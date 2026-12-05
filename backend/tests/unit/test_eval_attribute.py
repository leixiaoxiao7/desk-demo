"""Unit tests for eval attribution logic (T24)."""
import pytest
from app.eval.attribute import attribute_failure, summarize_attribution


class TestAttributeFailure:
    """Test 4-layer failure attribution."""

    def test_l1_asr_low_confidence(self):
        """L1: ASR low confidence for audio cases."""
        layer, reason = attribute_failure(
            is_audio=True,
            asr_low_confidence=True,
            route_expected="booking",
            route_actual="booking",
            tools_include=None,
            tools_actual=["find_available_slots"],
            error_codes=[],
            reply_text="I can help with that",
            expected_in_reply=None,
        )
        assert layer == "L1"
        assert "low confidence" in reason.lower()

    def test_l1_not_triggered_for_text(self):
        """L1: ASR issues don't apply to text-only cases."""
        layer, reason = attribute_failure(
            is_audio=False,
            asr_low_confidence=True,  # Should be ignored for text
            route_expected="booking",
            route_actual="clinic_faq",
            tools_include=None,
            tools_actual=[],
            error_codes=[],
            reply_text="",
            expected_in_reply=None,
        )
        # Should fall through to L2 (routing)
        assert layer == "L2"

    def test_l2_routing_mismatch(self):
        """L2: Wrong skill selected."""
        layer, reason = attribute_failure(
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
        assert "route" in reason.lower()
        assert "booking" in reason
        assert "clinic_faq" in reason

    def test_l3_contract_error(self):
        """L3: Contract error code."""
        layer, reason = attribute_failure(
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
        assert "contract error" in reason.lower()
        assert "DOCTOR_NOT_FOUND" in reason

    def test_l3_missing_tool(self):
        """L3: Required tool not called."""
        layer, reason = attribute_failure(
            is_audio=False,
            asr_low_confidence=False,
            route_expected="booking",
            route_actual="booking",
            tools_include=["find_available_slots", "propose_booking"],
            tools_actual=["find_available_slots"],  # Missing propose_booking
            error_codes=[],
            reply_text="",
            expected_in_reply=None,
        )
        assert layer == "L3"
        assert "missing tools" in reason.lower()
        assert "propose_booking" in reason

    def test_l3_retrieval_failure(self):
        """L3: Expected content not in reply (retrieval failure)."""
        layer, reason = attribute_failure(
            is_audio=False,
            asr_low_confidence=False,
            route_expected="clinic_faq",
            route_actual="clinic_faq",
            tools_include=None,
            tools_actual=["search_knowledge"],
            error_codes=[],
            reply_text="I don't have that information",
            expected_in_reply=["9:00", "Central"],
        )
        assert layer == "L3"
        assert "expected content not in reply" in reason.lower()

    def test_l4_llm_reasoning(self):
        """L4: Everything correct but answer wrong (LLM reasoning issue)."""
        layer, reason = attribute_failure(
            is_audio=False,
            asr_low_confidence=False,
            route_expected="clinic_faq",
            route_actual="clinic_faq",
            tools_include=None,
            tools_actual=["search_knowledge"],
            error_codes=[],
            reply_text="The clinic opens at 10:00",  # Wrong time
            expected_in_reply=None,  # No specific content check
        )
        assert layer == "L4"
        assert "LLM" in reason

    def test_priority_order(self):
        """Test that attribution follows priority: L1 > L2 > L3 > L4."""
        # If multiple issues, should return highest priority
        layer, reason = attribute_failure(
            is_audio=True,
            asr_low_confidence=True,  # L1
            route_expected="booking",
            route_actual="clinic_faq",  # L2
            tools_include=["find_available_slots"],
            tools_actual=[],  # L3
            error_codes=[],
            reply_text="",
            expected_in_reply=None,
        )
        # Should return L1 (highest priority)
        assert layer == "L1"


class TestSummarizeAttribution:
    """Test attribution summarization."""

    def test_empty_results(self):
        """Empty results return all zeros."""
        counts = summarize_attribution([])
        assert counts == {"L1": 0, "L2": 0, "L3": 0, "L4": 0}

    def test_all_passed(self):
        """All passed cases return all zeros."""
        results = [
            {"passed": True, "attribution": None},
            {"passed": True, "attribution": None},
        ]
        counts = summarize_attribution(results)
        assert counts == {"L1": 0, "L2": 0, "L3": 0, "L4": 0}

    def test_mixed_failures(self):
        """Mixed failure layers counted correctly."""
        results = [
            {"passed": False, "attribution": {"layer": "L1", "reason": "ASR"}},
            {"passed": False, "attribution": {"layer": "L2", "reason": "Route"}},
            {"passed": False, "attribution": {"layer": "L2", "reason": "Route"}},
            {"passed": False, "attribution": {"layer": "L3", "reason": "Tool"}},
            {"passed": True, "attribution": None},
            {"passed": False, "attribution": {"layer": "L4", "reason": "LLM"}},
        ]
        counts = summarize_attribution(results)
        assert counts["L1"] == 1
        assert counts["L2"] == 2
        assert counts["L3"] == 1
        assert counts["L4"] == 1

    def test_missing_attribution(self):
        """Failed cases without attribution are skipped."""
        results = [
            {"passed": False, "attribution": None},  # Skipped
            {"passed": False, "attribution": {"layer": "L2", "reason": "Route"}},
        ]
        counts = summarize_attribution(results)
        assert counts["L1"] == 0
        assert counts["L2"] == 1
        assert counts["L3"] == 0
        assert counts["L4"] == 0
