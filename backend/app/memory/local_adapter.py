"""Local soft memory adapter using SQLite and embeddings."""
import json
import numpy as np
import secrets
from typing import Any, Protocol

from app import clock
from app.domain.repo import Repository
from app.memory import privacy
from app.memory.soft import MemoryHit
from app.protocol.errors import DomainError, ErrorCode


class Embedder(Protocol):
    """Embedder interface."""

    dim: int

    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed texts, returning normalized float32 array."""
        ...


class LLMProvider(Protocol):
    """LLM interface for fact extraction."""

    async def complete_json(self, messages: list[dict], schema: dict, *, max_tokens: int = 100) -> dict:
        """Complete with JSON schema."""
        ...


EXTRACT_INSTRUCTION = """Extract only stable, non-medical facts the user explicitly states about themselves or their family that help with clinic booking: preferred doctor, preferred branch, morning or afternoon preference, language preference. Never extract names, symptoms, conditions, medications, allergies, ID numbers, or phone numbers. Return nothing if there is no such fact."""

DEDUP_THRESHOLD = 0.92  # Cosine similarity threshold for deduplication


class LocalMemoryAdapter:
    """Local memory using SQLite and embeddings."""

    name = "local"

    def __init__(self, repo: Repository, embedder: Embedder, llm: LLMProvider | None = None):
        self.repo = repo
        self.embedder = embedder
        self.llm = llm

    async def search(self, patient_id: str, query: str, limit: int = 5) -> list[MemoryHit]:
        """Search by embedding cosine similarity."""
        # Get query embedding
        query_emb = await self.embedder.embed([query])
        query_vec = query_emb[0]  # Shape: (dim,)

        # Get all memories for this patient
        rows = await self.repo.execute(
            "SELECT id, text, embedding, created_at FROM soft_memories WHERE patient_id = ?",
            (patient_id,),
            fetch_all=True,
        )

        if not rows:
            return []

        # Compute similarities
        scored = []
        for row in rows:
            mem_vec = np.frombuffer(row["embedding"], dtype=np.float32)
            # Cosine similarity (vectors are already normalized)
            similarity = float(np.dot(query_vec, mem_vec))
            scored.append((similarity, row))

        # Sort by similarity descending
        scored.sort(key=lambda x: x[0], reverse=True)

        # Return top results
        results = []
        for score, row in scored[:limit]:
            results.append(
                MemoryHit(
                    id=row["id"],
                    text=row["text"],
                    score=score,
                    created_at=row["created_at"],
                )
            )

        return results

    async def add_turn(self, patient_id: str, user_text: str, assistant_text: str) -> list[MemoryHit]:
        """Extract facts from filtered user text and store."""
        # Filter user text
        filtered = privacy.filter(user_text)
        if not filtered:
            return []

        # Extract facts
        if self.llm:
            facts = await self._extract_facts(filtered)
        else:
            # Fallback: treat filtered text as single fact
            facts = [filtered]

        if not facts:
            return []

        # Embed and store facts
        added = []
        for fact in facts[:3]:  # Max 3 facts
            hit = await self._store_fact(patient_id, fact)
            if hit:
                added.append(hit)

        return added

    async def _extract_facts(self, text: str) -> list[str]:
        """Use LLM to extract facts."""
        if not self.llm:
            return [text]

        try:
            messages = [
                {"role": "system", "content": EXTRACT_INSTRUCTION},
                {"role": "user", "content": text},
            ]
            schema = {"type": "object", "properties": {"facts": {"type": "array", "items": {"type": "string"}}}}

            result = await self.llm.complete_json(messages, schema, max_tokens=150)
            return result.get("facts", [])
        except Exception:
            # Fallback to raw text
            return [text]

    async def _store_fact(self, patient_id: str, fact: str) -> MemoryHit | None:
        """Store a fact after deduplication."""
        # Embed fact
        emb = await self.embedder.embed([fact])
        fact_vec = emb[0]

        # Check for duplicates
        existing = await self.repo.execute(
            "SELECT id, text, embedding FROM soft_memories WHERE patient_id = ?",
            (patient_id,),
            fetch_all=True,
        )

        for row in existing:
            existing_vec = np.frombuffer(row["embedding"], dtype=np.float32)
            similarity = float(np.dot(fact_vec, existing_vec))

            if similarity >= DEDUP_THRESHOLD:
                # Replace existing memory
                memory_id = row["id"]
                await self.repo.execute(
                    "UPDATE soft_memories SET text = ?, embedding = ?, created_at = ? WHERE id = ?",
                    (fact, fact_vec.tobytes(), clock.now().isoformat(), memory_id),
                )
                return MemoryHit(
                    id=memory_id,
                    text=fact,
                    score=1.0,
                    created_at=clock.now().isoformat(),
                )

        # Insert new memory
        memory_id = f"local_{secrets.randbelow(1_000_000):06d}"
        created_at = clock.now().isoformat()

        await self.repo.execute(
            "INSERT INTO soft_memories (id, patient_id, text, embedding, created_at) VALUES (?, ?, ?, ?, ?)",
            (memory_id, patient_id, fact, fact_vec.tobytes(), created_at),
        )

        return MemoryHit(
            id=memory_id,
            text=fact,
            score=1.0,
            created_at=created_at,
        )

    async def list(self, patient_id: str) -> list[MemoryHit]:
        """List all memories for patient."""
        rows = await self.repo.execute(
            "SELECT id, text, created_at FROM soft_memories WHERE patient_id = ? ORDER BY created_at DESC",
            (patient_id,),
            fetch_all=True,
        )

        return [
            MemoryHit(
                id=row["id"],
                text=row["text"],
                score=0.0,
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def delete(self, patient_id: str, memory_id: str) -> None:
        """Delete a specific memory."""
        # Verify memory belongs to patient
        row = await self.repo.execute(
            "SELECT id FROM soft_memories WHERE id = ? AND patient_id = ?",
            (memory_id, patient_id),
            fetch_one=True,
        )

        if not row:
            raise DomainError(ErrorCode.MEMORY_NOT_FOUND, f"Memory {memory_id} not found for patient {patient_id}")

        # Delete
        await self.repo.execute("DELETE FROM soft_memories WHERE id = ?", (memory_id,))
