"""The API's protection. The agent never runs here, so nothing calls OpenAI."""

import pytest
from fastapi.testclient import TestClient

import api
from src import search
from src.agent import build_agent

KEY = "k" * 40
AUTH = {"Authorization": f"Bearer {KEY}"}
# An unknown agent: AgentOS answers 404 after the gate has done its work.
RUN = "/agents/no-such-agent/runs"


@pytest.fixture
def client():
    return TestClient(api.create_app(build_agent(search=object()), KEY, daily_limit=2))


def test_refuses_to_start_without_a_strong_key():
    for key in ("", "short"):
        with pytest.raises(RuntimeError):
            api.create_app(build_agent(search=object()), key, daily_limit=2)


def test_docs_are_public_and_list_only_what_is_reachable(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/health").json()["status"] == "ok"
    spec = client.get("/openapi.json").json()
    listed = {(m.upper(), path) for path, methods in spec["paths"].items() for m in methods}
    assert listed == api.ENDPOINTS
    assert KEY not in str(spec)
    run = spec["paths"]["/agents/{agent_id}/runs"]["post"]
    form = run["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert set(form["properties"]) == {"message", "stream", "session_id"}


def test_everything_else_needs_the_key(client):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": KEY}):
        assert client.get("/agents", headers=headers).status_code == 401
        assert client.post(RUN, data={"message": "x"}, headers=headers).status_code == 401
    assert client.get("/agents", headers=AUTH).status_code == 200


def test_unused_endpoints_are_hidden_even_with_the_key(client):
    for path in ("/sessions", "/config", "/info", "/metrics", "/agents/a/runs/b", "/agents/"):
        assert client.get(path, headers=AUTH).status_code == 404
    assert client.delete("/sessions", headers=AUTH).status_code == 404


def test_daily_limit_counts_only_callers_with_the_key(client):
    for _ in range(5):
        client.post(RUN, data={"message": "x"})
    codes = [client.post(RUN, data={"message": "x"}, headers=AUTH).status_code for _ in range(3)]
    assert codes == [404, 404, 429]


def test_long_requests_are_refused_and_not_counted(client):
    for _ in range(3):
        response = client.post(RUN, data={"message": "x" * 30_000}, headers=AUTH)
        assert response.status_code == 413
    assert client.post(RUN, data={"message": "x"}, headers=AUTH).status_code == 404


def test_questions_wait_for_the_search_index_and_do_not_count():
    index = {"ready": False}
    app = api.create_app(build_agent(search=object()), KEY, 1, ready=lambda: index["ready"])
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    for _ in range(3):
        assert client.post(RUN, data={"message": "x"}, headers=AUTH).status_code == 503
    index["ready"] = True
    assert client.post(RUN, data={"message": "x"}, headers=AUTH).status_code == 404


def test_missing_index_is_not_created_by_looking_for_it(monkeypatch, tmp_path):
    monkeypatch.setattr(search, "CHROMA_DIR", tmp_path / "chroma")
    assert not search.SearchWhenReady().ready()
    assert not (tmp_path / "chroma").exists()
