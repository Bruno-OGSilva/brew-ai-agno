import pytest

from src import config


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(config.st, "secrets", {})
    for name in ("OPENAI_API_KEY", "ACCESS_CODE", "CHAT_MODEL", "SESSION_LIMIT", "DAILY_LIMIT"):
        monkeypatch.delenv(name, raising=False)


def test_secrets_win_over_env(monkeypatch):
    monkeypatch.setenv("CHAT_MODEL", "from-env")
    assert config.load_settings().chat_model == "from-env"
    monkeypatch.setattr(config.st, "secrets", {"CHAT_MODEL": "from-secrets"})
    assert config.load_settings().chat_model == "from-secrets"


def test_blank_values_use_defaults(monkeypatch):
    monkeypatch.setenv("SESSION_LIMIT", "")
    assert config.load_settings().session_limit == 15


def test_secrets_stay_out_of_repr(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("ACCESS_CODE", "fake-code")
    text = repr(config.load_settings())
    assert "fake-key" not in text and "fake-code" not in text
