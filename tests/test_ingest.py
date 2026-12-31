import pytest

from src.ingest import join_lines, open_collection, split_long, strip_web_clutter, sync


def chunk(id_, text, **meta):
    return {"id": id_, "text": text, "metadata": {"page": 1, **meta}}


@pytest.fixture
def embedder():
    calls = []

    def embed(texts):
        calls.extend(texts)
        return [[1.0, float(len(text))] for text in texts]

    embed.calls = calls
    return embed


def test_second_run_adds_and_pays_for_nothing(tmp_path, embedder):
    collection = open_collection(tmp_path, "fake")
    chunks = [chunk("a", "one"), chunk("b", "two")]
    sync(collection, chunks, embedder)
    result = sync(collection, chunks, embedder)
    assert result == {"embedded": 0, "relabelled": 0, "removed": 0}
    assert collection.count() == 2
    assert embedder.calls == ["one", "two"]


def test_changes_replace_old_pages(tmp_path, embedder):
    collection = open_collection(tmp_path, "fake")
    sync(collection, [chunk("a", "one"), chunk("b", "two"), chunk("c", "three")], embedder)
    result = sync(collection, [chunk("a", "new"), chunk("b", "two", priority=1)], embedder)
    assert result == {"embedded": 1, "relabelled": 1, "removed": 1}
    stored = collection.get()
    assert dict(zip(stored["ids"], stored["documents"], strict=True)) == {"a": "new", "b": "two"}


def test_web_clutter_goes_and_report_text_stays():
    page = "View All News\nNet sales fell 1.6%.\nNEWS DETAILS\n1\nOVERVIEW\nNEWS\n12/30/26, 8:01 PM"
    assert strip_web_clutter(page) == "Net sales fell 1.6%.\n1"
    assert strip_web_clutter("Source: Molson Coors\nCONTACT US\nSIGN UP") == "Source: Molson Coors"


def test_join_lines_keeps_hyphens_and_numbers():
    assert (
        join_lines("long-\nterm no-alcohol\nrevenue 16 512")
        == "long-term no-alcohol revenue 16 512"
    )
    assert join_lines("range -\n5.0%") == "range - 5.0%"


def test_split_long_loses_no_words():
    text = "word " * 50
    parts = split_long(text.strip(), limit=60)
    assert all(len(part) <= 60 for part in parts)
    assert " ".join(parts) == text.strip()
