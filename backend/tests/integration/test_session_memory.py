"""What the agent actually sees: session history and the patient's memories.

Drives the real TurnPipeline with mock providers and records the message list
handed to the LLM, so "the reply ignored the conversation" is a test failure
rather than a judgement call.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

from app.agent.router import RouteResult
from app.domain.repo import Repository
from app.domain.session_repo import SessionRepo
from app.memory.mock_memory import MockSoftMemory
from app.memory.profile_store import ProfileStore
from app.providers.base import Done, TextDelta, Usage
from app.providers.mock import MockASR, MockTTS
from app.runtime.outbox import Outbox
from app.runtime.session import SessionRuntime, SessionState
from app.runtime.turn import AudioInput

PATIENT_ID = "P0002"


class RecordingLLM:
    """Replays scripted replies and keeps every prompt it was given."""

    name = "recording_llm"

    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.prompts: list[list[tuple[str, str]]] = []

    async def stream(self, messages, tools, *, temperature=0.2, max_tokens=600):
        self.prompts.append([(m.role, m.content) for m in messages])
        yield TextDelta(text=self._replies.pop(0) if self._replies else "OK.")
        yield Usage(prompt_tokens=10, completion_tokens=5)
        yield Done(finish_reason="stop")

    async def complete_json(self, messages, schema, *, max_tokens=100):
        return {"skill": "clinic_faq"}

    def dialogue(self, prompt_index: int = -1) -> list[tuple[str, str]]:
        """The prompt's user/assistant messages, without the system blocks."""
        return [
            (role, text)
            for role, text in self.prompts[prompt_index]
            if role != "system"
        ]

    def system_prompt(self, prompt_index: int = -1) -> str:
        return self.prompts[prompt_index][0][1]


@dataclass
class _Settings:
    use_langgraph: bool = False
    enable_filler: bool = False
    asr_hints_limit: int = 10
    tts_voice_yue: str = "yue-voice"
    tts_voice_en: str = "en-voice"
    tts_voice_zh: str = "zh-voice"


@dataclass
class _SkillSpec:
    name: str = "clinic_faq"
    sop: str = "Answer clinic questions."
    tools: tuple[str, ...] = ()
    max_rounds: int = 3


class _SkillRegistry:
    def get(self, name: str) -> _SkillSpec:
        return _SkillSpec(name=name)


class _Router:
    def route(self, ctx) -> RouteResult:
        return RouteResult(skill="clinic_faq", method="rule", score=1.0)


class _Guard:
    def check(self, text):
        return None


class _ToolRegistry:
    def get_spec(self, name):  # pragma: no cover - no tools in these skills
        raise AssertionError("no tools expected")


class _NullWebSocket:
    async def send_text(self, _text):
        pass

    async def send_bytes(self, _data):
        pass


@dataclass
class _Deps:
    settings: _Settings
    llm: RecordingLLM
    asr: MockASR
    tts: MockTTS
    profile_store: ProfileStore
    soft_memory: MockSoftMemory
    session_repo: SessionRepo
    repo: Repository
    router: _Router = None
    skill_registry: _SkillRegistry = None
    tool_registry: _ToolRegistry = None
    guard: _Guard = None
    knowledge_index: None = None
    embedder: None = None
    action_service: None = None
    clinic_data: dict = None


async def _build_deps(tmp_path: Path, replies: list[str]) -> _Deps:
    repo = Repository(tmp_path / "memory_test.db")
    await repo.initialize()

    return _Deps(
        settings=_Settings(),
        llm=RecordingLLM(replies),
        asr=MockASR(),
        tts=MockTTS(),
        profile_store=ProfileStore(repo),
        soft_memory=MockSoftMemory(),
        session_repo=SessionRepo(repo),
        repo=repo,
        router=_Router(),
        skill_registry=_SkillRegistry(),
        tool_registry=_ToolRegistry(),
        guard=_Guard(),
        clinic_data={"branches": [], "doctors": [], "services": []},
    )


def _make_session(deps: _Deps, patient_id: str | None = None) -> SessionRuntime:
    outbox = Outbox(_NullWebSocket())
    outbox.start()
    state = SessionState(
        session_id="mem_test", lang_mode="en", patient_id=patient_id
    )
    return SessionRuntime(state, outbox, deps)


async def _say(session: SessionRuntime, deps: _Deps, text: str) -> None:
    """One audio turn whose transcript is ``text`` ("" means a silent clip)."""
    deps.asr.enqueue(text)
    await session.pipeline.run(AudioInput(wav=b"RIFF" + b"\x00" * 64))


# ====================
# Short-term memory (every session, no patient needed)
# ====================


@pytest.mark.asyncio
async def test_silent_clip_does_not_erase_the_conversation(tmp_path):
    """Tapping the mic with nothing to say must not blank out the history.

    Reproduces the reported bug: two stray taps between utterances left the
    model looking at empty user messages, so it answered "I didn't catch
    that" instead of continuing the booking.
    """
    deps = await _build_deps(
        tmp_path,
        replies=[
            "Yes, I understand you perfectly. How can I help you today?",
            "Of course. What is your mother's name?",
        ],
    )
    session = _make_session(deps)

    await _say(session, deps, "Hello, can you understand me?")
    await _say(session, deps, "")  # mic tapped and released
    await _say(session, deps, "")  # and again
    await _say(session, deps, "I would like to book an appointment for my mom.")

    dialogue = deps.llm.dialogue()

    assert dialogue == [
        ("user", "Hello, can you understand me?"),
        ("assistant", "Yes, I understand you perfectly. How can I help you today?"),
        ("user", "I would like to book an appointment for my mom."),
    ]
    await session.close()


@pytest.mark.asyncio
async def test_template_reply_reaches_the_next_prompt(tmp_path):
    """§7.10: history holds what the caller heard, template wording included."""
    deps = await _build_deps(tmp_path, replies=["ABSTAIN", "We open at 9am."])
    session = _make_session(deps)

    await _say(session, deps, "Do you sell insurance?")
    await _say(session, deps, "What time do you open?")

    assistant_turns = [text for role, text in deps.llm.dialogue() if role == "assistant"]
    assert assistant_turns, "the abstain template never reached the next prompt"
    assert "ABSTAIN" not in assistant_turns[0]
    await session.close()


@pytest.mark.asyncio
async def test_silent_clip_repeats_the_open_question(tmp_path):
    """Silence leaves the question open, so put it back to the caller."""
    deps = await _build_deps(
        tmp_path, replies=["Sure. Which branch would you prefer?"]
    )
    session = _make_session(deps)

    await _say(session, deps, "I want to book a check-up.")
    deps.tts.recorded_calls.clear()

    await _say(session, deps, "")

    said = [text for text, _lang, _voice in deps.tts.recorded_calls]
    assert any("didn't catch" in text for text in said), said
    assert any("Which branch would you prefer?" in text for text in said), said
    await session.close()


# ====================
# Long-term memory (patient portal)
# ====================


@pytest.mark.asyncio
async def test_bound_patient_puts_profile_and_memories_in_the_prompt(tmp_path):
    """A signed-in patient's profile [P#] and memories [M#] reach the model."""
    deps = await _build_deps(tmp_path, replies=["Sure, let me check."])
    await deps.repo.insert_patient(
        patient_id=PATIENT_ID,
        phone="92345678",
        name_zh="李美儀",
        name_en="Lee Mei Yi",
        surname_zh="李",
        surname_en="Lee",
        preferred_call="李太",
        spelling_note="木子李",
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=datetime.now().isoformat(),
    )
    await deps.soft_memory.add_turn(PATIENT_ID, "我通常去沙田分店", "")

    session = _make_session(deps, patient_id=PATIENT_ID)
    await _say(session, deps, "我想去我平時嘅分店")

    system_prompt = deps.llm.system_prompt()
    assert "[P1]" in system_prompt
    assert "李美儀" in system_prompt
    assert "[M1]" in system_prompt
    assert "沙田分店" in system_prompt
    await session.close()


@pytest.mark.asyncio
async def test_unbound_session_has_no_patient_context(tmp_path):
    """The staff test desk stays anonymous: short-term memory only."""
    deps = await _build_deps(tmp_path, replies=["We open at 9am."])
    session = _make_session(deps)

    await _say(session, deps, "What time do you open?")

    assert "caller not identified" in deps.llm.system_prompt()
    await session.close()
