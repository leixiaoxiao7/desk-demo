"""Dependency injection for singletons.

Creates provider instances via factory based on settings.
Loads services and data on first access.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.providers import ASRProvider, Embedder, LLMProvider, TTSProvider
from app.providers.factory import ProviderFactory


@dataclass
class Deps:
    """Singleton dependencies container."""

    # Providers
    asr: ASRProvider
    tts: TTSProvider
    llm: LLMProvider
    embedder: Embedder

    # Services
    profile_store: "Any"
    soft_memory: "Any"
    action_service: "Any"
    router: "Any"
    skill_registry: "Any"
    tool_registry: "Any"
    knowledge_index: "Any"
    guard: "Any"
    repo: "Any"
    session_repo: "Any"

    # Data
    clinic_data: dict
    settings: "Any"


# Singleton factory
_factory = ProviderFactory(settings)


class _SyncRouterEmbed:
    """Sync single-text adapter over the async batch embedder.

    Router (T14) calls embed(text) synchronously at construction and per turn.
    """

    def __init__(self, embedder):
        self._embedder = embedder

    def embed(self, text: str):
        return self._embedder.embed_batch_sync([text])[0]

# Singleton instances (created on import in mock mode)
# In real mode, creation will be deferred or will raise ProviderError
_deps: Deps | None = None


def get_deps() -> Deps:
    """Get singleton dependencies.

    Creates singletons on first call.
    """
    global _deps
    if _deps is None:
        # Create providers
        asr = _factory.create_asr()
        tts = _factory.create_tts()
        llm = _factory.create_llm(for_demo=True)
        embedder = _factory.create_embedder()

        # Load clinic data
        clinic_json = Path(__file__).parent.parent / "data" / "clinic.json"
        if clinic_json.exists():
            with open(clinic_json) as f:
                clinic_data = json.load(f)
        else:
            clinic_data = {
                "group_name_en": "Demo Medical Group",
                "group_name_zh": "示範醫療集團",
                "branches": [],
                "doctors": [],
                "services": [],
            }

        # Create services (lazy imports to avoid circular deps)
        from app.memory.profile_store import ProfileStore
        from app.memory.soft import get_soft_memory
        from app.domain.actions import ActionService
        from app.domain.repo import Repository
        from app.domain.session_repo import SessionRepo
        from app.agent.router import Router
        from app.agent.skills import SkillRegistry
        from app.agent.tools import ToolRegistry
        from app.rag.index import KnowledgeIndex
        from app.safety.guard import SafetyGuard

        # Resolve DB path from the *current* settings object at call time
        # (eval harness swaps app.config.settings to point at a temp seed DB)
        import app.config

        db_path = Path(app.config.settings.db_path)
        if not db_path.is_absolute():
            db_path = Path(__file__).parent.parent / db_path
        repo = Repository(db_path)
        profile_store = ProfileStore(repo)

        # Soft memory needs embedder
        if settings.memory_backend == "local":
            from app.memory.local_adapter import LocalMemoryAdapter
            soft_memory = LocalMemoryAdapter(repo, embedder)
        elif settings.memory_backend == "mem0":
            from app.memory.mem0_adapter import Mem0Adapter
            soft_memory = Mem0Adapter(settings)
        else:
            from app.memory.mock_memory import MockSoftMemory
            soft_memory = MockSoftMemory()

        # Create session repo (early, so ActionService can use it)
        session_repo = SessionRepo(repo)

        action_service = ActionService(repo, clinic_data, session_repo)

        # Load skills
        skills_dir = Path(__file__).parent.parent / "skills"
        skill_registry = SkillRegistry.load_from_dir(
            skills_dir, enable_reschedule=settings.enable_reschedule
        ) if skills_dir.exists() else SkillRegistry({})

        # Create router (needs skills dict). Router.route is synchronous and
        # expects a sync single-text embed(text) -> vector, so wrap the async
        # batch embedder with a sync adapter.
        router = Router(skill_registry.all(), _SyncRouterEmbed(embedder), llm)

        # Create tool registry
        tool_registry = ToolRegistry(
            profile_store=profile_store,
            action_service=action_service,
            repo=repo,
            clinic_data=clinic_data,
        )

        # Load RAG index (built by python -m app.rag.ingest into data/index)
        knowledge_index = KnowledgeIndex(embedder)
        try:
            knowledge_index.load()
        except (FileNotFoundError, ValueError) as exc:
            import logging

            logging.getLogger(__name__).warning("RAG index not loaded: %s", exc)
            knowledge_index = None

        # Create guard
        guard = SafetyGuard()

        _deps = Deps(
            asr=asr,
            tts=tts,
            llm=llm,
            embedder=embedder,
            profile_store=profile_store,
            soft_memory=soft_memory,
            action_service=action_service,
            router=router,
            skill_registry=skill_registry,
            tool_registry=tool_registry,
            knowledge_index=knowledge_index,
            guard=guard,
            repo=repo,
            session_repo=session_repo,
            clinic_data=clinic_data,
            settings=settings,
        )
    return _deps
