"""Dialogue history per §7.10 — 8-turn window with interruption handling."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.protocol.events import Lang

HISTORY_MAX_TURNS = 8


@dataclass
class HistoryTurn:
    """One turn in history."""

    user_text: str
    user_lang: "Lang"
    assistant_text: str  # Display text only (no tool messages)
    reply_lang: "Lang"
    interrupted: bool = False


class History:
    """Manages recent dialogue history.

    Keeps last 8 turns. Tool messages are not stored; pending actions
    are re-injected each turn via PENDING ACTION block.
    """

    def __init__(self):
        self._turns: list[HistoryTurn] = []

    def commit(self, turn) -> None:
        """Commit a completed turn to history.

        Args:
            turn: TurnContext with user_text, user_lang, assistant_visible, reply_lang, cancelled.
        """
        # Interrupted turns get "...(interrupted)" suffix
        assistant_text = turn.assistant_visible
        if turn.cancelled and assistant_text:
            assistant_text = assistant_text.rstrip() + " …(interrupted)"

        entry = HistoryTurn(
            user_text=turn.user_text,
            user_lang=turn.user_lang,
            assistant_text=assistant_text,
            reply_lang=turn.reply_lang,
            interrupted=turn.cancelled,
        )

        self._turns.append(entry)

        # Keep only last 8 turns
        if len(self._turns) > HISTORY_MAX_TURNS:
            self._turns = self._turns[-HISTORY_MAX_TURNS:]

    def build_messages(self) -> list[tuple[str, str, "Lang"]]:
        """Build history messages for prompt.

        Returns:
            List of (role, content, lang) tuples: ("user", text, lang), ("assistant", text, lang).
        """
        messages = []
        for t in self._turns:
            messages.append(("user", t.user_text, t.user_lang))
            if t.assistant_text:
                messages.append(("assistant", t.assistant_text, t.reply_lang))
        return messages

    def clear(self) -> None:
        """Clear all history."""
        self._turns.clear()
