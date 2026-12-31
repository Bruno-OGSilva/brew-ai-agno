"""Build the search index from the report PDFs. Run by hand, never when the app starts:

uv run python -m src.ingest
"""

import csv
import re

import chromadb
import pymupdf
from openai import OpenAI

from src.config import CHROMA_DIR, DOCUMENTS_CSV, ROOT, load_settings

MIN_WORDS = 25
# The embedding model takes 8,191 tokens. Dense tables run to about 2 characters per token.
MAX_CHARS = 16_000
EMBED_BATCH = 50


def read_documents() -> list[dict]:
    """Every report that goes into search. Priority 0 is the workbook, which never does."""
    with DOCUMENTS_CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = [{**row, "priority": int(row["priority"])} for row in csv.DictReader(f)]
    return [row for row in rows if row["priority"] > 0]


def strip_web_clutter(text: str) -> str:
    """Remove the site menu, footer and print stamp from a page saved from a browser.

    The menu starts at "OVERVIEW" and the site footer at "CONTACT US". Both come after
    the report's own text on the page.
    """
    lines = [line.strip() for line in text.splitlines()]
    for marker in ("CONTACT US", "OVERVIEW"):
        if marker in lines:
            lines = lines[: lines.index(marker)]
    return "\n".join(
        line for line in lines if line != "NEWS DETAILS" and not line.startswith("View All News")
    )


def join_lines(text: str) -> str:
    text = re.sub(r"[\ue000-\uf8ff\x00]", " ", text)  # icon glyphs with no meaning as text
    text = re.sub(r"(?<=\w)-[ \t]*\n\s*(?=[a-z])", "-", text)  # "long-\nterm" -> "long-term"
    return " ".join(text.split())


def split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    parts = []
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        cut = cut if cut > 0 else limit
        parts.append(text[:cut])
        text = text[cut:].strip()
    return [*parts, text]


def read_chunks(doc: dict) -> list[dict]:
    """One chunk per page, with the same id on every run."""
    is_web_page = doc["brewer_id"] == "molson_coors" and doc["doc_type"] == "press-release"
    keys = ("brewer_id", "brewer", "report_period", "doc_type", "priority", "title", "file")
    chunks = []
    with pymupdf.open(ROOT / doc["file"]) as pdf:
        for number, page in enumerate(pdf, start=1):
            text = page.get_text()
            text = join_lines(strip_web_clutter(text) if is_web_page else text)
            if len(text.split()) < MIN_WORDS:
                continue
            for part, piece in enumerate(split_long(text), start=1):
                chunks.append(
                    {
                        "id": f"{doc['file']}#p{number}.{part}",
                        "text": piece,
                        "metadata": {**{k: doc[k] for k in keys}, "page": number},
                    }
                )
    return chunks


def open_collection(path=CHROMA_DIR, embed_model: str | None = None):
    model = embed_model or load_settings().embed_model
    client = chromadb.PersistentClient(path=str(path))
    # The model is in the name because vectors from two models can't be mixed.
    return client.get_or_create_collection(
        f"reports-{model}",
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )


def sync(collection, chunks: list[dict], embed) -> dict[str, int]:
    """Make the collection match the chunks, paying to embed only new or changed text."""
    stored = collection.get(include=["documents", "metadatas"])
    current = {
        id_: (text, meta)
        for id_, text, meta in zip(
            stored["ids"], stored["documents"], stored["metadatas"], strict=True
        )
    }
    to_embed = [c for c in chunks if current.get(c["id"], (None,))[0] != c["text"]]
    embed_ids = {c["id"] for c in to_embed}
    relabel = [
        c for c in chunks if c["id"] not in embed_ids and current[c["id"]][1] != c["metadata"]
    ]
    stale = sorted(current.keys() - {c["id"] for c in chunks})

    for start in range(0, len(to_embed), EMBED_BATCH):
        batch = to_embed[start : start + EMBED_BATCH]
        collection.upsert(
            ids=[c["id"] for c in batch],
            documents=[c["text"] for c in batch],
            metadatas=[c["metadata"] for c in batch],
            embeddings=embed([c["text"] for c in batch]),
        )
    if relabel:
        collection.update(
            ids=[c["id"] for c in relabel], metadatas=[c["metadata"] for c in relabel]
        )
    if stale:
        collection.delete(ids=stale)
    return {"embedded": len(to_embed), "relabelled": len(relabel), "removed": len(stale)}


def main() -> None:
    settings = load_settings()
    client = OpenAI(api_key=settings.openai_api_key)
    tokens = 0

    def embed(texts: list[str]) -> list[list[float]]:
        nonlocal tokens
        response = client.embeddings.create(input=texts, model=settings.embed_model)
        tokens += response.usage.total_tokens
        return [item.embedding for item in response.data]

    chunks = [chunk for doc in read_documents() for chunk in read_chunks(doc)]
    collection = open_collection(embed_model=settings.embed_model)
    result = sync(collection, chunks, embed)
    print(f"{len(chunks)} chunks read, {collection.count()} in the index")
    print(", ".join(f"{count} {name}" for name, count in result.items()), f"({tokens} tokens)")


if __name__ == "__main__":
    main()
