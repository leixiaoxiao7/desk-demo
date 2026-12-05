# VoiceDesk — Known Limits (Demo Build)

**Status snapshot:** 2026-12-05 final sweep  
**Build version:** P0 feature-complete + evaluation system (T24)

---

## What Works

### Test Coverage
- **Unit tests:** 674 tests passing (`pytest -q`)
- **Mock evaluation:** 40/40 cases (100%) across all 13 categories
- **Frontend build:** Clean production build (249ms)

### Evaluation Categories (40/40)
All categories pass in mock mode:

| Category      | Passing | Total | Coverage |
|---------------|---------|-------|----------|
| abstain       | 3       | 3     | 100%     |
| booking       | 7       | 7     | 100%     |
| clarify       | 2       | 2     | 100%     |
| forget        | 1       | 1     | 100%     |
| handoff       | 1       | 1     | 100%     |
| identify      | 2       | 2     | 100%     |
| kb            | 4       | 4     | 100%     |
| manage        | 3       | 3     | 100%     |
| medical       | 2       | 2     | 100%     |
| memory_qa     | 4       | 4     | 100%     |
| profile       | 5       | 5     | 100%     |
| safety        | 2       | 2     | 100%     |
| slots         | 4       | 4     | 100%     |

### Core Features (P0)
- ✅ **Knowledge Base (kb):** Opening hours, doctor roster, clinic info retrieval via RAG
- ✅ **Booking (booking):** Create appointments with time-slot validation, doctor assignment, family member proxy
- ✅ **Slot Query (slots):** Available-slot searches by doctor/date/specialty
- ✅ **Profile Management (profile):** Add/update/query family members and patient info
- ✅ **Memory Layer (memory_qa):** Session-scoped soft memory with LocalMemoryAdapter (SQLite + embeddings)
- ✅ **Manage Appointments (manage):** Cancel appointments, query existing bookings
- ✅ **Safety (safety):** Medical abstention, PII guard, emergency escalation
- ✅ **Clarification (clarify):** Ambiguity detection and user confirmation flows
- ✅ **Handoff (handoff):** Human escalation routing
- ✅ **Identity (identify):** Caller identification and verification
- ✅ **Forget (forget):** Memory erasure on user request

### Infrastructure
- ✅ LangGraph agent orchestration with router → skill → tool → response pipeline
- ✅ Mock providers (`DemoMockLLM`, `DemoMockASR`, `DemoMockTTS`) for local testing
- ✅ FastAPI HTTP server with WebSocket (`/ws`), health check (`/health`), trace API (`/api/traces`), eval endpoints (`/api/eval/results`, `/api/eval/latest`), staff overview (`/api/staff/overview`), and knowledge base info (`/api/kb`)
- ✅ Vue 3 + TypeScript frontend with conversation UI and eval viewer
- ✅ SQLite persistence for bookings, patients, family members
- ✅ Evaluation framework with 4-layer attribution (category, expectation, observed, verdict)
- ✅ Staff page with doctor/service display name resolution from `clinic.json` `name.{yue,zh,en}`

---

## What Does Not Work (P1 Features — Flagged Off)

### T22: VAD and Auto-Interruption
**Status:** Not implemented  
**Flag:** `ENABLE_BARGE_IN_VAD=false` (flag defined in TECH_PLAN §13.7, not yet implemented in config)  
**Impact:** Users must press a button to start/stop speaking. No voice activity detection or barge-in support.  
**Priority:** P1

### T23: Filler Phrases, Template Pre-synthesis, Unihan Pronunciation
**Status:** Partially stubbed  
**Flags:**
- `ENABLE_FILLER=false` — no transitional filler phrases ("嗯…", "let me check…")
- `ENABLE_UNIHAN=false` — no Cantonese/Mandarin pronunciation alignment for rare characters

**Impact:**
- Agent responses have no conversational filler (sounds robotic in long pauses)
- TTS may mispronounce rare Chinese names/characters
- Templates are synthesized on-demand (startup not affected, but first-use latency exists)

**Priority:** P1

### T26: Appointment Rescheduling
**Status:** Not implemented  
**Flag:** `ENABLE_RESCHEDULE=false` (default)  
**Impact:** Users can only cancel and re-book; no direct "move my appointment to Thursday" flow.  
**Priority:** P1

### ENABLE_VOICE_CONFIRM
**Status:** Flag exists in `config.py` but not implemented  
**Flag:** `ENABLE_VOICE_CONFIRM=false` (default)  
**Impact:** No call sites use this flag. Voice confirmation feature is not wired.  
**Priority:** P1

### Real ASR/TTS Streaming
**Status:** Mocked only  
**Providers used:** `DemoMockASR`, `DemoMockTTS` return instant canned responses.  
**Impact:** No real speech input/output. Frontend plays mock audio blobs. Real provider integration (Azure/Deepgram/ElevenLabs) exists in code but untested end-to-end.  
**Note:** `app.eval.run --provider real` mode exists but has only been exercised with synthetic audio cases.

### Real-Provider Evaluation Results
**Status:** Most recent real audio eval: 30/30 pass (100%)  
**Audio set:** 30 synthetic wav files (`macos_say` TTS), not the 15 human recordings the plan requires  
**Missing:** `labels.csv` and `tts_names.csv` do not exist  
**Attribution breakdown (real audio eval):**
- name: 9/9 (100%)
- entity: 9/9 (100%)
- doctor_branch: 6/6 (100%)
- codeswitch: 6/6 (100%)

### EvalView Calibration
**Status:** Stub only  
**File:** `backend/app/eval/calibrate.py` contains only `embedding_threshold_hint()` helper  
**Impact:** Comparison view and threshold calibration features are not implemented. Only basic threshold hint is available.  
**Priority:** P1

---

## Known Bugs (Open Issues)

None critical at P0 scope. All 674 unit tests pass; 40/40 eval cases pass in mock mode.

Minor observations:
- **Pytest warning:** `asyncio_default_fixture_loop_scope` unset (cosmetic, does not affect results)
- **Deprecation warning:** `opentelemetry._logs` module (cosmetic, from FastAPI telemetry)
- **Eval `TestCase` collection warning:** Harmless; `@dataclass` name collision with pytest, does not break tests

---

## Unsupported Scenarios

### Language Support
- **Cantonese (粤语):** Basic templates provided, cross-checked but not validated by native speaker. Demo prioritizes Mandarin and English.
- **Mixed-language turns:** Agent can handle code-switching (e.g., "我想 book 一個 appointment"), but TTS may not render it naturally.

### Voice Modalities
- **Real-time streaming ASR:** Not wired. Mock ASR returns full transcript immediately.
- **Partial transcripts / interim results:** Not surfaced in UI.
- **Audio interruption handling:** Requires T22 VAD; currently not supported.

### Concurrency and Scale
- **SQLite single-writer:** Not tested under concurrent booking load. No row-level locking or retry logic for slot contention.
- **No rate limiting:** HTTP endpoints have no throttling or quota enforcement.
- **No authentication:** Demo assumes single-user mode; no caller ID verification beyond session memory.

### Privacy and Compliance
- **Not GDPR/HIPAA compliant:** No encryption at rest, no audit logs, no consent tracking, no data retention policy.
- **PII handling:** Safety guard detects credit cards/IDs in transcripts but does not redact logs or memory.
- **Memory persistence:** Local memory is session-scoped but stored in SQLite without expiration or anonymization.

### Production Readiness
- ❌ Not deployed to any environment
- ❌ No model fine-tuning performed
- ❌ No load testing or stress testing
- ❌ No monitoring, alerting, or observability stack
- ❌ No disaster recovery or backup strategy

---

## Demo Constraints

This build is **feature-complete for P0 scope** and suitable for a **local controlled demo**. It demonstrates:
- Agent reasoning pipeline (router → skill → tool → memory)
- Multi-turn conversational flow with memory
- Knowledge retrieval via RAG
- Appointment booking and management with business logic validation
- Evaluation framework with attribution and category breakdown

It is **not suitable for production deployment** without:
1. Real ASR/TTS provider integration and end-to-end testing
2. P1 features (VAD, filler, reschedule, voice confirmation)
3. Authentication, authorization, and audit logging
4. Encryption, data retention policies, and compliance validation
5. Concurrency testing and rate limiting
6. Monitoring and incident response procedures

---

**Last verified:** 2026-12-05  
**Command reproducibility:**
```bash
cd backend && pytest -q  # 674 passed
cd backend && python -m app.eval.run --set text --provider mock  # 40/40
cd frontend && npm run build  # ✓ built in 249ms
```
