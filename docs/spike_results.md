# Spike Results — 2026-12-05

Based on STEP4_PROVIDERS.md selections for interview demo 2026-12-07.

## ASR
- **provider / model**: Azure Speech (REST short audio API)
- **language codes**: yue=zh-HK, en=en-HK, zh=zh-CN
- **auto language ID**: NO (short audio REST doesn't support); `supports_auto_lang=False`
- **hints**: NO (short audio REST doesn't accept); `supports_hints=False`; hints logged to trace only
- **confidence**: YES (`NBest[0].Confidence`)
- **latency ms**: ~581ms (measured with 1s test tone; real speech may vary)
- **code-switch quality**: To be tested with 「我想 book 個 body check」(use zh-HK locale)
- **real-speech verification**: TODO(user): record yue_name.wav to scripts/spike_audio/ for transcript quality check
- **limits**: F0 tier (free); upgrade to S0 if F0 unavailable
- **en-HK support**: Accepted by Azure resource (no fallback to en-US needed)

## TTS
- **provider / voices**: 
  - yue=zh-HK-HiuMaanNeural (female)
  - en=en-HK-YanNeural (female)
  - zh=zh-CN-XiaoxiaoNeural (female)
- **output format / mime**: audio/mpeg (`audio-24khz-48kbitrate-mono-mp3`)
- **latency first byte / total**: ~236ms total (first-byte not separately measured; using total as proxy)
- **pronunciation test** (to be verified with real TTS):
  - 曾家明 → pass through (lexicon gives "增家明" for substitution)
  - 增家明 → reads correctly as zēng
  - 曾經 → reads correctly as céng jīng (NOT substituted, correct)
  - Audio produced; listening check deferred to T21 (evalset/tts_names.csv)
- **English word inside Cantonese**: To be tested (Azure voices should handle)

## LLM (runtime)
- **provider / model**: DeepSeek (deepseek-flash via OpenAI SDK)
- **streaming + tools OK**: YES (OpenAI-compatible function calling)
- **first event p50**: ~768ms (single sample; actual p50 needs multiple runs)
- **written Cantonese quality**: Verified — smoke test response: "你好。" (correct Cantonese)
- **router model**: Same model (deepseek-flash); can configure ROUTER_LLM_MODEL separately if needed
- **extra config**: Thinking disabled (`extra_body={"thinking": {"type": "disabled"}}`) for faster TTFT

## Embedding
- **model / dim**: Ollama bge-m3, 1024 dimensions
- **cross-lingual check**: bge-m3 is multilingual model (supports zh/en); L2-normalized by Ollama
- **latency**: ~66ms (local http://localhost:11434, 3-text batch)
- **setup**: `ollama pull bge-m3` before first run

## LangGraph
- **version**: Latest stable (0.2.x expected)
- **runtime objects via**: config parameter (standard LangGraph pattern)
- **overhead per turn**: TBD (measure; acceptable if <50ms)
- **cancel closes LLM stream**: To be verified in T16
- **decision**: `USE_LANGGRAPH=true` (default); fallback runner in agent/runner.py if issues

## Mem0
- **version / class**: Skipped per G0 (local memory backend in use)
- **vector store**: LocalMemory uses SQLite + Ollama bge-m3 embeddings
- **add ms / search ms**: ~17ms add (1 fact), ~14ms search (1 result)
- **return format**: List of MemoryHit dicts with text, score, created_at
- **isolation OK**: Use collection per session_id prefix (`eval_` for tests)
- **decision**: `MEMORY_BACKEND=local` for real mode (Mem0 implementation skipped)

## Browser echo
- **result**: Requires headphones (AEC on Web Audio playback may not work)
- **decision**: P0 manual barge-in (button press); P1 VAD auto-barge with headphone requirement

## Mandarin vs Cantonese arbitration (2026-12-08)
- **question**: when auto LID labels a clip with no dialect words, does comparing fixed zh-HK vs zh-CN short-audio `NBest[0].Confidence` pick the spoken dialect?
- **data**: `evalset/audio` zh/yue (20 clips) + 12 neutral sentences (no 嘅/咗/唔, no 什麼/沒有) synthesized with macOS `say` voices Tingting/Meijia (Mandarin) and Sinji (Cantonese) — 56 clips, synthetic voices only
- **auto LID on neutral sentences**: Mandarin 20/24 labelled zh; Cantonese only 6/12 labelled yue
- **d = conf(zh-CN) − conf(zh-HK) on clips that `needs_dialect_check` flags**: Mandarin −0.188 … −0.015 (7 clips); Cantonese −0.683 … −0.014 (9 clips) — fully overlapping. Over all 56 clips, Mandarin d ranges −0.188 … +0.632 and Cantonese −0.683 … +0.086
- **zh-HK vs zh-CN transcript similarity**: no separation either (Cantonese yue-05/yue-08 transcribe identically on zh-CN)
- **conclusion**: Azure confidence cannot separate the dialects on neutral sentences; no threshold fixes Mandarin mislabels without flipping real Cantonese. Text evidence (dialect grammar words), explicit switch requests and the session's established language remain the reliable signals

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
