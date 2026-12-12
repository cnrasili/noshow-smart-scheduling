import itertools
from datetime import date, timedelta

import pytest

from web_backend.holidays import EID_AL_ADHA, EID_AL_FITR, is_holiday


@pytest.mark.parametrize(
    ("month", "day"), [(1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)]
)
def test_fixed_holidays_apply_in_every_year(month, day) -> None:
    assert all(is_holiday(date(year, month, day)) for year in (2026, 2027, 2060))


@pytest.mark.parametrize(
    ("first", "last"),
    [
        (date(2027, 3, 9), date(2027, 3, 11)),
        (date(2028, 5, 5), date(2028, 5, 8)),
        (date(2033, 12, 23), date(2033, 12, 25)),
    ],
)
def test_religious_holidays_cover_exactly_their_days(first, last) -> None:
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]

    assert all(is_holiday(day) for day in days)
    # The day before is a half-day holiday from 13:00, so its morning session stays open
    assert not is_holiday(first - timedelta(days=1))
    assert not is_holiday(last + timedelta(days=1))


@pytest.mark.parametrize("first_days", [EID_AL_FITR, EID_AL_ADHA], ids=["fitr", "adha"])
def test_religious_holidays_are_listed_for_every_year_to_2035(first_days) -> None:
    assert {day.year for day in first_days} == set(range(2027, 2036))
    # A lunar year has 354 or 355 days, so a mistyped date breaks the distance
    gaps = {(later - earlier).days for earlier, later in itertools.pairwise(first_days)}
    assert gaps == {354, 355}


def test_eid_al_fitr_falls_twice_in_2033() -> None:
    # The first one follows New Year's Day
    assert [n for n in range(1, 8) if is_holiday(date(2033, 1, n))] == [1, 2, 3, 4]
    assert date(2033, 12, 23) in EID_AL_FITR


def test_ordinary_days_are_not_holidays() -> None:
    assert not is_holiday(date(2026, 12, 31))
    assert not is_holiday(date(2027, 1, 4))
    assert not is_holiday(date(2027, 10, 28))
