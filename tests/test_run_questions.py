from tests.run_questions import check

TOOL = '{"value": "16512", "growth_pct": "4.9", "title": "AB InBev Q3 2026 press release", "file": "f", "page": "1"}'
SEARCH = "[Asahi Q3 2026 presentation, p. 3]\nDown 6.5% in 9M 2026\n\n[Asahi Q3 2026 presentation, p. 4]\nx"
ROW = {"question": "Revenue in Q3 2026?", "expected_answer": "$16,512M, up 4.9%."}


def test_a_good_answer_passes():
    answer = (
        "Q3 2026 revenue was $16,512 million, up 4.9%. Asahi fell 6.5%.\n\n"
        "Sources: AB InBev Q3 2026 press release, p. 1; Asahi Q3 2026 presentation, pp. 3\u20134."
    )
    result = check(ROW, answer, [TOOL, SEARCH])
    assert result.pop("has_source")
    assert not any(result.values()), result


def test_problems_are_flagged():
    answer = (
        "Revenue was $16,513 million.\n\n"
        "Sources: AB InBev Q3 2026 press release, p. 2; Asahi Announcement 10/2026, p. 4"
    )
    result = check(ROW, answer, [TOOL, SEARCH])
    assert result["expected_figures_missing"] == [4.9, 16512.0]
    assert result["figures_not_from_tools"] == [16513.0]
    assert result["pages_not_looked_up"] == [("AB InBev Q3 2026 press release", 2)]
    assert result["sources_not_recognised"] == ["Asahi Announcement 10/2026, p. 4"]
    assert not check(ROW, "It was $16,512 million.", [TOOL])["has_source"]
