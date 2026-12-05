"""Retention calculations.

Syloria stores every archival record for three calendar months from its own
``saved_at``. This is deliberately not "90 days": the wall-clock time of day is
preserved and a missing day in the target month is clamped to the last day of
that month.
"""

from __future__ import annotations

import calendar
from datetime import UTC, datetime

RETENTION_MONTHS = 3


def add_calendar_months(value: datetime, months: int = RETENTION_MONTHS) -> datetime:
    """Add *months* calendar months to a timezone-aware datetime.

    The result keeps the original timezone, time of day and microsecond. If the
    source day does not exist in the target month, the last day of that month is
    used (for example 31 January -> 30 April).
    """

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("A timezone-aware datetime is required.")

    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def retention_deadline(saved_at: datetime) -> datetime:
    """Return the UTC instant when a record saved at *saved_at* expires."""

    if saved_at.tzinfo is None or saved_at.utcoffset() is None:
        raise ValueError("A timezone-aware datetime is required.")
    return add_calendar_months(saved_at.astimezone(UTC), RETENTION_MONTHS)
