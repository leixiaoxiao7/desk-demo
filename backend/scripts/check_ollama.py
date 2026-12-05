"""Embed three short clinic sentences with local Ollama and print cosine similarity.

Not part of pytest. From backend/, with the venv active and Ollama running:

    python -m scripts.check_ollama

Uses OLLAMA_HOST (default http://localhost:11434) and EMBED_MODEL (default bge-m3).
Cosine similarity is computed here; the embedder does not normalize vectors.
"""
from __future__ import annotations

import asyncio
import sys

import numpy as np

from app.config import Settings
from app.providers.embed_ollama import OllamaEmbedder
from app.protocol.errors import ProviderError

TEXTS = [
    "我想预约医生",
    "I want to book a checkup",
    "我唔記得帶身份證",
]


def _cosine(left: np.ndarray, right: np.ndarray) -> float:
    denom = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denom == 0.0:
        return 0.0
    return float(np.dot(left, right) / denom)


async def _run(settings: Settings) -> None:
    embedder = OllamaEmbedder(host=settings.ollama_host, model=settings.embed_model)
    vectors = await embedder.embed(TEXTS)
    print(f"dim={vectors.shape[1] if vectors.ndim == 2 else vectors.shape}")
    for i in range(len(TEXTS)):
        for j in range(i + 1, len(TEXTS)):
            score = _cosine(vectors[i], vectors[j])
            print(f"{TEXTS[i]} <> {TEXTS[j]}: {score:.4f}")


def main() -> None:
    settings = Settings()
    try:
        asyncio.run(_run(settings))
    except ProviderError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
