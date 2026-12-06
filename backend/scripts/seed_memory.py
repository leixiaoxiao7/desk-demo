"""Seed soft memories from JSON file."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

# Add backend to path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.config import Settings
from app.domain.repo import Repository
from app.memory.mock_memory import MockSoftMemory
from app.providers.factory import ProviderFactory


async def seed_soft_memories(
    data_path: Path, backend: str = "local", db_path: Path | None = None
) -> None:
    """Seed soft memories into the specified backend."""
    with open(data_path) as f:
        seed_data = json.load(f)

    if backend == "mock":
        memory = MockSoftMemory()
        for patient_id, memories in seed_data.items():
            for text in memories:
                await memory.add_turn(patient_id, text, "")
                print(f"  Added for {patient_id}: {text}")
        print(
            f"✓ Seeded {sum(len(v) for v in seed_data.values())} memories "
            f"for {len(seed_data)} patients (mock)"
        )
        return

    if backend == "local":
        if db_path is None:
            db_path = backend_dir / "data" / "voicedesk.db"
        repo = Repository(db_path)
        await repo.initialize()

        settings = Settings()
        factory = ProviderFactory(settings)
        embedder = factory.create_embedder()
        from app.memory.local_adapter import LocalMemoryAdapter

        memory = LocalMemoryAdapter(repo, embedder, llm=None)

        total = 0
        for patient_id, memories in seed_data.items():
            for text in memories:
                await memory.add_turn(patient_id, text, "")
                print(f"  Added for {patient_id}: {text}")
                total += 1

        print(f"✓ Seeded {total} memories for {len(seed_data)} patients into {db_path}")
        await repo.close()
        return

    print(f"Unknown backend: {backend}")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Seed soft memories")
    parser.add_argument(
        "--backend",
        type=str,
        default="local",
        choices=["mock", "local"],
        help="Memory backend (mock or local)",
    )
    parser.add_argument(
        "--data",
        type=str,
        default="data/seed_soft_memories.json",
        help="Path to seed data JSON",
    )
    parser.add_argument(
        "--db",
        type=str,
        default="data/voicedesk.db",
        help="SQLite path for local backend",
    )
    args = parser.parse_args()

    data_path = backend_dir / args.data
    if not data_path.exists():
        print(f"Error: {data_path} not found")
        sys.exit(1)

    db_path = backend_dir / args.db
    asyncio.run(seed_soft_memories(data_path, args.backend, db_path))


if __name__ == "__main__":
    main()