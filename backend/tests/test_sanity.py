"""Basic sanity tests for T01."""
from app.config import settings
from app.clock import now, today


def test_settings_loads():
    """Test that settings can be loaded."""
    assert settings.provider_mode in ["mock", "real"]


def test_clock_functions():
    """Test that clock functions work."""
    current = now()
    assert current is not None
    current_date = today()
    assert current_date is not None
