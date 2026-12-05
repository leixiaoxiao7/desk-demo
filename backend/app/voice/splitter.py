"""Sentence splitter for TTS streaming.

Splits LLM text stream into sentences for progressive speech synthesis.
See TECH_PLAN §6.6.
"""
from __future__ import annotations


class SentenceSplitter:
    """Splits streaming text into sentences for TTS.

    Rules per §6.6:
    - Sentence enders: 。！？!?；; and newline
    - If buffer exceeds 40 CJK chars (or 80 Latin chars), cut at next ，,、
    - Avoid splitting on decimal points and abbreviations (Dr., a.m., etc.)
    - flush() emits remaining buffer as final sentence
    """

    # Definite sentence enders
    _ENDERS = "。！？!?；;.\n"
    # Comma-like punctuation (can split long buffers)
    _COMMAS = "，,、"
    # Abbreviations that shouldn't split on period
    _ABBREVS = {"Dr.", "Mr.", "Mrs.", "Ms.", "a.m.", "p.m.", "A.M.", "P.M."}

    def __init__(self) -> None:
        self._buffer: list[str] = []

    def feed(self, chunk: str) -> list[str]:
        """Feed text chunk and yield complete sentences.

        Args:
            chunk: Incremental text from LLM

        Returns:
            List of complete sentences (empty if no complete sentence yet)
        """
        sentences: list[str] = []

        for char in chunk:
            self._buffer.append(char)
            current = "".join(self._buffer)

            # Check for sentence ender
            if char in self._ENDERS:
                # Check if it's a decimal point or abbreviation
                if char == "." and self._is_non_sentence_period(current):
                    continue

                # Emit sentence
                sentences.append(current.strip())
                self._buffer.clear()
                continue

            # Check if buffer is too long
            if self._is_buffer_long():
                # Look for comma to split
                if char in self._COMMAS:
                    sentences.append(current.strip())
                    self._buffer.clear()

        return sentences

    def flush(self) -> str | None:
        """Flush remaining buffer as final sentence.

        Returns:
            Remaining text as sentence, or None if buffer empty
        """
        if not self._buffer:
            return None

        sentence = "".join(self._buffer).strip()
        self._buffer.clear()
        return sentence if sentence else None

    def _is_buffer_long(self) -> bool:
        """Check if buffer exceeds length threshold.

        Returns True if buffer has > 40 CJK chars or > 80 Latin chars.
        """
        current = "".join(self._buffer)
        cjk_count = sum(1 for c in current if "一" <= c <= "鿿")
        return cjk_count > 40 or len(current) > 80

    def _is_non_sentence_period(self, text: str) -> bool:
        """Check if period is part of decimal or abbreviation.

        Args:
            text: Current buffer ending with '.'

        Returns:
            True if period should not split sentence
        """
        # Check for abbreviations first
        for abbrev in self._ABBREVS:
            if text.endswith(abbrev):
                return True

        # Check for decimal: digit before period (e.g. "3.14")
        if len(text) >= 2 and text[-2].isdigit():
            return True

        return False
