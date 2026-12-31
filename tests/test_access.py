from datetime import date

from src.access import DailyLimit, code_matches


def test_code_must_match_exactly_and_an_unset_code_opens_nothing():
    assert code_matches(" LAGER ", "LAGER")
    assert not code_matches("lager", "LAGER")
    assert not code_matches("", "")
    assert not code_matches("anything", "")
    assert not code_matches("é", "LAGER")


def test_daily_limit_stops_and_starts_again_the_next_day():
    day = [date(2026, 1, 1)]
    limit = DailyLimit(2, today=lambda: day[0])
    assert [limit.take(), limit.take(), limit.take()] == [True, True, False]
    day[0] = date(2026, 1, 2)
    assert limit.take()
