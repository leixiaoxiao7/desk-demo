"""Integration tests for memory isolation per §16.8.

Verifies that soft memories are strictly isolated by patient_id:
- Patient A's memories are never returned in Patient B's search
- Zero cross-patient contamination
"""
from pathlib import Path

import pytest

from app.domain.repo import Repository
from app.memory.local_adapter import LocalMemoryAdapter
from app.memory.mock_memory import MockSoftMemory
from app.providers.mock import HashEmbedder


@pytest.mark.asyncio
async def test_mock_memory_isolation():
    """Test MockSoftMemory isolation between patients."""
    memory = MockSoftMemory()

    # Patient A adds distinctive memories
    await memory.add_turn("P0001", "我通常去沙田分店", "")
    await memory.add_turn("P0001", "我喜欢早上的时间", "")
    await memory.add_turn("P0001", "我常看陈大文医生", "")

    # Patient B adds different memories
    await memory.add_turn("P0002", "我一般去中环", "")
    await memory.add_turn("P0002", "下午比较方便", "")

    # Patient B searches with Patient A's distinctive terms
    results_b_shatin = await memory.search("P0002", "沙田分店", limit=10)
    results_b_morning = await memory.search("P0002", "早上的时间", limit=10)
    results_b_doctor = await memory.search("P0002", "陈大文医生", limit=10)

    # Assertions: Patient B's search results should NEVER contain Patient A's content
    # (may return Patient B's own memories with low scores, but not A's)
    for result in results_b_shatin:
        assert "沙田" not in result.text, f"Patient B search returned Patient A's '沙田' memory: {result.text}"

    for result in results_b_morning:
        assert "早上" not in result.text, f"Patient B search returned Patient A's '早上' memory: {result.text}"

    for result in results_b_doctor:
        assert "陈大文" not in result.text, f"Patient B search returned Patient A's '陈大文' memory: {result.text}"

    # Patient A searches own terms - should find them
    results_a = await memory.search("P0001", "沙田", limit=10)
    assert len(results_a) > 0, "Patient A should find own memories"
    assert any("沙田" in r.text for r in results_a)

    # Patient B searches own terms - should find only own
    results_b_own = await memory.search("P0002", "中环", limit=10)
    assert len(results_b_own) > 0, "Patient B should find own memories"
    assert any("中环" in r.text for r in results_b_own)
    # Verify no cross-contamination
    for result in results_b_own:
        assert "沙田" not in result.text, f"Patient B search contaminated with Patient A content: {result.text}"


@pytest.mark.asyncio
async def test_mock_memory_list_isolation():
    """Test that list() only returns patient's own memories."""
    memory = MockSoftMemory()

    # Patient A memories (avoid medical terms)
    await memory.add_turn("P0001", "我是张先生", "")
    await memory.add_turn("P0001", "我喜欢沙田分店", "")

    # Patient B memories
    await memory.add_turn("P0002", "我是李女士", "")
    await memory.add_turn("P0002", "我喜欢中环分店", "")

    # List Patient A's memories
    list_a = await memory.list("P0001")
    assert len(list_a) == 2
    assert any("张先生" in m.text for m in list_a)
    assert any("沙田" in m.text for m in list_a)
    assert all("李女士" not in m.text for m in list_a)
    assert all("中环" not in m.text for m in list_a)

    # List Patient B's memories
    list_b = await memory.list("P0002")
    assert len(list_b) == 2
    assert any("李女士" in m.text for m in list_b)
    assert any("中环" in m.text for m in list_b)
    assert all("张先生" not in m.text for m in list_b)
    assert all("沙田" not in m.text for m in list_b)

    # List Patient C (no memories)
    list_c = await memory.list("P9999")
    assert len(list_c) == 0


@pytest.mark.asyncio
async def test_mock_memory_delete_isolation():
    """Test that delete only affects the specified patient's memories."""
    memory = MockSoftMemory()

    # Patient A and B add same content
    hits_a = await memory.add_turn("P0001", "shared content", "")
    hits_b = await memory.add_turn("P0002", "shared content", "")

    memory_id_a = hits_a[0].id
    memory_id_b = hits_b[0].id

    # Delete Patient A's memory
    await memory.delete("P0001", memory_id_a)

    # Patient A should have no memories
    list_a = await memory.list("P0001")
    assert len(list_a) == 0

    # Patient B should still have their memory
    list_b = await memory.list("P0002")
    assert len(list_b) == 1
    assert list_b[0].id == memory_id_b


@pytest.mark.asyncio
async def test_local_memory_isolation(tmp_path: Path):
    """Test LocalMemoryAdapter isolation using temporary database."""
    # Create temp database
    db_path = tmp_path / "test_memory.db"
    repo = Repository(db_path)
    await repo.initialize()

    # Create embedder and adapter
    embedder = HashEmbedder()
    adapter = LocalMemoryAdapter(repo, embedder, llm=None)

    # Patient A adds distinctive memories
    await adapter.add_turn("P0001", "我通常去沙田分店看医生", "")
    await adapter.add_turn("P0001", "我喜欢早上九点的时间", "")
    await adapter.add_turn("P0001", "陈大文主任人很好", "")

    # Patient B adds different memories
    await adapter.add_turn("P0002", "我一般去中环分店", "")
    await adapter.add_turn("P0002", "下午两点比较方便", "")

    # Patient B searches with Patient A's distinctive terms
    results_b_shatin = await adapter.search("P0002", "沙田分店", limit=10)
    results_b_morning = await adapter.search("P0002", "早上九点", limit=10)
    results_b_doctor = await adapter.search("P0002", "陈大文主任", limit=10)

    # Zero cross-patient contamination: results should not contain Patient A's content
    for result in results_b_shatin:
        assert "沙田" not in result.text, f"Patient B search returned Patient A's '沙田' memory: {result.text}"

    for result in results_b_morning:
        assert "早上" not in result.text and "九点" not in result.text, f"Patient B search returned Patient A's '早上' memory: {result.text}"

    for result in results_b_doctor:
        assert "陈大文" not in result.text, f"Patient B search returned Patient A's '陈大文' memory: {result.text}"

    # Patient A searches own terms - should find them
    results_a = await adapter.search("P0001", "沙田", limit=10)
    assert len(results_a) > 0, "Patient A should find own memories"
    assert any("沙田" in r.text for r in results_a)

    # Patient B searches own terms - should find only own
    results_b_own = await adapter.search("P0002", "中环", limit=10)
    assert len(results_b_own) > 0, "Patient B should find own memories"
    assert any("中环" in r.text for r in results_b_own)


@pytest.mark.asyncio
async def test_local_memory_list_isolation(tmp_path: Path):
    """Test LocalMemoryAdapter list() isolation."""
    db_path = tmp_path / "test_memory.db"
    repo = Repository(db_path)
    await repo.initialize()

    embedder = HashEmbedder()
    adapter = LocalMemoryAdapter(repo, embedder, llm=None)

    # Patient A memories (avoid medical terms)
    await adapter.add_turn("P0001", "张先生第一次来访", "")
    await adapter.add_turn("P0001", "张先生喜欢沙田分店", "")

    # Patient B memories
    await adapter.add_turn("P0002", "李女士常客", "")

    # List Patient A's memories
    list_a = await adapter.list("P0001")
    assert len(list_a) == 2
    assert any("张先生" in m.text for m in list_a)
    assert all("李女士" not in m.text for m in list_a)

    # List Patient B's memories
    list_b = await adapter.list("P0002")
    assert len(list_b) == 1
    assert "李女士" in list_b[0].text
    assert all("张先生" not in m.text for m in list_b)

    # List Patient C (no memories)
    list_c = await adapter.list("P9999")
    assert len(list_c) == 0


@pytest.mark.asyncio
async def test_local_memory_delete_isolation(tmp_path: Path):
    """Test LocalMemoryAdapter delete isolation."""
    db_path = tmp_path / "test_memory.db"
    repo = Repository(db_path)
    await repo.initialize()

    embedder = HashEmbedder()
    adapter = LocalMemoryAdapter(repo, embedder, llm=None)

    # Patient A and B add content
    hits_a = await adapter.add_turn("P0001", "shared distinctive content", "")
    hits_b = await adapter.add_turn("P0002", "shared distinctive content", "")

    memory_id_a = hits_a[0].id
    memory_id_b = hits_b[0].id

    # Delete Patient A's memory
    await adapter.delete("P0001", memory_id_a)

    # Patient A should have no memories
    list_a = await adapter.list("P0001")
    assert len(list_a) == 0

    # Patient B should still have their memory
    list_b = await adapter.list("P0002")
    assert len(list_b) == 1
    assert list_b[0].id == memory_id_b


@pytest.mark.asyncio
async def test_zero_shared_ids_across_patients():
    """Test that memory IDs never collide across patients."""
    memory = MockSoftMemory()

    # Add many memories for different patients
    ids_p1 = set()
    ids_p2 = set()
    ids_p3 = set()

    for i in range(10):
        hits = await memory.add_turn("P0001", f"memory {i} for patient 1", "")
        ids_p1.update(h.id for h in hits)

        hits = await memory.add_turn("P0002", f"memory {i} for patient 2", "")
        ids_p2.update(h.id for h in hits)

        hits = await memory.add_turn("P0003", f"memory {i} for patient 3", "")
        ids_p3.update(h.id for h in hits)

    # Verify no ID collisions
    assert len(ids_p1 & ids_p2) == 0, "Patient 1 and 2 share memory IDs"
    assert len(ids_p1 & ids_p3) == 0, "Patient 1 and 3 share memory IDs"
    assert len(ids_p2 & ids_p3) == 0, "Patient 2 and 3 share memory IDs"

    # Verify each patient has their expected memories
    list_p1 = await memory.list("P0001")
    list_p2 = await memory.list("P0002")
    list_p3 = await memory.list("P0003")

    assert len(list_p1) == 10
    assert len(list_p2) == 10
    assert len(list_p3) == 10

    # Verify no cross-contamination in IDs
    list_p1_ids = {m.id for m in list_p1}
    list_p2_ids = {m.id for m in list_p2}
    list_p3_ids = {m.id for m in list_p3}

    assert list_p1_ids == ids_p1
    assert list_p2_ids == ids_p2
    assert list_p3_ids == ids_p3
