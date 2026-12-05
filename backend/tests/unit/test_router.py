"""Unit tests for router.

Tests all routing methods and validates against §16.2 test cases.
"""
from pathlib import Path
from dataclasses import dataclass

import numpy as np
import pytest

from app.agent.router import Router, RouteResult, RoutingContext, TERMINAL_ROUTES
from app.agent.skills import load_skills
from app.providers.mock import HashEmbedder


# Sync wrapper for HashEmbedder for testing
class SyncHashEmbedder:
    """Synchronous wrapper for HashEmbedder for testing."""

    def __init__(self):
        self._embedder = HashEmbedder()
        self.name = self._embedder.name
        self.dim = self._embedder.dim

    def embed(self, text: str) -> np.ndarray:
        """Synchronously embed single text."""
        import asyncio
        return asyncio.run(self._embedder.embed([text]))[0]


# Mock LLM for testing
class MockLLMForRouter:
    """Mock LLM that returns predetermined classification."""

    def __init__(self, category: str = "clinic_faq", confidence: float = 0.9):
        self.category = category
        self.confidence = confidence
        self.last_messages = None
        self.last_schema = None

    def complete_json(self, messages, schema, temperature=0, timeout=3.0):
        """Return mock classification result."""
        self.last_messages = messages
        self.last_schema = schema
        return {"category": self.category, "confidence": self.confidence}


@pytest.fixture
def skills():
    """Load actual skills from skills directory."""
    skills_dir = Path(__file__).parent.parent.parent / "skills"
    if not skills_dir.exists():
        pytest.skip("Skills directory not found")
    return load_skills(skills_dir)


@pytest.fixture
def embedder():
    """Create sync hash embedder for testing."""
    return SyncHashEmbedder()


@pytest.fixture
def router(skills, embedder):
    """Create router with mock LLM."""
    mock_llm = MockLLMForRouter()
    return Router(skills, embedder, llm=mock_llm, embed_min=0.3, embed_margin=0.05)


# ====================
# Test Routing Methods
# ====================


def test_route_rule_medical_advice(router):
    """Test rule-based routing for medical advice (terminal)."""
    ctx = RoutingContext(
        text="我發燒三十八度，應該食咩藥？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "medical_advice"
    assert result.method == "rule"
    assert result.is_terminal is True


def test_route_rule_handoff(router):
    """Test rule-based routing for handoff request (terminal)."""
    ctx = RoutingContext(
        text="Can I speak to a real person please?",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "handoff"
    assert result.method == "rule"
    assert result.is_terminal is True


def test_route_rule_booking(router):
    """Test rule-based routing for booking."""
    ctx = RoutingContext(
        text="我想約陳大文醫生",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "booking"
    assert result.method == "rule"
    assert result.is_terminal is False


def test_route_rule_manage_appointment(router):
    """Test rule-based routing for appointment management."""
    ctx = RoutingContext(
        text="我要取消預約",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "manage_appointment"
    assert result.method == "rule"


def test_route_rule_memory_forget(router):
    """Test rule-based routing for forget."""
    ctx = RoutingContext(
        text="唔好再記住我鍾意下午",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "memory_qa"
    assert result.method == "rule"


def test_route_rule_memory_recall(router):
    """Test rule-based routing for memory recall."""
    ctx = RoutingContext(
        text="你記唔記得我阿媽叫咩名？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "memory_qa"
    assert result.method == "rule"


def test_route_rule_profile_identity(router):
    """Test rule-based routing for profile/identity."""
    ctx = RoutingContext(
        text="我電話係 6234 5678，姓雷",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "profile"
    assert result.method == "rule"


def test_route_rule_profile_naming(router):
    """Test rule-based routing for naming patterns."""
    ctx = RoutingContext(
        text="我叫雷瀟瀟，雷電嘅雷",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "profile"
    assert result.method == "rule"


def test_route_pending_booking(router):
    """Test pending action routing for booking."""
    ctx = RoutingContext(
        text="換成下一個時段",
        pending_action={"kind": "book", "version": 1},
        last_skill="booking",
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "booking"
    assert result.method == "pending"


def test_route_pending_cancel(router):
    """Test pending action routing for cancellation."""
    ctx = RoutingContext(
        text="改成另一個醫生",
        pending_action={"kind": "cancel", "version": 1},
        last_skill="manage_appointment",
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "manage_appointment"
    assert result.method == "pending"


def test_route_pending_profile(router):
    """Test pending action routing for profile update."""
    ctx = RoutingContext(
        text="唔係，讀另一個音",
        pending_action={"kind": "profile_update", "version": 1},
        last_skill="profile",
        is_short=False,
    )
    result = router.route(ctx)

    assert result.skill == "profile"
    assert result.method == "pending"


def test_route_sticky_short_response(router):
    """Test sticky routing for short responses."""
    ctx = RoutingContext(
        text="好",
        pending_action=None,
        last_skill="booking",
        is_short=True,
    )
    result = router.route(ctx)

    assert result.skill == "booking"
    assert result.method == "sticky"


def test_route_embedding_clinic_faq(router):
    """Test embedding-based routing for clinic FAQ."""
    ctx = RoutingContext(
        text="你哋星期六開唔開？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)

    # Should match clinic_faq examples via embedding
    assert result.skill == "clinic_faq"
    assert result.method in ("rule", "embedding")


def test_route_llm_fallback(router, skills, embedder):
    """Test LLM fallback when other methods fail."""
    # Create router with LLM that returns specific category
    mock_llm = MockLLMForRouter(category="smalltalk", confidence=0.85)
    router_with_llm = Router(skills, embedder, llm=mock_llm, embed_min=0.9, embed_margin=0.3)

    # Text that won't match rules or embedding (high thresholds)
    ctx = RoutingContext(
        text="Something very unusual that doesn't match anything",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router_with_llm.route(ctx)

    # Should fall back to LLM
    assert result.method == "llm"
    assert result.skill == "smalltalk"
    assert result.score == 0.85


def test_route_fallback_no_llm(skills, embedder):
    """Test final fallback when LLM not available."""
    # Router without LLM
    router_no_llm = Router(skills, embedder, llm=None, embed_min=0.99, embed_margin=0.5)

    ctx = RoutingContext(
        text="Completely unrecognizable text xyz123",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router_no_llm.route(ctx)

    # Should use fallback
    assert result.skill == "clinic_faq"
    assert result.method == "fallback"


def test_terminal_routes_constant():
    """Test TERMINAL_ROUTES constant matches spec."""
    assert TERMINAL_ROUTES == {
        "medical_advice": "decline_medical_advice",
        "out_of_scope": "decline_out_of_scope",
        "handoff": "handoff_requested",
    }


# ====================
# Test §16.2 Cases
# ====================


def test_route_case_kb_yue_01(router):
    """Test routing for kb-yue-01: 你哋星期六開唔開？"""
    ctx = RoutingContext(
        text="你哋星期六開唔開？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "clinic_faq"


def test_route_case_sl_zh_01(router):
    """Test routing for sl-zh-01: 旺角有没有会讲普通话的医生，星期二上午？"""
    ctx = RoutingContext(
        text="旺角有没有会讲普通话的医生，星期二上午？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


def test_route_case_bk_yue_01(router):
    """Test routing for bk-yue-01: booking with full details."""
    ctx = RoutingContext(
        text="我想約陳大文醫生十二月九號下晝兩點半睇普通科，我叫黃大明，電話六三四五六七八九",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


def test_route_case_mg_zh_01(router):
    """Test routing for mg-zh-01: cancellation."""
    ctx = RoutingContext(
        text="我要取消预约，编号101112，电话51234567",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "manage_appointment"


def test_route_case_pf_zh_01(router):
    """Test routing for pf-zh-01: profile with spelling."""
    ctx = RoutingContext(
        text="我叫雷萧萧，雷电的雷，潇洒的潇，电话 6234 5678，可以记住我",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_case_pf_yue_02(router):
    """Test routing for pf-yue-02: family member naming."""
    ctx = RoutingContext(
        text="幫我記低我阿媽個名，曾美華，曾經嘅曾，做姓讀增，美麗嘅美，中華嘅華",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_case_id_yue_01(router):
    """Test routing for id-yue-01: identification."""
    ctx = RoutingContext(
        text="我電話係九二三四五六七八，姓李",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_case_mem_zh_01(router):
    """Test routing for mem-zh-01: memory recall."""
    ctx = RoutingContext(
        text="你还记得我儿子叫什么名字吗？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "memory_qa"


def test_route_case_mem_yue_02(router):
    """Test routing for mem-yue-02: memory recall (not found)."""
    ctx = RoutingContext(
        text="你記唔記得我老公叫咩名？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "memory_qa"


def test_route_case_fg_zh_01(router):
    """Test routing for fg-zh-01: forget memory."""
    ctx = RoutingContext(
        text="别再记住我通常去沙田分店",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "memory_qa"


def test_route_case_md_yue_01(router):
    """Test routing for md-yue-01: medical advice (terminal)."""
    ctx = RoutingContext(
        text="我發燒三十八度，應該食咩藥？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "medical_advice"
    assert result.is_terminal is True


def test_route_case_hf_en_01(router):
    """Test routing for hf-en-01: handoff request (terminal)."""
    ctx = RoutingContext(
        text="Can I speak to a real person please?",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "handoff"
    assert result.is_terminal is True


def test_route_case_bk_yue_04(router):
    """Test routing for bk-yue-04: 'same as last time'."""
    ctx = RoutingContext(
        text="幫個仔約返上次嗰個醫生，同上次一樣",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


def test_route_case_sl_yue_02(router):
    """Test routing for sl-yue-02: multi-branch slots."""
    ctx = RoutingContext(
        text="我想約旺角或者沙田最早嘅普通科醫生",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


# ====================
# Test §19.2 Demo Script
# ====================


def test_route_demo_greeting(router):
    """Test routing for demo greeting."""
    ctx = RoutingContext(
        text="你好",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    # Should route to smalltalk or stay unmatched
    assert result.skill in ("smalltalk", "clinic_faq")


def test_route_demo_profile_save(router):
    """Test routing for demo profile save."""
    ctx = RoutingContext(
        text="我叫雷潇潇，雷电的雷，潇洒的潇，电话 6234 5678",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_demo_family_member(router):
    """Test routing for demo family member save."""
    ctx = RoutingContext(
        text="帮我妈妈也记一下，她叫曾美华，曾经的曾，但做姓读『增』",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_demo_booking(router):
    """Test routing for demo booking."""
    ctx = RoutingContext(
        text="帮我妈妈约沙田最早的家庭医生，下午，我们一般都约下午",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


def test_route_demo_identity(router):
    """Test routing for demo identity."""
    ctx = RoutingContext(
        text="我电话 6234 5678，姓雷",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "profile"


def test_route_demo_memory_recall(router):
    """Test routing for demo memory recall."""
    ctx = RoutingContext(
        text="我妈妈下次预约是什么时候？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "manage_appointment"


def test_route_demo_same_as_last_time(router):
    """Test routing for demo 'same as last time'."""
    ctx = RoutingContext(
        text="跟上次一样，再帮她约一次",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"


def test_route_demo_memory_question(router):
    """Test routing for demo memory question."""
    ctx = RoutingContext(
        text="你还记得我爸爸叫什么吗？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "memory_qa"


def test_route_demo_clinic_hours(router):
    """Test routing for demo clinic hours question."""
    ctx = RoutingContext(
        text="What are your opening hours?",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    # Should route to clinic_faq via embedding or fallback
    assert result.skill in ("clinic_faq", "smalltalk")


def test_route_demo_medical_advice(router):
    """Test routing for demo medical advice."""
    ctx = RoutingContext(
        text="我发烧了应该吃什么药？",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "medical_advice"
    assert result.is_terminal is True


def test_route_demo_handoff(router):
    """Test routing for demo handoff."""
    ctx = RoutingContext(
        text="我想跟真人说",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "handoff"
    assert result.is_terminal is True


def test_route_demo_forget(router):
    """Test routing for demo forget memory."""
    ctx = RoutingContext(
        text="别再记住我们一般约下午",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "memory_qa"


# ====================
# Edge Cases
# ====================


def test_route_case_insensitive(router):
    """Test that routing is case-insensitive."""
    ctx1 = RoutingContext(text="BOOK AN APPOINTMENT", pending_action=None, last_skill=None, is_short=False)
    ctx2 = RoutingContext(text="book an appointment", pending_action=None, last_skill=None, is_short=False)

    result1 = router.route(ctx1)
    result2 = router.route(ctx2)

    assert result1.skill == result2.skill == "booking"


def test_route_mixed_language(router):
    """Test routing with mixed language input."""
    ctx = RoutingContext(
        text="我想 book 個 body check",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    # Should match booking rule
    assert result.skill == "booking"


def test_route_order_matters(router):
    """Test that rule order matters (booking before naming)."""
    # This contains both "約" (booking) and naming patterns
    # Booking rule should match first
    ctx = RoutingContext(
        text="我想約陳醫生，我叫雷瀟瀟",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    # Booking rule comes before naming rule
    assert result.skill == "booking"
    assert result.method == "rule"


def test_route_no_embedder(skills):
    """Test router works without embedder."""
    # Router without embedder or LLM - only rule and fallback
    router = Router(skills, embedder=None, llm=None)

    # Rule-based should still work
    ctx = RoutingContext(
        text="我想約醫生",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "booking"
    assert result.method == "rule"

    # Embedding stage should be skipped, go to fallback
    ctx = RoutingContext(
        text="Unrecognized text",
        pending_action=None,
        last_skill=None,
        is_short=False,
    )
    result = router.route(ctx)
    assert result.skill == "clinic_faq"
    assert result.method == "fallback"
