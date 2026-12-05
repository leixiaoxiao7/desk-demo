# VoiceDesk — rules for every session

Source of truth: `docs/TECH_PLAN.md` (199 KB — never read whole). Step guide: `docs/DEV_STEPS.md` (33 KB — grep headings, read ranges).

## Token economy (hard rules)

1. TECH_PLAN: open `docs/TECH_PLAN_INDEX.md` first, then Read only the listed line ranges (`offset`/`limit`). Never read `TECH_PLAN.md` whole.
2. Any file: Grep/Glob exact symbols first; read the smallest range that answers the question. Never re-read unchanged files or re-run checks that already passed.
3. Keep tool output small: `pytest -q`, `pip install -q`, pipe noisy commands through `tail -50`. Acceptance output must be real, but prefer quiet variants.
4. One card per session; `/clear` between cards — old context is re-billed on every turn.

## Tooling (Claude Code + Cursor)

You **must** run shell commands for acceptance checks, installs, and spikes. This repo's `.claude/settings.json` pre-approves Bash (git writes and `backend/.env` reads stay denied). If Bash is still blocked: Shift+Tab to **accept edits**, or restart with `claude --permission-mode acceptEdits`.

- **Backend**: `backend/` (`app/`, `tests/`, `scripts/`); venv `backend/.venv` only.
- **Commands**: `pytest …`, `uvicorn app.main:app --port 8000`, `python -m scripts.…`, `curl localhost:8000/health`; frontend: `npm install|dev|build` in `frontend/`.

Git for agents: **read-only** (`status`, `diff`, `log`, `show`). Never `add`, `commit`, `push`, `reset`, `checkout`, `restore`, `stash`, `clean`, `rebase`, `merge`, or `tag` — the human commits.

## Task cards

1. One task card per session (TECH_PLAN §18.5). Read only the sections and files the card lists.
2. Dependencies: only the whitelist in TECH_PLAN §4. Ask before adding any. Install only into `backend/.venv`, never globally.
3. Contract names (events, fields, error codes, tools, skills, template keys) are fixed by the plan. To change a contract, stop and tell me.
4. Do not guess third-party SDK APIs (LangGraph, Mem0, ASR, TTS, LLM). Check the official docs or `docs/spike_results.md`. If still unclear, stop and ask.
5. Tests never call real providers. Use `app/providers/mock.py` and `app/memory/mock_memory.py`.
6. Never print, log, hardcode, or commit secrets. Do not open `backend/.env`; code reads it through pydantic-settings.
7. Finish each card by running its acceptance command and pasting the real output. Never say a check passed unless you ran it.
8. If the same approach fails twice, stop and report what you tried.
9. Items marked 【待定】 wait for `docs/spike_results.md`.
10. No refactors, renames, reformatting, or extra features outside the card.

End-of-card report: changed files; acceptance command with real output; what is not done.
