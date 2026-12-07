"""Integration tests for the confirmation fast path and WS confirm handlers.

Regression tests for the production bug: the caller answered the readback
card in words ("确认"), the text turn went to the LLM which claimed the
booking was done, and no appointment was ever written — the turn never
reached ActionService.confirm. The WS button path was also broken: the
handler called confirm()/cancel() with a session_id kwarg the signature
does not have, raising TypeError on every button press.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import clock
from app.runtime.session import SessionRuntime, SessionState, TextInput


class FakeOutbox:
    """Collects JSON events; swallows binary TTS frames."""

    def __init__(self):
        self.events: list[dict] = []
        self.frames: list[bytes] = []

    async def send_json(self, envelope: dict) -> None:
        self.events.append(envelope)

    async def send_bytes(self, frame: bytes) -> None:
        self.frames.append(frame)


@pytest.fixture
async def live_deps(tmp_path: Path):
    """Real deps wired to a temp DB (eval-harness pattern, mock providers)."""
    import app.config
    import app.deps

    old_settings = app.config.settings
    test_settings = old_settings.model_copy()
    test_settings.db_path = str(tmp_path / "test.db")
    app.config.settings = test_settings
    app.deps._deps = None
    try:
        deps = app.deps.get_deps()
        await deps.repo.initialize()
        yield deps
    finally:
        app.config.settings = old_settings
        app.deps._deps = None


def _make_view():
    from app.protocol.views import ActionView

    return ActionView(
        action_id="",
        version=1,
        kind="book",
        status="pending",
        payload_hash="",
        expires_at="",
        title="確認預約",
        lines=[],
    )


def _book_payload(start: str) -> dict:
    return {
        "doctor_id": "dr_chan_tm",
        "branch_id": "central",
        "service_id": "gp",
        "start": start,
        "patient_name": "李子軒",
        "phone": "91234567",
        "patient_id": None,
        "relation": "son",
    }


async def _propose_booking(deps, session_id: str, start: str):
    session_ctx = SimpleNamespace(
        session_id=session_id,
        patient_id=None,
        offered_slots={("dr_chan_tm", start)},
    )
    return await deps.action_service.propose(
        session_ctx, "book", _book_payload(start), _make_view()
    )


def _make_runtime(deps, session_id: str) -> tuple[SessionRuntime, FakeOutbox]:
    state = SessionState(session_id=session_id, lang_mode="auto")
    outbox = FakeOutbox()
    return SessionRuntime(state, outbox, deps), outbox


def _events_of(outbox: FakeOutbox, event_type: str) -> list[dict]:
    return [e for e in outbox.events if e["type"] == event_type]


@pytest.mark.asyncio
async def test_spoken_confirm_executes_booking(live_deps):
    """The reported bug: typed "确认" must execute the pending booking."""
    deps = live_deps
    session_id = f"test_{uuid.uuid4().hex[:8]}"
    start = "2099-01-12T09:00:00+08:00"
    await _propose_booking(deps, session_id, start)

    runtime, outbox = _make_runtime(deps, session_id)
    await runtime.pipeline.run(TextInput(text="确认"))

    # The appointment is really written (was: never inserted), stored in
    # canonical "YYYY-MM-DDTHH:MM" form.
    from app.domain.schedule import normalize_start
    row = await deps.repo.execute(
        "SELECT * FROM appointments WHERE doctor_id = ? AND start = ?",
        ("dr_chan_tm", normalize_start(start)),
        fetch_one=True,
    )
    assert row is not None
    assert row["patient_name"] == "李子軒"
    assert row["relation"] == "son"
    assert row["status"] == "booked"

    # action_result carries the protocol shape with the executed view.
    results = _events_of(outbox, "action_result")
    assert len(results) == 1
    payload = results[0]["payload"]
    assert payload["ok"] is True
    assert payload["kind"] == "book"
    assert payload["error_code"] is None
    assert payload["view"]["status"] == "executed"

    # The caller hears the result template, not an LLM hallucination.
    sentences = _events_of(outbox, "assistant_sentence")
    texts = [s["payload"]["display_text"] for s in sentences]
    assert any("预约编号" in t for t in texts), texts


@pytest.mark.asyncio
async def test_spoken_cancel_drops_pending_booking(live_deps):
    """"取消" cancels the pending action; nothing is booked."""
    deps = live_deps
    session_id = f"test_{uuid.uuid4().hex[:8]}"
    start = "2099-01-12T09:30:00+08:00"
    await _propose_booking(deps, session_id, start)

    runtime, outbox = _make_runtime(deps, session_id)
    await runtime.pipeline.run(TextInput(text="取消"))

    row = await deps.repo.execute(
        "SELECT * FROM appointments WHERE start = ?", (start,), fetch_one=True
    )
    assert row is None

    updates = _events_of(outbox, "action_updated")
    assert len(updates) == 1
    assert updates[0]["payload"]["status"] == "cancelled"

    pending = deps.action_service.get_pending(session_id)
    assert pending.status == "cancelled"

    sentences = _events_of(outbox, "assistant_sentence")
    texts = [s["payload"]["display_text"] for s in sentences]
    assert any("先不做" in t for t in texts), texts


@pytest.mark.asyncio
async def test_expired_pending_confirm_says_expired_once(live_deps):
    """An expired card + "确认" → action_expired, then the stale card is dropped."""
    deps = live_deps
    session_id = f"test_{uuid.uuid4().hex[:8]}"
    start = "2099-01-12T10:00:00+08:00"
    pending = await _propose_booking(deps, session_id, start)
    pending.expires_at = clock.now() - timedelta(seconds=1)

    runtime, outbox = _make_runtime(deps, session_id)
    await runtime.pipeline.run(TextInput(text="确认"))

    row = await deps.repo.execute(
        "SELECT * FROM appointments WHERE start = ?", (start,), fetch_one=True
    )
    assert row is None

    sentences = _events_of(outbox, "assistant_sentence")
    texts = [s["payload"]["display_text"] for s in sentences]
    assert any("过期" in t for t in texts), texts

    # Discarded: a later "好" goes through the normal turn instead.
    assert deps.action_service.get_pending(session_id) is None


@pytest.mark.asyncio
async def test_requested_language_sticks_across_turns(live_deps, monkeypatch):
    """Problem 1: after "用普通话" the reply stays Mandarin until asked back."""
    deps = live_deps
    from app.runtime.turn import TurnPipeline

    async def fake_run_graph(self, turn):
        # Stand in for the agent: any reply sentence, spoken with reply_lang.
        await turn.speech.say_verbatim("收到。")
        return {"skill": "clinic_faq", "route_method": "test"}

    monkeypatch.setattr(TurnPipeline, "_run_graph", fake_run_graph)

    session_id = f"test_{uuid.uuid4().hex[:8]}"
    state = SessionState(session_id=session_id, lang_mode="auto")
    # Profile prefers Cantonese, like the production caller.
    state.patient = SimpleNamespace(
        patient_id=None,
        preferred_call="李太",
        name_zh="李美儀",
        name_en=None,
        family=[],
        consent_memory=False,
        lang_pref="yue",
    )
    outbox = FakeOutbox()
    runtime = SessionRuntime(state, outbox, deps)

    # Turn 1: caller asks for Mandarin.
    await runtime.pipeline.run(TextInput(text="你可以用普通話回覆我嗎？"))
    assert state.requested_lang == "zh"
    assert deps.tts.recorded_calls[-1][1] == "zh"

    # Turn 2: caller speaks Cantonese — the reply must NOT revert.
    deps.tts.recorded_calls.clear()
    await runtime.pipeline.run(TextInput(text="幫我推薦個醫生啦"))
    assert deps.tts.recorded_calls[-1][1] == "zh"

    # Turn 3: caller explicitly asks for Cantonese again.
    await runtime.pipeline.run(TextInput(text="可唔可以講廣東話呀？"))
    assert state.requested_lang == "yue"
    assert deps.tts.recorded_calls[-1][1] == "yue"


@pytest.mark.asyncio
async def test_pending_action_visible_in_prompt(live_deps):
    """load_context surfaces the live pending action (was always "(none)")."""
    deps = live_deps
    session_id = f"test_{uuid.uuid4().hex[:8]}"
    start = "2099-01-12T11:00:00+08:00"
    pending = await _propose_booking(deps, session_id, start)

    from app.agent.graph import load_context

    turn = SimpleNamespace(
        session=SimpleNamespace(session_id=session_id, patient_id=None),
        issued_labels={},
        speech=None,
        trace=SimpleNamespace(spans=[], memory={}, metrics={}),
    )
    updates = await load_context(
        {"user_text": "好", "reply_lang": "zh"},
        {"configurable": {"turn": turn, "deps": deps}},
    )
    assert updates["pending"] is not None
    assert updates["pending"]["kind"] == "book"
    assert updates["pending"]["version"] == pending.version
    assert updates["pending"]["patient_name"] == "李子軒"
    assert updates["pending"]["doctor_name"]  # resolved, not a bare id
    assert updates["pending"]["start"] == start


def test_ws_action_confirm_button_path(tmp_path: Path):
    """The Confirm button: WS action_confirm executes and plays the result.

    Was broken twice: confirm() called with a session_id kwarg (TypeError),
    and the action_result payload did not match the frontend protocol.
    """
    import app.config
    import app.deps

    old_settings = app.config.settings
    test_settings = old_settings.model_copy()
    test_settings.db_path = str(tmp_path / "ws_test.db")
    app.config.settings = test_settings
    app.deps._deps = None
    try:
        deps = app.deps.get_deps()
        asyncio.run(deps.repo.initialize())

        from fastapi.testclient import TestClient
        from app.main import app as fastapi_app

        start = "2099-01-12T12:00:00+08:00"
        with TestClient(fastapi_app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.send_json({
                    "type": "hello",
                    "id": "h1",
                    "ts": 0,
                    "turn_no": None,
                    "payload": {"lang_mode": "auto", "client": {"ua": "test"}},
                })

                # Read until hello_ack → session id
                session_id = None
                for _ in range(20):
                    msg = ws.receive()
                    if msg.get("text"):
                        data = json.loads(msg["text"])
                        if data["type"] == "hello_ack":
                            session_id = data["payload"]["session_id"]
                            break
                assert session_id, "no hello_ack received"

                # A pending booking exists for this session (proposed earlier).
                pending = asyncio.run(_propose_booking(deps, session_id, start))

                ws.send_json({
                    "type": "action_confirm",
                    "id": "c1",
                    "ts": 1,
                    "turn_no": None,
                    "payload": {
                        "action_id": pending.action_id,
                        "version": pending.version,
                        "payload_hash": pending.payload_hash,
                    },
                })

                action_result = None
                result_sentence = None
                for _ in range(40):
                    msg = ws.receive()
                    if msg.get("text"):
                        data = json.loads(msg["text"])
                        if data["type"] == "action_result":
                            action_result = data["payload"]
                        elif data["type"] == "assistant_sentence":
                            text = data["payload"]["display_text"]
                            if "預約編號" in text or "预约编号" in text:
                                result_sentence = text
                        if action_result is not None and result_sentence is not None:
                            break

                assert action_result is not None, "no action_result received"
                assert action_result["ok"] is True
                assert action_result["kind"] == "book"
                assert action_result["view"]["status"] == "executed"
                # Result template played via system turn (§12.2).
                assert result_sentence is not None, "result template not spoken"

        from app.domain.schedule import normalize_start
        row = asyncio.run(
            deps.repo.execute(
                "SELECT * FROM appointments WHERE doctor_id = ? AND start = ?",
                ("dr_chan_tm", normalize_start(start)),
                fetch_one=True,
            )
        )
        assert row is not None
        assert row["status"] == "booked"
    finally:
        app.config.settings = old_settings
        app.deps._deps = None
