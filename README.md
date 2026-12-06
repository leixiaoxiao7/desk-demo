# VoiceDesk

**VoiceDesk** is a trilingual (Cantonese, English, Mandarin) voice front desk for a clinic group. It remembers returning patients exactly — names written and pronounced right — answers only from the clinic's own information, and books only what the patient confirms.

## Setup

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Frontend

```bash
cd frontend
npm install
```

## Quick start (mock demo)

No cloud keys required. Uses in-process mock ASR/LLM/TTS.

```bash
cd backend
source .venv/bin/activate
pip install -r requirements.txt   # first time only
python -m scripts.seed_db --reset
uvicorn app.main:app --port 8000 --reload
```

In another terminal:

```bash
cd frontend
npm install   # first time only
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`). API and WebSocket proxy to port 8000.

**Smoke checks**

```bash
curl -s http://localhost:8000/health | head -c 200
cd backend && pytest -q
cd frontend && npm run build
```

**Text eval (mock, 40 cases)**

```bash
cd backend && source .venv/bin/activate
python -m app.eval.run --provider mock
```

## Real voice mode

1. Copy `backend/.env.example` → `backend/.env`.
2. Set `PROVIDER_MODE=real` and provider keys (Azure Speech, DeepSeek, etc.).
3. Run Ollama locally: `ollama pull bge-m3` (embeddings / local memory).
4. Seed and start as above; use **headphones** for microphone + TTS.

Pre-demo checklist: `docs/TECH_PLAN.md` §19.1 (via `docs/TECH_PLAN_INDEX.md`).  
Progress and human todos: `docs/TODO.md`.

## Optional feature flags

Off by default; full `pytest -q` stays green without them.

| Env | Feature |
|-----|---------|
| `ENABLE_RESCHEDULE=true` | Appointment reschedule |
| `ENABLE_FILLER=true` | Filler audio + presynth cache |
| `ENABLE_BARGE_IN_VAD=true` | Client VAD auto-send / barge-in |

## Configuration

`PROVIDER_MODE=mock` never calls external APIs. Tests always use mocks (`app/providers/mock.py`).

## Project Structure

- `backend/` — Python FastAPI application
- `frontend/` — Vue 3 TypeScript frontend
- `docs/` — Technical plan and development steps
- `CLAUDE.md` — Rules for AI coding sessions
