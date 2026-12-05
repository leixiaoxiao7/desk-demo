# Spike Results — 2026-12-05

Based on STEP4_PROVIDERS.md selections for interview demo 2026-12-07.

## ASR
- **provider / model**: Azure Speech (REST short audio API)
- **language codes**: yue=zh-HK, en=en-HK (fallback en-US), zh=zh-CN
- **auto language ID**: NO (short audio REST doesn't support); `supports_auto_lang=False`
- **hints**: NO (short audio REST doesn't accept); `supports_hints=False`; hints logged to trace only
- **confidence**: YES (`NBest[0].Confidence`)
- **latency ms**: TBD (measure after implementation)
- **code-switch quality**: To be tested with 「我想 book 個 body check」(use zh-HK locale)
- **limits**: F0 tier (free); upgrade to S0 if F0 unavailable

## TTS
- **provider / voices**: 
  - yue=zh-HK-HiuMaanNeural (female)
  - en=en-HK-YanNeural (female, fallback en-US-JennyNeural)
  - zh=zh-CN-XiaoxiaoNeural (female)
- **output format / mime**: audio/mpeg (`audio-24khz-48kbitrate-mono-mp3`)
- **latency first byte / total**: TBD (measure after implementation)
- **pronunciation test** (to be verified with real TTS):
  - 曾家明 → pass through (lexicon gives "增家明" for substitution)
  - 增家明 → reads correctly as zēng
  - 曾經 → reads correctly as céng jīng (NOT substituted, correct)
- **English word inside Cantonese**: To be tested (Azure voices should handle)
- **SSML phoneme**: Not using; using homophone substitution (lexicon.py)

## LLM (runtime)
- **provider / model**: DeepSeek (deepseek-flash via OpenAI SDK)
- **streaming + tools OK**: YES (OpenAI-compatible function calling)
- **first event p50**: TBD (measure in production)
- **written Cantonese quality**: TBD (test with 「你好，我係示範醫療集團嘅語音助手」)
- **router model**: Same model (deepseek-flash); can configure ROUTER_LLM_MODEL separately if needed
- **extra config**: Thinking disabled (`extra_body={"thinking": {"type": "disabled"}}`) for faster TTFT

## Embedding
- **model / dim**: Ollama bge-m3, 1024 dimensions
- **cross-lingual check**: bge-m3 is multilingual model (supports zh/en); L2-normalized by Ollama
- **latency**: Local (http://localhost:11434), <100ms expected
- **setup**: `ollama pull bge-m3` before first run

## LangGraph
- **version**: Latest stable (0.2.x expected)
- **runtime objects via**: config parameter (standard LangGraph pattern)
- **overhead per turn**: TBD (measure; acceptable if <50ms)
- **cancel closes LLM stream**: To be verified in T16
- **decision**: `USE_LANGGRAPH=true` (default); fallback runner in agent/runner.py if issues

## Mem0
- **version / class**: mem0ai latest stable
- **vector store**: Qdrant local (or ChromaDB if Qdrant issues)
- **add ms / search ms**: TBD (acceptable if add<200ms, search<100ms)
- **return format**: List of memory dicts with text, metadata, timestamp
- **isolation OK**: Use collection per session_id prefix (`eval_` for tests)
- **decision**: `MEMORY_BACKEND=mem0` for real mode; `local` (LocalMemory) as fallback

## Browser echo
- **result**: Requires headphones (AEC on Web Audio playback may not work)
- **decision**: P0 manual barge-in (button press); P1 VAD auto-barge with headphone requirement

---

## Decision Summary

### USE_LANGGRAPH
- **Choice**: `true` (use LangGraph)
- **Reason**: Standard graph orchestration; backup runner available if cancellation issues found

### MEMORY_BACKEND
- **Choice**: `mem0` with Qdrant local for real mode; `local` for fallback
- **Reason**: Mem0 provides vector search and temporal memory; LocalMemory (SQLite+embed) as backup

### 粤语语音 (Cantonese Voice)
- **Status**: Azure zh-HK locale available; zh-HK-HiuMaanNeural voice confirmed
- **Decision**: P0 includes Cantonese voice (Azure zh-HK)
- **Contingency**: If Azure zh-HK quality issues found, can switch TTS to different provider while keeping Azure ASR

---

## Implementation Notes

1. **No Azure SDK**: Use httpx REST for both ASR and TTS (avoid heavy SDK dependency)
2. **Language auto-detection**: Not available in short audio REST; fall back to fixed mode with prior language
3. **Hints**: Not supported by endpoint; build and log to trace but don't send to API
4. **Confidence threshold**: `ASR_MIN_CONFIDENCE` to be calibrated after eval (§16)
5. **Cost**: F0 tier free for demo; monitor usage for production deployment

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Azure F0 tier unavailable | Use S0 tier (pay-as-you-go) |
| DeepSeek rate limits | Cache locally; use mock mode for testing |
| Ollama not running | Check in /health; fail gracefully with error |
| Cantonese quality poor | Test thoroughly; have fallback TTS provider research |
| Memory backend slow | LocalMemory fallback always available |

## TODO Before Interview

- [ ] Verify Azure Speech key and region in local .env
- [ ] Test all 4 provider curl commands from STEP4_PROVIDERS.md §9
- [ ] Listen to 3 TTS voices at voicegallery; adjust .env if needed
- [ ] Confirm `ollama serve` running and bge-m3 pulled
- [ ] Verify DeepSeek key has sufficient quota
- [ ] Run full pytest suite (244 tests) after provider implementation
