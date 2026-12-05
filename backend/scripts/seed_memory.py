"""Seed soft memories from JSON file."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

# Add backend to path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.domain.repo import Repository
from app.memory.mock_memory import MockSoftMemory


async def seed_soft_memories(data_path: Path, backend: str = "mock") -> None:
    """Seed soft memories into the specified backend.

    Args:
        data_path: Path to seed_soft_memories.json
        backend: Memory backend to use ('mock' or 'local')
    """
    # Load seed data
    with open(data_path) as f:
        seed_data = json.load(f)

    if backend == "mock":
        # Mock backend: in-memory, ephemeral
        memory = MockSoftMemory()

        for patient_id, memories in seed_data.items():
            for text in memories:
                # Add as if from a turn (user text only, no assistant)
                await memory.add_turn(patient_id, text, "")
                print(f"  Added for {patient_id}: {text}")

        print(f"✓ Seeded {sum(len(v) for v in seed_data.values())} memories for {len(seed_data)} patients (mock)")

    elif backend == "local":
        # Local backend: requires DB and embedder
        # Note: This needs embedder setup which is typically in providers
        # For now, just document the approach
        print("Local backend seeding requires embedder and LLM configuration.")
        print("Run after providers are configured in T13/T20.")
        return

    else:
        print(f"Unknown backend: {backend}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Seed soft memories")
    parser.add_argument(
        "--backend",
        type=str,
        default="mock",
        choices=["mock", "local"],
        help="Memory backend (mock or local)",
    )
    parser.add_argument(
        "--data",
        type=str,
        default="data/seed_soft_memories.json",
        help="Path to seed data JSON",
    )
    args = parser.parse_args()

    data_path = backend_dir / args.data
    if not data_path.exists():
        print(f"Error: {data_path} not found")
        sys.exit(1)

    asyncio.run(seed_soft_memories(data_path, args.backend))


if __name__ == "__main__":
    main()
