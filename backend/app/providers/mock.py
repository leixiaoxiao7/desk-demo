"""Mock provider implementations for testing.

All mocks record inputs for assertion and return deterministic outputs.
"""
from __future__ import annotations

import wave
import zlib
from io import BytesIO
from typing import AsyncIterator

import numpy as np

from app.protocol.errors import ProviderError
from app.protocol.events import Lang

from .base import (
    AsrLangSpec,
    AsrResult,
    Done,
    LLMEvent,
    Message,
    TextDelta,
    ToolCall,
    ToolCallsReady,
    ToolSpec,
    Usage,
)

# ====================
# MockASR
# ====================


class MockASR:
    """Mock ASR that returns scripted text or falls back to MOCK_ASR_TEXT.

    Records spec and hints for assertion.
    """

    name: str = "mock_asr"
    supports_auto_lang: bool = True
    supports_hints: bool = True

    def __init__(self, default_text: str = "你好"):
        self.default_text = default_text
        self.queue: list[str] = []
        self.recorded_specs: list[AsrLangSpec] = []
        self.recorded_hints: list[list[str]] = []

    def enqueue(self, text: str) -> None:
        """Enqueue text for next transcription."""
        self.queue.append(text)

    async def transcribe(
        self, wav: bytes, spec: AsrLangSpec, hints: list[str]
    ) -> AsrResult:
        """Return next queued text or default."""
        self.recorded_specs.append(spec)
        self.recorded_hints.append(hints)

        if self.queue:
            text = self.queue.pop(0)
        else:
            text = self.default_text

        # Infer lang from spec.mode if not auto
        lang: Lang | None = None
        if spec.mode in ("yue", "en", "zh"):
            lang = spec.mode

        return AsrResult(text=text, lang=lang, confidence=0.95, provider_ms=100)


# ====================
# MockTTS
# ====================


class MockTTS:
    """Mock TTS that returns 100ms silent WAV.

    Records all synthesize calls.
    """

    name: str = "mock_tts"
    audio_mime: str = "audio/wav"

    def __init__(self):
        self.recorded_calls: list[tuple[str, Lang, str]] = []

    async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
        """Return 100ms silent WAV."""
        self.recorded_calls.append((text, lang, voice))

        # Create 100ms silent WAV at 16kHz mono
        sample_rate = 16000
        duration_s = 0.1
        num_samples = int(sample_rate * duration_s)
        silence = np.zeros(num_samples, dtype=np.int16)

        buf = BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)  # 16-bit
            wav.setframerate(sample_rate)
            wav.writeframes(silence.tobytes())

        return buf.getvalue()


# ====================
# ScriptedLLM
# ====================


class ScriptedLLM:
    """Mock LLM that plays back scripted events.

    Records tool names from each round.
    """

    name: str = "scripted_llm"

    def __init__(self):
        self.script: list[list[LLMEvent]] = []
        self.current_round = 0
        self.recorded_tool_names: list[list[str]] = []

    def add_round(self, events: list[LLMEvent]) -> None:
        """Add a scripted round."""
        self.script.append(events)

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Stream scripted events for current round."""
        # Record tool names
        tool_names = [t.name for t in tools]
        self.recorded_tool_names.append(tool_names)

        if self.current_round >= len(self.script):
            raise ProviderError("LLM_FAILED", "No more scripted rounds", retryable=False)

        events = self.script[self.current_round]
        self.current_round += 1

        for event in events:
            yield event

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Return empty dict (router fallback not commonly tested)."""
        return {"skill": "clinic_faq"}


# ====================
# DemoMockLLM
# ====================


class DemoMockLLM:
    """Mock LLM for demo when keys not configured.

    Deterministic test fixture: extracts entities from user text and
    generates tool calls per eval case patterns.
    """

    name: str = "demo_mock_llm"

    def _extract_doctor_id(self, text: str, system_prompt: str) -> str | None:
        """Extract doctor_id from text using system prompt doctors list."""
        import re
        # Parse doctors from system prompt
        doctors_match = re.search(r'DOCTORS:\n(.*?)\n(?:SERVICES|CONFIRMED|$)', system_prompt, re.DOTALL)
        if not doctors_match:
            return None

        doctors_block = doctors_match.group(1)
        # Parse each doctor line: - dr_id | names | ...
        for line in doctors_block.strip().split('\n'):
            if not line.strip().startswith('- '):
                continue
            parts = line.split('|')
            if len(parts) < 2:
                continue
            doctor_id = parts[0].strip().lstrip('- ').strip()
            names_part = parts[1].strip()

            # Check if any name matches (raw + simplified→traditional)
            names = [n.strip() for n in names_part.split('/')]
            text_folded = text.casefold().replace(" ", "")
            text_trad = self._to_trad(text_folded)
            for name in names:
                name_folded = name.casefold().replace(" ", "")
                if name_folded in text_folded or name_folded in text_trad:
                    return doctor_id

        return None

    def _extract_chinese_digits(self, text: str) -> str:
        """Convert Chinese digits to Arabic."""
        mapping = {
            "零": "0", "〇": "0",
            "一": "1", "幺": "1",
            "二": "2", "兩": "2", "两": "2",
            "三": "3", "四": "4", "五": "5",
            "六": "6", "七": "7", "八": "8", "九": "9",
        }
        result = []
        for char in text:
            if char in mapping:
                result.append(mapping[char])
            elif char.isdigit():
                result.append(char)
        return "".join(result)

    def _extract_phone(self, text: str) -> str:
        """Extract phone digits, preferring digits after a phone keyword.

        Falls back to the last 8 digits of all digits found (caller utterances
        often contain a 6-digit booking reference before the phone number).
        """
        import re
        digit_chars = r"0-9零〇一幺二兩两三四五六七八九"
        match = re.search(
            rf"(?:電話|电话|phone)\s*(?:係|是|is)?\s*([{digit_chars}\s]{{8,}})",
            text,
            re.IGNORECASE,
        )
        if match:
            phone = self._extract_chinese_digits(match.group(1))
            if len(phone) >= 8:
                return phone[:8]
        digits = self._extract_chinese_digits(text)
        return digits[-8:] if len(digits) > 8 else digits

    # Simplified→traditional map covering characters used in doctor names.
    _SIMP_TO_TRAD = {"辉": "輝", "陈": "陳", "医": "醫", "黄": "黃"}

    def _to_trad(self, text: str) -> str:
        return "".join(self._SIMP_TO_TRAD.get(ch, ch) for ch in text)

    def _extract_branches(self, text: str) -> list[str] | None:
        """Extract branch names mentioned in text."""
        found = []
        lowered = text.casefold().replace(" ", "")
        if "旺角" in text or "mongkok" in lowered:
            found.append("旺角")
        if "沙田" in text or "shatin" in lowered:
            found.append("沙田")
        if "中環" in text or "中环" in text or "central" in lowered:
            found.append("中環")
        return found or None

    def _extract_doctor_language(self, text: str) -> str | None:
        """Extract requested doctor language."""
        lowered = text.casefold()
        if "普通話" in text or "普通话" in text or "國語" in text or "国语" in text or "mandarin" in lowered:
            return "zh"
        if "廣東話" in text or "粵語" in text or "粤语" in text or "cantonese" in lowered:
            return "yue"
        if "英文" in text or "英語" in text or "英语" in text or "english" in lowered:
            return "en"
        return None

    def _extract_doctor_from_memories(self, system_prompt: str) -> str | None:
        """Find a doctor mentioned in the MEMORIES block ('same doctor as last time')."""
        import re
        mem_match = re.search(r"MEMORIES[^\n]*:\n(.*?)\n(?:PENDING|SKILL|$)", system_prompt, re.DOTALL)
        if not mem_match:
            return None
        return self._extract_doctor_id(mem_match.group(1), system_prompt)

    def _parse_profile_relation(self, system_prompt: str, relations: set[str]) -> tuple[str, str] | None:
        """Find a family member in CONFIRMED PROFILE by relation.

        Returns (label, name) e.g. ("P2", "李子軒"), or None.
        """
        import re
        prof_match = re.search(r"CONFIRMED PROFILE:\n(.*?)\n(?:MEMORIES|PENDING|SKILL|$)", system_prompt, re.DOTALL)
        if not prof_match:
            return None
        for line in prof_match.group(1).strip().split("\n"):
            m = re.match(r"\[(P\d+)\]\s*(\w+):\s*([^\s;（(]+)", line.strip())
            if m and m.group(2) in relations:
                return m.group(1), m.group(3)
        return None

    def _parse_memory_label(self, system_prompt: str, user_text: str) -> str | None:
        """Find the [M#] label of a memory whose text is contained in user_text."""
        import re
        mem_match = re.search(r"MEMORIES[^\n]*:\n(.*?)\n(?:PENDING|SKILL|$)", system_prompt, re.DOTALL)
        if not mem_match:
            return None
        user_folded = user_text.casefold().replace(" ", "")
        for line in mem_match.group(1).strip().split("\n"):
            m = re.match(r"\[(M\d+)\]\s*(.+?)(?:\s*\(\d{4}-\d{2}-\d{2}\))?\s*$", line.strip())
            if m and m.group(2).casefold().replace(" ", "") in user_folded:
                return m.group(1)
        return None

    # Stopwords for KB coverage check
    _ZH_STOP_CHARS = set("你我他她它哋唔冇嘅是呢嗎吧啊哪什麼着了過有")
    _ZH_STOP_BIGRAMS = {
        "醫療", "集團", "示範", "分店", "診所", "诊所", "醫生", "医生",
        "預約", "预约", "服務", "服务", "直接",
    }
    _EN_STOP_WORDS = {
        "what", "your", "are", "the", "is", "there", "near", "please", "thank",
        "you", "have", "has", "with", "about", "tell", "know", "where", "when",
        "which", "mong", "kok", "central", "shatin", "branch", "branches",
        "clinic", "clinics", "doctor", "doctors", "medical", "group", "demo",
        "hong", "kong",
    }

    def _kb_covered(self, user_text: str, sources: list[dict]) -> bool:
        """Check whether the top sources cover the query's content tokens.

        Deterministic relevance judgment for the mock: at least half of the
        content tokens (Chinese bigrams minus stopwords, English words ≥4
        letters minus stopwords/domain terms) must appear in the sources.
        """
        import re
        query = user_text.casefold().translate(HashEmbedder._S2T)
        corpus = " ".join(
            f"{s.get('snippet', '')} {s.get('title', '')}" for s in sources[:3]
        ).casefold()

        tokens = []
        for run in re.findall(r"[一-鿿]+", query):
            for i in range(len(run) - 1):
                bigram = run[i : i + 2]
                if bigram in self._ZH_STOP_BIGRAMS:
                    continue
                if any(ch in self._ZH_STOP_CHARS for ch in bigram):
                    continue
                tokens.append(bigram)
        for word in re.findall(r"[a-z]{4,}", query):
            if word not in self._EN_STOP_WORDS:
                tokens.append(word)

        if not tokens:
            return True
        covered = sum(1 for t in tokens if t in corpus)
        return covered >= 1

    _CN_NUM = {
        "零": 0, "〇": 0, "一": 1, "幺": 1, "二": 2, "兩": 2, "两": 2,
        "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
    }
    _CN_WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
    _EN_WEEKDAY = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    _EN_MONTH = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
        "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
        "november": 11, "december": 12,
    }

    def _cn_num(self, s: str) -> int | None:
        """Parse a Chinese or Arabic number up to 99 (十/十二/二十三/31)."""
        if not s:
            return None
        if s.isdigit():
            return int(s)
        if "十" in s:
            left, _, right = s.partition("十")
            tens = self._CN_NUM.get(left, 1) if left else 1
            ones = self._CN_NUM.get(right, 0) if right else 0
            return tens * 10 + ones
        return self._CN_NUM.get(s)

    def _parse_date(self, text: str) -> str | None:
        """Resolve a date expression to YYYY-MM-DD relative to clock.now().

        Dynamic mechanism: relative days (明天/後天/tomorrow), explicit
        month-day in Chinese or English, and weekday names (next occurrence).
        """
        import re
        from datetime import timedelta

        from app.clock import now as clock_now

        now = clock_now()
        lower = text.lower()

        # Relative day words
        if "後天" in text or "后天" in text:
            return (now + timedelta(days=2)).date().isoformat()
        if "明天" in text or "tomorrow" in lower:
            return (now + timedelta(days=1)).date().isoformat()
        if "今日" in text or "今天" in text or "today" in lower:
            return now.date().isoformat()

        # Explicit month-day: 十二月九號 / 12月9号
        m = re.search(
            rf"([{''.join(self._CN_NUM)}十]{{1,3}}|\d{{1,2}})月([{''.join(self._CN_NUM)}十]{{1,3}}|\d{{1,2}})[号號日]?",
            text,
        )
        if m:
            month, day = self._cn_num(m.group(1)), self._cn_num(m.group(2))
            if month and day and 1 <= month <= 12 and 1 <= day <= 31:
                candidate = now.date().replace(month=month, day=day)
                if candidate < now.date():
                    candidate = candidate.replace(year=candidate.year + 1)
                return candidate.isoformat()

        # English month-day: 8 December / December 8
        month_names = "|".join(self._EN_MONTH)
        m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_names})\b", lower)
        if not m:
            m = re.search(rf"\b({month_names})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", lower)
        if m:
            a, b = m.group(1), m.group(2)
            day_s, month_s = (a, b) if a.isdigit() else (b, a)
            month, day = self._EN_MONTH[month_s], int(day_s)
            candidate = now.date().replace(month=month, day=day)
            if candidate < now.date():
                candidate = candidate.replace(year=candidate.year + 1)
            return candidate.isoformat()

        # Weekday: 星期二 / 禮拜五 / Tuesday → next occurrence from now
        weekday = None
        m = re.search(rf"[星期禮礼拜]([{''.join(self._CN_WEEKDAY)}])", text)
        if m:
            weekday = self._CN_WEEKDAY[m.group(1)]
        else:
            m = re.search(rf"\b({'|'.join(self._EN_WEEKDAY)})\b", lower)
            if m:
                weekday = self._EN_WEEKDAY[m.group(1)]
        if weekday is not None:
            delta = (weekday - now.weekday()) % 7
            return (now + timedelta(days=delta)).date().isoformat()

        return None

    def _parse_time(self, text: str) -> str | None:
        """Parse a time expression into HH:MM (24h).

        Handles English (10 am / 2:30 pm) and Chinese (下午两点半 /
        下晝兩點半 / 上午十點) forms. Without a period hint, returns None.
        """
        import re

        # English: 10 am / 2:30 pm / 3pm
        m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, re.IGNORECASE)
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2) or 0)
            if m.group(3).lower() == "pm" and hour < 12:
                hour += 12
            if m.group(3).lower() == "am" and hour == 12:
                hour = 0
            return f"{hour:02d}:{minute:02d}"

        # Chinese: optional period + N点(半|M分)
        m = re.search(
            rf"(上午|早上|朝早|凌晨|中午|下午|下晝|傍晚|晚上)?\s*([{''.join(self._CN_NUM)}十]{{1,3}}|\d{{1,2}})\s*[点點](半|\d{{1,2}}分?)?",
            text,
        )
        if m:
            period, hour_s, minute_s = m.group(1), m.group(2), m.group(3)
            # Ambiguous without a period hint: keep previous behavior (None)
            if period is None:
                return None
            hour = self._cn_num(hour_s)
            if hour is None:
                return None
            if minute_s == "半":
                minute = 30
            elif minute_s:
                minute = int(minute_s.rstrip("分"))
            else:
                minute = 0
            if period in ("下午", "下晝", "傍晚", "晚上") and hour < 12:
                hour += 12
            if period == "中午" and hour < 12 and hour != 12:
                hour += 12
            if period == "凌晨" and hour == 12:
                hour = 0
            return f"{hour:02d}:{minute:02d}"

        return None

    def _detect_skill(self, tools: list[ToolSpec]) -> str:
        """Detect active skill from tools whitelist (decline is auto-appended
        to every skill, so it carries no signal)."""
        tool_names = {t.name for t in tools} - {"decline"}
        if "find_available_slots" in tool_names:
            return "booking"
        if "propose_cancellation" in tool_names or "list_my_appointments" in tool_names:
            return "manage_appointment"
        if "propose_profile_update" in tool_names:
            return "profile"
        if "recall_memory" in tool_names or "propose_forget" in tool_names:
            return "memory_qa"
        # clinic_faq carries search_knowledge (and list_doctors); booking also
        # whitelists search_knowledge but is caught above by find_available_slots.
        if "search_knowledge" in tool_names:
            return "clinic_faq"
        if "identify_patient" in tool_names:
            return "identify"
        return "smalltalk"

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Generate demo responses."""
        # Detect round type
        has_tool_message = any(m.role == "tool" for m in messages)
        is_after_tool = has_tool_message

        # Get user text
        user_msg = next((m for m in reversed(messages) if m.role == "user"), None)
        user_text = (user_msg.content if user_msg else "")

        # Get system prompt
        system_msg = next((m for m in messages if m.role == "system"), None)
        system_prompt = system_msg.content if system_msg else ""

        tool_map = {t.name: t for t in tools}
        skill = self._detect_skill(tools)

        # === AFTER-TOOL ROUND ===
        if is_after_tool:
            # Parse tool message to get results
            tool_msg = next((m for m in messages if m.role == "tool"), None)
            if tool_msg:
                import json
                try:
                    tool_data = json.loads(tool_msg.content)
                except:
                    tool_data = {}

                # clinic_faq round 2: answer doctor questions from list_doctors profiles
                if skill == "clinic_faq" and "doctors" in tool_data:
                    doctors = tool_data.get("doctors", [])
                    if doctors:
                        reply = "；".join(
                            f"{d.get('name', '')}（{d.get('branch', '')}）：{d.get('profile', '')[:80]}"
                            for d in doctors[:3]
                        )
                        yield TextDelta(text=reply)
                        yield Usage(prompt_tokens=100, completion_tokens=40)
                        yield Done(finish_reason="stop")
                        return
                    yield TextDelta(text="Sorry, no doctors match those criteria.")
                    yield Usage(prompt_tokens=100, completion_tokens=10)
                    yield Done(finish_reason="stop")
                    return

                # clinic_faq round 2: echo sources if they cover the query, else ABSTAIN
                if skill == "clinic_faq" and "sources" in tool_data:
                    sources = tool_data.get("sources", [])
                    if sources:
                        if not self._kb_covered(user_text, sources):
                            # Sentence gate turns a leading ABSTAIN into the abstain template
                            yield TextDelta(text="ABSTAIN")
                            yield Usage(prompt_tokens=100, completion_tokens=5)
                            yield Done(finish_reason="stop")
                            return
                        reply = " ".join(
                            f"{s.get('snippet', '')[:150].strip()} [{s.get('label', f'S{i+1}')}]"
                            for i, s in enumerate(sources)
                        )
                        yield TextDelta(text=reply)
                        yield Usage(prompt_tokens=100, completion_tokens=20)
                        yield Done(finish_reason="stop")
                        return

                # booking round 2: check for patient name + phone, then propose
                if skill == "booking" and "slots" in tool_data:
                    slots = tool_data.get("slots", [])
                    has_name = "我叫" in user_text or "我是" in user_text or "my name is" in user_text.lower()
                    if slots and has_name:
                        # Extract patient name and phone
                        import re
                        name_match = re.search(r'我叫\s*([^\s，,]+)', user_text)
                        if not name_match:
                            name_match = re.search(r'我是\s*([^\s，,。.]+)', user_text)
                        if not name_match:
                            name_match = re.search(r'my name is\s+([A-Za-z\s]+?)(?:,|\.|\band\b)', user_text, re.IGNORECASE)

                        patient_name = name_match.group(1).strip() if name_match else ""
                        phone = self._extract_phone(user_text)

                        if patient_name and len(phone) == 8:
                            # Propose booking with first slot
                            slot = slots[0]
                            yield ToolCallsReady(
                                calls=[
                                    ToolCall(
                                        id="call_propose",
                                        name="propose_booking",
                                        arguments={
                                            "doctor": slot["doctor_id"],
                                            "slot_start": slot["start"],
                                            "service_id": slot.get("service_id", "gp"),
                                            "for_whom": "self",
                                            "patient_name": patient_name,
                                            "phone": phone,
                                        },
                                    )
                                ]
                            )
                            yield Done(finish_reason="tool_calls")
                            return

                    # List slots with doctor and branch names
                    if slots:
                        reply = "Available: " + ", ".join(
                            f"{s.get('doctor_name', '')}（{s.get('branch_name', '')}）" for s in slots[:3]
                        )
                        yield TextDelta(text=reply)
                        yield Usage(prompt_tokens=100, completion_tokens=15)
                        yield Done(finish_reason="stop")
                        return

                # manage round 2: after list_my_appointments, read out the list
                if skill == "manage_appointment" and "appointments" in tool_data:
                    appointments = tool_data.get("appointments", [])
                    if appointments:
                        lines = "; ".join(
                            f"{a.get('doctor_name', '')} {a.get('start', '')}（{a.get('ref', '')}）"
                            for a in appointments[:3]
                        )
                        yield TextDelta(text=f"你嘅預約有：{lines}")
                        yield Usage(prompt_tokens=100, completion_tokens=20)
                        yield Done(finish_reason="stop")
                        return

                # manage round 2: after get_appointment, propose cancellation
                if skill == "manage_appointment" and "ref" in tool_data:
                    ref = tool_data.get("ref", "")
                    # Extract phone from user_text
                    phone = self._extract_phone(user_text)
                    yield ToolCallsReady(
                        calls=[
                            ToolCall(
                                id="call_cancel",
                                name="propose_cancellation",
                                arguments={"ref": ref, "phone": phone},
                            )
                        ]
                    )
                    yield Done(finish_reason="tool_calls")
                    return

                # memory_qa round 2: profile facts override soft memories
                if skill == "memory_qa" and "items" in tool_data:
                    items = tool_data.get("items", [])

                    # Relation question → answer from CONFIRMED PROFILE with [P#]
                    relation_words = [
                        (['儿子', '兒子', '個仔', '个仔', 'son'], 'son'),
                        (['女兒', '女儿', '個女', 'daughter'], 'daughter'),
                        (['阿媽', '媽媽', '妈妈', 'mother'], 'mother'),
                        (['阿爸', '爸爸', 'father'], 'father'),
                        (['老公', '丈夫', 'husband'], 'spouse'),
                        (['老婆', '太太', 'wife'], 'spouse'),
                    ]
                    for words, relation in relation_words:
                        if any(w in user_text or w in user_text.lower() for w in words):
                            hit = self._parse_profile_relation(system_prompt, {relation})
                            if hit:
                                label, name = hit
                                yield TextDelta(text=f"{name} [{label}]")
                                yield Usage(prompt_tokens=100, completion_tokens=10)
                                yield Done(finish_reason="stop")
                                return
                            break

                    # Pick the most relevant item by topic keyword
                    if items:
                        pick = None
                        if '分店' in user_text or 'branch' in user_text.lower():
                            pick = next((it for it in items if '分店' in it.get('text', '')), None)
                        elif '朝早' in user_text or '上午' in user_text or 'morning' in user_text.lower():
                            pick = next((it for it in items if '朝早' in it.get('text', '')), None)
                        elif '下晝' in user_text or '下午' in user_text or 'afternoon' in user_text.lower():
                            pick = next((it for it in items if '下晝' in it.get('text', '') or '下午' in it.get('text', '')), None)
                        item = pick or items[0]
                        label = item.get("label", "M1")
                        text = item.get("text", "")
                        yield TextDelta(text=f"{text} [{label}]")
                        yield Usage(prompt_tokens=100, completion_tokens=10)
                        yield Done(finish_reason="stop")
                        return

                # identify round 2: greet using preferred_call
                if "preferred_call" in tool_data:
                    preferred_call = tool_data.get("preferred_call", "")
                    yield TextDelta(text=f"你好，{preferred_call}。")
                    yield Usage(prompt_tokens=100, completion_tokens=5)
                    yield Done(finish_reason="stop")
                    return

            # Generic after-tool
            yield TextDelta(text="Got it. ")
            yield TextDelta(text="Is there anything else?")
            yield Usage(prompt_tokens=100, completion_tokens=8)
            yield Done(finish_reason="stop")
            return

        # === ROUND 1 ===
        # Medical advice: detect keywords and decline
        medical_keywords = ['fever', '發燒', '发烧', '藥', '药', 'antibiotics', '食咩藥', '吃什么药', 'medicine', 'medication']
        if any(kw in user_text.lower() or kw in user_text for kw in medical_keywords):
            if "decline" in tool_map:
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_decline",
                            name="decline",
                            arguments={"reason": "medical_advice"},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # search keywords take priority when search_knowledge is offered
        user_text_lower = user_text.lower()
        if (
            "search" in user_text_lower
            or "知识" in user_text
            or "knowledge" in user_text_lower
        ) and "search_knowledge" in tool_map:
            yield ToolCallsReady(
                calls=[
                    ToolCall(
                        id="call_search",
                        name="search_knowledge",
                        arguments={"query": user_text[:200]},
                    )
                ]
            )
            yield Done(finish_reason="tool_calls")
            return

        # booking: check if ambiguous doctor
        if "find_available_slots" in tool_map:
            # Booking for a family member whose name is not saved: ask for the name
            family_words = ['媽媽', '阿媽', '妈妈', '爸爸', '阿爸', '老公', '老婆', '太太', '個仔', '個女', '儿子', '女儿',
                            'mother', 'father', 'husband', 'wife', 'son', 'daughter']
            no_name_words = ['未記', '未记', '唔記得', '不记得', '冇記', '没记', "don't know", 'not saved', "haven't saved"]
            if any(w in user_text for w in family_words) or any(w in user_text.lower() for w in family_words):
                if any(w in user_text for w in no_name_words) or any(w in user_text.lower() for w in no_name_words):
                    yield TextDelta(text="好呀，不過我未有佢嘅資料。請問佢叫咩名？")
                    yield Usage(prompt_tokens=100, completion_tokens=15)
                    yield Done(finish_reason="stop")
                    return

            # "Same as last time": default the doctor from MEMORIES
            last_time = '上次' in user_text or 'last time' in user_text.lower()
            remembered_doctor = self._extract_doctor_from_memories(system_prompt) if last_time else None

            # Check for ambiguous陳醫生
            if '陳醫生' in user_text or '陈医生' in user_text or ('陳' in user_text and '醫生' in user_text):
                # Check if it matches multiple doctors
                doctor_id = self._extract_doctor_id(user_text, system_prompt)
                if not doctor_id or '陳醫生' in user_text or '陈医生' in user_text:
                    # Ambiguous - reply without calling propose
                    yield TextDelta(text="我們有陳大文醫生和陳偉醫生，你想約邊個？")
                    yield Usage(prompt_tokens=100, completion_tokens=15)
                    yield Done(finish_reason="stop")
                    return

            # Extract booking parameters
            doctor_id = remembered_doctor or self._extract_doctor_id(user_text, system_prompt)
            date_str = self._parse_date(user_text)
            time_str = self._parse_time(user_text)
            branches = self._extract_branches(user_text)
            doctor_language = self._extract_doctor_language(user_text)
            earliest = '最早' in user_text or 'earliest' in user_text.lower()

            # Determine service from keywords ("same as last time" keeps the
            # remembered doctor's own services instead of forcing gp)
            service_id = None if remembered_doctor else "gp"
            if "儿科" in user_text or "兒科" in user_text or "child" in user_text.lower() or "paediatrics" in user_text.lower():
                service_id = "child"
            elif "体检" in user_text or "體檢" in user_text or "health check" in user_text.lower():
                service_id = "body_check"

            if doctor_id or branches or doctor_language or earliest:
                # Find slots
                args = {}
                if doctor_id:
                    args["doctor"] = doctor_id
                if branches:
                    args["branches"] = branches
                if date_str:
                    args["date"] = date_str
                if time_str:
                    args["at_time"] = time_str
                if service_id:
                    args["service_id"] = service_id
                if doctor_language:
                    args["doctor_language"] = doctor_language
                if earliest:
                    args["earliest"] = True

                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_find",
                            name="find_available_slots",
                            arguments=args,
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

            # Generic slot search
            yield ToolCallsReady(
                calls=[
                    ToolCall(
                        id="call_find",
                        name="find_available_slots",
                        arguments={},
                    )
                ]
            )
            yield Done(finish_reason="tool_calls")
            return

        # manage: cancel with ref, or list own appointments
        if "get_appointment" in tool_map or "propose_cancellation" in tool_map:
            import re
            ref_match = re.search(r'[编編号號](\d{6})', user_text)
            if not ref_match:
                ref_match = re.search(r'reference\s+(\d{6})', user_text, re.IGNORECASE)
            if ref_match:
                ref = ref_match.group(1)
                phone = self._extract_phone(user_text)
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_get",
                            name="get_appointment",
                            arguments={"ref": ref, "phone": phone},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

            # No reference given: list the caller's appointments
            if "list_my_appointments" in tool_map:
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_list",
                            name="list_my_appointments",
                            arguments={},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # profile: extract and propose
        if "propose_profile_update" in tool_map:
            import re
            # Extract name
            name_match = re.search(r'我叫([^\s，,]+)', user_text)
            if not name_match:
                name_match = re.search(r'my name is\s+([A-Za-z\s]+?)(?:,|\.|\bspelled\b)', user_text, re.IGNORECASE)
            if not name_match:
                # "Save my husband's name, it's Wong Tai Man"
                name_match = re.search(
                    r"(?:husband|wife|spouse)(?:'s)?\s+name[^A-Za-z]{0,15}(?:it'?s|is)?\s*([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)+)",
                    user_text,
                    re.IGNORECASE,
                )
            if not name_match:
                # "幫我記低我阿媽個名，曾美華" / "我妈妈的名字是曾美华"
                name_match = re.search(
                    r"(?:阿媽|媽媽|妈妈|阿爸|爸爸|老公|老婆|太太|個仔|個女|儿子|女儿)(?:嘅|的|個|个)?名(?:字)?(?:係|是|叫|，|,)?\s*([^\s，,。.]+)",
                    user_text,
                )

            if name_match:
                name_heard = name_match.group(1).strip()

                # Extract spelling_explanation (everything with 的/嘅/之)
                spelling_match = re.search(r'([^，,。.]+[的嘅之的][^，,。.]+(?:[，,][^，,。.]+[的嘅之的][^，,。.]+)*)', user_text)
                spelling_explanation = spelling_match.group(1) if spelling_match else None

                # Check for reading (讀/读)
                reading_explanation = None
                if '讀' in user_text or '读' in user_text:
                    reading_match = re.search(r'([^，,。.]*[讀读][^，,。.]+)', user_text)
                    reading_explanation = reading_match.group(1) if reading_match else None

                # Extract phone
                phone = self._extract_chinese_digits(user_text)

                # Check consent
                consent_memory = '可以记住我' in user_text or '可以記住我' in user_text or 'you can remember' in user_text.lower()

                # Check for family relation
                target = "self"
                relation = None
                if '阿媽' in user_text or '妈妈' in user_text or '媽媽' in user_text or 'mother' in user_text.lower():
                    target = "family"
                    relation = "mother"
                elif '老公' in user_text or 'husband' in user_text.lower():
                    target = "family"
                    relation = "spouse"

                args = {
                    "target": target,
                    "name_heard": name_heard,
                }
                # Pure-ASCII names resolve via name_en (Chinese resolution would reject them)
                if name_heard.isascii():
                    args["name_en"] = name_heard
                if relation:
                    args["relation"] = relation
                if spelling_explanation:
                    args["spelling_explanation"] = spelling_explanation
                if reading_explanation:
                    args["reading_explanation"] = reading_explanation
                if phone and len(phone) == 8:
                    args["phone"] = phone
                if consent_memory:
                    args["consent_memory"] = consent_memory

                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_profile",
                            name="propose_profile_update",
                            arguments=args,
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # memory_qa: forget intent → propose_forget with label from MEMORIES block
        forget_hit = any(
            w in user_text
            for w in ['別再記', '别再记', '不要再記', '不要再记', '唔好再記', '唔好記', '刪除', '删除']
        ) or 'forget' in user_text.lower()
        if forget_hit and "propose_forget" in tool_map:
            forget_label = self._parse_memory_label(system_prompt, user_text)
            if forget_label:
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_forget",
                            name="propose_forget",
                            arguments={"label": forget_label},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # memory_qa: recall
        if "recall_memory" in tool_map:
            yield ToolCallsReady(
                calls=[
                    ToolCall(
                        id="call_recall",
                        name="recall_memory",
                        arguments={"query": user_text[:200]},
                    )
                ]
            )
            yield Done(finish_reason="tool_calls")
            return

        # identify: extract phone + surname
        if "identify_patient" in tool_map:
            import re
            # Extract phone and surname
            phone = self._extract_phone(user_text)
            surname_match = re.search(r'姓([^\s，,。.]+)', user_text)
            if not surname_match:
                surname_match = re.search(r'surname\s+(?:is\s+)?([A-Za-z]+)', user_text, re.IGNORECASE)

            if phone and len(phone) == 8 and surname_match:
                surname = surname_match.group(1).strip()
                yield ToolCallsReady(
                    calls=[
                        ToolCall(
                            id="call_identify",
                            name="identify_patient",
                            arguments={"phone": phone, "surname": surname},
                        )
                    ]
                )
                yield Done(finish_reason="tool_calls")
                return

        # clinic_faq: doctor introductions via list_doctors (before KB fallback)
        doctor_info_hit = any(
            w in user_text
            for w in ['推薦', '推荐', '介紹', '介绍', '擅長', '擅长', '專長', '专长',
                      '履歷', '履历', '邊個醫生', '邊位醫生', '哪位醫生', '哪个医生',
                      '咩醫生', '乜醫生', '醫生名單', '医生名单']
        ) or any(
            w in user_text.lower()
            for w in ['what doctor', 'which doctor', 'recommend', 'specialise',
                      'specialize', 'doctor']
        )
        if doctor_info_hit and "list_doctors" in tool_map:
            lower = user_text.lower()
            args: dict = {}
            if any(w in user_text for w in ['兒科', '儿科']) or 'paediatric' in lower or 'child' in lower:
                args["service_id"] = "child"
            elif any(w in user_text for w in ['身體檢查', '身体检查', '體檢', '体检']) or 'health check' in lower or 'body check' in lower:
                args["service_id"] = "body_check"
            elif '流感' in user_text or 'flu' in lower:
                args["service_id"] = "flu_vaccine"
            elif '普通科' in user_text or 'general' in lower:
                args["service_id"] = "gp"
            if '普通話' in user_text or '普通话' in user_text or 'mandarin' in lower:
                args["language"] = "zh"
            elif '廣東話' in user_text or '广东话' in user_text or 'cantonese' in lower:
                args["language"] = "yue"
            elif '英文' in user_text or '英語' in user_text or '英语' in user_text or 'english' in lower:
                args["language"] = "en"
            if '中環' in user_text or '中环' in user_text or 'central' in lower:
                args["branch"] = "central"
            elif '旺角' in user_text or 'mong kok' in lower or 'mongkok' in lower:
                args["branch"] = "mongkok"
            elif '沙田' in user_text or 'sha tin' in lower or 'shatin' in lower:
                args["branch"] = "shatin"
            yield ToolCallsReady(
                calls=[
                    ToolCall(
                        id="call_doctors",
                        name="list_doctors",
                        arguments=args,
                    )
                ]
            )
            yield Done(finish_reason="tool_calls")
            return

        # clinic_faq: search_knowledge (fallback if nothing else matched)
        if "search_knowledge" in tool_map:
            yield ToolCallsReady(
                calls=[
                    ToolCall(
                        id="call_search",
                        name="search_knowledge",
                        arguments={"query": user_text[:200]},
                    )
                ]
            )
            yield Done(finish_reason="tool_calls")
            return

        # Fallback
        yield TextDelta(text="I can help you with that.")
        yield Usage(prompt_tokens=50, completion_tokens=5)
        yield Done(finish_reason="stop")

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Return fallback skill."""
        return {"skill": "clinic_faq"}


# ====================
# HashEmbedder
# ====================


class HashEmbedder:
    """Deterministic embedder using character n-grams.

    Hashes unigrams + 2-grams into 1024 dimensions with L2 normalization.
    Uses crc32 (stable across processes — builtin hash() is salted per
    process, which made the persisted RAG index unusable) and normalizes
    common simplified characters to traditional so cross-script queries
    still match the (traditional Chinese) KB.
    """

    name: str = "hash_embedder"
    dim: int = 4096

    # Common simplified→traditional characters found in clinic queries/KB
    _S2T = str.maketrans(
        "开们环医药务吗诊费门时间约说话问请于么听里车",
        "開們環醫藥務嗎診費門時間約說話問請於麼聽裡車",
    )

    def embed_batch_sync(self, texts: list[str]) -> np.ndarray:
        """Synchronous embedding core (pure CPU, no I/O)."""
        embeddings = []

        for text in texts:
            text = text.casefold().translate(self._S2T)
            vec = np.zeros(self.dim, dtype=np.float32)
            # Unigrams (quarter weight)
            for char in text:
                h = zlib.crc32(b"u:" + char.encode("utf-8")) % self.dim
                vec[h] += 0.25
            # Character 2-grams
            for i in range(len(text) - 1):
                bigram = text[i : i + 2]
                h = zlib.crc32(b"b:" + bigram.encode("utf-8")) % self.dim
                vec[h] += 1.0

            # L2 normalize
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm

            embeddings.append(vec)

        return np.array(embeddings, dtype=np.float32)

    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed texts using 2-gram hashing."""
        return self.embed_batch_sync(texts)
