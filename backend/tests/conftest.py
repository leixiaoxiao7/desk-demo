"""Test-wide fixtures and environment guardrails.

Tests must never call real providers (CLAUDE.md §5). The developer's
.env may set PROVIDER_MODE=real for demo runs; process env beats the
.env file in pydantic-settings, so forcing it here keeps tests in mock
mode regardless of the local .env.
"""
from __future__ import annotations

import asyncio
import atexit
import os
import shutil
import tempfile
from pathlib import Path

os.environ["PROVIDER_MODE"] = "mock"

# Isolate the database the same way. `app.deps` resolves DB_PATH when it
# builds the service container, so without this every WebSocket integration
# test writes sessions, messages and action_log rows straight into the demo
# database the developer runs `uvicorn` against.
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="voicedesk-tests-"))
os.environ["DB_PATH"] = str(_TEST_DB_DIR / "voicedesk.db")
atexit.register(shutil.rmtree, _TEST_DB_DIR, True)


def _seed_test_database() -> None:
    """Give the isolated database the same demo rows as the dev one.

    Tests that stub `profile_store` do not need this, but the ones that go
    through the real patient lookup do, and they used to get those rows for
    free from the shared dev database.
    """
    from scripts.seed_db import seed_database

    asyncio.run(seed_database(Path(os.environ["DB_PATH"]), reset=False))


_seed_test_database()
