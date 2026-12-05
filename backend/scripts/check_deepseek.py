"""Send one Cantonese prompt to DeepSeek and print time-to-first-token.

Not part of pytest. From backend/, with the venv active:

    DEEPSEEK_API_KEY=... python -m scripts.check_deepseek

The key is read from the environment (or backend/.env). It is not printed.
"""
from __future__ import annotations

import asyncio
import sys
import time

from app.config import Settings
from app.providers.base import Message, TextDelta
from app.providers.llm_deepseek import DeepSeekLLM
from app.protocol.errors import ProviderError


async def _run(settings: Settings) -> None:
    llm = DeepSeekLLM(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        model=settings.deepseek_model,
    )
    started = time.perf_counter()
    ttft_ms: float | None = None
    parts: list[str] = []
    async for event in llm.stream(
        [Message(role="user", content="你好，用粤语回一句")],
        [],
    ):
        if isinstance(event, TextDelta):
            if ttft_ms is None:
                ttft_ms = (time.perf_counter() - started) * 1000
            parts.append(event.text)
    if ttft_ms is None:
        print("ttft_ms=")
    else:
        print(f"ttft_ms={ttft_ms:.0f}")
    print("".join(parts))


def main() -> None:
    settings = Settings()
    if not settings.deepseek_api_key.strip():
        print("DEEPSEEK_API_KEY is not set", file=sys.stderr)
        raise SystemExit(1)
    try:
        asyncio.run(_run(settings))
    except ProviderError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
