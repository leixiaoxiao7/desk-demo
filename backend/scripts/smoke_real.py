"""Smoke test for real providers.

Usage:
    python -m scripts.smoke_real --only asr|tts|llm|embed|memory|all
    python -m scripts.smoke_real --wav path/to/audio.wav

Runs minimal real calls against Azure Speech, DeepSeek, Ollama, and local memory.
Requires PROVIDER_MODE=real and credentials in .env.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
import time
import wave
from pathlib import Path

from app.config import Settings
from app.providers.base import AsrLangSpec, Message
from app.providers.factory import ProviderFactory
from app.protocol.errors import ProviderError


def generate_test_wav() -> bytes:
    """Generate a 1-second 16kHz mono WAV with a simple tone."""
    sample_rate = 16000
    duration_s = 1.0
    n_samples = int(sample_rate * duration_s)

    # Simple sine wave at 440 Hz (A4)
    import struct
    frequency = 440.0
    amplitude = 32767 // 4  # Quarter volume

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        wav_path = f.name

    with wave.open(wav_path, 'wb') as wav:
        wav.setnchannels(1)  # Mono
        wav.setsampwidth(2)  # 16-bit
        wav.setframerate(sample_rate)

        samples = []
        for i in range(n_samples):
            t = i / sample_rate
            value = int(amplitude * (2 * (i % (sample_rate // frequency)) / (sample_rate // frequency) - 1))
            samples.append(struct.pack('<h', value))

        wav.writeframes(b''.join(samples))

    with open(wav_path, 'rb') as f:
        wav_bytes = f.read()

    Path(wav_path).unlink()
    return wav_bytes


async def test_asr(factory: ProviderFactory, wav_bytes: bytes) -> tuple[int, str]:
    """Test ASR provider. Returns (latency_ms, result_snippet)."""
    print("\n[ASR] Creating provider...")
    asr = factory.create_asr()
    print(f"[ASR] Provider: {asr.name}")
    print(f"[ASR] Supports auto language: {asr.supports_auto_lang}")
    print(f"[ASR] Supports hints: {asr.supports_hints}")

    spec = AsrLangSpec(mode="fixed", lang="yue")
    hints = ["示範醫療", "預約"]

    print(f"[ASR] Transcribing {len(wav_bytes)} bytes (lang=yue)...")
    start = time.perf_counter()
    result = await asr.transcribe(wav_bytes, spec, hints)
    elapsed_ms = int((time.perf_counter() - start) * 1000)

    print(f"[ASR] ✓ provider_ms={result.provider_ms}, total_ms={elapsed_ms}")
    print(f"[ASR] text: '{result.text}' (confidence={result.confidence})")

    return result.provider_ms, result.text[:50]


async def test_tts(factory: ProviderFactory) -> tuple[int, int, str]:
    """Test TTS provider. Returns (first_byte_ms, total_ms, temp_path)."""
    print("\n[TTS] Creating provider...")
    tts = factory.create_tts()
    print(f"[TTS] Provider: {tts.name}, mime: {tts.audio_mime}")

    text = "你好，我係示範醫療集團嘅語音助手。"
    lang = "yue"

    print(f"[TTS] Synthesizing: '{text}' (lang={lang})...")
    start = time.perf_counter()
    audio_bytes = await tts.synthesize(text, lang, "")
    total_ms = int((time.perf_counter() - start) * 1000)

    # Save to temp file
    temp_path = tempfile.mktemp(suffix=".mp3")
    with open(temp_path, 'wb') as f:
        f.write(audio_bytes)

    print(f"[TTS] ✓ total_ms={total_ms}, bytes={len(audio_bytes)}")
    print(f"[TTS] Audio saved to: {temp_path}")

    # Estimate first_byte (not measured in current API, use total as proxy)
    return total_ms, total_ms, temp_path


async def test_llm(factory: ProviderFactory) -> tuple[int, str]:
    """Test LLM provider. Returns (first_event_ms, response_snippet)."""
    print("\n[LLM] Creating provider...")
    llm = factory.create_llm(for_demo=False)
    print(f"[LLM] Provider: {llm.name}")

    messages = [
        Message(role="system", content="你是一個醫療診所的語音助手。"),
        Message(role="user", content="請用粵語講「你好」。"),
    ]

    print(f"[LLM] Streaming with {len(messages)} messages...")
    start = time.perf_counter()
    first_event_ms = None
    text_parts = []

    async for event in llm.stream(messages, [], temperature=0.2, max_tokens=50):
        if first_event_ms is None:
            first_event_ms = int((time.perf_counter() - start) * 1000)

        from app.providers.base import TextDelta
        if isinstance(event, TextDelta):
            text_parts.append(event.text)

    total_ms = int((time.perf_counter() - start) * 1000)
    response = "".join(text_parts)

    print(f"[LLM] ✓ first_event_ms={first_event_ms}, total_ms={total_ms}")
    print(f"[LLM] response: '{response[:100]}'")

    return first_event_ms or total_ms, response[:50]


async def test_embed(factory: ProviderFactory) -> tuple[int, int]:
    """Test embedder. Returns (latency_ms, dim)."""
    print("\n[EMBED] Creating provider...")
    embedder = factory.create_embedder()
    print(f"[EMBED] Provider: {embedder.name}, dim: {embedder.dim}")

    texts = ["預約醫生", "book appointment", "预约医生"]

    print(f"[EMBED] Embedding {len(texts)} texts...")
    start = time.perf_counter()
    embeddings = await embedder.embed(texts)
    elapsed_ms = int((time.perf_counter() - start) * 1000)

    print(f"[EMBED] ✓ latency_ms={elapsed_ms}")
    print(f"[EMBED] shape: {embeddings.shape}, dtype: {embeddings.dtype}")

    return elapsed_ms, embedder.dim


async def test_memory(factory: ProviderFactory, settings: Settings) -> tuple[int, int, int]:
    """Test local memory. Returns (add_ms, search_ms, result_count)."""
    print("\n[MEMORY] Creating local memory adapter...")
    print(f"[MEMORY] Backend: {settings.memory_backend} (Mem0 skipped per G0)")

    # Use temp SQLite for isolation
    import tempfile
    from app.domain.repo import Repository
    from app.memory.local_adapter import LocalMemoryAdapter

    temp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    temp_db_path = Path(temp_db.name)
    temp_db.close()

    print(f"[MEMORY] Using isolated temp DB: {temp_db_path}")

    # Create repo and adapter
    repo = Repository(temp_db_path)
    await repo.initialize()

    embedder = factory.create_embedder()
    llm = factory.create_llm(for_demo=False)
    adapter = LocalMemoryAdapter(repo=repo, embedder=embedder, llm=llm)

    patient_id = "test_patient_smoke"
    user_text = "我想約王醫生，我比較喜歡上午的時間。"
    assistant_text = "好的，我幫您查一下王醫生上午的時間。"

    print(f"[MEMORY] Adding turn for patient_id={patient_id}...")
    start = time.perf_counter()
    added = await adapter.add_turn(patient_id, user_text, assistant_text)
    add_ms = int((time.perf_counter() - start) * 1000)

    print(f"[MEMORY] ✓ add_ms={add_ms}, facts_added={len(added)}")
    for hit in added:
        print(f"[MEMORY]   - '{hit.text}'")

    query = "病人喜歡什麼時間"
    print(f"[MEMORY] Searching: '{query}'...")
    start = time.perf_counter()
    results = await adapter.search(patient_id, query, limit=3)
    search_ms = int((time.perf_counter() - start) * 1000)

    print(f"[MEMORY] ✓ search_ms={search_ms}, results={len(results)}")
    for hit in results[:2]:
        print(f"[MEMORY]   - score={hit.score:.3f} '{hit.text[:50]}'")

    # Cleanup
    await repo.close()
    temp_db_path.unlink()

    return add_ms, search_ms, len(results)


async def run_smoke_tests(targets: set[str], wav_path: str | None) -> int:
    """Run smoke tests for selected providers."""
    settings = Settings()

    if settings.provider_mode != "real":
        print("❌ Error: PROVIDER_MODE must be 'real' for smoke tests")
        print(f"   Current value: {settings.provider_mode}")
        return 1

    print("=" * 70)
    print("SMOKE TEST — Real Providers")
    print("=" * 70)
    print(f"Testing: {', '.join(sorted(targets))}")

    factory = ProviderFactory(settings)
    results: dict[str, tuple] = {}

    # Load or generate WAV
    wav_bytes = None
    if "asr" in targets:
        if wav_path:
            wav_path_obj = Path(wav_path)
            if not wav_path_obj.exists():
                print(f"\n❌ Error: WAV file not found: {wav_path}")
                return 1
            print(f"\n[WAV] Loading from: {wav_path}")
            wav_bytes = wav_path_obj.read_bytes()
        else:
            print(f"\n[WAV] No --wav provided; generating 1s test tone...")
            wav_bytes = generate_test_wav()
            print(f"[WAV] Generated {len(wav_bytes)} bytes")

    # Run tests
    try:
        if "asr" in targets:
            provider_ms, snippet = await test_asr(factory, wav_bytes)
            results["asr"] = ("✓", provider_ms, snippet)

        if "tts" in targets:
            first_byte_ms, total_ms, temp_path = await test_tts(factory)
            results["tts"] = ("✓", first_byte_ms, total_ms, temp_path)

        if "llm" in targets:
            first_event_ms, snippet = await test_llm(factory)
            results["llm"] = ("✓", first_event_ms, snippet)

        if "embed" in targets:
            latency_ms, dim = await test_embed(factory)
            results["embed"] = ("✓", latency_ms, dim)

        if "memory" in targets:
            add_ms, search_ms, result_count = await test_memory(factory, settings)
            results["memory"] = ("✓", add_ms, search_ms, result_count)

    except ProviderError as exc:
        print(f"\n❌ Provider error: {exc.code}")
        print(f"   Message: {exc.message}")
        print(f"   Retryable: {exc.retryable}")
        return 1
    except Exception as exc:
        print(f"\n❌ Unexpected error: {exc}")
        import traceback
        traceback.print_exc()
        return 1

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)

    if "asr" in results:
        status, provider_ms, snippet = results["asr"]
        print(f"[ASR]   {status} provider_ms={provider_ms}")
        print(f"        text='{snippet}'")

    if "tts" in results:
        status, first_ms, total_ms, path = results["tts"]
        print(f"[TTS]   {status} first_byte_ms={first_ms}, total_ms={total_ms}")
        print(f"        saved to: {path}")

    if "llm" in results:
        status, first_ms, snippet = results["llm"]
        print(f"[LLM]   {status} first_event_ms={first_ms}")
        print(f"        response='{snippet}'")

    if "embed" in results:
        status, latency_ms, dim = results["embed"]
        print(f"[EMBED] {status} latency_ms={latency_ms}, dim={dim}")

    if "memory" in results:
        status, add_ms, search_ms, result_count = results["memory"]
        print(f"[MEMORY] {status} add_ms={add_ms}, search_ms={search_ms}, results={result_count}")
        print(f"         backend=local (Mem0 skipped per G0)")

    print("\n✅ All tests passed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test for real providers")
    parser.add_argument(
        "--only",
        type=str,
        default="all",
        choices=["asr", "tts", "llm", "embed", "memory", "all"],
        help="Run specific provider test (default: all)",
    )
    parser.add_argument(
        "--wav",
        type=str,
        default=None,
        help="Path to WAV file for ASR test (16kHz mono). If not provided, generates test tone.",
    )

    args = parser.parse_args()

    if args.only == "all":
        targets = {"asr", "tts", "llm", "embed", "memory"}
    else:
        targets = {args.only}

    return asyncio.run(run_smoke_tests(targets, args.wav))


if __name__ == "__main__":
    sys.exit(main())
