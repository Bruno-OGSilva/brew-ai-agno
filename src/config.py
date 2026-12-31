"""Settings, paths and brewer names. Real environment variables win over .env."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"
TMP_DIR = ROOT / "tmp"
DOCUMENTS_CSV = DATA_DIR / "documents.csv"
METRICS_CSV = DATA_DIR / "metrics.csv"
SAVED_ANSWERS_JSON = DATA_DIR / "saved_answers.json"
CHROMA_DIR = Path(os.getenv("CHROMA_DIR") or TMP_DIR / "chroma")  # on Render, a folder on its disk

BREWERS = {
    "abi": "AB InBev",
    "heineken": "Heineken",
    "carlsberg": "Carlsberg",
    "asahi": "Asahi",
    "molson_coors": "Molson Coors",
}


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = field(repr=False)
    access_code: str = field(repr=False)
    api_key: str = field(repr=False)
    api_url: str
    chat_model: str
    embed_model: str
    session_limit: int
    daily_limit: int


def _read(name: str, default: str = "") -> str:
    # A blank entry, as in .env.example, counts as not set.
    return os.getenv(name, "").strip() or default


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        openai_api_key=_read("OPENAI_API_KEY"),
        access_code=_read("ACCESS_CODE"),
        api_key=_read("API_KEY"),
        api_url=_read("API_URL", "http://127.0.0.1:10000").rstrip("/"),
        chat_model=_read("CHAT_MODEL", "gpt-6.1-terra"),
        embed_model=_read("EMBED_MODEL", "text-embedding-3-small"),
        session_limit=int(_read("SESSION_LIMIT", "15")),
        daily_limit=int(_read("DAILY_LIMIT", "100")),
    )
