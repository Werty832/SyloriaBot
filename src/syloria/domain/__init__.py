"""Domain rules that do not depend on infrastructure."""

from syloria.domain.retention import add_calendar_months, retention_deadline

__all__ = ["add_calendar_months", "retention_deadline"]
