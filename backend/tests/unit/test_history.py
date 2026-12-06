"""Tests for the short-term dialogue history per §7.10."""
from __future__ import annotations

from dataclasses import dataclass

from app.runtime.history import History


@dataclass
class FakeTurn:
    """Minimal stand-in for TurnContext."""

    user_text: str = ""
    user_lang: str = "en"
    assistant_visible: str = ""
    reply_lang: str = "en"
    cancelled: bool = False


def test_blank_user_turn_is_not_committed():
    """A silent clip must not put an empty user message in later prompts."""
    history = History()
    history.commit(FakeTurn(user_text="Can you hear me?", assistant_visible="Yes, I can."))
    history.commit(FakeTurn(assistant_visible="Sorry, I didn't catch that."))

    roles_and_text = [(role, text) for role, text, _lang in history.build_messages()]

    assert ("user", "") not in roles_and_text
    assert roles_and_text == [
        ("user", "Can you hear me?"),
        ("assistant", "Yes, I can."),
    ]


def test_restored_blank_messages_are_skipped():
    """Turns rebuilt from the database can hold blank text; skip those too."""
    from app.runtime.history import HistoryTurn

    history = History()
    history._turns.append(
        HistoryTurn(user_text="   ", user_lang="en", assistant_text="", reply_lang="en")
    )
    history._turns.append(
        HistoryTurn(user_text="Hello", user_lang="en", assistant_text="Hi.", reply_lang="en")
    )

    assert [role for role, _text, _lang in history.build_messages()] == ["user", "assistant"]


def test_interrupted_turn_keeps_what_was_played():
    history = History()
    history.commit(
        FakeTurn(user_text="Book me in", assistant_visible="We have Tuesday at", cancelled=True)
    )

    _role, text, _lang = history.build_messages()[1]
    assert text == "We have Tuesday at …(interrupted)"


def test_last_assistant_question_returns_the_open_question():
    history = History()
    history.commit(
        FakeTurn(
            user_text="Can you hear me?",
            assistant_visible="Yes, I understand you. How can I help you today?",
        )
    )

    assert history.last_assistant_question("en") == "How can I help you today?"


def test_last_assistant_question_ignores_statements():
    history = History()
    history.commit(FakeTurn(user_text="Thanks", assistant_visible="You are welcome."))

    assert history.last_assistant_question("en") is None


def test_last_assistant_question_does_not_cross_languages():
    """Repeating a question in the wrong language would mix scripts mid-reply."""
    history = History()
    history.commit(
        FakeTurn(
            user_text="想預約",
            assistant_visible="請問邊位醫生？",
            user_lang="yue",
            reply_lang="yue",
        )
    )

    assert history.last_assistant_question("yue") == "請問邊位醫生？"
    assert history.last_assistant_question("en") is None


def test_window_keeps_last_eight_turns():
    history = History()
    for i in range(10):
        history.commit(FakeTurn(user_text=f"turn {i}", assistant_visible=f"reply {i}"))

    texts = [text for _role, text, _lang in history.build_messages()]
    assert texts[0] == "turn 2"
    assert len(texts) == 16
