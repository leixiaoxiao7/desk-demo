# T20 Implementation — Real Provider Smoke Tests

## Changed Files

### 1. backend/scripts/smoke_real.py (NEW)
- CLI smoke test script with `--only asr|tts|llm|embed|all` and `--wav <path>`
- Generates 1-second test tone if no WAV provided for ASR
- Tests each provider with minimal real call
- Saves TTS output to temp MP3 and prints path
- Reports latency and result snippets
- Clear error messages on provider failures

### 2. backend/app/providers/factory.py
**Fixed real mode wiring:**
- All 4 providers now check if provider name is configured (ASR_PROVIDER, TTS_PROVIDER, etc.)
- Clear error messages: "X_PROVIDER not configured. Set X_PROVIDER=Y in .env"
- Changed "not yet implemented" errors to specific "Unknown X provider: Y" or "not configured"
- Verified all branches return real instances (not fallthrough to NotImplementedError)

### 3. backend/app/providers/asr_azure.py
**Added en-HK → en-US fallback:**
- If lang=en, locale=en-HK, and response status=400, retry with en-US
- Checks for error payload before fallback
- Total latency includes both attempts (measured from start)

### 4. backend/app/providers/embed_ollama.py
**Better Ollama error messages:**
- httpx.ConnectError → "Cannot reach Ollama at {host}. Run `ollama serve` and `ollama pull {model}`"
- 404 response → "Ollama model not found. Run `ollama pull bge-m3`"
- Clear distinction between connection vs model-not-found issues

### 5. backend/tests/unit/test_provider_factory.py
- Updated test assertions from "not yet implemented" to "not configured"
- Tests verify new error messages match

## Verification

### Unit Tests (Mock Mode)
```bash
python -m pytest tests/unit/test_provider_factory.py -xvs
# Result: 15 passed
python -m pytest tests/unit/ -q
# Result: 545 passed
```

Mock mode untouched; all existing tests green.

## Real Mode Testing

**Requires:**
1. Set `PROVIDER_MODE=real` in backend/.env
2. Configure real credentials:
   - `ASR_PROVIDER=azure`, `TTS_PROVIDER=azure`
   - `AZURE_SPEECH_KEY=...`, `AZURE_SPEECH_REGION=...`
   - `DEEPSEEK_API_KEY=...`
   - `ollama serve` running with `ollama pull bge-m3`

**Run smoke tests:**
```bash
# All providers
PROVIDER_MODE=real python -m scripts.smoke_real --only all

# Individual providers
PROVIDER_MODE=real python -m scripts.smoke_real --only asr --wav path/to/audio.wav
PROVIDER_MODE=real python -m scripts.smoke_real --only tts
PROVIDER_MODE=real python -m scripts.smoke_real --only llm
PROVIDER_MODE=real python -m scripts.smoke_real --only embed
```

**Expected outputs:**
- ASR: provider_ms, text snippet, confidence
- TTS: first_byte_ms (=total_ms in current API), total_ms, bytes count, temp file path
- LLM: first_event_ms, total_ms, response snippet
- EMBED: latency_ms, shape, dim

## Latency Measurements Needed (for spike_results.md)

After running smoke tests with real keys:

1. **ASR latency ms**: provider_ms from smoke_real output
2. **TTS first byte / total**: Both reported; first_byte not separately measured yet (uses total as proxy)
3. **LLM first event**: first_event_ms from smoke_real output
4. **Embedding latency**: latency_ms from smoke_real output

Fill these into docs/spike_results.md TBD lines:
- Line 11: ASR latency ms
- Line 21: TTS latency first byte / total
- Line 32: LLM first event p50
- Line 40: Embedding latency

## Known Issues Found (To Report, Not Fixed)

If smoke_real reveals bugs in:
- runtime/turn.py
- agent/graph.py
- api/ws.py
- api/http.py
- tests/*

Report them (do not fix per task boundary).

## Remaining (For Human)

1. Run smoke_real with real keys and paste full output
2. Listen to TTS MP3 at the temp path printed
3. Fill measured latencies into spike_results.md
4. Test en-HK rejection if Azure resource rejects it (verify fallback works)
5. Test Ollama bge-m3 missing (verify error message is clear)
