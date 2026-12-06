"""A signed-in patient portal binds its patient before the first turn.

The phone front desk identifies callers mid-conversation; a portal already
knows who is calling, so `/ws?patient=<id>` loads that patient's profile and
soft memories up front. Without it the long-term memory layer is unreachable.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.deps import get_deps
from app.main import app
from app.memory.profile_store import PatientContext
from app.memory.soft import MemoryHit
from tests.integration.conftest import recv_json, recv_until

PATIENT_ID = "P0002"


def _hello():
    return {
        "type": "hello",
        "id": "test-hello",
        "ts": 1234567890000,
        "turn_no": None,
        "payload": {
            "lang_mode": "auto",
            "client": {"ua": "test", "sample_rate": 16000},
        },
    }


@pytest.fixture
def seeded_patient(monkeypatch):
    """Serve one patient and one memory without touching the demo database."""
    deps = get_deps()
    context = PatientContext(
        patient_id=PATIENT_ID,
        phone="92345678",
        name_zh="李美儀",
        name_en="Lee Mei Yi",
        preferred_call="李太",
        lang_pref="yue",
        consent_memory=True,
    )

    async def get_context(patient_id: str):
        return context if patient_id == PATIENT_ID else None

    async def list_memories(patient_id: str):
        if patient_id != PATIENT_ID:
            return []
        return [MemoryHit(id="soft:1", text="通常去沙田分店", created_at="2026-12-01")]

    monkeypatch.setattr(deps.profile_store, "get_context", get_context)
    monkeypatch.setattr(deps.soft_memory, "list", list_memories)
    return context


def test_signed_in_patient_is_bound_at_connect(seeded_patient):
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws?patient={PATIENT_ID}") as websocket:
            websocket.send_json(_hello())

            hello_ack = recv_json(websocket)
            assert hello_ack["type"] == "hello_ack"

            state = recv_json(websocket)
            assert state["type"] == "state"
            assert state["payload"]["patient"]["name"] == "李美儀"
            assert state["payload"]["patient"]["patient_id"] == "P0002"
            assert "phone" not in state["payload"]["patient"]

            identified, _seen = recv_until(websocket, "patient_identified")
            assert identified["payload"]["profile"]["preferred_call"] == "李太"

            memory, _seen = recv_until(websocket, "memory_updated")
            items = memory["payload"]["items"]
            assert [item["text"] for item in items] == ["通常去沙田分店"]


def test_unknown_patient_leaves_the_session_anonymous(seeded_patient):
    with TestClient(app) as client:
        with client.websocket_connect("/ws?patient=P9999") as websocket:
            websocket.send_json(_hello())

            assert recv_json(websocket)["type"] == "hello_ack"
            state = recv_json(websocket)
            assert state["payload"]["patient"] is None


def test_no_patient_param_leaves_the_session_anonymous(seeded_patient):
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json(_hello())

            assert recv_json(websocket)["type"] == "hello_ack"
            state = recv_json(websocket)
            assert state["payload"]["patient"] is None
