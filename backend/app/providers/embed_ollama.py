"""Local Ollama embeddings via POST /api/embed.

Vectors are returned in request order, unchanged. Ollama's bge-m3 endpoint
already L2-normalizes; this client does not normalize again. Retrieval owns
cosine similarity.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import json

import httpx
import numpy as np

from app.protocol.errors import ErrorCode, ProviderError


class OllamaEmbedder:
    """Embedder for a local Ollama model (default bge-m3, 1024 dims)."""

    name = "ollama"
    dim = 1024

    def __init__(
        self,
        *,
        host: str,
        model: str,
        client: httpx.AsyncClient | None = None,
        timeout_s: float = 10.0,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self._client = client

    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed a batch. An empty input returns shape (0, dim) and does not call Ollama."""
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        if not self.host or not self.model:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "Ollama embedder is not configured",
                retryable=False,
            )
        if self._client is not None:
            return await self._embed_with(self._client, texts)
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            return await self._embed_with(client, texts)

    def embed_batch_sync(self, texts: list[str]) -> np.ndarray:
        """Sync batch embed for Router.route (called inside the asyncio loop)."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.embed(texts))
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, self.embed(texts)).result()

    async def _embed_with(self, client: httpx.AsyncClient, texts: list[str]) -> np.ndarray:
        try:
            response = await asyncio.wait_for(
                client.post(
                    f"{self.host}/api/embed",
                    json={"model": self.model, "input": list(texts)},
                    timeout=self.timeout_s,
                ),
                timeout=self.timeout_s,
            )
        except TimeoutError as exc:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "Embedding request timed out",
                retryable=True,
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "Embedding request timed out",
                retryable=True,
            ) from exc
        except httpx.ConnectError as exc:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                f"Cannot reach Ollama at {self.host}. Run `ollama serve` and `ollama pull {self.model}`",
                retryable=False,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "Embedding request failed",
                retryable=True,
            ) from exc
        return _parse_embeddings(response, dim=self.dim, expected=len(texts))


def _parse_embeddings(response: httpx.Response, *, dim: int, expected: int) -> np.ndarray:
    if response.status_code == 404:
        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            "Ollama model not found. Run `ollama pull bge-m3`",
            retryable=False,
        )
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:180]
        message = f"Embedding request failed ({response.status_code})"
        if detail:
            message = f"{message}: {detail}"
        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            message,
            retryable=response.status_code >= 500,
        )
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            "Embedding response was not JSON",
            retryable=True,
        ) from exc
    vectors = payload.get("embeddings") if isinstance(payload, dict) else None
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            "Embedding response did not match the input batch",
            retryable=True,
        )
    rows: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != dim or not vector:
            raise ProviderError(
                ErrorCode.EMBED_FAILED,
                "Embedding response had an unexpected dimension",
                retryable=True,
            )
        rows.append(vector)
    array = np.asarray(rows, dtype=np.float32)
    if array.shape != (expected, dim) or not np.isfinite(array).all():
        raise ProviderError(
            ErrorCode.EMBED_FAILED,
            "Embedding response was invalid",
            retryable=True,
        )
    return array
