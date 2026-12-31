import csv
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.config import BREWERS, CHROMA_DIR, ROOT
from src.ingest import open_collection, sync
from src.search import ReportSearch, open_search

NEAR, FAR = [1.0, 0.0], [0.0, 1.0]


@pytest.fixture
def make_search(tmp_path):
    """Build a search over (brewer_id, priority, period, is_relevant) pages."""

    def build(pages):
        chunks, vectors = [], {}
        for number, (brewer_id, priority, period, relevant) in enumerate(pages, start=1):
            text = f"page {number}"
            vectors[text] = NEAR if relevant else FAR
            metadata = {
                "brewer_id": brewer_id,
                "brewer": BREWERS[brewer_id],
                "priority": priority,
                "report_period": period,
                "title": "t",
                "file": "f",
                "page": number,
            }
            chunks.append({"id": str(number), "text": text, "metadata": metadata})
        collection = open_collection(tmp_path, "fake")
        sync(collection, chunks, lambda texts: [vectors[t] for t in texts])
        asked = []
        search = ReportSearch(collection, lambda text: asked.append(text) or NEAR)
        search.asked = asked
        return search

    return build


def test_filters_by_brewer_and_period(make_search):
    search = make_search(
        [("abi", 1, "q3_2026", True), ("abi", 1, "fy_2025", True), ("asahi", 1, "q3_2026", True)]
    )
    assert [p.page for p in search.search_reports("volume", "AB InBev", "q3_2026")] == [1]
    assert [p.page for p in search.search_reports("volume", "asahi", "9m_2026")] == [3]


def test_annual_report_only_when_others_fall_short(make_search):
    enough = [("carlsberg", 1, "fy_2025", True)] * 3
    annual = [("carlsberg", 3, "fy_2025", True)]
    assert 4 not in [p.page for p in make_search(enough + annual).search_reports("x", "carlsberg")]


def test_annual_report_fills_the_gap(make_search):
    pages = [("carlsberg", 1, "fy_2025", True)] * 2 + [("carlsberg", 1, "fy_2025", False)]
    search = make_search([*pages, ("carlsberg", 3, "fy_2025", True)])
    assert 4 in [p.page for p in search.search_reports("x", "carlsberg")]


def test_no_brewer_is_crowded_out(make_search):
    search = make_search([("abi", 1, "q3_2026", True)] * 9 + [("asahi", 2, "q3_2026", False)])
    found = search.search_reports("volume", ["abi", "asahi"])
    assert len(found) == 6
    assert "Asahi" in {p.brewer for p in found}


def test_words_the_filters_cover_leave_the_query(make_search):
    search = make_search([("carlsberg", 1, "q3_2026", True)])
    search.search_reports("Why did Carlsberg's volume fall in Q3 2026?", "carlsberg", "q3_2026")
    search.search_reports("Why did Carlsberg's volume fall in Q3 2026?", "carlsberg")
    search.search_reports("Carlsberg Q3 2026", "carlsberg", "q3_2026")
    assert search.asked == [
        "Why did volume fall ?",
        "Why did volume fall in Q3 2026?",  # no period filter, so the period stays
        "Carlsberg Q3 2026",  # nothing else to search for
    ]


def test_unknown_brewer_or_period_is_an_error(make_search):
    search = make_search([("abi", 1, "q3_2026", True)])
    with pytest.raises(ValueError, match="diageo"):
        search.search_reports("revenue", "diageo")
    with pytest.raises(ValueError, match="q1_2020"):
        search.search_reports("revenue", "abi", "q1_2020")


# --- Against the real index and OpenAI: uv run pytest -m live -----------------------------


@pytest.fixture(scope="module")
def live_search():
    if not CHROMA_DIR.exists():
        pytest.skip("No index. Run: uv run python -m src.ingest")
    return open_search()


@pytest.mark.live
def test_why_questions_find_their_page(live_search):
    with (ROOT / "tests" / "test_questions.csv").open(encoding="utf-8-sig", newline="") as f:
        questions = [row for row in csv.DictReader(f) if row["category"] == "why"]
    assert len(questions) == 4

    def missing(row):
        expected = set()
        for source in row["sources"].split(";"):
            file, page = source.strip().rsplit(" p.", 1)
            expected.add((file, int(page)))
        brewer = next(iter(expected))[0].split("/")[1]
        found = live_search.search_reports(row["question"], brewer, "q3_2026")
        return row["id"], expected - {(p.file, p.page) for p in found}

    with ThreadPoolExecutor(4) as pool:
        assert dict(pool.map(missing, questions)) == {row["id"]: set() for row in questions}


@pytest.mark.live
def test_carlsberg_filter_returns_only_carlsberg(live_search):
    found = live_search.search_reports("How did Heineken's beer volume develop?", "carlsberg")
    assert len(found) == 6
    assert {p.brewer for p in found} == {"Carlsberg"}


@pytest.mark.live
def test_follow_ups_use_history_within_a_session_only(live_search):
    from src.agent import build_agent

    agent = build_agent(search=live_search)
    agent.run("What was Heineken's net revenue in Q3 2026?", session_id="visitor-1")
    follow_up = "And what was it for full-year 2025?"
    assert "28,890" in agent.run(follow_up, session_id="visitor-1").content
    assert "28,890" not in agent.run(follow_up, session_id="visitor-2").content
