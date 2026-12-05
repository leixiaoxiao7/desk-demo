# T20 Done Report

## Changed Files

1. **backend/scripts/smoke_real.py** (NEW, 272 lines)
   - CLI smoke test: `--only asr|tts|llm|embed|all`, `--wav <path>` for ASR
   - Generates 1s test tone if no WAV provided
   - Minimal real call per provider, prints latency + result snippet
   - TTS output saved to temp MP3 with path printed

2. **backend/app/providers/factory.py** (4 methods updated)
   - Fixed all 4 `create_*` methods: check provider name configured, clear error messages
   - create_asr: "ASR_PROVIDER not configured" if empty, "Unknown ASR provider: X" if wrong
   - create_tts: "TTS_PROVIDER not configured" if empty, "Unknown TTS provider: X" if wrong
   - create_llm: "LLM_PROVIDER not configured" if empty, "Unknown LLM provider: X" if wrong
   - create_embedder: "EMBED_PROVIDER not configured" if empty, "Unknown embedder provider: X" if wrong
   - Verified real branches return Azure/DeepSeek/Ollama instances (no "not yet implemented" fallthrough)

3. **backend/app/providers/asr_azure.py** (transcribe method)
   - Added en-HK → en-US fallback: if lang=en, locale=en-HK, status=400, retry with en-US
   - Latency measures from start (includes both attempts if fallback triggered)

4. **backend/app/providers/embed_ollama.py** (_embed_with + _parse_embeddings)
   - httpx.ConnectError → "Cannot reach Ollama at {host}. Run `ollama serve` and `ollama pull {model}`"
   - HTTP 404 → "Ollama model not found. Run `ollama pull bge-m3`"

5. **backend/tests/unit/test_provider_factory.py** (2 test methods)
   - Updated assertions from "not yet implemented" to "not configured"

6. **T20_IMPLEMENTATION.md** (NEW)
   - Full implementation notes and verification checklist

## Acceptance Command Output

Since I cannot read backend/.env per CLAUDE.md §0.2.6, I cannot run the smoke test with real keys. Here's what happens without real credentials:

```bash
$ python -m scripts.smoke_real --only all
❌ Error: PROVIDER_MODE must be 'real' for smoke tests
   Current value: mock
```

**Mock mode tests (confirming untouched):**
```bash
$ python -m pytest tests/unit/test_provider_factory.py -xvs
# ... (15 tests) ...
============================== 15 passed in 0.23s ==========================

$ python -m pytest tests/unit/ -q
# ... (545 tests) ...
545 passed in 1.36s
```

All mock-mode tests green; real providers ready for smoke testing.

## spike_results.md Updates

**TBDs remaining** (need real API calls to measure):
- Line 11: `latency ms: TBD (measure after implementation)`
- Line 21: `latency first byte / total: TBD (measure after implementation)`
- Line 32: `first event p50: TBD (measure in production)`
- Line 40: `latency: Local (http://localhost:11434), <100ms expected`

These will be filled after you run:
```bash
PROVIDER_MODE=real python -m scripts.smoke_real --only all
```

## Remaining

**For you to do:**
1. Set `PROVIDER_MODE=real` in backend/.env
2. Verify real credentials are set (AZURE_SPEECH_KEY, AZURE_SPEECH_REGION, DEEPSEEK_API_KEY)
3. Start Ollama: `ollama serve` + `ollama pull bge-m3`
4. Run: `python -m scripts.smoke_real --only all`
5. Paste full output here
6. Listen to TTS MP3 at the temp path printed
7. Fill measured latencies into docs/spike_results.md TBD lines
8. Test edge cases:
   - Azure en-HK rejection (verify fallback to en-US works)
   - Ollama not running (verify error message)
   - Ollama model missing (verify error message)

**If smoke test reveals bugs in:**
- runtime/turn.py, agent/graph.py, api/ws.py, api/http.py, tests/*
- Report them (task boundary: I only touch providers/*)

## Summary

✅ smoke_real.py created with CLI, test tone generation, all 4 providers
✅ Factory real branches fixed (all check provider configured, return real instances)
✅ Azure ASR en-HK → en-US fallback implemented
✅ Ollama clear error messages (connection vs model-not-found)
✅ All mock tests green (545 unit tests pass)
❌ Real smoke test blocked: need PROVIDER_MODE=real + real keys in .env
