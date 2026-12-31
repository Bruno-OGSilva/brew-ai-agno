"""How the screen talks to the API."""

import json
import time
from collections.abc import Iterator

import httpx

AGENT_ID = "brewer-financial-chat"
WAKE_SECONDS = 240  # a free host sleeps when idle and can take a minute or two to start


class DailyLimitReached(Exception):
    pass


def is_awake(api_url: str) -> bool:
    try:
        return httpx.get(f"{api_url}/health", timeout=3).json().get("status") == "ok"
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def wait_until_awake(api_url: str, seconds: float = WAKE_SECONDS) -> None:
    deadline = time.monotonic() + seconds
    while not is_awake(api_url):
        if time.monotonic() > deadline:
            raise TimeoutError("The API did not start in time")
        time.sleep(1)


def ask(api_url: str, api_key: str, question: str, session_id: str) -> Iterator[dict]:
    """Yield the agent's events as they arrive."""
    with httpx.stream(
        "POST",
        f"{api_url}/agents/{AGENT_ID}/runs",
        headers={"Authorization": f"Bearer {api_key}"},
        data={"message": question, "stream": "true", "session_id": session_id},
        timeout=httpx.Timeout(90, connect=10),
    ) as response:
        if response.status_code == 429:
            raise DailyLimitReached
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data: "):
                yield json.loads(line.removeprefix("data: "))
