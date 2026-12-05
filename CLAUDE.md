# VoiceDesk — rules for every session

Source of truth: docs/TECH_PLAN.md. Step guide: docs/DEV_STEPS.md.

## Tooling (Claude Code + Cursor)

You **must** run shell commands for acceptance checks, installs, and spikes. Do not skip Bash because of “permission mode”; this repo’s `.claude/settings.json` pre-approves Bash (git writes and `backend/.env` reads stay denied).

- **Repo root**: `voice-desk/`
- **Backend**: `backend/` — Python app under `backend/app/`, tests under `backend/tests/`, scripts under `backend/scripts/`
- **Virtualenv**: `backend/.venv` only (`python3 -m venv backend/.venv`, then `source backend/.venv/bin/activate` and `pip install -r backend/requirements.txt`)
- **Common commands** (from repo root or `backend/` as the card says): `pytest …`, `uvicorn app.main:app --port 8000`, `python -m scripts.…`, `curl localhost:8000/health`
- **Frontend** (when the card owns it): `frontend/` with `npm install`, `npm run dev`, `npm run build`

If Claude Code still blocks Bash: press **Shift+Tab** until the status shows **accept edits** (not **plan**). Restart with `claude --permission-mode acceptEdits` if needed. For fully unattended shell on your machine only, set `"defaultMode": "bypassPermissions"` in `~/.claude/settings.json` (not in the committed project file).

Git for agents: **read-only** (`status`, `diff`, `log`, `show`). Never `git add`, `commit`, `push`, `reset`, `checkout`, `restore`, `stash`, `clean`, `rebase`, `merge`, or `tag` — the human commits.

## Task cards

1. One task card per session (TECH_PLAN §18.5). Read only the sections and files the card lists.
2. Dependencies: only the whitelist in TECH_PLAN §4. Ask before adding any. Install only into `backend/.venv`, never globally.
3. Contract names (events, fields, error codes, tools, skills, template keys) are fixed by the plan. To change a contract, stop and tell me.
4. Do not guess third-party SDK APIs (LangGraph, Mem0, ASR, TTS, LLM). Check the official docs or docs/spike_results.md. If still unclear, stop and ask.
5. Tests never call real providers. Use `app/providers/mock.py` and `app/memory/mock_memory.py`.
6. Never print, log, hardcode, or commit secrets. Do not open `backend/.env`; code reads it through pydantic-settings.
7. Finish each card by running its acceptance command and pasting the real output. Never say a check passed unless you ran it.
8. If the same approach fails twice, stop and report what you tried.
9. Items marked 【待定】 wait for docs/spike_results.md.
10. No refactors, renames, reformatting, or extra features outside the card.

End-of-card report: changed files; acceptance command with real output; what is not done.