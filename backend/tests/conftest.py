"""Test-wide fixtures and environment guardrails.

Tests must never call real providers (CLAUDE.md §5). The developer's
.env may set PROVIDER_MODE=real for demo runs; process env beats the
.env file in pydantic-settings, so forcing it here keeps tests in mock
mode regardless of the local .env.
"""
from __future__ import annotations

import os

os.environ["PROVIDER_MODE"] = "mock"