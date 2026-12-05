"""Ollama embedder tests. No live Ollama calls."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import numpy as np
import pytest

from app.config import Settings
from app.providers.embed_ollama import OllamaEmbedder
from app.providers.factory import ProviderFactory
from app.providers.mock import HashEmbedder
from app.protocol.errors import ErrorCode, ProviderError


def _vec(marker: float) -> list[float]:
    values = [0.0] * 1024
    values[0] = marker
    values[1] = 3.5
    return values


@asynccontextmanager
async def _embedder(handler, **kwargs):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    embedder = OllamaEmbedder(
        host="http://localhost:11434",
        model="bge-m3",
        client=client,
        **kwargs,
    )
    try:
        yield embedder
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_embed_batch_preserves_order_and_does_not_normalize():
    texts = ["我想预约医生", "I want to book a checkup"]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"model": "bge-m3", "embeddings": [_vec(1), _vec(2)]},
        )

    async with _embedder(handler) as embedder:
        result = await embedder.embed(texts)

    assert len(seen) == 1
    assert str(seen[0].url) == "http://localhost:11434/api/embed"
    body = json.loads(seen[0].content.decode())
    assert body == {"model": "bge-m3", "input": texts}
    assert result.dtype == np.float32
    assert result.shape == (2, 1024)
    assert float(result[0, 0]) == 1.0
    assert float(result[1, 0]) == 2.0
    assert float(result[0, 1]) == pytest.approx(3.5)
    assert float(np.linalg.norm(result[0])) != pytest.approx(1.0)


@pytest.mark.asyncio
async def test_empty_input_skips_the_network():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(500)

    async with _embedder(handler) as embedder:
        result = await embedder.embed([])

    assert called is False
    assert result.dtype == np.float32
    assert result.shape == (0, 1024)
    assert result.tolist() == []


@pytest.mark.asyncio
async def test_status_500_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "down"})

    async with _embedder(handler) as embedder:
        with pytest.raises(ProviderError) as exc_info:
            await embedder.embed(["我想预约医生"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is True
    assert "503" in exc_info.value.message


@pytest.mark.asyncio
async def test_status_404_is_not_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    async with _embedder(handler) as embedder:
        with pytest.raises(ProviderError) as exc_info:
            await embedder.embed(["我想预约医生"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is False
    assert "model not found" in exc_info.value.message


@pytest.mark.asyncio
async def test_read_timeout_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with _embedder(handler) as embedder:
        with pytest.raises(ProviderError) as exc_info:
            await embedder.embed(["我想预约医生"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is True
    assert "timed out" in exc_info.value.message


@pytest.mark.asyncio
async def test_deadline_is_retryable():
    class _Hang:
        async def post(self, url: str, *, json: dict, timeout: float):
            await asyncio.sleep(1)
            raise AssertionError("embed deadline did not fire")

    embedder = OllamaEmbedder(
        host="http://localhost:11434",
        model="bge-m3",
        client=_Hang(),  # type: ignore[arg-type]
        timeout_s=0.05,
    )
    with pytest.raises(ProviderError) as exc_info:
        await embedder.embed(["我想预约医生"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_batch_mismatch_does_not_return_partial_vectors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [_vec(1)]})

    async with _embedder(handler) as embedder:
        with pytest.raises(ProviderError) as exc_info:
            await embedder.embed(["我想预约医生", "I want to book a checkup"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_empty_vector_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[]]})

    async with _embedder(handler) as embedder:
        with pytest.raises(ProviderError) as exc_info:
            await embedder.embed(["我唔記得帶身份證"])

    assert exc_info.value.code == ErrorCode.EMBED_FAILED
    assert exc_info.value.retryable is True


def test_mock_mode_does_not_construct_ollama():
    settings = Settings(provider_mode="mock", embed_provider="ollama", embed_model="bge-m3")
    embedder = ProviderFactory(settings).create_embedder()
    assert isinstance(embedder, HashEmbedder)
