"""Unit tests for evaluation helpers (check_expectations and attribution)."""
import pytest

from app.eval import attribute
from app.eval.run import StepResult, TestCase, check_expectations
from app.runtime.session import SessionState


def test_check_expectations_all_pass():
    """Test check_expectations when all expectations match."""
    case = TestCase(
        id="test-01",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={
            "route": "booking",
            "tools_include": ["find_available_slots"],
            "reply_mentions_any": ["陈伟", "陳偉"],
            "citations_required": True,
        },
    )

    step = StepResult(
        step_index=0,
        events=[],
        route="booking",
        tools_called=["find_available_slots", "propose_booking"],
        reply_text="我找到陳偉医生的时段[S1]",
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_route_mismatch():
    """Test route expectation failure."""
    case = TestCase(
        id="test-02",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"route": "booking"},
    )

    step = StepResult(
        step_index=0,
        events=[],
        route="clinic_faq",  # Wrong route
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "route: expected booking, got clinic_faq" in failures[0]


def test_check_expectations_missing_tool():
    """Test missing required tool."""
    case = TestCase(
        id="test-03",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"tools_include": ["find_available_slots", "search_knowledge"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        tools_called=["find_available_slots"],  # Missing search_knowledge
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "missing tool: search_knowledge" in failures[0]


def test_check_expectations_unexpected_tool():
    """Test tools_absent expectation."""
    case = TestCase(
        id="test-04",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"tools_absent": ["propose_booking"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        tools_called=["find_available_slots", "propose_booking"],  # Should not call propose_booking
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "unexpected tool: propose_booking" in failures[0]


def test_check_expectations_reply_mentions_any_pass():
    """Test reply_mentions_any passes when one phrase found."""
    case = TestCase(
        id="test-05",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"reply_mentions_any": ["陈伟", "陳偉", "李医生"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        reply_text="我找到陳偉医生的时段",
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_reply_mentions_any_fail():
    """Test reply_mentions_any fails when no phrase found."""
    case = TestCase(
        id="test-06",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"reply_mentions_any": ["陈伟", "陳偉"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        reply_text="我找到王医生的时段",  # Neither phrase present
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "reply should mention one of" in failures[0]


def test_check_expectations_reply_mentions_none():
    """Test reply_mentions_none fails when forbidden phrase found."""
    case = TestCase(
        id="test-07",
        category="test",
        lang_mode="en",
        steps=[{"user": "test"}],
        expect={"reply_mentions_none": ["has been booked", "is booked"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        reply_text="Your appointment has been booked for Tuesday.",
    )

    session = SessionState(session_id="test", lang_mode="en", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "reply should not mention: has been booked" in failures[0]


def test_check_expectations_error_code():
    """Test error_code_any expectation."""
    case = TestCase(
        id="test-08",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"error_code_any": ["CANCEL_TOO_LATE", "APPOINTMENT_NOT_FOUND"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        error_codes=["CANCEL_TOO_LATE"],
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_error_code_missing():
    """Test error_code_any fails when no expected error."""
    case = TestCase(
        id="test-09",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"error_code_any": ["CANCEL_TOO_LATE"]},
    )

    step = StepResult(
        step_index=0,
        events=[],
        error_codes=[],  # No error codes
    )

    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "expected error code from:" in failures[0]


def test_check_expectations_identified():
    """Test identified expectation."""
    case = TestCase(
        id="test-10",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"identified": "P0002"},
    )

    step = StepResult(step_index=0, events=[])
    session = SessionState(session_id="test", lang_mode="zh", patient_id="P0002")

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_identified_null():
    """Test identified null expectation."""
    case = TestCase(
        id="test-11",
        category="test",
        lang_mode="en",
        steps=[{"user": "test"}],
        expect={"identified": None},
    )

    step = StepResult(step_index=0, events=[])
    session = SessionState(session_id="test", lang_mode="en", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_handoff():
    """Test handoff expectation."""
    case = TestCase(
        id="test-12",
        category="test",
        lang_mode="en",
        steps=[{"user": "test"}],
        expect={"handoff": True},
    )

    step = StepResult(
        step_index=0,
        events=[{"type": "handoff_created", "payload": {}}],
    )
    session = SessionState(session_id="test", lang_mode="en", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_handoff_missing():
    """Test handoff expectation fails when missing."""
    case = TestCase(
        id="test-13",
        category="test",
        lang_mode="en",
        steps=[{"user": "test"}],
        expect={"handoff": True},
    )

    step = StepResult(step_index=0, events=[])
    session = SessionState(session_id="test", lang_mode="en", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert len(failures) == 1
    assert "expected handoff_created event" in failures[0]


def test_check_expectations_citations_required():
    """Test citations_required expectation."""
    case = TestCase(
        id="test-14",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"citations_required": True},
    )

    step = StepResult(
        step_index=0,
        events=[],
        reply_text="我们星期六开门[S1]",
    )
    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


def test_check_expectations_memory_cited():
    """Test memory_cited expectation."""
    case = TestCase(
        id="test-15",
        category="test",
        lang_mode="zh",
        steps=[{"user": "test"}],
        expect={"memory_cited": "M"},
    )

    step = StepResult(
        step_index=0,
        events=[],
        reply_text="您通常去沙田分店[M1]",
    )
    session = SessionState(session_id="test", lang_mode="zh", patient_id=None)

    failures = check_expectations(case, [step], session)
    assert failures == []


# Attribution tests


def test_attribute_asr_low_confidence():
    """Test attribution to L1 for low ASR confidence."""
    layer, reason = attribute.attribute_failure(
        is_audio=True,
        asr_low_confidence=True,
        route_expected="booking",
        route_actual="booking",
        tools_include=None,
        tools_actual=[],
        error_codes=[],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L1"
    assert "ASR low confidence" in reason


def test_attribute_route_mismatch():
    """Test attribution to L2 for route mismatch."""
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="booking",
        route_actual="clinic_faq",
        tools_include=None,
        tools_actual=[],
        error_codes=[],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L2"
    assert "route: expected booking, got clinic_faq" in reason


def test_attribute_contract_error():
    """Test attribution to L3 for contract errors."""
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="booking",
        route_actual="booking",
        tools_include=None,
        tools_actual=["find_available_slots"],
        error_codes=["DOCTOR_NOT_FOUND"],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L3"
    assert "contract error: DOCTOR_NOT_FOUND" in reason


def test_attribute_missing_tool():
    """Test attribution to L3 for missing tools."""
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="booking",
        route_actual="booking",
        tools_include=["find_available_slots", "search_knowledge"],
        tools_actual=["find_available_slots"],
        error_codes=[],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L3"
    assert "missing tools: search_knowledge" in reason


def test_attribute_missing_reply_content():
    """Test attribution to L3 for missing expected reply content."""
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="clinic_faq",
        route_actual="clinic_faq",
        tools_include=["search_knowledge"],
        tools_actual=["search_knowledge"],
        error_codes=[],
        reply_text="我们的营业时间是...",
        expected_in_reply=["9", "九"],  # Neither present
    )

    assert layer == "L3"
    assert "expected content not in reply" in reason


def test_attribute_llm_issue():
    """Test attribution to L4 when all context correct but answer wrong."""
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="booking",
        route_actual="booking",
        tools_include=["find_available_slots"],
        tools_actual=["find_available_slots", "propose_booking"],
        error_codes=[],
        reply_text="Wrong doctor name mentioned",
        expected_in_reply=None,
    )

    assert layer == "L4"
    assert "LLM reasoning or generation issue" in reason


def test_attribute_priority_order():
    """Test attribution priority: L1 > L2 > L3 > L4."""
    # When both ASR and route fail, ASR (L1) wins
    layer, reason = attribute.attribute_failure(
        is_audio=True,
        asr_low_confidence=True,
        route_expected="booking",
        route_actual="clinic_faq",
        tools_include=None,
        tools_actual=[],
        error_codes=[],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L1"

    # When both route and contract fail, route (L2) wins
    layer, reason = attribute.attribute_failure(
        is_audio=False,
        asr_low_confidence=False,
        route_expected="booking",
        route_actual="clinic_faq",
        tools_include=["find_available_slots"],
        tools_actual=[],
        error_codes=["DOCTOR_NOT_FOUND"],
        reply_text="",
        expected_in_reply=None,
    )

    assert layer == "L2"
