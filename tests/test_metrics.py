import csv
import re

import pymupdf
import pytest

from src.config import BREWERS, METRICS_CSV, ROOT
from src.metrics import PERIODS, Metrics, growth_numbers, printed_forms, read_metrics

ROWS = read_metrics()
# Tables saved as an image, with no text to search. Checked by eye.
PICTURES = {("files/asahi/asahi_q3_2026_presentation.pdf", "15")}


@pytest.fixture
def metrics(tmp_path):
    """The drafted table with every row marked as checked, so the lookups can be tested."""
    path = tmp_path / "metrics.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(ROWS[0]))
        writer.writeheader()
        writer.writerows({**row, "checked": "yes"} for row in ROWS)
    return Metrics(path)


def figures(result):
    return {
        (r["company_term"], r["value"], r["growth_pct"], r["growth_basis"]) for r in result["rows"]
    }


# --- The table itself ---------------------------------------------------------------------


def test_every_row_is_complete():
    for row in ROWS:
        assert row["brewer_id"] in BREWERS and row["period"] in PERIODS, row
        assert row["measure"] and row["company_term"] and row["basis"], row
        assert row["file"] and row["page"].isdigit(), row
        assert row["value"] or row["growth_pct"], row
        assert bool(row["value"]) == bool(row["unit"]), row
        assert row["growth_basis"] in ("", "organic", "constant currency", "reported"), row
        assert row["growth_pct"] or not row["growth_basis"], row
        assert row["checked"] in ("yes", "no"), row
        assert row["period"] != "9m_2026" or row["brewer_id"] == "asahi", row


def test_no_row_is_repeated():
    keys = [tuple(v for k, v in row.items() if k != "checked") for row in ROWS]
    assert len(keys) == len(set(keys))


@pytest.mark.skipif(not (ROOT / "files").exists(), reason="The reports aren't in the repo")
def test_every_figure_is_on_its_page():
    text = {}
    for file, page in {(row["file"], int(row["page"])) for row in ROWS}:
        with pymupdf.open(ROOT / file) as pdf:
            text[file, page] = " ".join(pdf[page - 1].get_text().split())
    missing = []
    for row in ROWS:
        if (row["file"], row["page"]) in PICTURES:
            continue
        page = text[row["file"], int(row["page"])]
        numbers = [row["value"]] if row["value"] else []
        numbers += growth_numbers(row["growth_pct"])
        for number in numbers:
            forms = "|".join(re.escape(form) for form in printed_forms(number))
            if not re.search(rf"(?<![\d.,])(?:{forms})(?![\d]|[.,]\d)", page):
                missing.append((row["company_term"], number, row["file"], row["page"]))
        in_words = row["growth_pct"] and not growth_numbers(row["growth_pct"])
        if in_words and row["growth_pct"] not in page:
            missing.append((row["company_term"], row["growth_pct"], row["file"]))
    assert missing == []


# --- get_metrics --------------------------------------------------------------------------


def test_number_questions(metrics):
    get = metrics.get_metrics
    assert ("Revenue", "16512", "4.9", "organic") in figures(get("abi", "revenue", "q3_2026"))
    assert ("Net revenue (beia)", "28890", "1.6", "organic") in figures(
        get("Heineken", "revenue", "fy_2025")
    )
    assert figures(get("molson_coors", "revenue", "fy_2025")) == {
        ("Net sales", "11140.8", "-4.2", "reported"),
        ("Net sales", "11140.8", "-4.8", "constant currency"),
    }
    regions = get("carlsberg", "volume_by_region", "q3_2026")["rows"]
    assert [r["growth_pct"] for r in regions] == ["-6.7", "7.5", "0.3"]
    core = get("asahi", "operating_profit", "9m_2026")
    assert ("Core Operating Profit", "207064", "-6.5", "constant currency") in figures(core)
    assert figures(get("carlsberg", "beer_volume", "q3_2026")) == {
        ("Beer", "26.7", "-3.5", "organic")
    }


def test_carlsberg_has_three_operating_profits(metrics):
    rows = metrics.get_metrics("carlsberg", "operating_profit", "fy_2025")["rows"]
    assert {r["value"] for r in rows} == {"13356", "13996", "13686"}


def test_asahi_nine_months_stand_in_only_when_there_is_no_quarter(metrics):
    result = metrics.get_metrics("asahi", "eps", "q3_2026")
    assert {r["period"] for r in result["rows"]} == {"9m_2026"}
    assert any("nine months" in note for note in result["notes"])


def test_quarter_comparison_covers_everyone_and_flags_currencies(metrics):
    result = metrics.get_metrics(None, "revenue", "q3_2026")
    assert {r["brewer"] for r in result["rows"]} == set(BREWERS.values())
    assert {r["period"] for r in result["rows"]} == {"q3_2026"}
    assert not any("nine months" in note for note in result["notes"])
    assert any("currencies" in note for note in result["notes"])


def test_nothing_found_says_what_exists(metrics):
    result = metrics.get_metrics(["heineken", "Diageo"], "beer_volume", "q3_2026")
    assert result["rows"] == []
    assert "Diageo" in result["notes"][0]
    assert "Heineken q3_2026 total_volume" in result["notes"][1]


def test_only_checked_rows_come_back(tmp_path):
    path = tmp_path / "metrics.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(ROWS[0]))
        writer.writeheader()
        writer.writerows({**row, "checked": "no"} for row in ROWS)
    result = Metrics(path).get_metrics("abi", "revenue", "q3_2026")
    assert result["rows"] == []
    assert "nothing yet" in result["notes"][0]


def test_the_table_is_saved_as_plain_utf8():
    assert not METRICS_CSV.read_bytes().startswith(b"\xef\xbb\xbf")
