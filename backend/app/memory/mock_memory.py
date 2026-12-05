"""Mock soft memory for testing."""
import secrets
from datetime import datetime

from app import clock
from app.memory import privacy
from app.memory.soft import MemoryHit
from app.protocol.errors import DomainError, ErrorCode


class MockSoftMemory:
    """Mock soft memory using character overlap scoring."""

    name = "mock"

    # Bilingual topic synonyms: English query words → Chinese memory keywords.
    # Matches get double weight so a relevant English query can retrieve
    # Cantonese/Mandarin memories (the real backends do this via embeddings).
    _SYNONYMS: dict[str, list[str]] = {
        "branch": ["分店"],
        "morning": ["朝早", "上午"],
        "afternoon": ["下晝", "下午"],
        "doctor": ["醫生"],
    }

    def __init__(self):
        # patient_id -> list[MemoryHit]
        self._memories: dict[str, list[MemoryHit]] = {}

    async def search(self, patient_id: str, query: str, limit: int = 5) -> list[MemoryHit]:
        """Search by character overlap score (zero-overlap results are dropped)."""
        memories = self._memories.get(patient_id, [])
        if not memories:
            return []

        # Score by character overlap (+ weighted synonym matches)
        query_chars = set(query)
        query_lower = query.casefold()
        syn_chars: set[str] = set()
        for word, equivalents in self._SYNONYMS.items():
            if word in query_lower:
                for eq in equivalents:
                    syn_chars.update(eq)

        scored = []
        for mem in memories:
            mem_chars = set(mem.text)
            if not mem_chars:
                continue
            overlap = len(query_chars & mem_chars) + 2 * len(syn_chars & mem_chars)
            score = overlap / len(mem_chars)
            if score > 0:
                scored.append((score, mem))

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)

        # Return top results with score
        results = []
        for score, mem in scored[:limit]:
            # Create new hit with updated score
            results.append(
                MemoryHit(
                    id=mem.id,
                    text=mem.text,
                    score=score,
                    created_at=mem.created_at,
                )
            )

        return results

    async def add_turn(self, patient_id: str, user_text: str, assistant_text: str) -> list[MemoryHit]:
        """Add filtered user text as memory.

        Only stores the filtered user text (not assistant text in mock version).
        """
        # Filter user text
        filtered = privacy.filter(user_text)
        if not filtered:
            return []

        # Create memory
        memory_id = f"mock_{secrets.randbelow(1_000_000):06d}"
        hit = MemoryHit(
            id=memory_id,
            text=filtered,
            score=1.0,
            created_at=clock.now().isoformat(),
        )

        # Store
        if patient_id not in self._memories:
            self._memories[patient_id] = []
        self._memories[patient_id].append(hit)

        return [hit]

    async def list(self, patient_id: str) -> list[MemoryHit]:
        """List all memories for patient."""
        return self._memories.get(patient_id, []).copy()

    async def delete(self, patient_id: str, memory_id: str) -> None:
        """Delete a specific memory."""
        memories = self._memories.get(patient_id, [])

        # Find memory
        found = None
        for i, mem in enumerate(memories):
            if mem.id == memory_id:
                found = i
                break

        if found is None:
            raise DomainError(ErrorCode.MEMORY_NOT_FOUND, f"Memory {memory_id} not found for patient {patient_id}")

        # Delete
        memories.pop(found)
