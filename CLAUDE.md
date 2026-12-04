# VoiceDesk — rules for every session

Source of truth: docs/TECH_PLAN.md. Step guide: docs/DEV_STEPS.md.

1. One task card per session (TECH_PLAN §18.5). Read only the sections and files the card lists.
2. Dependencies: only the whitelist in TECH_PLAN §4. Ask before adding any. Install only into backend/.venv, never globally.
3. Contract names (events, fields, error codes, tools, skills, template keys) are fixed by the plan. To change a contract, stop and tell me.
4. Do not guess third-party SDK APIs (LangGraph, Mem0, ASR, TTS, LLM). Check the official docs or docs/spike_results.md. If still unclear, stop and ask.
5. Tests never call real providers. Use app/providers/mock.py and app/memory/mock_memory.py.
6. Never print, log, hardcode, or commit secrets. Do not open backend/.env; code reads it through pydantic-settings.
7. Finish each card by running its acceptance command and pasting the real output. Never say a check passed unless you ran it.
8. If the same approach fails twice, stop and report what you tried.
9. Items marked 【待定】 wait for docs/spike_results.md.
10. No refactors, renames, reformatting, or extra features outside the card.

Git: read-only (status, diff, log, show). Never run git add, commit, push, reset, checkout, restore, stash, clean, rebase, merge, or tag. The human commits.

End-of-card report: changed files; acceptance command with real output; what is not done.