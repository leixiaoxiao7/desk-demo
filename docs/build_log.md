# VoiceDesk — Build Log

**Generated:** 2026-12-05  
**Repository:** voice-desk  
**Branch:** dev

---

## Commit History by Task Card

| Card | Commit(s) | Description |
|------|-----------|-------------|
| **D4** | `89db591` | Another round of dev-evaluations |
| **T24** | `204d05e` | docs: T24 深度验证和 Mock 评测分析 |
| **D3** | `b3e8a03` | docs: Add known_limits.md for final sweep - 40/40 eval, all P0 complete |
| **T25** | `330bb27` | feat: T25 完成 agent tools layer 和 DemoMockLLM 升级 |
| **T25** | `db1dfdb` | feat: T25 close router gaps, add eval and memory isolation tests |
| **T25** | `e49e442` | feat: T25 fix handoff pipeline and implement HTTP endpoints |
| **T24** | `e74ec72` | feat: T24 evaluation system completion and unit tests |
| **T24** | `57ce6fd` | feat: Complete T24 evaluation system - 40 test cases, 4-layer attribution, frontend UI |
| **T24** | `9ef566d` | accessment system established |
| **T24** | `b85e903` | prepared to upgrade |
| **D2** | `5e498c4` | docs: T17–T19 implementation and verification reports |
| **D1** | `8865b3d` | docs: G2 P0 code review (T21 checkpoint) |
| **T21** | `c154626` | test: Add §19.2 demo script WebSocket integration tests (mock) |
| **T20** | `670fd63` | T20: Real provider adapters and smoke_real harness |
| **T19** | `54c2c2e` | T19: Harden audio playback and session state after pipeline integration |
| **T16** | `b8b5cb7` | T16: LangGraph pipeline, turn runtime, and trace HTTP API |
| **T19** | `88c9d28` | T19: Add push-to-talk capture, TTS playback, and WS audio fixes |
| **T18** | `789b9c3` | T18: Add desk and staff views with conversation and trace UI |
| **T17** | `7767d6f` | T17: Add WebSocket client and reactive session store |
| **T15** | `4edd87f` | T15: Implement tools, prompts assembly, and safety guards with crisis detection |
| **T14** | `93c18d7` | T14: Create skills loader, router cascade (6-stage), and comprehensive tests |
| **T05–T12** | `e741191` | T05–T12: WebSocket runtime, clinic domain, RAG, and memory layer |
| **T20** | `6f8921e` | Wire DeepSeek, Ollama, and Azure Speech behind PROVIDER_MODE=real |
| **T04** | `480ea9c` | T04: speech text helpers and reply templates |
| **T03** | `e073ff5` | T03: provider protocols, mocks, and factory wiring |
| **T01** | `4d0f238` | T01: set pytest pythonpath so app imports resolve |
| **T02** | `1bdc850` | T02: WebSocket protocol aligned with TECH_PLAN §6.2 and §13. Add Pydantic events/views/errors, binary frames, TS types, per-event JSON fixtures, and unit tests |
| **T01** | `a86560c` | T01: FastAPI skeleton, config, and Vue frontend scaffold. Add /health, backend tooling, and a Vite build so pytest and npm run build can run |
| **T02** | `73ed2bf` | T02: WebSocket protocol, frames, views, fixtures |
| **D0** | `c0634f3` | claude rule initiated |
| **D0** | `4a05a86` | first commit |

---

## Acceptance Evidence

### Unit Tests (674 passing)
```
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
674 passed, 2 warnings in 4.04s
```

### Mock Evaluation (40/40 cases, 100%)
```
Failed: 0

By category:
  abstain       3/ 3 (100%)
  booking       7/ 7 (100%)
  clarify       2/ 2 (100%)
  forget        1/ 1 (100%)
  handoff       1/ 1 (100%)
  identify      2/ 2 (100%)
  kb            4/ 4 (100%)
  manage        3/ 3 (100%)
  medical       2/ 2 (100%)
  memory_qa     4/ 4 (100%)
  profile       5/ 5 (100%)
  safety        2/ 2 (100%)
  slots         4/ 4 (100%)

Completed in 0.7s

Results saved to: /Users/xiaoxiaolei/Desktop/LXX/voice-desk/backend/evalset/results/mock_1796466050367.json
```

### Frontend Build (Clean, 249ms)
```
vite v5.4.21 building for production...
transforming...
✓ 60 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.46 kB │ gzip:  0.29 kB
dist/assets/index-DReQLIce.css   18.64 kB │ gzip:  3.98 kB
dist/assets/index-OaBmSkHA.js   104.33 kB │ gzip: 38.59 kB
✓ built in 249ms
```

---

## Current Checkpoint Status

### G0: Spike and Tech Plan (✅ Complete)
- **Evidence:** `docs/spike_results.md` exists, all provider choices documented
- **Decision:** MEMORY_BACKEND=local (LocalMemoryAdapter + SQLite), DeepSeek LLM, Azure TTS, Ollama embeddings

### G1: P0 Backend Core (✅ Complete)
- **Evidence:** 674 unit tests passing
- **Coverage:** All skills, tools, router, safety guards, memory layer, RAG, domain logic

### G2: P0 Frontend + Integration (✅ Complete)
- **Evidence:** Frontend build passes, WebSocket client, desk/staff views, eval viewer
- **Coverage:** Conversation UI, trace display, staff overview with display names from `clinic.json`

### G3: Mock Evaluation (✅ Complete)
- **Evidence:** 40/40 mock cases pass (100%)
- **Coverage:** All 13 categories, 4-layer attribution system, frontend EvalView

### G4: Real Provider Demo (⚠️ Pending)
- **Missing items:**
  - T25 human validation items (staff page tested with mock data, not real human validation)
  - 15 human audio recordings (current audio set: 30 synthetic files from `macos_say`)
  - `labels.csv` and `tts_names.csv` metadata files
  - Backup demo video
  - Git tag `demo` for release checkpoint

---

**Commands to reproduce acceptance:**
```bash
cd backend && .venv/bin/pytest -q
cd backend && python -m app.eval.run --set text --provider mock
cd frontend && npm run build
```

**Next milestone:** G4 completion requires human audio recordings, real provider validation, and demo packaging.
