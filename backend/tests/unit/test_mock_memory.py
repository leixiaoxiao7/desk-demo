"""Tests for mock soft memory."""
import pytest

from app.memory.mock_memory import MockSoftMemory
from app.protocol.errors import DomainError, ErrorCode


@pytest.fixture
def memory():
    """Create mock memory."""
    return MockSoftMemory()


@pytest.mark.asyncio
async def test_add_turn_stores_filtered_text(memory):
    """add_turn stores filtered user text."""
    hits = await memory.add_turn("P0001", "我鍾意朝早嘅時段", "好的")

    assert len(hits) == 1
    assert hits[0].text == "我鍾意朝早嘅時段"
    assert hits[0].id.startswith("mock_")


@pytest.mark.asyncio
async def test_add_turn_filters_medical(memory):
    """add_turn filters out medical content."""
    hits = await memory.add_turn("P0001", "我頭痛發燒", "請去看醫生")

    # Should be filtered out completely
    assert len(hits) == 0


@pytest.mark.asyncio
async def test_add_turn_filters_hkid(memory):
    """add_turn filters HKID patterns."""
    hits = await memory.add_turn("P0001", "我係A123456(7)", "好的")

    assert len(hits) == 0


@pytest.mark.asyncio
async def test_search_character_overlap(memory):
    """search scores by character overlap."""
    # Add memories
    await memory.add_turn("P0001", "我鍾意朝早嘅時段", "")
    await memory.add_turn("P0001", "通常去沙田分店", "")
    await memory.add_turn("P0001", "陳醫生好好", "")

    # Search for "朝早"
    results = await memory.search("P0001", "朝早", limit=5)

    # Should find the morning preference
    assert len(results) > 0
    assert any("朝早" in hit.text for hit in results)

    # First result should have highest overlap
    assert results[0].score >= results[-1].score if len(results) > 1 else True


@pytest.mark.asyncio
async def test_search_no_memories(memory):
    """search returns empty for patient with no memories."""
    results = await memory.search("P9999", "任何查詢", limit=5)
    assert results == []


@pytest.mark.asyncio
async def test_search_limit(memory):
    """search respects limit parameter."""
    # Add many memories
    for i in range(10):
        await memory.add_turn("P0001", f"記憶{i}", "")

    results = await memory.search("P0001", "記憶", limit=3)
    assert len(results) <= 3


@pytest.mark.asyncio
async def test_list_all_memories(memory):
    """list returns all memories for patient."""
    await memory.add_turn("P0001", "第一個記憶", "")
    await memory.add_turn("P0001", "第二個記憶", "")
    await memory.add_turn("P0001", "第三個記憶", "")

    results = await memory.list("P0001")
    assert len(results) == 3

    texts = [hit.text for hit in results]
    assert "第一個記憶" in texts
    assert "第二個記憶" in texts
    assert "第三個記憶" in texts


@pytest.mark.asyncio
async def test_list_empty_for_new_patient(memory):
    """list returns empty for patient with no memories."""
    results = await memory.list("P9999")
    assert results == []


@pytest.mark.asyncio
async def test_delete_memory(memory):
    """delete removes specific memory."""
    hits = await memory.add_turn("P0001", "要刪除的記憶", "")
    memory_id = hits[0].id

    # Verify exists
    before = await memory.list("P0001")
    assert len(before) == 1

    # Delete
    await memory.delete("P0001", memory_id)

    # Verify deleted
    after = await memory.list("P0001")
    assert len(after) == 0


@pytest.mark.asyncio
async def test_delete_wrong_patient_fails(memory):
    """delete fails if memory doesn't belong to patient."""
    hits = await memory.add_turn("P0001", "我鍾意朝早", "")
    memory_id = hits[0].id

    # Try to delete from wrong patient
    with pytest.raises(DomainError) as exc:
        await memory.delete("P0002", memory_id)

    assert exc.value.code == ErrorCode.MEMORY_NOT_FOUND


@pytest.mark.asyncio
async def test_delete_nonexistent_memory_fails(memory):
    """delete fails for non-existent memory."""
    with pytest.raises(DomainError) as exc:
        await memory.delete("P0001", "mock_999999")

    assert exc.value.code == ErrorCode.MEMORY_NOT_FOUND


@pytest.mark.asyncio
async def test_patient_isolation(memory):
    """Memories are isolated by patient_id."""
    await memory.add_turn("P0001", "我是第一個人", "")
    await memory.add_turn("P0002", "我是第二個人", "")

    # P0001 should only see their memory
    p1_results = await memory.search("P0001", "人", limit=10)
    assert len(p1_results) == 1
    assert "第一" in p1_results[0].text

    # P0002 should only see their memory
    p2_results = await memory.search("P0002", "人", limit=10)
    assert len(p2_results) == 1
    assert "第二" in p2_results[0].text


@pytest.mark.asyncio
async def test_add_turn_ignores_assistant_text(memory):
    """add_turn only stores user text, not assistant."""
    hits = await memory.add_turn("P0001", "用戶說話", "助手回應這裡")

    # Only user text stored
    assert len(hits) == 1
    assert hits[0].text == "用戶說話"
    assert "助手" not in hits[0].text


@pytest.mark.asyncio
async def test_search_scores_ordered(memory):
    """search returns results ordered by score descending."""
    await memory.add_turn("P0001", "我鍾意朝早", "")
    await memory.add_turn("P0001", "我鍾意", "")
    await memory.add_turn("P0001", "朝早好", "")

    results = await memory.search("P0001", "朝早", limit=10)

    # Scores should be descending
    for i in range(len(results) - 1):
        assert results[i].score >= results[i + 1].score


@pytest.mark.asyncio
async def test_memory_has_created_at(memory):
    """Memories have created_at timestamp."""
    hits = await memory.add_turn("P0001", "測試記憶", "")

    assert hits[0].created_at is not None
    # Should be ISO format
    assert "T" in hits[0].created_at or "-" in hits[0].created_at


@pytest.mark.asyncio
async def test_add_empty_after_filter(memory):
    """If filter removes all content, no memory added."""
    # Only medical terms
    hits = await memory.add_turn("P0001", "發燒咳嗽頭痛", "")

    assert len(hits) == 0

    # Verify nothing stored
    all_mems = await memory.list("P0001")
    assert len(all_mems) == 0
