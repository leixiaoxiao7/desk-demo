"""Unit tests for event protocol."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.protocol.events import (
    CLIENT_EVENTS,
    PAYLOAD_MODELS,
    SERVER_EVENTS,
    Envelope,
    HelloPayload,
    TextInputPayload,
    ActionConfirmPayload,
    HelloAckPayload,
    AssistantSentencePayload,
    ErrorPayload,
)


FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "events"


def test_envelope_basic():
    """Test basic envelope structure."""
    env = Envelope(
        type="hello",
        id="test-123",
        ts=1765000000000,
        turn_no=None,
        payload={"lang_mode": "auto", "client": {"ua": "test", "sample_rate": 48000}},
    )
    assert env.type == "hello"
    assert env.id == "test-123"
    assert env.turn_no is None


def test_envelope_forbids_extra_fields():
    """Test that envelope forbids extra fields."""
    with pytest.raises(ValidationError):
        Envelope(
            type="hello",
            id="test",
            ts=1765000000000,
            turn_no=None,
            payload={},
            extra_field="not_allowed",
        )


def test_hello_payload():
    """Test HelloPayload validation."""
    payload = HelloPayload(
        session_id=None,
        lang_mode="yue",
        client={"ua": "Mozilla/5.0", "sample_rate": 48000},
    )
    assert payload.lang_mode == "yue"
    assert payload.session_id is None


def test_hello_payload_invalid_lang_mode():
    """Test HelloPayload rejects invalid lang_mode."""
    with pytest.raises(ValidationError):
        HelloPayload(
            lang_mode="invalid",  # type: ignore
            client={"ua": "test", "sample_rate": 48000},
        )


def test_text_input_payload_min_length():
    """Test TextInputPayload enforces min length."""
    with pytest.raises(ValidationError):
        TextInputPayload(text="")


def test_text_input_payload_max_length():
    """Test TextInputPayload enforces max length."""
    with pytest.raises(ValidationError):
        TextInputPayload(text="x" * 1001)


def test_action_confirm_payload():
    """Test ActionConfirmPayload."""
    payload = ActionConfirmPayload(
        action_id="act_123",
        version=2,
        payload_hash="hash123",
    )
    assert payload.version == 2


def test_hello_ack_payload():
    """Test HelloAckPayload."""
    payload = HelloAckPayload(
        session_id="sess_abc",
        restored=True,
        server_version="2.1.0",
        providers={"asr": "mock", "llm": "mock", "tts": "mock", "memory": "mock"},
        langgraph=True,
    )
    assert payload.restored is True
    assert payload.langgraph is True


def test_assistant_sentence_payload():
    """Test AssistantSentencePayload."""
    payload = AssistantSentencePayload(
        index=0,
        display_text="你好 [S1]",
        lang="yue",
        source_labels=["S1"],
    )
    assert payload.index == 0
    assert payload.lang == "yue"
    assert "S1" in payload.source_labels


def test_error_payload():
    """Test ErrorPayload."""
    payload = ErrorPayload(
        code="SLOT_NOT_OFFERED",
        message="Slot was not offered",
        retryable=False,
        turn_no=1,
    )
    assert payload.code == "SLOT_NOT_OFFERED"
    assert payload.retryable is False


def test_client_events_set():
    """Test CLIENT_EVENTS contains expected events."""
    assert "hello" in CLIENT_EVENTS
    assert "text_input" in CLIENT_EVENTS
    assert "action_confirm" in CLIENT_EVENTS
    assert "hello_ack" not in CLIENT_EVENTS  # server event


def test_server_events_set():
    """Test SERVER_EVENTS contains expected events."""
    assert "hello_ack" in SERVER_EVENTS
    assert "assistant_sentence" in SERVER_EVENTS
    assert "error" in SERVER_EVENTS
    assert "hello" not in SERVER_EVENTS  # client event


def test_payload_models_registry():
    """Test PAYLOAD_MODELS has entries for all events."""
    all_events = CLIENT_EVENTS | SERVER_EVENTS
    for event in all_events:
        assert event in PAYLOAD_MODELS, f"Missing payload model for {event}"


@pytest.mark.parametrize(
    "fixture_file",
    [
        "hello.json",
        "text_input.json",
        "audio_start.json",
        "audio_end.json",
        "action_confirm.json",
        "hello_ack.json",
        "assistant_sentence.json",
        "action_proposed.json",
        "error.json",
    ],
)
def test_fixture_can_be_parsed(fixture_file):
    """Test that each fixture file can be parsed as Envelope and payload."""
    fixture_path = FIXTURES_DIR / fixture_file
    assert fixture_path.exists(), f"Fixture {fixture_file} not found"

    with open(fixture_path) as f:
        data = json.load(f)

    # Parse as envelope
    env = Envelope(**data)
    assert env.type
    assert env.id
    assert env.ts > 0

    # Parse payload with appropriate model
    payload_model = PAYLOAD_MODELS.get(env.type)
    assert payload_model is not None, f"No payload model for {env.type}"

    payload = payload_model(**env.payload)
    assert payload is not None


def test_fixture_hello():
    """Test hello fixture specifically."""
    with open(FIXTURES_DIR / "hello.json") as f:
        data = json.load(f)

    env = Envelope(**data)
    payload = HelloPayload(**env.payload)

    assert payload.lang_mode == "auto"
    assert payload.session_id is None
    assert payload.client["ua"] == "Mozilla/5.0 (Test)"


def test_fixture_action_proposed():
    """Test action_proposed fixture structure."""
    with open(FIXTURES_DIR / "action_proposed.json") as f:
        data = json.load(f)

    env = Envelope(**data)
    # Import here to avoid circular import at module level
    from app.protocol.events import ActionProposedPayload

    payload = ActionProposedPayload(**env.payload)

    assert payload.action.kind == "book"
    assert payload.action.status == "pending"
    assert len(payload.action.lines) > 0
    assert payload.action.lines[0].label
    assert payload.action.lines[0].value
