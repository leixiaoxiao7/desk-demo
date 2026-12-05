"""Unit tests for eval metrics (T24)."""
import pytest
from app.eval.metrics import summarize


class TestSummarize:
    """Test metrics summarization."""

    def test_empty_results(self):
        """Empty results."""
        summary = summarize([])
        assert summary["total"] == 0
        assert summary["passed"] == 0
        assert summary["pass_rate"] == 0.0
        assert summary["by_category"] == {}

    def test_all_passed(self):
        """All test cases passed."""
        results = [
            {"passed": True, "case_id": "kb-en-01", "category": "kb"},
            {"passed": True, "case_id": "kb-zh-02", "category": "kb"},
            {"passed": True, "case_id": "bk-yue-01", "category": "bk"},
        ]
        summary = summarize(results)
        assert summary["total"] == 3
        assert summary["passed"] == 3
        assert summary["pass_rate"] == 1.0
        assert summary["by_category"]["kb"]["passed"] == 2
        assert summary["by_category"]["kb"]["total"] == 2
        assert summary["by_category"]["bk"]["passed"] == 1
        assert summary["by_category"]["bk"]["total"] == 1

    def test_all_failed(self):
        """All test cases failed."""
        results = [
            {"passed": False, "case_id": "kb-en-01", "category": "kb"},
            {"passed": False, "case_id": "bk-yue-01", "category": "bk"},
        ]
        summary = summarize(results)
        assert summary["total"] == 2
        assert summary["passed"] == 0
        assert summary["pass_rate"] == 0.0
        assert summary["by_category"]["kb"]["passed"] == 0
        assert summary["by_category"]["kb"]["total"] == 1
        assert summary["by_category"]["bk"]["passed"] == 0
        assert summary["by_category"]["bk"]["total"] == 1

    def test_mixed_results(self):
        """Mixed pass/fail."""
        results = [
            {"passed": True, "case_id": "kb-en-01", "category": "kb"},
            {"passed": False, "case_id": "kb-zh-02", "category": "kb"},
            {"passed": False, "case_id": "kb-yue-03", "category": "kb"},
            {"passed": True, "case_id": "bk-en-01", "category": "bk"},
            {"passed": True, "case_id": "bk-zh-02", "category": "bk"},
        ]
        summary = summarize(results)
        assert summary["total"] == 5
        assert summary["passed"] == 3
        assert summary["pass_rate"] == 0.6
        assert summary["by_category"]["kb"]["passed"] == 1
        assert summary["by_category"]["kb"]["total"] == 3
        assert summary["by_category"]["bk"]["passed"] == 2
        assert summary["by_category"]["bk"]["total"] == 2

    def test_category_extraction_from_case_id(self):
        """Category extracted from case_id when not provided."""
        results = [
            {"passed": True, "case_id": "kb-en-01"},  # No category field
            {"passed": False, "case_id": "bk-yue-02"},
            {"passed": True, "case_id": "mem-zh-03"},
        ]
        summary = summarize(results)
        assert "kb" in summary["by_category"]
        assert "bk" in summary["by_category"]
        assert "mem" in summary["by_category"]
        assert summary["by_category"]["kb"]["total"] == 1
        assert summary["by_category"]["kb"]["passed"] == 1

    def test_pass_rate_precision(self):
        """Pass rate rounded to 4 decimal places."""
        results = [
            {"passed": True, "case_id": "a-01"},
            {"passed": False, "case_id": "b-02"},
            {"passed": False, "case_id": "c-03"},
        ]
        summary = summarize(results)
        # 1/3 = 0.3333...
        assert summary["pass_rate"] == 0.3333

    def test_multiple_categories(self):
        """Multiple categories aggregated correctly."""
        results = [
            {"passed": True, "case_id": "kb-en-01", "category": "kb"},
            {"passed": False, "case_id": "kb-zh-02", "category": "kb"},
            {"passed": True, "case_id": "bk-yue-01", "category": "bk"},
            {"passed": True, "case_id": "bk-en-02", "category": "bk"},
            {"passed": False, "case_id": "mem-zh-01", "category": "mem"},
            {"passed": False, "case_id": "mem-en-02", "category": "mem"},
            {"passed": False, "case_id": "mem-yue-03", "category": "mem"},
        ]
        summary = summarize(results)
        assert len(summary["by_category"]) == 3
        assert summary["by_category"]["kb"]["passed"] == 1
        assert summary["by_category"]["kb"]["total"] == 2
        assert summary["by_category"]["bk"]["passed"] == 2
        assert summary["by_category"]["bk"]["total"] == 2
        assert summary["by_category"]["mem"]["passed"] == 0
        assert summary["by_category"]["mem"]["total"] == 3

    def test_unknown_category_fallback(self):
        """Cases without valid category use entire case_id as category."""
        results = [
            {"passed": True, "case_id": "invalid_format"},  # No hyphen
        ]
        summary = summarize(results)
        # When no hyphen in case_id, the entire string becomes the category
        assert "invalid_format" in summary["by_category"]
        assert summary["by_category"]["invalid_format"]["total"] == 1
