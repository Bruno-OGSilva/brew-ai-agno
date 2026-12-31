"""The API. AgentOS serves the agent over HTTP, with interactive docs at /docs.

It holds the OpenAI key and the daily limit. app.py is its only intended caller.

uv run python api.py        then open http://localhost:10000/docs
"""

import copy
import hmac
import json
import os
import re
from collections.abc import Callable

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.os.settings import AgentOSSettings
from fastapi import FastAPI
from starlette.responses import JSONResponse

from src.access import DailyLimit
from src.agent import build_agent
from src.config import load_settings
from src.search import SearchWhenReady

MIN_KEY_CHARS = 32
MAX_BODY_BYTES = 20_000  # a question plus the saved answers shown before it

# AgentOS adds about 100 endpoints. Only these are reachable, and only these are in the docs.
ENDPOINTS = {
    ("GET", "/health"),
    ("GET", "/agents"),
    ("GET", "/agents/{agent_id}"),
    ("POST", "/agents/{agent_id}/runs"),
}
DOCS = {("GET", path) for path in ("/docs", "/redoc", "/openapi.json")}
PUBLIC = DOCS | {("GET", "/health")}
RUN = ("POST", "/agents/{agent_id}/runs")
# The docs page pre-fills every field, and AgentOS's upload fields then make "Try it out" fail.
RUN_FORM = {
    "type": "object",
    "required": ["message"],
    "properties": {
        "message": {"type": "string", "example": "What was Heineken's total volume in Q3 2026?"},
        "stream": {"type": "boolean", "default": True},
        "session_id": {"type": "string", "example": "my-test"},
    },
}

DESCRIPTION = """
The agent behind **Brewer Financial Chat**. It answers questions about AB InBev, Heineken,
Carlsberg, Asahi and Molson Coors, using only their full-year 2025 and third-quarter 2026 reports.

Anyone can read these docs. Calling the agent costs money, so every endpoint except `/health`
needs a private key, sent as `Authorization: Bearer <key>`. To try the agent, use the chat app.

Send `message`, `stream=true` and a `session_id` to `POST /agents/brewer-financial-chat/runs`. The
answer arrives as server-sent events: `ToolCallStarted` when it looks something up, then
`RunContent` for each piece of text. Reuse the `session_id` to ask a follow-up question.

A personal project, not affiliated with the brewers. Not investment advice.
"""


class Gate:
    """Runs before AgentOS: hides unused endpoints, checks the key, then the limits."""

    # AgentOS checks the key too, but accepts it in other forms, which would slip past the limit.

    def __init__(self, app, api_key: str, limit: DailyLimit, ready: Callable[[], bool]):
        self.app = app
        self.expected = f"Bearer {api_key}".encode()
        self.limit = limit
        self.ready = ready

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        refusal = self._refusal(scope)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        elif refusal:
            await refusal(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    def _refusal(self, scope) -> JSONResponse | None:
        if scope["type"] != "http":
            return None
        endpoint = find_endpoint(scope["method"], scope["path"])
        if endpoint is None:
            return JSONResponse({"detail": "Not found"}, 404)
        headers = dict(scope["headers"])
        if endpoint in PUBLIC:
            return None
        if not hmac.compare_digest(headers.get(b"authorization", b""), self.expected):
            return JSONResponse({"detail": "Missing or wrong key"}, 401)
        if endpoint != RUN:
            return None
        size = headers.get(b"content-length", b"")
        if not size.isdigit() or int(size) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "The question is too long"}, 413)
        if not self.ready():
            return JSONResponse({"detail": "The search index isn't in place yet"}, 503)
        if not self.limit.take():
            return JSONResponse({"detail": "Daily limit reached"}, 429)
        return None


def find_endpoint(method: str, path: str) -> tuple[str, str] | None:
    for allowed_method, template in ENDPOINTS | DOCS:
        pattern = re.sub(r"{\w+}", "[^/]+", template)
        if method == allowed_method and re.fullmatch(pattern, path):
            return allowed_method, template
    return None


def trim_docs(spec: dict) -> dict:
    """Keep only the reachable endpoints, and the schemas they mention."""
    spec = copy.deepcopy(spec)
    paths = {}
    for path, methods in spec["paths"].items():
        kept = {m: detail for m, detail in methods.items() if (m.upper(), path) in ENDPOINTS}
        if kept:
            paths[path] = kept
    form = paths[RUN[1]]["post"]["requestBody"]["content"]["multipart/form-data"]
    form["schema"] = RUN_FORM
    for path in ("/agents/{agent_id}", RUN[1]):
        for detail in paths[path].values():
            detail["parameters"][0]["example"] = "brewer-financial-chat"
    spec["paths"] = paths
    schemas = spec.get("components", {}).get("schemas", {})
    used, to_read = set(), [json.dumps(paths)]
    while to_read:
        for name in re.findall(r"#/components/schemas/([^\"]+)", to_read.pop()):
            if name in schemas and name not in used:
                used.add(name)
                to_read.append(json.dumps(schemas[name]))
    if schemas:
        spec["components"]["schemas"] = {n: s for n, s in schemas.items() if n in used}
    return spec


def create_app(
    agent: Agent, api_key: str, daily_limit: int, ready: Callable[[], bool] = lambda: True
) -> FastAPI:
    if len(api_key) < MIN_KEY_CHARS:
        # Without a key, AgentOS would let anyone spend the OpenAI credit.
        raise RuntimeError(f"Set API_KEY to a random value of at least {MIN_KEY_CHARS} characters")
    agent_os = AgentOS(
        name=agent.name,
        agents=[agent],
        settings=AgentOSSettings(os_security_key=api_key),
        telemetry=False,
    )
    app = agent_os.get_app()
    app.title = "Brewer Financial Chat API"
    app.description = DESCRIPTION
    full_docs = app.openapi
    app.openapi = lambda: trim_docs(full_docs())
    app.add_middleware(Gate, api_key=api_key, limit=DailyLimit(daily_limit), ready=ready)
    return app


def main() -> None:
    settings = load_settings()
    search = SearchWhenReady()
    if not search.ready():  # opened now, so the first visitor doesn't wait for it
        print("No search index yet, so questions are refused until it is copied.", flush=True)
    app = create_app(
        build_agent(search=search), settings.api_key, settings.daily_limit, search.ready
    )
    port = os.getenv("PORT")  # set by the host; without it, only this computer can connect
    uvicorn.run(app, host="0.0.0.0" if port else "127.0.0.1", port=int(port or 10000))


if __name__ == "__main__":
    main()
