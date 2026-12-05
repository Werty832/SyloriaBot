from __future__ import annotations

from datetime import UTC, datetime

import pytest

from syloria.domain.retention import add_calendar_months, retention_deadline


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            datetime(2027, 1, 31, 12, 34, 56, 789000, tzinfo=UTC),
            datetime(2027, 4, 30, 12, 34, 56, 789000, tzinfo=UTC),
        ),
        (
            datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
            datetime(2027, 2, 28, 8, 0, tzinfo=UTC),
        ),
        (
            datetime(2027, 11, 30, 8, 0, tzinfo=UTC),
            datetime(2028, 2, 29, 8, 0, tzinfo=UTC),
        ),
        (
            datetime(2027, 8, 31, 23, 59, 59, tzinfo=UTC),
            datetime(2027, 11, 30, 23, 59, 59, tzinfo=UTC),
        ),
    ],
)
def test_three_calendar_months(source: datetime, expected: datetime) -> None:
    assert add_calendar_months(source) == expected


def test_time_of_day_is_preserved() -> None:
    source = datetime(2027, 5, 15, 6, 7, 8, 9000, tzinfo=UTC)
    result = add_calendar_months(source)
    assert (result.hour, result.minute, result.second, result.microsecond) == (6, 7, 8, 9000)


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValueError):
        add_calendar_months(datetime(2027, 1, 31))


def test_retention_deadline_converts_to_utc() -> None:
    source = datetime(2027, 1, 31, 12, 0, tzinfo=UTC)
    assert retention_deadline(source) == datetime(2027, 4, 30, 12, 0, tzinfo=UTC)
