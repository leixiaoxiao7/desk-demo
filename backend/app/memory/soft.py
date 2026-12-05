"""Soft memory protocol and shared types."""
from typing import Protocol

from pydantic import BaseModel


class MemoryHit(BaseModel):
    """Memory search/list result."""

    id: str
    text: str
    score: float = 0.0
    created_at: str | None = None
    label: str = ""  # Turn-specific label like M1, M2...


class SoftMemory(Protocol):
    """Protocol for soft memory backends (Mem0, local, mock)."""

    name: str

    async def search(self, patient_id: str, query: str, limit: int = 5) -> list[MemoryHit]:
        """Search patient's memories by query."""
        ...

    async def add_turn(self, patient_id: str, user_text: str, assistant_text: str) -> list[MemoryHit]:
        """Add a conversation turn, extracting relevant facts."""
        ...

    async def list(self, patient_id: str) -> list[MemoryHit]:
        """List all memories for a patient."""
        ...

    async def delete(self, patient_id: str, memory_id: str) -> None:
        """Delete a specific memory.

        Raises:
            DomainError with MEMORY_NOT_FOUND if memory doesn't belong to patient.
        """
        ...


def memory_write_allowed(patient_consented: bool, skill: str | None, is_terminal_decline: bool) -> bool:
    """Check if memory writing is allowed for this turn.

    Args:
        patient_consented: Whether patient has consent_memory=True
        skill: The skill name for this turn (or None)
        is_terminal_decline: Whether turn ended with decline_* template

    Returns:
        True if memory should be written
    """
    if not patient_consented:
        return False

    # Don't write memory for profile and memory_qa skills
    if skill in ("memory_qa", "profile"):
        return False

    # Don't write memory for declined turns
    if is_terminal_decline:
        return False

    return True


def get_soft_memory(settings) -> SoftMemory:
    """Get soft memory backend based on settings.

    Args:
        settings: Settings with memory_backend

    Returns:
        SoftMemory implementation
    """
    backend = settings.memory_backend

    if backend == "mem0":
        from app.memory.mem0_adapter import Mem0Adapter
        return Mem0Adapter(settings)
    elif backend == "local":
        from app.memory.local_adapter import LocalMemoryAdapter
        return LocalMemoryAdapter()
    else:
        # Default to mock
        from app.memory.mock_memory import MockSoftMemory
        return MockSoftMemory()

