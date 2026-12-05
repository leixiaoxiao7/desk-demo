# VoiceDesk 最终冲刺计划（Claude Code 执行）

> 生成时间：2026-12-05 17:40
> 前置状态：P0 完成；mock 文本评测 **40/40**；`pytest -q` **674 passed**；P1 未做项见下
> 目标：完成剩余可编码项（T22/T23/T26/T24 残留/文档），人工项给出清单
> 执行工具：Claude Code（每会话粘贴对应 Prompt；模型选择见表格）

---

## 一、会话总览与并行矩阵

| 会话 | 模型 | 内容 | 独占文件（不与他人重叠） | 预估 | 并行 |
|---|---|---|---|---|---|
| **A** | **Opus** | T26 改期全链路 + 职员页增强 | `agent/tools.py` `domain/actions.py` `domain/repo.py` `agent/skills.py` `deps.py` `api/http.py` `frontend/ActionCard.vue` `StaffView.vue` 相关测试 | 60–75 min | ✅ 与 B/C/D 同开 |
| **B** | **Opus** | T23 过渡语 + 模板预合成 + Unihan 读音校正 | `config.py` `agent/graph.py`（仅 dispatch_tools 加 hook） `voice/speech.py` `main.py` `domain/names.py` `scripts/build_unihan.py`（新） 相关测试 | 50–70 min | ✅ |
| **C** | **Sonnet** | T24 残留：calibrate 阈值扫描 + EvalView 双结果对比 | `eval/calibrate.py` `frontend/views/EvalView.vue` 新测试 | 35–45 min | ✅ |
| **D** | **Sonnet** | 文档修复与补齐（零代码冲突） | `docs/known_limits.md` `docs/build_log.md` `docs/d4_surnames.md` | 25–30 min | ✅ |
| **E** | **Sonnet** | T22 VAD 免按键（**B 合并后**再开；文件与 B 相邻） | `app/audio/vad.py`（新） `frontend/audio/vad.ts`（新） `runtime/turn.py` `config.py`（追加一个 flag） | 60–90 min | ⛔ 等 B |
| **F** | **Sonnet** | 冻结前终审：全量验收 + 更新 known_limits 数字 | `docs/known_limits.md` | 20 min | ⛔ 等全部合并 |

**并行安全依据**：四个会话的文件 ownership 完全不交叉（A 不碰 `graph.py/speech.py/names.py`；B 不碰 `tools.py/actions.py`；C 只碰评测与 EvalView；D 只碰 docs）。
`ENABLE_VOICE_CONFIRM` 本会话不做：它是电话渠道特性，demo 用网页点击确认，明确列入 known_limits。

**合并与验收顺序**：A∥B∥C∥D 同时开 → 全部报绿后人工合并 → （可选）E → F → 人工执行 T25/演示清单/git tag。

---

## 二、Prompt A（T26 改期 + 职员页增强）— 模型：Opus

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Task card T26 (partial): implement appointment rescheduling end-to-end behind ENABLE_RESCHEDULE, plus staff-page enhancements (handoff status transitions + names-to-review list).

HARD RULES (from CLAUDE.md):
- Git is READ-ONLY (status/diff/log only). Never add/commit. The human commits.
- No new dependencies. Tests never call real providers (use app/providers/mock.py, app/memory/mock_memory.py).
- Contract names (events, error codes, template keys, tool names) are fixed by docs/TECH_PLAN.md. Do NOT rename anything.
- You OWN ONLY: backend/app/agent/tools.py, backend/app/domain/actions.py, backend/app/domain/repo.py, backend/app/agent/skills.py, backend/app/deps.py, backend/app/api/http.py, frontend/src/components/ActionCard.vue, frontend/src/views/StaffView.vue, backend/tests/unit/test_actions.py, backend/tests/unit/test_tools.py, backend/tests/integration/test_reschedule.py (NEW). Do NOT edit graph.py, speech.py, names.py, config.py, eval/*, EvalView.vue, docs/* — other agents own them in parallel.

READ FIRST:
1. docs/TECH_PLAN.md §7.6 (manage_appointment loader note about ENABLE_RESCHEDULE), §7.7 (propose_reschedule row + rule 9), §10.6 (reschedule), §13.6 (staff overview), §1.3
2. backend/app/agent/tools.py — ProposeRescheduleArgs (line ~86: fields ref, new_slot_start, doctor|None, phone|None); current _propose_reschedule stub (line ~833) raising "Reschedule is disabled (P1)"; study how _propose_booking and _propose_cancellation are implemented (clinic lookups, ActionView building, turn.emit("action_proposed", {"action": pending.view.model_dump()}), vars dict) — follow that pattern exactly.
3. backend/app/domain/actions.py — ActionService.propose validation block (line ~118-130, reschedule branch is a stub), confirm() dispatch (line ~208-218, reschedule raises "Reschedule not implemented in P0"), _execute_book/_execute_cancel patterns, _validate_book_propose SLOT_NOT_OFFERED check (line ~66-80).
4. backend/app/domain/repo.py — execute(), insert_appointment, get_booked_slots; there is NO update_appointment method — add one.
5. backend/app/agent/skills.py — load_skills(skills_dir, tool_registry) and SkillRegistry.load_from_dir (line ~35 and ~194); backend/app/deps.py — where SkillRegistry.load_from_dir is called (line ~126).
6. backend/app/agent/templates.py — "readback_reschedule" vars: {ref, old_date, old_time, date, time, doctor_name, branch_name}; "result_rescheduled" vars: {ref, date, time, doctor_name, branch_name}.
7. backend/app/agent/router.py — TERMINAL_ROUTES and how manage_appointment is routed (do not edit).
8. backend/app/config.py — enable_reschedule already exists (do not edit config.py).
9. frontend/src/components/ActionCard.vue and frontend/src/protocol.ts (kind union already includes "reschedule").
10. backend/tests/integration/test_demo_script.py for integration-test style.

IMPLEMENT:

A. Reschedule — tools layer (backend/app/agent/tools.py):
   1. _propose_reschedule: resolve appointment by args["ref"] via repo (SELECT * FROM appointments WHERE ref=? AND status='booked'; not found → DomainError("APPOINTMENT_NOT_FOUND")). If args.phone provided, verify against appointment phone (to_digits). Determine target doctor: args.doctor (map name→id like _propose_booking does) or the appointment's existing doctor_id.
   2. Build payload {ref, doctor_id, branch_id, service_id (from appointment), start: args["new_slot_start"], patient_name, phone, patient_id, relation} and ActionView with ActionLine rows: 预约编号/ref, 原时间 (old date+time from appointment), 新时间 (new date+time), 医生, 分店. Include old start in payload as old_start (needed for readback vars and validation).
   3. Call deps.action_service.propose(turn.session, "reschedule", payload, view). Then emit action_proposed (same as booking). Return {"tool": "propose_reschedule", "action_id": pending.action_id, "kind": "reschedule", "vars": {ref, old_date, old_time, date, time, doctor_name, branch_name}} matching readback_reschedule placeholders.

B. Reschedule — domain layer (backend/app/domain/actions.py + repo.py):
   4. repo.py: add `async def update_appointment_schedule(self, ref: str, doctor_id: str, start: str, updated_at: str) -> None` (UPDATE appointments SET doctor_id=?, start=?, updated_at=? WHERE ref=? AND status='booked') and `async def update_handoff_status(self, handoff_id: str, status: str) -> None` (UPDATE handoffs SET status=? WHERE id=?).
   5. actions.py propose validation for reschedule: require ref, start, old_start, doctor_id; verify (doctor_id, start) ∈ session.offered_slots (SLOT_NOT_OFFERED, same as book — §7.7 rule 9).
   6. actions.py confirm: implement _execute_reschedule: load appointment by ref (not found → APPOINTMENT_NOT_FOUND); cutoff check: if appointment.start − clock.now() < clinic cancel_cutoff_minutes → DomainError("CANCEL_TOO_LATE") (read how clinic_data/cutoff is accessed elsewhere in this class and reuse); verify the new slot is still free via repo.get_booked_slots() excluding this appointment's own current slot (SLOT_TAKEN); call repo.update_appointment_schedule. Result vars must feed "result_rescheduled" template.
   7. skills.py + deps.py: load_skills and SkillRegistry.load_from_dir accept a new optional kwarg `enable_reschedule: bool = False`; when True, after loading manage_appointment, append "find_available_slots" and "propose_reschedule" to its tools list if absent. deps.py passes enable_reschedule=settings.enable_reschedule. With flag False (default), behavior and loaded tools MUST be identical to today.
   8. tools.py: keep the flag gate — if deps.settings (or turn/deps exposes settings; find how other code accesses settings and reuse) has enable_reschedule False, _propose_reschedule raises DomainError("TOOL_FAILED", "Reschedule is disabled (P1)") exactly as now. When True, run the real implementation.

C. Staff enhancements (api/http.py + repo.py + StaffView.vue):
   9. PATCH endpoint: @router.patch("/api/staff/handoffs/{handoff_id}") accepting {"status": "open"|"resolved"} → repo.update_handoff_status; 404 if id unknown (list first or check rowcount).
   10. Names-to-review: tools._propose_profile_update already resolves names; add "changed_from_heard": <bool from resolver> into the profile_update payload. actions.py _execute_profile_update: when payload.changed_from_heard is true, set patients.needs_name_review=1 (add column: in repo.py init schema, use `ALTER TABLE patients ADD COLUMN needs_name_review INTEGER DEFAULT 0` wrapped in try/except sqlite3.OperationalError so existing DBs migrate; also set for family_members table if that is where target='family' writes — read the code and cover both consistently).
   11. GET /api/staff/overview: add "names_to_review": [{patient_id, name, phone_last4}] from patients (and family if applicable) where needs_name_review=1.
   12. StaffView.vue: add a "Resolve" button per handoff row calling the PATCH endpoint then refresh; add a third table "Names to Review" rendering names_to_review. Keep the existing two tables and styling conventions. No new UI libraries.

D. ActionCard.vue: ensure kind "reschedule" renders (title 改期确认/Reschedule and the field lines from view.lines — it likely already renders generic lines; verify and only add what's missing).

TESTS:
- tests/unit/test_actions.py: add test_reschedule_success (propose→confirm updates appointment start), test_reschedule_too_late (start within cutoff → CANCEL_TOO_LATE), test_reschedule_slot_not_offered (propose without offered slot → SLOT_NOT_OFFERED).
- tests/integration/test_reschedule.py (NEW): with settings.enable_reschedule=True monkeypatched and deps rebuilt, run a WS text flow: find_available_slots → propose_reschedule → action_confirm → expect result_rescheduled template and DB row updated (use the existing integration fixtures/conftest patterns).
- With ENABLE_RESCHEDULE unset/false: the entire existing suite must pass unchanged.

ACCEPTANCE (paste REAL output):
1. cd backend && pytest -q → all green (including your new tests).
2. cd backend && ENABLE_RESCHEDULE=true pytest tests/integration/test_reschedule.py -q → green.
3. cd frontend && npm run build → success.
4. cd backend && python -m app.eval.run --set text --provider mock → still 40/40.
5. Report: changed files, outputs, anything not done.

If the same approach fails twice, STOP and report. Do not touch files outside your ownership list.
```

---

## 三、Prompt B（T23 过渡语 + 预合成 + Unihan）— 模型：Opus

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Task card T23: filler phrase during tool calls, startup pre-synthesis of fixed templates, and Unihan-based reading alignment in the name resolver — all behind flags.

HARD RULES (from CLAUDE.md):
- Git is READ-ONLY. Never add/commit. No new dependencies. Tests never call real providers.
- Contract names fixed by docs/TECH_PLAN.md. Template key "filler_checking" already exists in templates.py — use it, do not invent new keys.
- You OWN ONLY: backend/app/config.py, backend/app/agent/graph.py (ONLY the dispatch_tools function — add the filler hook, change nothing else), backend/app/voice/speech.py, backend/app/main.py, backend/app/domain/names.py, backend/scripts/build_unihan.py (NEW), backend/data/unihan_readings.json (GENERATED), backend/tests/unit/test_names.py, backend/tests/unit/test_filler.py (NEW). Do NOT edit tools.py, actions.py, repo.py, skills.py, deps.py, http.py, eval/*, frontend/*, docs/* — other agents own them in parallel.

READ FIRST:
1. docs/TECH_PLAN.md §6.4 L4 (filler), §6.6 (TTS cache/pre-synthesis), §9.3 P1 (Unihan reading alignment), §13.7 (flag list)
2. backend/app/agent/graph.py — dispatch_tools (line ~480-577): the tool_started emit is the hook point. Note how turn.speech is used elsewhere in the file.
3. backend/app/voice/speech.py — SpeechOutput.say_template (line ~118), how TTS is invoked and queued, where a pre-synthesized audio cache could be consulted.
4. backend/app/main.py — lifespan (line ~14-20): startup hook point.
5. backend/app/agent/templates.py — "filler_checking" (line ~141) exists with yue/en/zh.
6. backend/app/domain/names.py — resolve_name flow, especially step 3 c/d (line ~400-435) where changed_from_heard is set; COMMON_SURNAMES (line 16).
7. backend/app/config.py — add the new flag alongside existing enable_reschedule/enable_voice_confirm.
8. backend/tests/unit/test_names.py — existing resolver test style.

IMPLEMENT:

1. config.py: add `enable_filler: bool = Field(default=False, alias="ENABLE_FILLER")`. (ENABLE_BARGE_IN_VAD belongs to another session — do NOT add it.)

2. Filler (graph.py dispatch_tools + speech.py): when settings.enable_filler is True and a turn issues ≥1 non-terminal tool call, play the "filler_checking" template exactly once per turn, right after the first tool_started emit (await turn.say via the same path finalize uses: turn.speech.say_template("filler_checking", {}, {})). Guard with a per-turn flag (e.g. attribute on turn) so multiple tool calls in one turn don't repeat it. Access settings via deps.settings (verify the attribute name on Deps and reuse it). With flag False: byte-identical behavior to today.

3. Pre-synthesis (main.py + speech.py): on startup (lifespan), if enable_filler is True, pre-synthesize the fixed templates ["greeting", "filler_checking", "abstain", "memory_none", "decline_medical_advice", "decline_out_of_scope", "handoff_requested"] × langs [yue, en, zh] into an in-memory dict keyed (template_key, lang) → audio bytes, using deps.tts. Failures must log a warning and continue (never block startup). speech.py: before calling TTS for say_template, consult this cache; on hit, enqueue the cached bytes instead of synthesizing. Inject the cache into SpeechOutput via deps (add a simple module-level dict in speech.py, e.g. PRESYNTH_CACHE, that main.py fills at startup — keep it simple and test-friendly). Mock mode: MockTTS synthesizes instantly, so the cache path must also work with it.

4. Unihan (scripts/build_unihan.py + names.py):
   - build_unihan.py: download the Unicode Unihan readings (Unihan_Readings.txt from unicode.org; if the download fails, exit 0 with a clear message — per plan, failure is skippable). Extract kMandarin and kCantonese per hanzi, strip tone marks/digits, write backend/data/unihan_readings.json as {char: {"mandarin": [...], "cantonese": [...]}}. If network is unavailable in the sandbox, generate the file from a small built-in fallback table covering at least: 曾 張 章 區 冼 陳 雷 瀟 華 美 增 先 欣 志 山 黃 李 劉 梁 周 (so the feature and tests work offline), and log "unihan_unavailable" when the live download was skipped.
   - names.py: in resolve_name step 3, BEFORE the existing 3c/3d rules, when rem and unc don't align, try reading alignment using data/unihan_readings.json (load lazily, cache; file missing → skip silently): map heard chars to candidate chars whose mandarin or cantonese reading (tone-stripped) matches. On a mapped replacement, set changed_from_heard=True as existing rules do. Do not change any existing rule's behavior when the file is absent.
   - trace: when the file is absent, record "unihan_unavailable" in the resolution trace if the resolver already has a trace/notes channel; otherwise just skip (do not invent new event types).

TESTS:
- tests/unit/test_names.py: add 2 reading-alignment cases using the fallback table, e.g. heard 「章美華」 resolves to 「張美華」 (mandarin zhāng match) with changed_from_heard=True; and a case that must NOT map (different readings) falling through to existing behavior. These must pass with data/unihan_readings.json present (commit-ready generated file) and the suite must also pass if the file is deleted (silent skip).
- tests/unit/test_filler.py (NEW): with enable_filler=True, a turn that triggers a tool call emits/plays filler_checking exactly once before the first tool finishes; with False, never. Use mock providers only (follow tests/unit/test_tools.py and tests/integration/test_voice_turn_mock.py fixture patterns — unit-level: drive dispatch_tools directly with a fake turn/deps).

ACCEPTANCE (paste REAL output):
1. cd backend && pytest -q → all green.
2. cd backend && python -m scripts.build_unihan && ls -la data/unihan_readings.json → file exists.
3. cd backend && ENABLE_FILLER=true pytest tests/unit/test_filler.py -q → green.
4. cd backend && python -m app.eval.run --set text --provider mock → still 40/40.
5. Report: changed files, outputs, anything not done.

If the same approach fails twice, STOP and report. Do not touch files outside your ownership list.
```

---

## 四、Prompt C（T24 残留：calibrate + EvalView 对比）— 模型：Sonnet

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Task: finish the two remaining T24 items — a real threshold calibration CLI, and side-by-side comparison of two eval results in EvalView.

HARD RULES (from CLAUDE.md):
- Git is READ-ONLY. Never add/commit. No new dependencies. Tests never call real providers.
- Contract names fixed by docs/TECH_PLAN.md.
- You OWN ONLY: backend/app/eval/calibrate.py, backend/tests/unit/test_eval_calibrate.py (NEW), frontend/src/views/EvalView.vue. Do NOT edit any other file — other agents own them in parallel.

READ FIRST:
1. docs/TECH_PLAN.md §16 (eval, esp. calibration note near §7.5/§16.6: ROUTER_EMBED_MIN default 0.55, ROUTER_MARGIN default 0.05 are placeholders to be calibrated on the eval set)
2. backend/app/eval/calibrate.py — currently a stub (embedding_threshold_hint only).
3. backend/app/eval/run.py — how cases.jsonl is loaded (TestCase dataclass), and print_summary.
4. backend/app/agent/router.py — Router class: constructor signature (skills dict, embedder, llm), route(ctx) cascade (rule → sticky → embedding with ROUTER_EMBED_MIN/ROUTER_MARGIN → llm fallback). RoutingContext fields.
5. backend/app/agent/skills.py — SkillRegistry.load_from_dir.
6. backend/app/providers/mock.py — HashEmbedder (name "hash_embedder", dim 4096) and the sync embed adapter used for the router in backend/app/deps.py (search "_SyncRouterEmbed").
7. backend/evalset/cases.jsonl — use only cases that have expect.route (read the file; do not hardcode).
8. frontend/src/views/EvalView.vue — entire file. Comparison must be client-side only: reuse GET /api/eval/results and /api/eval/results/{filename}; NO backend changes.

IMPLEMENT:

1. calibrate.py — real CLI: `python -m app.eval.calibrate [--provider mock]`.
   - Load skills via SkillRegistry.load_from_dir(backend/skills). Build a Router with HashEmbedder wrapped in a sync single-text adapter (copy the pattern from deps.py) and a trivial LLM whose complete_json always returns {"skill": "clinic_faq"} (the fallback outcome is part of what we measure).
   - For each case in evalset/cases.jsonl with expect.route: take the FIRST user step's text.
   - Grid search: ROUTER_EMBED_MIN in [0.40, 0.45, ..., 0.70], ROUTER_MARGIN in [0.00, 0.05, 0.10, 0.15]. For each grid point, monkeypatch/parameterize the router thresholds (read router.py to find how thresholds are read — from settings or constants — and override in the least invasive way), run route() on all texts, and record route accuracy.
   - Print a table of all grid points with accuracy, mark the best, and print a suggestion block: "Suggested .env: ROUTER_EMBED_MIN=.. ROUTER_MARGIN=.. (accuracy N/M, baseline with current defaults X/M)". Do NOT write to .env or any file.
   - Must run fully offline with mock embedder in <10s.

2. tests/unit/test_eval_calibrate.py (NEW): run the calibration routine programmatically (import, not subprocess): assert it returns a grid with the expected shape, that the best config achieves accuracy ≥ the defaults' accuracy, and that cases without expect.route are skipped. Mock providers only.

3. EvalView.vue — comparison mode:
   - In the results list, add a checkbox on each result card; when exactly 2 are selected, show a "Compare" button opening a comparison panel (keep the existing single-result detail view untouched).
   - Comparison panel: overall pass rate of A vs B with delta; per-category table (category, A passed/total, B passed/total, delta); per-case table listing only cases whose verdict differs between A and B (case id, category, A ✓/✗, B ✓/✗). Cases are matched by case id from each file's "results" array.
   - Show each file's provider/model/timestamp in the panel header. Reuse existing CSS conventions; no new dependencies.

ACCEPTANCE (paste REAL output):
1. cd backend && python -m app.eval.calibrate → prints grid table and suggestion block.
2. cd backend && pytest tests/unit/test_eval_calibrate.py -q → green.
3. cd backend && pytest -q → all green.
4. cd frontend && npm run build → success.
5. cd backend && python -m app.eval.run --set text --provider mock → still 40/40.
6. Report: changed files, outputs, anything not done.

If the same approach fails twice, STOP and report. Do not touch files outside your ownership list.
```

---

## 五、Prompt D（文档修复与补齐）— 模型：Sonnet

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Task: fix factual errors in docs/known_limits.md and create the two missing docs (build_log.md, d4_surnames.md). Docs only — zero code changes.

HARD RULES:
- Git is READ-ONLY (status/diff/log are allowed and encouraged). Never add/commit.
- You OWN ONLY: docs/known_limits.md, docs/build_log.md (NEW), docs/d4_surnames.md (NEW). Do NOT edit any code or other docs.
- Every number you write must come from a command you actually ran or a file you actually read. No invented metrics.

FACTS TO CORRECT in docs/known_limits.md (verify each against the repo, then rewrite the relevant sections):
1. "Memory Layer ... with Mem0 integration" — WRONG. backend/app/memory/mem0_adapter.py does not exist; docs/spike_results.md decided MEMORY_BACKEND=local (LocalMemoryAdapter, SQLite + embeddings). Fix the feature description accordingly.
2. "FastAPI HTTP server with /invoke and /stream endpoints" — WRONG. Real endpoints: /ws (WebSocket), /health, /api/traces, /api/eval/results, /api/eval/results/{filename}, /api/eval/latest, /api/staff/overview, /api/kb (read backend/app/main.py and backend/app/api/http.py).
3. T22 flag "ENABLE_VAD=false" — WRONG name. The planned flag per TECH_PLAN §13.7 is ENABLE_BARGE_IN_VAD (not yet implemented in config).
4. Add to "What Does Not Work": ENABLE_VOICE_CONFIRM not implemented (flag exists in config.py, no call sites); EvalView comparison and threshold calibration status (check backend/app/eval/calibrate.py — if it is still a stub, list as not done).
5. Add a measured real-mode data point: read the newest backend/evalset/results/real_*.json and report its passed/total plus the attribution breakdown (L1–L4 counts) under "What Does Not Work — real provider mode". Note the audio set: 30 wav files exist but all are synthetic (evalset/audio_cases.jsonl field "synthetic": true, source "macos_say"), not the 15 human recordings the plan requires; labels.csv and tts_names.csv do not exist.
6. Update the test count: run `cd backend && .venv/bin/pytest -q` (or the project's venv pytest) and write the real number; run the mock eval `python -m app.eval.run --set text --provider mock` and write the real pass count.
7. Staff page: /api/staff/overview now resolves doctor/service display names from clinic.json name.{yue,zh,en} (fixed today, regression test backend/tests/unit/test_staff_overview.py).

CREATE docs/build_log.md:
- Run `git log --oneline` and map commits to task cards (T01–T27, D1–D4) by commit message; present as a table: card → commit(s) → one-line description.
- Section "Acceptance evidence": paste the tail (last ~10 lines) of REAL outputs you just ran: pytest -q; python -m app.eval.run --set text --provider mock; (cd frontend && npm run build).
- Section "Current checkpoint status": G0–G3 done (evidence: spike_results.md exists, 40/40 mock eval, staff page live), G4 pending (missing: human T25 items, backup video, git tag demo).

CREATE docs/d4_surnames.md:
- Extract COMMON_SURNAMES from backend/app/domain/names.py (line 16) and quote it verbatim in a code block.
- Report backend/data/surname_splits.json entry count (load the JSON and count).
- Build the "20 name test corpus" table from backend/tests/unit/test_names.py: each test case's input (heard name + spelling explanation) and expected resolution — read the test file and transcribe faithfully, do not invent rows.

ACCEPTANCE (paste REAL output):
1. The three files exist; known_limits.md contains no mention of Mem0-as-integrated, /invoke, /stream, or ENABLE_VAD.
2. `git status --short docs/` shows exactly 3 files touched by you.
3. Report: what you corrected, the real numbers used.
```

---

## 六、Prompt E（T22 VAD，**B 合并后再开**）— 模型：Sonnet

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Task card T22: VAD auto segmentation and barge-in, behind ENABLE_BARGE_IN_VAD (default false). With the flag off, behavior must be identical to P0.

HARD RULES (from CLAUDE.md):
- Git is READ-ONLY. No new dependencies. Tests never call real providers.
- Spike result (docs/spike_results.md, Browser echo): browser echo cancellation on Web Audio playback is unreliable — VAD barge-in is a headphones-only feature; note this in code comments.
- You OWN ONLY: backend/app/config.py (add ONE flag), backend/app/audio/vad.py (NEW), backend/app/runtime/turn.py, frontend/src/audio/vad.ts (NEW), frontend/src/audio/capture.ts, frontend/src/views/DeskView.vue, backend/tests/unit/test_vad.py (NEW), backend/tests/integration/test_vad_auto_send.py (NEW). Do NOT edit any other file.

READ FIRST:
1. docs/TECH_PLAN.md §6.8 (VAD: noise floor from first 500ms RMS; speech start = 60ms above threshold; barge-in = 200ms above threshold during playback; speech end = 700ms silence; keep 200ms pre-roll audio)
2. backend/app/runtime/turn.py — how audio input (AudioInput) flows, where audio_start/audio_end events are handled.
3. frontend/src/audio/capture.ts and player.ts — existing push-to-talk capture and playback; how PCM16 16kHz 20ms frames flow.
4. backend/app/config.py — existing enable_* flags; backend/app/protocol/events.py — client event names (audio_start, audio_end, barge_in) already defined.
5. backend/tests/integration/test_barge_in_cancels.py — existing manual barge-in test.

IMPLEMENT:
1. config.py: add `enable_barge_in_vad: bool = Field(default=False, alias="ENABLE_BARGE_IN_VAD")` only.
2. frontend/src/audio/vad.ts: a VadController class implementing the §6.8 thresholds on the capture stream: compute noise floor from first 500ms RMS; emit onSpeechStart (with the 200ms pre-roll PCM buffer), onSpeechEnd after 700ms silence, onBargeIn when 200ms sustained speech is detected while the player is playing. Wire into capture.ts/DeskView.vue ONLY when the server hello_ack or settings indicates the flag is on (read how the frontend learns config today; if there is no channel, gate it behind a build-time constant documented in the file — do NOT invent new protocol fields; check protocol events first for an existing capability field).
3. backend/app/audio/vad.py: server-side handling for an audio_start event carrying 200ms pre-roll audio: prepend the pre-roll buffer to the turn's audio buffer before ASR (read turn.py's audio handling and integrate minimally). Flag-gated via settings.enable_barge_in_vad.
4. tests/unit/test_vad.py: pure-logic tests of the threshold state machine (feed synthetic RMS sequences; assert start/end/barge-in transitions and the 200ms pre-roll slice).
5. tests/integration/test_vad_auto_send.py: with the flag on, posting an audio_start with pre-roll then silence produces a completed turn (mock ASR); with the flag off, existing barge-in test still passes unchanged.

ACCEPTANCE (paste REAL output):
1. cd backend && pytest -q → all green. 2. cd frontend && npm run build → success.
3. cd backend && python -m app.eval.run --set text --provider mock → still 40/40.
4. Report changed files, outputs, anything not done. If the same approach fails twice, STOP.
```

---

## 七、Prompt F（冻结终审，**全部合并后**）— 模型：Sonnet

```text
You are working in /Users/xiaoxiaolei/Desktop/LXX/voice-desk. Final freeze pass (T27 code part). No new features. Fix only regressions; then finalize docs/known_limits.md.

HARD RULES: Git READ-ONLY (the human tags and commits). No new deps. Never weaken tests or eval expectations.

STEPS:
1. cd backend && pytest -q → must be all green. If a failure is a regression from today's merges, fix the smallest root cause; report each fix.
2. cd backend && python -m app.eval.run --set text --provider mock → record the number (target 40/40).
3. cd backend && ENABLE_RESCHEDULE=true pytest -q → all green (flag-on suite).
4. cd backend && ENABLE_FILLER=true pytest -q → all green (if T23 was merged).
5. cd frontend && npm run build → success.
6. Update docs/known_limits.md: move newly completed items (reschedule / filler+presynthesis+unihan / calibrate+compare / VAD — only those actually merged and verified by steps 2–4) from "What Does Not Work" to "What Works" with the real numbers you just measured. Keep everything not done listed honestly. No "future can" statements.
7. Report: every command's real output tail, final known_limits.md diff summary, and the remaining not-done list. Tell the human: ready for `git tag demo` after T25 human items (or ready to freeze at G3 level now).
```

---

## 八、人工任务（Claude Code 做不了，你自己来）

| # | 任务 | 命令 / 产出 | 预估 |
|---|---|---|---|
| 1 | 录 15 段真实音频（粤/英/普各 5，16kHz 单声道 wav）覆盖名字、号码、时间、医生、分店 | 替换/补充 `backend/evalset/audio/`；更新 `audio_cases.jsonl`（去掉 synthetic 标记） | 40 min |
| 2 | 真实模式评测 | `cd backend && python -m app.eval.run --set text --provider real --llm <model> --out evalset/results/real_$(date +%s).json`（需 .env key） | 20 min |
| 3 | 失败归因标注 | 按 real 结果填 `backend/evalset/labels.csv`：`case_id,passed,layer,notes` | 20 min |
| 4 | TTS 读音试听 | 真实 TTS 播「曾美華/曾家明醫生/曾經」，填 `backend/evalset/tts_names.csv`：`name,lang,expected_reading,actual_pass` | 15 min |
| 5 | D3 粤语核对 | 找母语者过一遍 templates.py 的 yue 模板 + skills/*.md 粤语 examples；找不到就按 known_limits 写的「交叉核对」如实讲 | 30 min |
| 6 | §19.1 演示清单 | key 额度、`python -m scripts.seed_db --reset && python -m scripts.seed_memory`、耳机、两个窗口、彩排 3 次、录备份视频 | 60 min |
| 7 | 冻结打标 | F 会话通过后：`git add <具体文件> && git commit && git tag demo`（你来执行） | 5 min |

**说明（诚实边界）**：real 文本评测最近一次为 **10/40**（已有归因数据）。按 REMAINING_WORK 的预案：演示以 mock 40/40 + real 模式四层归因为工程证据，不回避数字；若时间允许，先修 real 模式里归因 L2/L3 最集中的两类（路由阈值可用 C 会话的 calibrate 输出）。

---

## 九、一页纸执行顺序

```text
0:00  同开 A(Opus) B(Opus) C(Sonnet) D(Sonnet)     ← 4 个 Claude Code 会话
0:45  D、C 通常先完成 → 你检查输出
1:15  A、B 完成 → 全量 pytest + mock eval 抽查 → 合并
1:30  （可选）开 E(Sonnet) 做 VAD；不做则跳过
1:35  开 F(Sonnet) 终审 + 更新 known_limits
之后  你：人工任务 1–7，git tag demo
```
