"""Dialogue history per §7.10 — 8-turn window with interruption handling."""
from __future__ import annotations

import re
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
        # A silent or unintelligible clip is not an utterance. Committing it
        # would put a blank user message in front of the model on every later
        # turn, which reads as "the caller said nothing" and costs a slot in
        # the 8-turn window.
        if not turn.user_text.strip():
            return

        # Interrupted turns get "...(interrupted)" suffix
        assistant_text = turn.assistant_visible.strip()
        if turn.cancelled and assistant_text:
            assistant_text = assistant_text + " …(interrupted)"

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
            # Turns restored from the database can carry blank text; an empty
            # message teaches the model nothing and wastes prompt budget.
            if t.user_text.strip():
                messages.append(("user", t.user_text, t.user_lang))
            if t.assistant_text.strip():
                messages.append(("assistant", t.assistant_text, t.reply_lang))
        return messages

    def last_assistant_question(self, reply_lang: "Lang") -> str | None:
        """The question the assistant last asked, if it is still answerable.

        Used when a clip arrives empty: repeating the open question is more
        useful than only saying we heard nothing. Restricted to the same reply
        language so the re-ask cannot mix languages mid-sentence.
        """
        for t in reversed(self._turns):
            if not t.assistant_text.strip():
                continue
            if t.reply_lang != reply_lang:
                return None
            sentences = [s for s in re.split(r"(?<=[。.!?！？])\s*", t.assistant_text) if s.strip()]
            last = sentences[-1].strip() if sentences else ""
            return last if last.endswith(("?", "？")) else None
        return None

    def clear(self) -> None:
        """Clear all history."""
        self._turns.clear()
