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

## Development

### Run backend

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --port 8000 --reload
```

### Run frontend dev server

```bash
cd frontend
npm run dev
```

### Run tests

```bash
cd backend
pytest -q
```

## Configuration

Copy `backend/.env.example` to `backend/.env` and fill in provider credentials when using `PROVIDER_MODE=real`.

## Project Structure

- `backend/` — Python FastAPI application
- `frontend/` — Vue 3 TypeScript frontend
- `docs/` — Technical plan and development steps
- `CLAUDE.md` — Rules for AI coding sessions
