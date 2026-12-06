"""Tests for RAG (knowledge base) functionality."""
import pytest
import numpy as np
import json
from pathlib import Path
from unittest.mock import AsyncMock

from app.rag.chunker import chunk_markdown, Chunk
from app.rag.index import KnowledgeIndex, cosine_similarity
from app.providers.mock import HashEmbedder


class TestChunker:
    """Tests for markdown chunking."""

    def test_simple_document(self):
        """Test chunking a simple document with sections."""
        content = """# Title

## 中文

這是中文內容。

## English

This is English content.
"""
        chunks = chunk_markdown("test_doc", content)

        assert len(chunks) == 2
        assert chunks[0].doc_id == "test_doc"
        assert chunks[0].title == "中文"
        assert chunks[0].section_lang == "中文"
        assert "中文內容" in chunks[0].text

        assert chunks[1].title == "English"
        assert chunks[1].section_lang == "English"
        assert "English content" in chunks[1].text

    def test_subsections(self):
        """Test chunking with subsections (###)."""
        content = """## Section A

### Subsection A1

Content for A1.

### Subsection A2

Content for A2.

## Section B

Content for B.
"""
        chunks = chunk_markdown("doc", content)

        assert len(chunks) >= 3
        titles = [c.title for c in chunks]
        assert "Subsection A1" in titles
        assert "Subsection A2" in titles
        assert "Section B" in titles

    def test_max_chars_splitting(self):
        """Test that long sections are split by paragraphs."""
        # Create content with multiple paragraphs that exceed 400 chars total
        para1 = "This is paragraph one. " * 10  # ~230 chars
        para2 = "This is paragraph two. " * 10  # ~230 chars
        content = f"""## Section

{para1}

{para2}
"""
        chunks = chunk_markdown("doc", content, max_chars=400)

        # Should be split into multiple chunks since total > 400
        assert len(chunks) >= 2
        for chunk in chunks:
            # Each chunk should have the same title
            assert chunk.title == "Section"

    def test_empty_sections_ignored(self):
        """Test that empty sections are not included."""
        content = """## Section A

## Section B

Content here.
"""
        chunks = chunk_markdown("doc", content)

        # Only Section B should be in chunks
        assert len(chunks) == 1
        assert chunks[0].title == "Section B"

    def test_language_detection(self):
        """Test language detection from section headers."""
        content = """## 中文

中文內容

## English

English content

## 繁體

繁體內容
"""
        chunks = chunk_markdown("doc", content)

        assert len(chunks) == 3
        assert chunks[0].section_lang == "中文"
        assert chunks[1].section_lang == "English"
        assert chunks[2].section_lang == "中文"  # 繁體 also detects as 中文


class TestCosineSimilarity:
    """Tests for cosine similarity."""

    def test_identical_vectors(self):
        """Test similarity of identical vectors."""
        a = np.array([1.0, 2.0, 3.0])
        b = np.array([1.0, 2.0, 3.0])
        sim = cosine_similarity(a, b)
        assert abs(sim - 1.0) < 1e-6

    def test_opposite_vectors(self):
        """Test similarity of opposite vectors."""
        a = np.array([1.0, 0.0])
        b = np.array([-1.0, 0.0])
        sim = cosine_similarity(a, b)
        assert abs(sim - (-1.0)) < 1e-6

    def test_orthogonal_vectors(self):
        """Test similarity of orthogonal vectors."""
        a = np.array([1.0, 0.0])
        b = np.array([0.0, 1.0])
        sim = cosine_similarity(a, b)
        assert abs(sim) < 1e-6

    def test_zero_vector(self):
        """Test that zero vectors return 0 similarity."""
        a = np.array([0.0, 0.0])
        b = np.array([1.0, 2.0])
        sim = cosine_similarity(a, b)
        assert sim == 0.0


class TestKnowledgeIndex:
    """Tests for knowledge index."""

    @pytest.fixture
    def temp_index_dir(self, tmp_path):
        """Create temporary index directory."""
        index_dir = tmp_path / "index"
        index_dir.mkdir()
        return index_dir

    @pytest.fixture
    def mock_embedder(self):
        """Create mock embedder."""
        return HashEmbedder()

    @pytest.fixture
    async def sample_index(self, temp_index_dir, mock_embedder):
        """Create a sample index for testing."""
        # Create sample data
        chunks = [
            {"doc_id": "doc1", "title": "Title 1", "section_lang": "中文", "text": "這是測試文本一"},
            {"doc_id": "doc1", "title": "Title 2", "section_lang": "English", "text": "This is test text two"},
            {"doc_id": "doc2", "title": "Title 3", "section_lang": "中文", "text": "這是測試文本三"},
        ]

        # Embed chunks - embedder expects list of texts
        vectors = []
        for chunk in chunks:
            vec_batch = await mock_embedder.embed([chunk["text"]])
            vec = vec_batch[0]  # Get single vector
            vectors.append(vec)

        # Stack into 2D array (n_chunks, embedding_dim)
        vectors_array = np.vstack(vectors)

        # Save index
        np.save(temp_index_dir / "kb.npy", vectors_array)

        metadata = {
            "embedder_name": mock_embedder.name,
            "embedder_dim": mock_embedder.dim,
            "file_hashes": {"doc1": "hash1", "doc2": "hash2"},
            "chunks": chunks,
            "num_chunks": len(chunks),
        }

        with open(temp_index_dir / "kb_meta.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False)

        return temp_index_dir

    def test_load_index_success(self, sample_index, mock_embedder):
        """Test loading index successfully."""
        index = KnowledgeIndex(mock_embedder, index_dir=sample_index)
        index.load()

        assert index.vectors is not None
        assert index.chunks is not None
        assert len(index.vectors) == 3
        assert len(index.chunks) == 3

    def test_load_index_missing_files(self, temp_index_dir, mock_embedder):
        """Test error when index files don't exist."""
        index = KnowledgeIndex(mock_embedder, index_dir=temp_index_dir)

        with pytest.raises(FileNotFoundError) as exc_info:
            index.load()

        assert "python -m app.rag.ingest" in str(exc_info.value)

    def test_load_index_embedder_mismatch_name(self, temp_index_dir, mock_embedder):
        """Test error when embedder name doesn't match."""
        # Create index with different embedder name
        metadata = {
            "embedder_name": "different_embedder",
            "embedder_dim": mock_embedder.dim,
            "chunks": [],
        }

        with open(temp_index_dir / "kb_meta.json", "w") as f:
            json.dump(metadata, f)

        # Create empty vectors file
        np.save(temp_index_dir / "kb.npy", np.array([]))

        index = KnowledgeIndex(mock_embedder, index_dir=temp_index_dir)

        with pytest.raises(ValueError) as exc_info:
            index.load()

        assert "Embedder mismatch" in str(exc_info.value)
        assert "python -m app.rag.ingest" in str(exc_info.value)

    def test_load_index_dimension_mismatch(self, temp_index_dir, mock_embedder):
        """Test error when embedding dimension doesn't match."""
        metadata = {
            "embedder_name": mock_embedder.name,
            "embedder_dim": 999,  # Wrong dimension
            "chunks": [],
        }

        with open(temp_index_dir / "kb_meta.json", "w") as f:
            json.dump(metadata, f)

        np.save(temp_index_dir / "kb.npy", np.array([]))

        index = KnowledgeIndex(mock_embedder, index_dir=temp_index_dir)

        with pytest.raises(ValueError) as exc_info:
            index.load()

        assert "dimension mismatch" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_search_basic(self, sample_index, mock_embedder):
        """Test basic search functionality."""
        index = KnowledgeIndex(mock_embedder, index_dir=sample_index, top_k=2, score_threshold=0.0)
        index.load()

        results = await index.search("測試")

        # Should return results
        assert len(results) > 0
        assert all(r.score >= 0.0 for r in results)

        # Results should be sorted by score
        for i in range(len(results) - 1):
            assert results[i].score >= results[i+1].score

        # Labels should be S1, S2, ...
        for i, result in enumerate(results, 1):
            assert result.label == f"S{i}"

    @pytest.mark.asyncio
    async def test_search_with_threshold(self, sample_index, mock_embedder):
        """Test search with score threshold."""
        index = KnowledgeIndex(
            mock_embedder,
            index_dir=sample_index,
            top_k=10,
            score_threshold=0.9  # Very high threshold
        )
        index.load()

        results = await index.search("completely different query that won't match")

        # With high threshold, should get few or no results
        assert all(r.score >= 0.9 for r in results)

    @pytest.mark.asyncio
    async def test_search_respects_top_k(self, sample_index, mock_embedder):
        """Test that search respects top_k limit."""
        index = KnowledgeIndex(
            mock_embedder,
            index_dir=sample_index,
            top_k=1,
            score_threshold=0.0
        )
        index.load()

        results = await index.search("test")

        # Should return at most top_k results
        assert len(results) <= 1

    @pytest.mark.asyncio
    async def test_search_guarantees_strong_lexical_match(self, temp_index_dir, mock_embedder):
        """A chunk verbatim containing the query's CJK name is never dropped,
        even at top_k=1 where hash-collision noise could outrank it."""
        chunks = [
            {"doc_id": "d1", "title": "兒童疫苗", "section_lang": "中文", "text": "流感疫苗接種服務 兒童疫苗"},
            {"doc_id": "d2", "title": "黃美玲醫生", "section_lang": "中文", "text": "黃美玲醫生 兒科專科 沙田分店"},
            {"doc_id": "d3", "title": "Flu", "section_lang": "English", "text": "Flu vaccination service"},
        ]
        vectors = np.vstack([(await mock_embedder.embed([c["text"]]))[0] for c in chunks])
        np.save(temp_index_dir / "kb.npy", vectors)
        with open(temp_index_dir / "kb_meta.json", "w") as f:
            json.dump({
                "embedder_name": mock_embedder.name,
                "embedder_dim": mock_embedder.dim,
                "file_hashes": {},
                "chunks": chunks,
                "num_chunks": len(chunks),
            }, f)

        index = KnowledgeIndex(mock_embedder, index_dir=temp_index_dir, top_k=1, score_threshold=0.0)
        index.load()
        results = await index.search("黃美玲醫生嘅經驗")

        assert len(results) == 1
        assert results[0].title == "黃美玲醫生"

    @pytest.mark.asyncio
    async def test_search_without_load_error(self, temp_index_dir, mock_embedder):
        """Test that search fails if index not loaded."""
        index = KnowledgeIndex(mock_embedder, index_dir=temp_index_dir)

        with pytest.raises(RuntimeError) as exc_info:
            await index.search("test")

        assert "not loaded" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_search_result_structure(self, sample_index, mock_embedder):
        """Test that search results have correct structure."""
        index = KnowledgeIndex(mock_embedder, index_dir=sample_index, score_threshold=0.0)
        index.load()

        results = await index.search("test")

        for result in results:
            assert hasattr(result, 'doc_id')
            assert hasattr(result, 'title')
            assert hasattr(result, 'section_lang')
            assert hasattr(result, 'text')
            assert hasattr(result, 'score')
            assert hasattr(result, 'label')
            assert isinstance(result.score, float)
            assert result.label.startswith('S')


class TestIngestIntegration:
    """Integration tests for the ingest process."""

    def test_chunk_validates_non_empty(self):
        """Test that Chunk validates non-empty text."""
        with pytest.raises(ValueError):
            Chunk(doc_id="test", title="Test", section_lang="中文", text="   ")

    def test_chunk_creation(self):
        """Test creating a valid chunk."""
        chunk = Chunk(
            doc_id="test",
            title="Test Title",
            section_lang="English",
            text="Test content"
        )

        assert chunk.doc_id == "test"
        assert chunk.title == "Test Title"
        assert chunk.section_lang == "English"
        assert chunk.text == "Test content"
