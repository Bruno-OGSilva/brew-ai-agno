import pytest

from src import config


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda *_: None)
    for name in ("OPENAI_API_KEY", "ACCESS_CODE", "API_KEY", "API_URL", "SESSION_LIMIT"):
        monkeypatch.delenv(name, raising=False)


def test_api_url_has_no_trailing_slash(monkeypatch):
    assert config.load_settings().api_url == "http://127.0.0.1:10000"
    monkeypatch.setenv("API_URL", "https://example.com/")
    assert config.load_settings().api_url == "https://example.com"


def test_blank_values_use_defaults(monkeypatch):
    monkeypatch.setenv("SESSION_LIMIT", "")
    assert config.load_settings().session_limit == 15


def test_secrets_stay_out_of_repr(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("ACCESS_CODE", "fake-code")
    monkeypatch.setenv("API_KEY", "fake-api")
    text = repr(config.load_settings())
    assert "fake-key" not in text and "fake-code" not in text and "fake-api" not in text
