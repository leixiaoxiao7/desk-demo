# VoiceDesk — Known Limits (Demo Build)

**Status snapshot:** 2026-12-05 T27 final freeze  
**Build version:** P0 feature-complete + optional flagged features (T22-T26 merged)

---

## What Works

### Test Coverage
- **Backend suite:** 699 tests passing, 1 skipped (`pytest -q`)
- **Backend suite with ENABLE_RESCHEDULE=true:** 700 tests passing
- **Backend suite with ENABLE_FILLER=true:** 701 tests passing, 1 skipped
- **Mock evaluation:** 40/40 cases (100%) across all 13 categories
- **Frontend build:** Clean production build (298ms)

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

### Optional and Operational Features
- ✅ **Appointment rescheduling (T26):** `ENABLE_RESCHEDULE=false` by default. When enabled, the agent can propose a new slot and applies the change only after explicit confirmation. Verified with 700 tests passing under flag.
- ✅ **Filler and pre-synthesis (T23):** `ENABLE_FILLER=false` by default. When enabled, the first eligible tool call emits `filler_checking`; startup fills the in-memory `PRESYNTH_CACHE` for fixed templates and supported languages. Verified with 701 tests passing, 1 skipped under flag.
- ✅ **Router threshold calibration (T24):** `python -m app.eval.calibrate --provider mock` runs the router-threshold grid search and prints a suggested configuration.
- ✅ **Eval comparison view (T24):** EvalView compares two saved results, including pass-rate delta, per-category results, and differing cases.
- ✅ **VAD and barge-in (T22):** `ENABLE_BARGE_IN_VAD=false` by default. When enabled, the client VAD state machine (§6.8 thresholds: 500ms noise floor calibration, 60ms speech start, 200ms barge-in during playback, 700ms speech end, 200ms pre-roll buffer) auto-segments speech and supports interrupting an active turn. Push-to-talk remains unchanged when disabled. Note: VAD barge-in is headphones-only (browser echo cancellation on Web Audio playback is unreliable).
- ✅ **Staff operations (T26):** Staff can mark open handoffs as resolved, and the staff overview includes `names_to_review`.
- ✅ **Unihan fallback (T23):** Name alignment uses `backend/data/unihan_readings.json` when available. The bundled file is a 20-character offline fallback, not the full Unicode Unihan data set.

### Infrastructure
- ✅ LangGraph agent orchestration with router → skill → tool → response pipeline
- ✅ Mock providers (`DemoMockLLM`, `DemoMockASR`, `DemoMockTTS`) for local testing
- ✅ FastAPI HTTP server with WebSocket (`/ws`), health check (`/health`), trace API (`/api/traces`), eval endpoints (`/api/eval/results`, `/api/eval/latest`), staff overview (`/api/staff/overview`), and knowledge base info (`/api/kb`)
- ✅ Vue 3 + TypeScript frontend with conversation UI and eval viewer
- ✅ SQLite persistence for bookings, patients, family members
- ✅ Evaluation framework with 4-layer attribution (category, expectation, observed, verdict)
- ✅ Staff page with doctor/service display name resolution from `clinic.json` `name.{yue,zh,en}`

---

## What Does Not Work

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

---

## Known Bugs (Open Issues)

None critical at P0 scope. All 701 backend tests pass (1 skipped); 40/40 eval cases pass in mock mode.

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
- **VAD availability:** Auto-segmentation and barge-in require `ENABLE_BARGE_IN_VAD=true`; the default interaction remains push-to-talk.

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
2. Voice confirmation for phone-only confirmation flows
3. Authentication, authorization, and audit logging
4. Encryption, data retention policies, and compliance validation
5. Concurrency testing and rate limiting
6. Monitoring and incident response procedures

---

**Last verified:** 2026-12-05 T27 freeze  
**Command reproducibility:**
```bash
cd backend && .venv/bin/pytest -q  # 699 passed, 1 skipped
cd backend && ENABLE_RESCHEDULE=true .venv/bin/pytest -q  # 700 passed
cd backend && ENABLE_FILLER=true .venv/bin/pytest -q  # 701 passed, 1 skipped
cd backend && .venv/bin/python -m app.eval.run --set text --provider mock  # 40/40 (100%)
cd frontend && npm run build  # ✓ built in 298ms
```
