"""Clock utilities for getting current time, with demo override support."""
from datetime import datetime, date
from zoneinfo import ZoneInfo
from app.config import settings

TIMEZONE = ZoneInfo("Asia/Hong_Kong")


def now() -> datetime:
    """Return current datetime in Hong Kong timezone.

    If DEMO_NOW is set (format: YYYY-MM-DD HH:MM), returns that time instead.
    """
    if settings.demo_now:
        try:
            dt = datetime.strptime(settings.demo_now, "%Y-%m-%d %H:%M")
            return dt.replace(tzinfo=TIMEZONE)
        except ValueError:
            pass  # Fall through to real time
    return datetime.now(TIMEZONE)


def today() -> date:
    """Return current date in Hong Kong timezone."""
    return now().date()
