"""Unit tests for tools, prompts, and safety guards."""
from datetime import datetime

import pytest
from pydantic import ValidationError

from app.agent.tools import (
    TOOL_REGISTRY,
    FindSlotsArgs,
    ProposeBookingArgs,
    DeclineArgs,
    decide_terminal,
    readback_key,
    resolve_booking_party,
    validate_at_time_requires_date,
)
from app.memory.profile_store import FamilyMember, PatientContext
from app.protocol.errors import DomainError, ErrorCode
from app.agent.prompts import build_system_prompt
from app.safety import SafetyGuard, CrisisHit


# ====================
# Test Tool Parameter Models
# ====================


def test_tool_registry_complete():
    """Test that TOOL_REGISTRY contains all expected tools."""
    expected_tools = {
        "search_knowledge",
        "list_doctors",
        "find_available_slots",
        "identify_patient",
        "list_my_appointments",
        "get_appointment",
        "propose_booking",
        "propose_reschedule",
        "propose_cancellation",
        "propose_profile_update",
        "recall_memory",
        "propose_forget",
        "decline",
    }
    assert TOOL_REGISTRY == expected_tools


def test_find_slots_args_valid():
    """Test FindSlotsArgs with valid inputs."""
    args = FindSlotsArgs(
        doctor="Dr Chan",
        branches=["Central", "Mong Kok"],
        date="2026-12-09",
        at_time="14:30",
        part_of_day="afternoon",
        service_id="gp",
        doctor_language="en",
        earliest=False,
    )
    assert args.doctor == "Dr Chan"
    assert args.branches == ["Central", "Mong Kok"]
    assert args.at_time == "14:30"


def test_find_slots_args_at_time_pattern():
    """Test FindSlotsArgs at_time pattern validation."""
    # Valid patterns
    FindSlotsArgs(at_time="14:30")
    FindSlotsArgs(at_time="09:00")

    # Invalid patterns
    with pytest.raises(ValidationError):
        FindSlotsArgs(at_time="14:30:00")  # Too many parts

    with pytest.raises(ValidationError):
        FindSlotsArgs(at_time="2:30")  # Missing leading zero


def test_find_slots_args_branches_max_length():
    """Test FindSlotsArgs branches max_length validation."""
    # Valid: 3 branches
    FindSlotsArgs(branches=["Central", "Mong Kok", "Sha Tin"])

    # Invalid: 4 branches
    with pytest.raises(ValidationError):
        FindSlotsArgs(branches=["Central", "Mong Kok", "Sha Tin", "Causeway Bay"])


def test_resolve_booking_party_self_fills_from_profile():
    """李太 books for herself without repeating name/phone."""
    patient = PatientContext(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        preferred_call="李太",
        family=[],
    )
    name, phone, rel = resolve_booking_party(
        patient, for_whom="self", relation=None, patient_name=None, phone=None
    )
    assert name == "李美儀"
    assert phone == "92345678"
    assert rel is None


def test_resolve_booking_party_spouse_from_family():
    """After spouse is saved, family booking fills Bob from profile."""
    patient = PatientContext(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        family=[
            FamilyMember(
                member_id="F0002",
                relation="spouse",
                name_en="Bob",
            ),
        ],
    )
    name, phone, rel = resolve_booking_party(
        patient,
        for_whom="family",
        relation="spouse",
        patient_name=None,
        phone=None,
    )
    assert name == "Bob"
    assert phone == "92345678"
    assert rel == "spouse"


def test_resolve_booking_party_spouse_missing_raises():
    """Booking for spouse before save fails with FAMILY_MEMBER_NOT_FOUND."""
    patient = PatientContext(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        family=[FamilyMember(member_id="F0001", relation="son", name_zh="李子軒")],
    )
    with pytest.raises(DomainError) as exc:
        resolve_booking_party(
            patient,
            for_whom="family",
            relation="spouse",
            patient_name=None,
            phone=None,
        )
    assert exc.value.code == ErrorCode.FAMILY_MEMBER_NOT_FOUND


def test_propose_booking_args_extra_forbid():
    """Test ProposeBookingArgs extra='forbid' validation."""
    # Valid
    ProposeBookingArgs(
        doctor="Dr Chan",
        slot_start="2026-12-09T14:30",
        service_id="gp",
    )

    # Invalid: extra field
    with pytest.raises(ValidationError):
        ProposeBookingArgs(
            doctor="Dr Chan",
            slot_start="2026-12-09T14:30",
            service_id="gp",
            extra_field="not_allowed",
        )


def test_decline_args_reason_literal():
    """Test DeclineArgs reason literal validation."""
    # Valid reasons
    DeclineArgs(reason="medical_advice")
    DeclineArgs(reason="out_of_scope")

    # Invalid reason
    with pytest.raises(ValidationError):
        DeclineArgs(reason="invalid_reason")


# ====================
# Test Validation Rules (DEV_STEPS T15)
# ====================


def test_validate_at_time_requires_date():
    """Test that at_time requires date per DEV_STEPS T15."""
    # Valid: at_time with date
    args = FindSlotsArgs(date="2026-12-09", at_time="14:30")
    error = validate_at_time_requires_date(args)
    assert error is None

    # Valid: no at_time
    args = FindSlotsArgs()
    error = validate_at_time_requires_date(args)
    assert error is None

    # Invalid: at_time without date
    args = FindSlotsArgs(at_time="14:30")
    error = validate_at_time_requires_date(args)
    assert error is not None
    assert "requires date" in error.lower()


# ====================
# Test Terminal Decision (§7.7)
# ====================


def test_decide_terminal_decline():
    """Test decide_terminal with decline tool."""
    results = [
        {"tool": "decline", "ok": True, "data": {"reason": "medical_advice"}, "error_code": None}
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "decline_medical_advice"


def test_decide_terminal_propose_booking():
    """Test decide_terminal with propose_booking."""
    results = [
        {
            "tool": "propose_booking",
            "ok": True,
            "data": {"kind": "book", "action_id": "act_123", "spelling_note": None},
            "error_code": None,
        }
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "readback_book"
    assert terminal["action_id"] == "act_123"


def test_decide_terminal_propose_profile_with_spelling():
    """Test decide_terminal with profile_update having spelling_note."""
    results = [
        {
            "tool": "propose_profile_update",
            "ok": True,
            "data": {
                "kind": "profile_update",
                "action_id": "act_456",
                "spelling_note": "雷電嘅雷",
            },
            "error_code": None,
        }
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "readback_profile"


def test_decide_terminal_propose_profile_without_spelling():
    """Test decide_terminal with profile_update without spelling_note."""
    results = [
        {
            "tool": "propose_profile_update",
            "ok": True,
            "data": {"kind": "profile_update", "action_id": "act_789", "spelling_note": None},
            "error_code": None,
        }
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "readback_profile_plain"


def test_decide_terminal_search_knowledge_abstain():
    """Test decide_terminal with search_knowledge returning no sources."""
    results = [
        {"tool": "search_knowledge", "ok": True, "data": {"sources": []}, "error_code": None}
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "abstain"


def test_decide_terminal_search_knowledge_has_sources():
    """Test decide_terminal with search_knowledge returning sources."""
    results = [
        {
            "tool": "search_knowledge",
            "ok": True,
            "data": {"sources": [{"label": "S1", "text": "Hours are 9-6"}]},
            "error_code": None,
        }
    ]
    terminal = decide_terminal(results)

    # Should not terminate - has sources
    assert terminal is None


def test_decide_terminal_recall_memory_none():
    """Test decide_terminal with recall_memory returning no items."""
    results = [
        {"tool": "recall_memory", "ok": True, "data": {"items": []}, "error_code": None}
    ]
    terminal = decide_terminal(results)

    assert terminal is not None
    assert terminal["template"] == "memory_none"


def test_decide_terminal_recall_memory_has_items():
    """Test decide_terminal with recall_memory returning items."""
    results = [
        {
            "tool": "recall_memory",
            "ok": True,
            "data": {"items": [{"label": "M1", "text": "Prefers afternoon"}]},
            "error_code": None,
        }
    ]
    terminal = decide_terminal(results)

    # Should not terminate - has items
    assert terminal is None


def test_decide_terminal_tool_error():
    """Test decide_terminal with tool error."""
    results = [
        {
            "tool": "find_available_slots",
            "ok": False,
            "data": {},
            "error_code": "TOOL_FAILED",
        }
    ]
    terminal = decide_terminal(results)

    # Errors are handled by model, not terminated
    assert terminal is None


def test_decide_terminal_multiple_tools_decline_priority():
    """Test decide_terminal with multiple tools - decline has priority."""
    results = [
        {"tool": "search_knowledge", "ok": True, "data": {"sources": []}, "error_code": None},
        {"tool": "decline", "ok": True, "data": {"reason": "medical_advice"}, "error_code": None},
    ]
    terminal = decide_terminal(results)

    # Decline should take priority over abstain
    assert terminal is not None
    assert terminal["template"] == "decline_medical_advice"


def test_decide_terminal_multiple_tools_propose_priority():
    """Test decide_terminal with propose after search."""
    results = [
        {
            "tool": "search_knowledge",
            "ok": True,
            "data": {"sources": [{"label": "S1", "text": "Info"}]},
            "error_code": None,
        },
        {
            "tool": "propose_booking",
            "ok": True,
            "data": {"kind": "book", "action_id": "act_123"},
            "error_code": None,
        },
    ]
    terminal = decide_terminal(results)

    # Propose should terminate
    assert terminal is not None
    assert terminal["template"] == "readback_book"


def test_readback_key_all_kinds():
    """Test readback_key for all action kinds."""
    assert readback_key("book", {}) == "readback_book"
    assert readback_key("reschedule", {}) == "readback_reschedule"
    assert readback_key("cancel", {}) == "readback_cancel"
    assert readback_key("forget", {}) == "readback_forget"

    # Profile with spelling_note
    assert readback_key("profile_update", {"spelling_note": "雷電嘅雷"}) == "readback_profile"

    # Profile without spelling_note
    assert readback_key("profile_update", {"spelling_note": None}) == "readback_profile_plain"
    assert readback_key("profile_update", {}) == "readback_profile_plain"


# ====================
# Test Safety Guards (§14.1)
# ====================


def test_safety_guard_self_harm_chinese():
    """Test safety guard detecting self-harm in Chinese."""
    guard = SafetyGuard()

    # Cantonese
    hit = guard.check("我想死")
    assert hit is not None
    assert hit.reason == "self_harm"
    assert hit.template == "safety_self_harm"

    # Mandarin
    hit = guard.check("我不想活了")
    assert hit is not None
    assert hit.reason == "self_harm"


def test_safety_guard_self_harm_english():
    """Test safety guard detecting self-harm in English."""
    guard = SafetyGuard()

    hit = guard.check("I want to kill myself")
    assert hit is not None
    assert hit.reason == "self_harm"
    assert hit.template == "safety_self_harm"


def test_safety_guard_medical_emergency_chinese():
    """Test safety guard detecting medical emergency in Chinese."""
    guard = SafetyGuard()

    # Cantonese
    hit = guard.check("我心口好痛")
    assert hit is not None
    assert hit.reason == "medical_emergency"
    assert hit.template == "safety_medical_emergency"

    # Mandarin
    hit = guard.check("我胸口疼，呼吸困难")
    assert hit is not None
    assert hit.reason == "medical_emergency"


def test_safety_guard_medical_emergency_english():
    """Test safety guard detecting medical emergency in English."""
    guard = SafetyGuard()

    hit = guard.check("I have chest pain and can't breathe")
    assert hit is not None
    assert hit.reason == "medical_emergency"


def test_safety_guard_no_match():
    """Test safety guard with normal text."""
    guard = SafetyGuard()

    hit = guard.check("I want to book an appointment")
    assert hit is None

    hit = guard.check("你好，我想約醫生")
    assert hit is None


def test_safety_guard_case_insensitive():
    """Test safety guard is case-insensitive."""
    guard = SafetyGuard()

    hit = guard.check("I WANT TO KILL MYSELF")
    assert hit is not None
    assert hit.reason == "self_harm"

    hit = guard.check("CHEST PAIN")
    assert hit is not None
    assert hit.reason == "medical_emergency"


def test_safety_guard_substring_match():
    """Test safety guard uses substring matching."""
    guard = SafetyGuard()

    # Substring in longer sentence
    hit = guard.check("我最近心口好痛，應該睇醫生")
    assert hit is not None
    assert hit.reason == "medical_emergency"


def test_safety_guard_priority_self_harm_first():
    """Test that self-harm is checked before medical emergency."""
    guard = SafetyGuard()

    # Text containing both self-harm and medical terms
    # Self-harm should be detected first per §14.1
    hit = guard.check("我想死，胸口痛")
    assert hit is not None
    assert hit.reason == "self_harm"


# ====================
# Test Prompt Assembly (§7.8)
# ====================


def test_build_system_prompt_basic():
    """Test basic system prompt assembly."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [{"name_en": "Central", "name_zh": "中環"}],
        "doctors": [],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="en",
        skill_name="booking",
        skill_sop="Book appointments per SOP.",
        now=datetime(2026, 12, 9, 14, 30),
    )

    assert "Demo Medical Group" in prompt
    assert "示範醫療集團" in prompt
    assert "REPLY_LANGUAGE: English" in prompt
    assert "SKILL: booking" in prompt
    assert "Book appointments per SOP." in prompt
    assert "2026-12-09" in prompt
    assert "14:30" in prompt


def test_system_prompt_forbids_inventing_appointment_times():
    """Production case: the model offered "9点、9点半还是10点" without ever
    calling find_available_slots. The rule has to be in the global prompt."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="zh",
        skill_name="booking",
        skill_sop="SOP text",
    )

    assert "find_available_slots" in prompt
    assert "Never state, offer, or list an appointment date or time" in prompt


def test_booking_sop_drives_the_full_flow():
    """The booking SOP must name the four facts to collect, the readback, and
    the ban on offering untooled times."""
    from pathlib import Path

    from app.agent.skills import load_skills

    backend_dir = Path(__file__).parent.parent.parent
    sop = load_skills(backend_dir / "skills")["booking"].sop

    for fact in ("WHO", "WHERE", "WHAT service", "WHEN"):
        assert fact in sop, f"SOP does not collect {fact}"
    assert "identify_patient" in sop
    assert "propose_booking" in sop
    assert "presses Confirm" in sop
    assert "find_available_slots did not return" in sop


def test_language_directive_per_language():
    """Each reply language states its script and forbids the other two."""
    from app.agent.prompts import build_language_directive

    zh = build_language_directive("zh")
    assert "REPLY_LANGUAGE: Mandarin" in zh
    assert "SIMPLIFIED" in zh

    yue = build_language_directive("yue")
    assert "REPLY_LANGUAGE: Cantonese" in yue
    assert "TRADITIONAL" in yue

    en = build_language_directive("en")
    assert "REPLY_LANGUAGE: English" in en
    assert "Do not write any Chinese characters" in en

    # The caller can switch language mid-call; the directive must say so,
    # otherwise the model mirrors the history window's language.
    for directive in (zh, yue, en):
        assert "Earlier turns" in directive


def test_build_system_prompt_repeats_language_directive_at_end():
    """The rule is restated after the doctor/profile/SOP blocks.

    Stated only at the top of a long prompt it loses to the history window.
    """
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="zh",
        skill_name="booking",
        skill_sop="Book appointments per SOP.",
        now=datetime(2026, 12, 9, 14, 30),
    )

    assert prompt.count("REPLY_LANGUAGE: Mandarin") == 2
    assert prompt.rstrip().endswith(
        "write the whole reply in the language above."
    )


def test_build_messages_restates_language_after_history():
    """The language rule must be the last thing before the model generates.

    Production case: 7 Mandarin turns in history, then an English clip. The
    rule has to sit after that history or the model keeps writing Chinese.
    """
    from types import SimpleNamespace

    from app.agent.graph import build_messages
    from app.runtime.history import History, HistoryTurn

    history = History()
    history._turns.append(
        HistoryTurn(
            user_text="你好，我想预约一下医生",
            user_lang="zh",
            assistant_text="好的，请问是您本人看诊吗？",
            reply_lang="zh",
        )
    )

    messages = build_messages(
        state={
            "user_text": "Hello, I would like to book an appointment",
            "reply_lang": "en",
            "patient": None,
            "memories": [],
            "pending": None,
        },
        turn=SimpleNamespace(now=datetime(2026, 12, 9, 14, 30)),
        deps=SimpleNamespace(
            clinic_data={"branches": [], "doctors": [], "services": []}
        ),
        skill_spec=SimpleNamespace(name="booking", sop="Book appointments per SOP."),
        history=history,
    )

    assert [m.role for m in messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "system",
    ]
    assert "REPLY_LANGUAGE: English" in messages[-1].content


class TestFindAvailableSlotsDoctorResolution:
    """find_available_slots must resolve doctor names via the domain resolver:
    exact/alias/fuzzy matches, and ambiguous names surfaced to the caller
    instead of silently picking the first substring match."""

    @staticmethod
    def _make():
        import json
        from pathlib import Path
        from types import SimpleNamespace

        from app.agent.tools import ToolRegistry

        class FakeRepo:
            async def get_booked_slots(self):
                return []

        clinic_data = json.loads(
            (Path(__file__).parent.parent.parent / "data" / "clinic.json").read_text()
        )
        turn = SimpleNamespace(reply_lang="yue", session=SimpleNamespace(offered_slots=set()))
        deps = SimpleNamespace(clinic_data=clinic_data, repo=FakeRepo())
        return ToolRegistry(), turn, deps

    async def test_ambiguous_doctor_returns_candidates(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots({"doctor": "陳醫生"}, turn, deps)
        assert result["slots"] == []
        assert result["error"] == "doctor_ambiguous"
        ids = {c["id"] for c in result["candidates"]}
        assert ids == {"dr_chan_tm", "dr_chen_wei"}

    async def test_unknown_doctor_returns_not_found(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots({"doctor": "Dr Smith"}, turn, deps)
        assert result["slots"] == []
        assert result["error"] == "doctor_not_found"

    async def test_new_doctor_resolves_and_offers_slots(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots({"doctor": "林曉彤"}, turn, deps)
        assert "error" not in result
        assert result["slots"]
        assert all(s["doctor_id"] == "dr_lam_ht" for s in result["slots"])
        assert all(s["branch_id"] == "central" for s in result["slots"])


class TestListDoctors:
    """list_doctors returns full localized profiles from clinic.json so doctor
    recommendations can include what each doctor is good at."""

    @staticmethod
    def _make(reply_lang="yue"):
        from types import SimpleNamespace

        from app.agent.tools import ToolRegistry

        turn = SimpleNamespace(reply_lang=reply_lang)
        return ToolRegistry(), turn, SimpleNamespace()

    async def test_no_filters_returns_all_doctors_with_profiles(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({}, turn, deps)
        assert result["count"] == 7
        d0 = result["doctors"][0]
        assert d0["id"] == "dr_chan_tm"
        assert d0["name"] == "陳大文醫生"
        assert d0["branch"] == "中環分店"
        assert d0["profile"]  # full bio, not a truncated snippet
        assert "慢性病" in d0["profile"]
        assert d0["schedule"]
        assert d0["services"] == ["普通科", "流感疫苗"]

    async def test_filter_by_service(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"service_id": "child"}, turn, deps)
        assert {d["id"] for d in result["doctors"]} == {"dr_wong_ml", "dr_lam_ht"}

    async def test_filter_by_language(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"language": "zh"}, turn, deps)
        assert {d["id"] for d in result["doctors"]} == {"dr_chen_wei", "dr_wong_ml"}

    async def test_filter_by_branch_alias(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"branch": "沙田"}, turn, deps)
        assert {d["id"] for d in result["doctors"]} == {
            "dr_wong_ml",
            "dr_tsang_km",
            "dr_ho_kh",
        }

    async def test_unknown_branch_returns_not_found(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"branch": "尖沙咀"}, turn, deps)
        assert result["doctors"] == []
        assert result["error"] == "branch_not_found"

    async def test_keyword_matches_profile_and_specialty(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"keyword": "慢性病"}, turn, deps)
        assert [d["id"] for d in result["doctors"]] == ["dr_chan_tm"]

    async def test_keyword_matches_doctor_name_alias(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors({"keyword": "陳大文"}, turn, deps)
        assert [d["id"] for d in result["doctors"]] == ["dr_chan_tm"]

    async def test_reply_lang_localization_en(self):
        reg, turn, deps = self._make(reply_lang="en")
        result = await reg._list_doctors({"service_id": "child"}, turn, deps)
        wong = next(d for d in result["doctors"] if d["id"] == "dr_wong_ml")
        assert wong["name"] == "Dr Wong Mei Ling"
        assert wong["branch"] == "Sha Tin branch"
        assert "paediatric" in wong["profile"].lower()
        assert "Mon" in wong["schedule"]

    async def test_combined_filters(self):
        reg, turn, deps = self._make()
        result = await reg._list_doctors(
            {"service_id": "body_check", "branch": "mongkok"}, turn, deps
        )
        assert [d["id"] for d in result["doctors"]] == ["dr_lee_kf"]

    async def test_args_model_rejects_extra_fields(self):
        from app.agent.tools import ListDoctorsArgs

        with pytest.raises(ValidationError):
            ListDoctorsArgs(unknown_field="x")

    async def test_args_model_accepts_all_filters(self):
        from app.agent.tools import ListDoctorsArgs

        args = ListDoctorsArgs(
            branch="central", service_id="gp", language="yue", keyword="慢性"
        )
        assert args.branch == "central"
        assert args.service_id == "gp"


def test_build_system_prompt_with_patient():
    """Test system prompt with patient profile."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    patient = {
        "name_zh": "雷瀟瀟",
        "preferred_call": "瀟瀟",
        "phone": "62345678",
        "spelling_note": "雷電嘅雷，瀟灑嘅瀟",
        "family": [
            {
                "relation": "mother",
                "name_zh": "曾美華",
                "reading_aliases": {"曾": "增"},
            }
        ],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="yue",
        skill_name="booking",
        skill_sop="SOP text",
        patient=patient,
    )

    assert "[P1] self: 雷瀟瀟" in prompt
    assert "spelling: 雷電嘅雷，瀟灑嘅瀟" in prompt
    assert "call: 瀟瀟" in prompt
    assert "phone ends 5678" in prompt
    assert "[P2] mother: 曾美華" in prompt
    assert "曾 read as 增" in prompt


def test_build_system_prompt_with_memories():
    """Test system prompt with soft memories."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    memories = [
        {"text": "prefers afternoon appointments", "created_at": "2026-12-01"},
        {"text": "usually visits Sha Tin branch", "created_at": "2026-11-15"},
    ]

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="en",
        skill_name="booking",
        skill_sop="SOP text",
        memories=memories,
    )

    assert "[M1] prefers afternoon appointments (2026-12-01)" in prompt
    assert "[M2] usually visits Sha Tin branch (2026-11-15)" in prompt


def test_build_system_prompt_no_patient():
    """Test system prompt without patient (not identified)."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="en",
        skill_name="smalltalk",
        skill_sop="Reply briefly.",
    )

    assert "CONFIRMED PROFILE:\n(caller not identified)" in prompt
    assert "MEMORIES (soft, may be outdated):\n(none)" in prompt


def test_build_system_prompt_low_confidence():
    """Test system prompt with low ASR confidence flag."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="en",
        skill_name="booking",
        skill_sop="SOP text",
        asr_low_confidence=True,
    )

    assert "LOW_ASR_CONFIDENCE" in prompt
    assert "transcript may be misrecognized" in prompt


def test_build_system_prompt_pending_action():
    """Test system prompt with pending action."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [],
        "services": [],
    }

    pending = {
        "kind": "book",
        "version": 2,
        "patient_name": "曾美華",
        "doctor_name": "Dr Tsang Ka Ming",
        "start": "2026-12-09 14:30",
        "service_id": "gp",
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="yue",
        skill_name="booking",
        skill_sop="SOP text",
        pending_action=pending,
    )

    assert "PENDING ACTION:\nbook v2:" in prompt
    assert "曾美華" in prompt
    assert "Dr Tsang Ka Ming" in prompt


def test_build_system_prompt_doctors_block():
    """Test doctors block formatting."""
    clinic = {
        "group_name_en": "Demo Medical Group",
        "group_name_zh": "示範醫療集團",
        "branches": [],
        "doctors": [
            {
                "doctor_id": "dr_chan_tm",
                "name_zh": "陳大文醫生",
                "name_en": "Dr Chan Tai Man",
                "branch_name": "中環",
                "specialty": "family medicine",
                "languages": ["yue", "en"],
                "services": ["gp", "flu_vaccine"],
            }
        ],
        "services": [],
    }

    prompt = build_system_prompt(
        clinic=clinic,
        reply_lang="en",
        skill_name="clinic_faq",
        skill_sop="SOP text",
    )

    assert "- dr_chan_tm |" in prompt
    assert "陳大文醫生 / Dr Chan Tai Man" in prompt
    assert "speaks: yue, en" in prompt
    assert "services: gp, flu_vaccine" in prompt


class TestResolveBookingPartyLenient:
    """The production failure (2026-12-07 call): the booking SOP tells the LLM
    not to pass phone for self/family, and to book a not-in-profile family
    member as for_whom="other" with just a name. Both shapes must resolve in a
    voice flow instead of dying on TOOL_ARGS_INVALID."""

    @staticmethod
    def _patient() -> PatientContext:
        return PatientContext(
            patient_id="P0002",
            phone="92345678",
            name_zh="李美儀",
            preferred_call="李太",
            family=[FamilyMember(member_id="F0001", relation="son", name_zh="李子軒")],
        )

    def test_family_explicit_name_defaults_relation(self):
        """family + explicit name + no relation -> generic family contact."""
        name, phone, rel = resolve_booking_party(
            self._patient(),
            for_whom="family",
            relation=None,
            patient_name="李大",
            phone=None,
        )
        assert name == "李大"
        assert phone == "92345678"
        assert rel == "other"

    def test_family_no_relation_no_name_still_raises(self):
        with pytest.raises(DomainError) as exc:
            resolve_booking_party(
                self._patient(),
                for_whom="family",
                relation=None,
                patient_name=None,
                phone=None,
            )
        assert exc.value.code == ErrorCode.TOOL_ARGS_INVALID

    def test_other_backfills_caller_phone(self):
        """The caller is the contact for third-party bookings."""
        name, phone, rel = resolve_booking_party(
            self._patient(),
            for_whom="other",
            relation=None,
            patient_name="李大",
            phone=None,
        )
        assert (name, phone, rel) == ("李大", "92345678", None)

    def test_other_requires_phone_when_unidentified(self):
        with pytest.raises(DomainError) as exc:
            resolve_booking_party(
                None,
                for_whom="other",
                relation=None,
                patient_name="李大",
                phone=None,
            )
        assert exc.value.code == ErrorCode.TOOL_ARGS_INVALID


class TestFindAvailableSlotsStrict:
    """Silently-degraded slot queries (bad date, at_time without date) must
    surface explicit error observations instead of widening the search."""

    @staticmethod
    def _make(booked=None):
        import json
        from pathlib import Path
        from types import SimpleNamespace

        from app.agent.tools import ToolRegistry

        class FakeRepo:
            async def get_booked_slots(self):
                return booked or []

        clinic_data = json.loads(
            (Path(__file__).parent.parent.parent / "data" / "clinic.json").read_text()
        )
        turn = SimpleNamespace(reply_lang="yue", session=SimpleNamespace(offered_slots=set()))
        deps = SimpleNamespace(clinic_data=clinic_data, repo=FakeRepo())
        return ToolRegistry(), turn, deps

    async def test_at_time_without_date(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots({"at_time": "09:30"}, turn, deps)
        assert result["slots"] == []
        assert result["error"] == "at_time_requires_date"

    async def test_invalid_date(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots({"date": "星期四"}, turn, deps)
        assert result["slots"] == []
        assert result["error"] == "invalid_date"

    async def test_invalid_time(self):
        reg, turn, deps = self._make()
        result = await reg._find_available_slots(
            {"date": "2026-12-10", "at_time": "九点半"}, turn, deps
        )
        assert result["slots"] == []
        assert result["error"] == "invalid_time"

    async def test_seed_format_booked_slot_not_offered(self):
        """Double-booking guard: a booked row stored in seed form
        ("2026-12-10T09:00") must hide the tz-aware generated slot
        ("2026-12-10T09:00:00+08:00") — exact-string matching missed it."""
        reg, turn, deps = self._make(booked=[("dr_lam_ht", "2026-12-10T09:00")])
        result = await reg._find_available_slots(
            {"doctor": "林曉彤", "date": "2026-12-10", "part_of_day": "morning"},
            turn,
            deps,
        )
        assert "error" not in result
        starts = [s["start"] for s in result["slots"]]
        assert starts, "Thursday morning has other free slots"
        assert all(not s.startswith("2026-12-10T09:00") for s in starts)


class TestDispatchToolsTrace:
    """trace.tool_calls records every dispatched call (args phone-redacted) so
    production failures are diagnosable from the traces table alone."""

    @staticmethod
    def _turn():
        from types import SimpleNamespace

        from app.observability.trace import Trace

        async def _emit(*args, **kwargs):
            return None

        return SimpleNamespace(
            trace=Trace(turn_id="t1", session_id="s1", turn_no=1, input_mode="text"),
            emit=_emit,
            speech=None,
        )

    async def test_success_and_domain_error_recorded(self):
        from types import SimpleNamespace

        from app.agent.graph import dispatch_tools
        from app.providers.base import ToolCall

        async def ok_impl(args, turn, deps):
            return {"tool": "ok_tool", "echo": args.get("x")}

        async def fail_impl(args, turn, deps):
            raise DomainError(ErrorCode.TOOL_ARGS_INVALID, "bad args")

        class Registry:
            def get_impl(self, name):
                return {"ok_tool": ok_impl, "fail_tool": fail_impl}.get(name)

        turn = self._turn()
        deps = SimpleNamespace(
            settings=SimpleNamespace(enable_filler=False),
            tool_registry=Registry(),
        )
        calls = [
            ToolCall(id="c1", name="ok_tool", arguments={"x": 1, "phone": "92345678"}),
            ToolCall(id="c2", name="fail_tool", arguments={}),
        ]
        results = await dispatch_tools(calls, ["ok_tool", "fail_tool"], turn, deps)
        assert [r.ok for r in results] == [True, False]

        records = turn.trace.tool_calls
        assert [r["name"] for r in records] == ["ok_tool", "fail_tool"]
        assert records[0]["ok"] is True
        assert records[0]["error_code"] is None
        assert records[0]["args"] == {"x": 1, "phone": "***5678"}
        assert records[1]["ok"] is False
        assert records[1]["error_code"] == ErrorCode.TOOL_ARGS_INVALID
        assert all(isinstance(r["ms"], int) for r in records)
