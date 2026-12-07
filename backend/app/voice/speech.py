"""SpeechOutput: Sentence-by-sentence TTS with progressive synthesis.

Manages the full text-to-speech pipeline per turn:
- Splits LLM stream into sentences
- Applies gates, lexicon, and normalization
- Queues TTS synthesis serially
- Emits assistant_sentence JSON + binary audio frames
See TECH_PLAN §6.6 and §12.3.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

from app.agent import templates
from app.protocol import frames
from app.protocol.events import Lang
from app.voice.gates import SentenceGates, strip_markers
from app.voice.lexicon import Lexicon
from app.voice.speak import normalize_for_tts
from app.voice.script import adjust_display_script
from app.voice.splitter import SentenceSplitter

if TYPE_CHECKING:
    from app.runtime.turn import Turn, Dependencies


# Pre-synthesized template cache: {(template_key, lang): audio_bytes}
PRESYNTH_CACHE: dict[tuple[str, str], bytes] = {}


class SpeechOutput:
    """Manages sentence-by-sentence TTS for one turn.

    Interface per §12.3:
    - __init__(turn, deps, reply_lang)
    - set_reply_lang(lang)
    - set_lexicon(lex)
    - async feed(delta) — LLM text increments
    - async say_template(key, display_vars=None, spoken_vars=None)
    - async finish() — flush splitter and wait until TTS queue empty
    - async worker() — synthesize sentences serially

    State transitions:
    - thinking: until first audio enqueued
    - speaking: after first audio enqueued

    Each sentence emits:
    1. assistant_sentence JSON event (index, display_text, lang, source_labels)
    2. Binary audio frame (kind=2, seq=index, turn_no=turn.turn_no, flags=1)

    One TTS failure emits error TTS_FAILED for that sentence only, shows the text, and continues.
    """

    def __init__(self, turn: Turn, deps: Dependencies, reply_lang: Lang, write_message_fn=None, human_takeover=False):
        """Initialize SpeechOutput with fallback reply_lang.

        Args:
            turn: Turn context
            deps: Dependencies (TTS provider, settings, clinic, outbox)
            reply_lang: Fallback language (updated via set_reply_lang after decide_langs)
            write_message_fn: Optional async callback to write messages to DB
            human_takeover: True if human receptionist has taken over
        """
        self.turn = turn
        self.deps = deps
        self.reply_lang = reply_lang
        self.voice = self._get_voice(reply_lang)
        self.lexicon: Lexicon | None = None
        self._write_message_fn = write_message_fn
        self._human_takeover = human_takeover

        self.splitter = SentenceSplitter()
        self.gates: SentenceGates | None = None  # Initialized when issued_citations known

        # Sentence queue: (index, display_text, spoken_text, lang, cache_key, sender_type)
        # cache_key is None for sentences requiring synthesis, or (template_key, lang) for cached
        # sender_type is "ai" for AI-generated, "human" for human receptionist
        self._sentence_queue: asyncio.Queue[tuple[int, str, str, Lang, tuple[str, str] | None, str] | None] = asyncio.Queue()
        self._sentence_index = 0
        self._is_first_sentence = True
        self._speaking_started = False
        self._issued_citations: set[str] = set()

        # For tracking medical advice gate hits (emit decline_medical_advice at end)
        self._medical_advice_blocked = False

        # For tracking if worker has started
        self._worker_task: asyncio.Task[None] | None = None

    def _get_voice(self, lang: Lang) -> str:
        """Get TTS voice for language from settings."""
        voice_map = {
            "yue": self.deps.settings.tts_voice_yue,
            "en": self.deps.settings.tts_voice_en,
            "zh": self.deps.settings.tts_voice_zh,
        }
        return voice_map[lang]

    def set_reply_lang(self, lang: Lang) -> None:
        """Update reply language and voice after decide_langs.

        Called in TurnPipeline after decide_langs, before first synthesis.
        """
        self.reply_lang = lang
        self.voice = self._get_voice(lang)

    def set_lexicon(self, lex: Lexicon) -> None:
        """Set pronunciation lexicon for this turn."""
        self.lexicon = lex

    def add_citation(self, label: str) -> None:
        """Register issued citation (S1, M2, P3) for gate validation."""
        self._issued_citations.add(label)

    async def feed(self, delta: str) -> None:
        """Feed LLM text increment.

        Splits into sentences and enqueues for synthesis.
        """
        logger.info("speech.feed: %r", delta[:100])
        sentences = self.splitter.feed(delta)
        for sentence in sentences:
            await self._enqueue_sentence(sentence)

    async def say_template(
        self,
        key: str,
        display_vars: dict[str, Any] | None = None,
        spoken_vars: dict[str, Any] | None = None,
    ) -> None:
        """Render and say a template.

        Args:
            key: Template key (e.g., "greeting", "readback_book")
            display_vars: Variables for display text
            spoken_vars: Variables for spoken text (with TTS formatting)

        If vars not provided, uses empty dict.
        """
        display_vars = display_vars or {}
        spoken_vars = spoken_vars or {}

        # Build formatted vars
        display_formatted = templates.format_vars_for_display(display_vars, self.reply_lang)
        spoken_formatted = templates.format_vars_for_speech(spoken_vars, self.reply_lang)

        display_text, spoken_text = templates.render(
            key, self.reply_lang, display_formatted, spoken_formatted
        )
        display_text = adjust_display_script(display_text, self.reply_lang)

        # Observability: let clients/eval know which template was played
        await self.deps.outbox.emit("template_played", {"key": key})

        # Template sentences don't go through gates (already vetted content)
        # and don't go through splitter (already complete sentence)
        # For fixed templates with no variables, pass cache key
        cache_key = None
        if not display_vars and not spoken_vars:
            cache_key = (key, self.reply_lang)
        await self._enqueue_raw(display_text, spoken_text, cache_key)

    async def say_verbatim(self, text: str) -> None:
        """Say an exact sentence the system composed, bypassing the gates.

        Like templates, the text is already vetted — it is either fixed
        wording or a sentence this session has displayed before.
        """
        raw = text.strip()
        await self._enqueue_raw(
            adjust_display_script(raw, self.reply_lang),
            self._prepare_spoken_text(text),
        )

    async def finish(self) -> None:
        """Flush splitter and wait until TTS queue empty.

        Call at end of turn to:
        1. Emit final incomplete sentence from splitter
        2. Add medical advice template if needed
        3. Signal worker to stop
        4. Wait for worker completion
        """
        # Flush splitter
        final = self.splitter.flush()
        if final:
            await self._enqueue_sentence(final)

        # Add medical advice decline if any sentence was blocked
        if self._medical_advice_blocked:
            await self.say_template("decline_medical_advice")

        # Signal end of queue
        await self._sentence_queue.put(None)

        # Wait for worker to drain queue
        if self._worker_task:
            await self._worker_task

    async def worker(self) -> None:
        """TTS worker: synthesize sentences serially.

        Runs in background TaskGroup. Processes queue until None sentinel.
        Each sentence:
        1. Synthesize (timeout 8s, retry once) or use cache
        2. Emit assistant_sentence JSON
        3. Emit binary audio frame (kind=2, flags=1)

        On TTS failure:
        - Emit error TTS_FAILED
        - Emit assistant_sentence JSON (text still visible)
        - Continue to next sentence
        """
        try:
            while True:
                item = await self._sentence_queue.get()
                if item is None:
                    # End sentinel
                    break

                index, display_text, spoken_text, lang, cache_key, sender_type = item

                # Emit JSON first
                await self._emit_sentence_event(index, display_text, lang, sender_type)

                # Synthesize audio (or use cache)
                try:
                    # Check cache first
                    if cache_key and cache_key in PRESYNTH_CACHE:
                        audio = PRESYNTH_CACHE[cache_key]
                    else:
                        audio = await self._synthesize_with_retry(spoken_text, lang)

                    # Emit binary frame
                    await self._emit_audio_frame(index, audio)

                    # Mark speaking started after first audio
                    if not self._speaking_started:
                        self._speaking_started = True
                        await self.deps.outbox.emit_state("speaking")

                except Exception as e:
                    # TTS failed: emit error, but continue
                    await self.deps.outbox.emit_error(
                        "TTS_FAILED",
                        f"Sentence {index} TTS failed: {e}",
                        {"index": index}
                    )
                    # Text is already shown via assistant_sentence event

        except asyncio.CancelledError:
            # Turn was cancelled (barge-in)
            raise
        except Exception as e:
            # Unexpected error in worker
            await self.deps.outbox.emit_error(
                "TTS_WORKER_FAILED",
                f"TTS worker crashed: {e}",
            )
            raise

    async def _enqueue_sentence(self, sentence: str) -> None:
        """Process sentence through gates and enqueue for TTS.

        Args:
            sentence: Complete sentence from splitter or flush
        """
        # Initialize gates if first sentence
        if self.gates is None:
            self.gates = SentenceGates(self._issued_citations)

        # Check gates
        gate_result = self.gates.check(sentence, self._is_first_sentence)
        self._is_first_sentence = False

        if not gate_result.allowed:
            # Sentence blocked
            if gate_result.reason == "abstain":
                # Replace entire turn output with abstain template
                # (Abstain only appears as first sentence)
                await self.say_template(gate_result.replacement or "abstain")
                # Mark to skip further model output
                self.turn.abstain_triggered = True
                return

            if gate_result.reason == "medical_advice":
                # Mark to append decline_medical_advice at end
                self._medical_advice_blocked = True
                # Don't synthesize this sentence
                return

            # Other blocks (citation_invalid, blocked_claim): just skip sentence
            # Trace logging happens in gates
            return

        # Sentence allowed: prepare for TTS
        display_text = adjust_display_script(sentence.strip(), self.reply_lang)
        spoken_text = self._prepare_spoken_text(sentence)

        await self._enqueue_raw(display_text, spoken_text)

    async def _enqueue_raw(self, display_text: str, spoken_text: str, cache_key: tuple[str, str] | None = None) -> None:
        """Enqueue display and spoken text directly (bypass gates).

        Used for templates and gate-approved sentences.

        Args:
            display_text: Text to display
            spoken_text: Text to speak
            cache_key: Optional (template_key, lang) for pre-synthesized cache lookup
        """
        index = self._sentence_index
        self._sentence_index += 1

        sender_type = "human" if self._human_takeover else "ai"
        await self._sentence_queue.put((index, display_text, spoken_text, self.reply_lang, cache_key, sender_type))

    def _prepare_spoken_text(self, sentence: str) -> str:
        """Prepare sentence for TTS.

        1. Strip citation markers [S#] [M#] [P#]
        2. Normalize for TTS (remove markdown, URLs)
        3. Apply lexicon (pronunciation substitutions)
        """
        text = strip_markers(sentence)
        text = normalize_for_tts(text, self.reply_lang)
        if self.lexicon:
            text = self.lexicon.apply(text, self.reply_lang)
        return text

    async def _synthesize_with_retry(self, text: str, lang: Lang) -> bytes:
        """Synthesize with timeout and retry.

        Timeout 8s, retry once per §6.6.
        Raises on failure after retry.
        """
        last_error = None
        for attempt in range(2):
            try:
                return await asyncio.wait_for(
                    self.deps.tts.synthesize(text, lang, self.voice),
                    timeout=8.0
                )
            except (asyncio.TimeoutError, Exception) as e:
                last_error = e
                if attempt == 0:
                    continue  # Retry
                # Give up after retry
                raise last_error

    async def _emit_sentence_event(self, index: int, display_text: str, lang: Lang, sender_type: str = "ai") -> None:
        """Emit assistant_sentence JSON event."""
        # Extract source labels from display_text
        import re
        source_labels = re.findall(r"\[(S|M|P)(\d+)\]", display_text)
        labels = [f"{t}{n}" for t, n in source_labels]

        await self.deps.outbox.emit(
            "assistant_sentence",
            {
                "index": index,
                "display_text": display_text,
                "lang": lang,
                "source_labels": labels,
                "sender_type": sender_type,
            },
            turn_no=self.turn.turn_no,
        )

        # §7.10: history keeps what the caller actually heard — template text
        # included, and for an interrupted turn only the sentences that got
        # out. Recording it here is the only place that sees both.
        if display_text.strip():
            previous = getattr(self.turn, "assistant_visible", "")
            self.turn.assistant_visible = previous + display_text.strip() + " "

        # Write to database if callback provided
        if self._write_message_fn:
            asyncio.create_task(self._write_message_fn(
                index + 1,  # seq starts at 1 for assistant (0 is user)
                display_text,
                lang,
                labels,
                sender_type,
            ))

    async def _emit_audio_frame(self, index: int, audio: bytes) -> None:
        """Emit binary audio frame.

        kind=2 (server TTS audio)
        seq=index (sentence index)
        flags=1 (last chunk of sentence)
        """
        if "tts_first_chunk" not in self.turn.timings:
            self.turn.timings["tts_first_chunk"] = time.time()

        frame = frames.pack_frame(
            kind=frames.KIND_SERVER_AUDIO,
            turn_no=self.turn.turn_no,
            seq=index,
            flags=frames.FLAG_LAST_CHUNK,
            payload=audio,
        )
        await self.deps.outbox.send_bytes(frame)
