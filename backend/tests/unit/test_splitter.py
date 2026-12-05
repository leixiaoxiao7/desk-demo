"""Tests for sentence splitter."""
import pytest

from app.voice.splitter import SentenceSplitter


class TestSentenceSplitter:
    """Test sentence splitting for TTS."""

    def test_period_splits(self):
        """Period ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("Hello.")
        assert sentences == ["Hello."]

    def test_chinese_period(self):
        """Chinese period ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("你好。")
        assert sentences == ["你好。"]

    def test_question_mark(self):
        """Question mark ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("How are you?")
        assert sentences == ["How are you?"]

    def test_exclamation_mark(self):
        """Exclamation mark ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("Great!")
        assert sentences == ["Great!"]

    def test_semicolon(self):
        """Semicolon ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("First；Second；")
        assert sentences == ["First；", "Second；"]

    def test_newline_splits(self):
        """Newline ends sentence."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("Line one\nLine two\n")
        assert sentences == ["Line one", "Line two"]

    def test_multiple_sentences(self):
        """Multiple sentences in one feed."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("First. Second.")
        assert sentences == ["First.", "Second."]

    def test_incremental_feeding(self):
        """Sentences emitted as they complete."""
        splitter = SentenceSplitter()
        assert splitter.feed("Hello") == []
        assert splitter.feed(" world") == []
        sentences = splitter.feed(".")
        assert sentences == ["Hello world."]

    def test_long_buffer_comma_split(self):
        """Long buffer splits at comma."""
        splitter = SentenceSplitter()
        # Build a long sentence (> 40 CJK chars)
        long_text = "我" * 41 + "，"
        sentences = splitter.feed(long_text)
        assert len(sentences) == 1
        assert sentences[0] == long_text.strip()

    def test_comma_doesnt_split_short_buffer(self):
        """Comma doesn't split if buffer not long."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("Hello, world")
        assert sentences == []  # No split yet

    def test_flush_emits_remaining(self):
        """Flush emits incomplete sentence."""
        splitter = SentenceSplitter()
        splitter.feed("Incomplete")
        final = splitter.flush()
        assert final == "Incomplete"

    def test_flush_empty_buffer(self):
        """Flush on empty buffer returns None."""
        splitter = SentenceSplitter()
        assert splitter.flush() is None

    def test_decimal_point_no_split(self):
        """Decimal points don't split sentences."""
        splitter = SentenceSplitter()
        # Decimals like "3.14" are protected from splitting
        sentences = splitter.feed("3.14")
        # No split yet - waiting for real sentence ender
        assert sentences == []
        # Flush to get the content
        final = splitter.flush()
        assert final == "3.14"

    def test_abbreviation_no_split(self):
        """Abbreviations don't split."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("Dr. Chan")
        assert sentences == []  # Dr. not a sentence end

    def test_whitespace_stripped(self):
        """Sentences are stripped."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("  Hello  .  ")
        assert sentences == ["Hello  ."]

    def test_mixed_punctuation(self):
        """Mixed sentence enders."""
        splitter = SentenceSplitter()
        sentences = splitter.feed("First! Second? Third.")
        assert len(sentences) == 3
