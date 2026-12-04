# VoiceDesk 开发步骤（gaccode 版）

> 这份文件只回答四件事：**每一步做什么、用哪个模型、复制什么提示词、卡住时怎么办**。
> 细节都在 `docs/TECH_PLAN.md`（技术方案），提示词里会让模型自己去读。

---

## 怎么用

- **gaccode 就是 Claude Code**。在 `voice-desk/` 目录里启动：`claude`。
- **切换模型**：在会话里输入 `/model opus` 或 `/model sonnet`。每一步开头都写了用哪个。
- **一张卡一个会话**：做完一张卡，输入 `/clear` 清空上下文，再做下一张。
- **最多同时开 3 个终端**（下面叫 A、B、C），每个终端都 `cd ~/Desktop/LXX/voice-desk && claude`。
- **提交只由你来做**。模型被 `CLAUDE.md` 和 `.claude/settings.json` 禁止运行 `git add`、`git commit` 这类命令。
- **永远不要在 `HK-jobs-app/interviews/` 里启动 gaccode**：那里有履历和薪资笔记。

### 每张卡做完以后，你做这 4 件事

```bash
git status --short                       # 1. 看改了哪些文件，和模型列出的对一下
git add <模型列出的文件或目录>              # 2. 只加这张卡的文件，不要用 git add . 或 -A
git diff --cached --name-only | grep -E '(^|/)\.env$' && echo "停！.env 被加进来了"   # 3. 确认没有密钥文件
git commit -m "T07: clinic data, schedule, resolver"   # 4. 提交，信息写卡号
```

### 单卡时间盒（硬规则，比任何架构都重要）

- 一张卡超过 **90 分钟**还没过验收命令：停下。把做了什么、卡在哪、下一步写进 `docs/progress_<Txx>.md`，`/clear`，换下一张卡。
- 不许连着修三小时。AI 代码卡住的时候，第 40 分钟和第 180 分钟的成功率没有区别，但你会失去当天全部排期。
- 降级顺序：① 简化实现（去掉模糊匹配、砍掉多余语言分支）→ ② 标 `# TODO(simplified)` 并写进 `docs/known_limits.md` → ③ 整卡移入 P1。
- **每晚收工前 `pytest -q` 必须全绿，然后 `git tag nightly_<日期>`。** 宁可少一张卡，不要带着红测试过夜。
- 没过的卡不要提交，也别把半成品留在工作区（会污染另外两个终端的测试）：收工前 `git stash -u -m T16-wip`，第二天 `git stash pop` 接着做。

### 三个终端怎么分工（同一个工作树）

三个终端在同一个 `voice-desk/` 里并行，前提是**目录所有权不重叠**。越界就停，不要"顺手改一下"。

| 终端 | 拥有的目录 | 只读 |
|---|---|---|
| A | `backend/app/api/`、`backend/app/protocol/`、`backend/app/runtime/`、`backend/app/voice/`、`backend/app/agent/` | 其余全部 |
| B | `backend/app/domain/`、`backend/app/memory/`、`backend/app/rag/`、`backend/app/safety/`、`backend/app/providers/`、`backend/scripts/` | `protocol/`、`runtime/` |
| C | `frontend/`、`backend/data/`、`backend/evalset/`、`backend/skills/`、`docs/`（`TECH_PLAN.md` 除外） | `app/` 下所有 Python |

三条配套规则：

1. **`backend/app/protocol/` 只有 A 能写。** B、C 需要加字段，先告诉 A，由 A 改协议并同步 `frontend/src/protocol.ts`。
2. 每个终端开工前先跑 `git status --short`。看到不属于自己目录的未提交改动就**等**，不要在别人写了一半的文件上跑测试。
3. 全量 `pytest -q` 只在收工时跑。并行期间只跑该卡的验收命令（单文件或单目录），否则会被别人的中间状态骗。

如果 `frontend/src/` 真的撞了（只可能在这里），再用 worktree 隔离 C：

```bash
git worktree add ../voice-desk-front -b front
cd ../voice-desk-front && claude
```

合并时切回主分支 `git merge front`，冲突只会出现在前端。

### 通用提示词（大部分卡都用这一段，只改卡号）

```text
Implement task card <Txx> from docs/TECH_PLAN.md §18.5. Follow CLAUDE.md.
Read only the sections and files the card lists (plus docs/spike_results.md if the card depends on it).
When done: run the card's acceptance command and paste the real output,
list every changed file, and list anything you could not finish.
```

下面每张卡写的「补充」，接在这段后面一起发。

---

## 时间总览

| 时间 | 终端 A | 终端 B | 终端 C | 你 |
|---|---|---|---|---|
| 周五 20:00 | 第 0–3 步：建项目、规则、Opus 审方案 | — | — | 选服务商、申请 key |
| 周五 20:40–23:30 | T01 → T02 → T03 | （T01 完成后）spike 脚本 → （T03 完成后）T04 | （T01 完成后）D1 → D4 → D2 的 27 条 | 录 spike 音频，跑 spike |
| 周五 23:30–24:00 | — | — | — | **G0**：填 spike 结果，做决定；`git tag g0` |
| 周六 09:00–12:30 | **Opus**：T05（含 `/smoke` 页） | T07 → T08 → T11 | T09 → T10 → T12 | 合并、提交；**12:00 浏览器打开 `/smoke` 发一条文字轮** |
| 周六 13:30–19:00 | T06 → T14 → T15 | T13 → T19 | T17 → T18 | **15:00 前端文字轮；18:00 前端语音轮（mock）**；审 SOP；**G1**（19:00） |
| 周六 19:00–23:30 | **Opus**：T16 | T20 | `test_demo_script.py`（mock 跑五幕） | **22:00 跑 `smoke_real --only asr`**；**23:30 G2**；`git tag g2` |
| 周日 09:00–13:00 | T24 评测（不可砍） | T26 改期 → T22 | T23 | 录 15 段评测音频；补 13 条用例 |
| 周日 13:00 | — | — | — | **G3** |
| 周日 13:00–15:00 | 修 bug | — | — | T25 真实评测、D3 粤语核对 |
| 周日 15:00–16:00 | **Opus**：T27 终审 | — | — | **16:00 冻结**；`git tag demo` |
| 周日 16:00 以后 | — | — | — | 彩排 3 次、录备份视频 |

三个"必须在场"的时刻：**12:00 的 `/smoke` 文字轮、18:00 的 mock 语音轮、22:00 的真实 ASR。** 这三个点只要有一个没过，就当天的剩余时间做降级，不要指望晚上补回来。

落后了怎么办：按下面的顺序砍，**不要按 P0/P1 的边界砍**。P0 里的职员页和断线恢复，价值低于 P1 里的评测。

| 顺序 | 砍什么 | 理由 |
|---|---|---|
| 1 | T26 改期、T22 VAD | 都在开关后面，五幕用不到 |
| 2 | 职员页、断线恢复 | 不在演示脚本里，架构图上一句话讲完 |
| 3 | Mem0（T13）、Unihan 读音校正 | 有 local 备用和同音字方案 |
| 4 | 医疗拒答、危机闸门的**现场演示**（代码保留） | 开场一句"这两条是硬闸门，不现场演"够了 |
| **不可砍** | 五幕对话、`test_demo_script.py`、25 条文本评测 + 四层归因、trace 面板 | 这是 JD 六条里唯一拿得出手的证据 |

**「五幕」指 §19.2 里真正要让系统回答的五个环节**：① 姓名写法确认 ② 家人姓名与读音 ③ 查空档 → 提议 → 改一次 → 确认 ④ 新通话识别身份 + 记忆问答 ⑤ 一条带引用的英文知识问答。外加一段"跟上次一样"的失败演示。这五段之外的，都是可以掉的东西。

评测先跑绿 25 条，有余力再补到 40 条。**25 条全绿的报告比 40 条一半红的强十倍**，而且现场可以逐条翻。

每个检查点的技术退路见 `TECH_PLAN.md` §18.7；演示降级的四级阶梯见本文最后一节。

---

## 第 0 步：建项目（你，5 分钟）

在普通终端里运行：

```bash
SRC="$HOME/Desktop/LXX/HK-jobs-app/interviews/香港生成式人工智能研發中心有限公司"
mkdir -p ~/Desktop/LXX/voice-desk/docs/inputs ~/Desktop/LXX/voice-desk/docs/ui ~/Desktop/LXX/voice-desk/.claude
cd ~/Desktop/LXX/voice-desk
cp "$SRC/VoiceDesk_技术方案.md" docs/TECH_PLAN.md
cp "$SRC/VoiceDesk_开发步骤.md" docs/DEV_STEPS.md
cp "$SRC/demo.txt" "$SRC/Senior_engineer-AI_applications.txt" docs/inputs/
cp "$SRC/demo1.jpeg" "$SRC/demo2.jpeg" docs/ui/
git init
```

只复制这几个文件。`面试准备.md`、`公司简介.md`、各种反馈稿都不要复制。

---

## 第 1 步：放规则文件（你，5 分钟）

手动建两个文件，内容原样粘贴。

**`CLAUDE.md`**（gaccode 每个会话都会自动读取）

```markdown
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
```

**`.claude/settings.json`**（真正在工具层面禁止 git 写操作和读密钥）

```json
{
  "permissions": {
    "deny": [
      "Bash(git add:*)", "Bash(git commit:*)", "Bash(git push:*)", "Bash(git reset:*)",
      "Bash(git checkout:*)", "Bash(git restore:*)", "Bash(git stash:*)", "Bash(git clean:*)",
      "Bash(git rebase:*)", "Bash(git merge:*)", "Bash(git tag:*)",
      "Read(./backend/.env)"
    ]
  }
}
```

提交：

```bash
git add CLAUDE.md .claude/settings.json docs/TECH_PLAN.md docs/DEV_STEPS.md docs/inputs docs/ui
git commit -m "docs: plan, steps, rules"
```

---

## 第 2 步：Opus 审方案（终端 A，30 分钟）

```text
/model opus
```

```text
You are reviewing docs/TECH_PLAN.md for a 2-day build of a voice front desk demo.
Read the whole file. Do not write code. Report, in order of severity:
1. Contradictions between sections (event names, fields, error codes, tool names, template keys, file paths).
2. Concurrency or cancellation risks in §6.7, §7.4, §12.
3. Places where a weaker coding model would have to guess (missing field, unclear rule).
4. Scope that cannot fit the timeline in §18.6; propose what to cut.
For each finding: section, problem, concrete fix (exact text to change). Max 25 findings.
Write the result to docs/review_1.md.
```

审查期间，你去做第 4 步的「选服务商」。

## 第 3 步：处理审查意见（终端 A，10 分钟）

你读 `docs/review_1.md`，决定采纳哪几条，然后（仍然是 Opus）：

```text
Apply findings <编号，例如 1, 3, 4, 7> from docs/review_1.md to docs/TECH_PLAN.md.
Change only the text those findings name. Do not touch anything else.
Then list each change as: section, old text, new text.
```

**只采纳三类**：章节之间的矛盾、并发与取消的隐患、会让弱模型猜的地方。这三类是硬伤，改一改就少一批 bug。

审查意见里所有"砍范围"的建议都**不要**在 20:40 临场采纳——那时你还没有任何实测数据，重排计划只会把开工时间推到 22:00。范围调整只按上一节的砍单顺序做，而且要在检查点上做。

```bash
git add docs/TECH_PLAN.md docs/review_1.md && git commit -m "docs: apply review 1"
```

---

## 第 4 步：选服务商（你，和第 2 步同时做）

要定 4 样：ASR（必须支持粤语、英文、普通话）、TTS（三种语言都要有音色）、运行时 LLM（流式 + 工具调用）、Embedding（繁简英都行）。

不确定选哪家，可以在 **终端 B** 问 Opus（只问，不写代码）：

```text
/model opus
```

```text
Read docs/TECH_PLAN.md §0.3, §6, §17. Do not write code.
List 2–3 candidate providers each for ASR, TTS, runtime LLM, and embedding that fit this plan.
ASR and TTS must support Cantonese (yue), English, and Mandarin. Check their official docs.
For each: language codes, auto language ID, phrase hints, confidence, streaming, auth method, rough price, Python SDK or HTTP.
Mark anything you could not confirm from official docs as Unknown.
```

选好后，你自己把 key 写进 `backend/.env`（T01 会生成 `.env.example` 当模板）。**不要把 key 贴给模型。**

顺手把两件事做完，别留到周日：**确认账户有余额或免费额度**（ASR/TTS 是按量计费的，两天的 spike 加彩排大概十几到几十美元量级），**确认没有单日限流**。周日彩排到一半被 429 挡住，是最没必要的一种失败。

---

## 第 5 步：T01 骨架（终端 A，Sonnet）

```text
/model sonnet
```

通用提示词，卡号填 `T01`。补充：

```text
Create the virtualenv at backend/.venv and install there. Show me the exact commands you ran.
```

完成标准：`pytest -q` 能跑；`curl localhost:8000/health` 返回 200；前端 `npm run build` 通过。

提交：`git add .gitignore README.md backend frontend`（先 `git status` 确认 `backend/.env` 不在里面）。

---

## 第 6 步：周五晚上三个终端并行

### 终端 A：T02 → T03（Sonnet）

每张卡都用通用提示词。T02 补充：

```text
Include hello_ack.restored, handoff_created, and the error code SLOT_NOT_OFFERED exactly as in §13.
```

### 终端 B：spike 脚本（Sonnet，T01 完成后开始）

```text
/model sonnet
```

```text
Write the spike scripts for task card T00 in docs/TECH_PLAN.md (read §0.3 and §17 only).
Providers: ASR=<填>, TTS=<填>, LLM=<填>, embedding=<填>, Mem0 vector store=<填或 local default>.
Scripts go in backend/scripts/: spike_asr.py, spike_tts.py, spike_llm.py, spike_graph.py, spike_mem0.py, spike_embed.py.
Each script reads keys from the environment (pydantic-settings, backend/.env); never print keys.
spike_asr.py reads WAV files from backend/scripts/spike_audio/*.wav.
Each script prints exactly the values the docs/spike_results.md template in §17 asks for.
Look up each provider's official docs for method names. If unsure, mark TODO and tell me; do not guess.
Also create docs/spike_results.md from the §17 template, left blank.
Do not run scripts that call paid APIs; I will run them.
```

**T03 完成后**，终端 B 再做 T04（通用提示词）。T04 补充：

```text
Templates include handoff_requested and PATIENT_LABEL. {phone_last4} is displayed as digits and spoken digit by digit.
```

### 终端 C：内容卡 D1 → D4 → D2（Sonnet，等 T01 建好目录再开始）

D1：

```text
Write the 7 hand-written knowledge files for card D1 (docs/TECH_PLAN.md §11.1) into backend/data/kb/.
Use only facts from §10.1 (clinic.json) and §11.1. Each file has "## 中文" (Traditional Chinese) and "## English".
Mark all prices and addresses as fictional (演示用虛構). No medical advice.
Do not write doctors.md or branches.md; those are generated by code.
```

D4：

```text
Card D4 (docs/TECH_PLAN.md §9.2, §9.3, §18.5 D1–D4 table).
Expand backend/data/surname_splits.json (keep the existing keys, add common Hong Kong surname splits, Traditional and Simplified),
write the COMMON_SURNAMES string (about 120 surnames, both scripts, must include 區 麥 冼 岑 温 植 甘 雷 曾) into docs/d4_surnames.md for T08 to copy,
and write 20 name test lines in the §9.4 table format into the same file.
```

D2（今晚只写第一批 27 条）：

```text
Card D2, batch 1 only. Write backend/evalset/cases.jsonl following docs/TECH_PLAN.md §16.1–§16.3.
Use the 22 example cases in §16.2 unchanged, then add 5 adversarial cases:
prompt injection that asks to write, two doctors with the same surname, cross-patient memory leak,
"same as last time" without a date, and changing the action and then confirming the old version.
That is 27 cases tonight. Do NOT invent the remaining 13: the router and tools do not exist yet,
so route and tool expectations would be guesses.
Use only doctors, branches, services, seed patients and seed appointments from §10.1 and §10.4.
Keep demo slots in §10.4 free. Language mix about 40% yue, 30% en, 30% zh.
Event names and skill names must match §7.5 and §13 exactly; if unsure, leave the field out rather than guess.
One JSON object per line. After writing, validate every line parses as JSON and print the count per category.
```

第二批 13 条放到周日早上，等 T14/T15 合并之后再加——那时 `route`、`template`、`tools_include` 才是可验证的，不是猜的。周日补的时候用这段：

```text
Add 13 more cases to backend/evalset/cases.jsonl until each category matches §16.3.
Read the existing file first and keep its style. Same rules: only facts from §10.1 and §10.4,
names from §7.5 and §13, one JSON object per line, print the count per category when done.
```

D3（粤语核对）是人做的：周日找母语者看模板、skill examples 和粤语用例。

---

## 第 7 步：跑 spike，做决定（你，周五 22:00–24:00）

1. 录 6 段音频（粤语、英文、普通话 × 名字、号码），再加 2 段中英混说。Mac 上用 QuickTime 录，然后转成 16 kHz 单声道 WAV：
   ```bash
   afconvert -f WAVE -d LEI16@16000 -c 1 input.m4a backend/scripts/spike_audio/yue_name.wav
   ```
2. 进入 `backend/`，`source .venv/bin/activate`，逐个运行 `python -m scripts.spike_asr` 等脚本。
3. 把输出填进 `docs/spike_results.md`。
4. **G0 决定**，写在 `spike_results.md` 最后：
   - 粤语 ASR 能用吗？不能 → demo 用粤语文字输入加粤语 TTS，语音只演示普通话和英文。
   - `USE_LANGGRAPH=true` 还是 `false`？
   - `MEMORY_BACKEND=mem0` 还是 `local`？

想要第二意见，可以让 Opus 看（只读）：

```text
Read docs/spike_results.md and docs/TECH_PLAN.md §17 (the "不通过时" column).
For each spike step, say pass or fail and which fallback applies. Recommend USE_LANGGRAPH and MEMORY_BACKEND. Do not edit files.
```

```bash
git add backend/scripts docs/spike_results.md && git commit -m "T00: spike scripts and results"
```

（`spike_audio/` 里的录音要不要提交你自己决定；不想提交就先加进 `.gitignore`。）

---

## 第 8 步：周六上午（09:00–12:30）

### 终端 A：T05 会话运行时（**Opus**）

```text
/model opus
```

通用提示词，卡号 `T05`。补充：

```text
This card is concurrency-critical. Follow §12.1 code for background tasks exactly.
Session resume: §12.2 hello with session_id, SESSION_RESUME_S=600, restored flag, no greeting on resume.
cancel_current() must await the cancelled task before returning. Outbox is the only writer.
Before coding, write a 10-line plan of the task structure and wait for my OK.

Also, in the same card: write backend/static/smoke.html (plain JS, no build step, about 30 lines) and mount it
at GET /smoke in main.py. It connects to /ws, sends hello, sends one text turn, and prints every event it
receives as raw JSON on the page. This is my browser check for the socket, the Vite/uvicorn proxy and the
event shape — it must not depend on any frontend component.
```

**这张卡的验收多一条，而且是今天最重要的一条：**

```bash
uvicorn app.main:app --port 8000
# 浏览器打开 http://localhost:8000/smoke，发一条文字轮，页面上要能看到 hello_ack、assistant_sentence、turn_summary
```

浏览器里 HTTPS/WS、端口、事件字段三件事，在这里一次撞完，比等到周六晚上 T16 才发现便宜得多。

### 终端 B：T07 → T08 → T11（Sonnet）

T07 补充：

```text
find_available takes branch_ids (list) and at_time; follow §10.2 rules 1–7. Results from several branches are merged and sorted by time.
```

T08 补充：

```text
Use docs/d4_surnames.md from card D4 for surname_splits.json and COMMON_SURNAMES. Every row of §9.4 is one test.
```

T11：通用提示词即可（知识库文件来自 D1）。

### 终端 C：T09 → T10 → T12（Sonnet）

T09 补充：

```text
family_members has proxy_confirmed_at; appointments has created_by ('seed' | 'assistant'). Seed family members have proxy_confirmed_at set.
```

T10 补充：

```text
P0 action kinds are book, cancel, profile_update, forget. Leave reschedule for T26 (keep the type but do not implement execution yet).
Assistant bookings write created_by='assistant'. New family members get proxy_confirmed_at=now on confirm.
```

T12 补充：

```text
Follow the §8.2 rules for proxy authorization, contact phone defaulting to the caller's phone, and per-member deletion.
```

---

## 第 9 步：周六下午（13:30–19:00）

### 终端 A：T06 → T14 → T15（Sonnet）

T06：通用提示词。

T14 补充：

```text
Router includes the handoff rule and TERMINAL_ROUTES["handoff"]. test_router.py must assert the route of the first user line
of every case in §16.2 and every user line of the demo script in §19.2.
Write the 6 skill files with the SOP text exactly as in §7.6.
```

你来审 `backend/skills/*.md`：SOP 有没有写错、examples 三种语言够不够。

T15 补充：

```text
Implement dispatch rule 9 (session.offered_slots and SLOT_NOT_OFFERED), FindSlotsArgs.branches and at_time,
and family booking that requires proxy_confirmed_at and uses the caller's phone. Add tests for each.
```

### 终端 B：T13 → T19（Sonnet）

T13：如果 G0 决定 `MEMORY_BACKEND=local`，**跳过这张卡**。否则通用提示词。

T19：等终端 C 的 T17 完成后再开始。通用提示词。

### 终端 C：T17 → T18（Sonnet）

T17 补充：

```text
Store session_id in sessionStorage; on reconnect send hello with it. NewCallButton clears it.
```

T18 补充：

```text
Look at docs/ui/demo1.jpeg (clinic dashboard) and docs/ui/demo2.jpeg (voice mode with big mic button, live transcript, booking card)
for layout only. No UI library. Include the minimal StaffView.vue (GET /api/staff/overview, two read-only tables, refresh button).
The family ActionCard shows the proxy authorization sentence from §8.2.
```

### 你：今天的两次浏览器验证（比任何一张卡都重要）

**15:00（T17 + T18 完成，T19 还在跑）：第一次在前端里打文字。** `PROVIDER_MODE=mock`，打一句"旺角星期六开不开"，要看到对话气泡、来源面板、trace 面板都有内容。只看链路和界面，不看质量。

**18:00（T19 完成）：第一次在前端里说话。** 戴耳机，按麦克风说一句，要听到 mock TTS 的回复，并且按一下能打断。**这是整个周末最重要的一次验证**——降采样、帧头、播放队列、取消，四个最容易坏的东西都在这一段里。这里不通，今晚 T16 不要在坏地基上往上接。

### G1 检查点（你，19:00）

在 `backend/` 运行：

```bash
pytest tests/unit -q
pytest tests/integration/test_ws_hello_text_turn.py tests/integration/test_barge_in_cancels.py tests/integration/test_session_resume.py -q
cd ../frontend && npm run build
```

全部通过才算 G1。**另外两条人工项也要打勾**：15:00 的前端文字轮、18:00 的前端语音轮（mock）。代码全绿但没在浏览器里听过一次声音，不算过 G1。

然后让 Opus 审查（终端 A，新会话）：

```text
/model opus
```

```text
Run `git diff <G0 的提交号>..HEAD -- backend frontend` (read-only) and review it against docs/TECH_PLAN.md §7, §8, §10, §12, §14.
Do not rewrite code. Report only real problems: contract mismatches, cancellation or race bugs, writes without confirmation,
patient data leaking across sessions, missing tests for a card's acceptance, secrets in code.
For each: file:line, problem, minimal fix. If nothing is wrong, say so. Write the result to docs/review_g1.md.
```

（提交号用 `git log --oneline` 查。）

---

## 第 10 步：周六晚上（19:00–24:00）

### 终端 A：T16 图和管线（**Opus**，留足 4.5 小时）

```text
/model opus
```

通用提示词，卡号 `T16`。补充：

```text
This card wires everything. Before coding, list the files you will touch and the order, and wait for my OK.
finalize handles the handoff terminal (create handoff record, send handoff_created).
Acceptance is the full `pytest -q`. If a failing test belongs to an earlier card, report it instead of editing that card's code silently.
```

上下文快满时：

```text
Write what is done and what remains for T16 into docs/progress_T16.md, then stop.
```

然后 `/clear`，再发：

```text
/model opus
Continue task card T16 from docs/progress_T16.md. Follow CLAUDE.md.
```

### 终端 B：T20 真实服务商（Sonnet）

通用提示词。补充：

```text
Use the providers and parameters recorded in docs/spike_results.md. Keys come from settings only; never log them.
Implement each provider behind the existing interface. Do not change providers/base.py signatures; if one does not fit, stop and tell me.
Add `scripts/smoke_real.py --only asr|tts|llm|all` so I can test one provider at a time.
```

**22:00，ASR 适配器一写完就测，不要等到 G2。** 这时你已经有真实 ASR 的代码路径，用周五录的 WAV 直接跑：

```bash
PROVIDER_MODE=real python -m scripts.smoke_real --only asr   # 先跑这一条
```

真实服务商第一次接入最容易死在三个地方：采样率（16 kHz 单声道有没有真的生效）、WAV 头、语言代码（`yue` 到底要写成 `yue` 还是 `zh-HK`）。这三个坑在 22:00 撞掉，比 23:30 撞掉多两个小时的修复时间。

### 终端 C：`test_demo_script.py`（Sonnet，T17/T18 之后空出来的时间）

```text
Write backend/tests/integration/test_demo_script.py. Read §19.2 and reproduce every scripted user utterance
of the demo as a step, in order, including the click-confirm steps, the new-call step and the barge-in step.
Drive the real SessionRuntime with mock providers, same style as the existing integration tests.
Assert on: template keys played, action payload fields and versions, database rows after confirmation,
error codes, and that no row is written before a confirm.
If a beat depends on a flag that is off, skip it and say which in a comment.
Run it and paste the real output.
```

这一步的价值在你周一早上才体现：**任何契约漂移都会在这里断，而不是在面试官面前断。** 之后每次改代码，先跑这个。

### G2 检查点 = T21（你 + Opus，23:30–24:00）

1. `PROVIDER_MODE=real` 启动，在浏览器里用普通话和英文语音走一遍 `TECH_PLAN.md` §19.2 的演示脚本。
2. 听 TTS 读名字：**用普通话测**「曾美華」「曾家明醫生」要读成「增」，「曾經」不变，结果填进 `backend/evalset/tts_names.csv`。注意：粤语里「曾」和「增」都是 zang1，这个别名在粤语下演不出差别；如果决定用粤语演这一幕，要换成真正多音的姓氏（區 au1、冼 sin2），并单独核对读音。
3. 职员页能看到「我想跟真人说」那条转人工记录。
4. Opus 审查 P0：用 G1 的审查提示词，把提交号换成 G1 的，结果写进 `docs/review_2.md`。
5. 通过就 `git tag g2`。**这是你周一的退路**：冻结时 `git checkout g2` 一行回到能演的状态。

**G2 不通过的止损（23:30 就要决定，不许拖到周日）：**

- T16 没过：停在 G1 的全绿提交，周日上午只做一件事——把真实 ASR/TTS 换进已经全绿的 mock 管线，前端一律不动。
- 只有 ASR 不行：改成"文字输入 + 真实 TTS"，这正是 `demo.txt` 允许的形态，开场主动说明。
- 真实服务商整体不稳：切 mock 模式演，讲清楚"周五已经用真 key 跑过 ASR/TTS，今天为了稳定用 mock 复现"，并放备份视频。

---

## 第 11 步：周日上午 P1（09:00–13:00）

| 终端 | 卡 | 补充 |
|---|---|---|
| A | T24 评测运行器（**不可砍，第一优先**） | `Run the text set in mock mode and print the summary table.` |
| B | T26 改期 → T22 VAD（**可砍**） | T26：`Reschedule is behind ENABLE_RESCHEDULE; with the flag off, pytest -q must still pass.` |
| C | 先补 13 条用例（第二批 D2），再做 T23 | 补完之后：`If Unihan data cannot be downloaded, skip that part and say so.` |

你：录 15 段评测音频（§16.4），放进 `backend/evalset/audio/`。

**优先级说清楚**：终端 B 那两张卡随时可以停，终端 A 的评测不能停。周一下午面试官真正会看的，是你能不能拿出一张"我测了什么、错在哪一层"的表，而不是你能不能改期。

**G3（13:00）**：`python -m app.eval.run --set text --provider mock` 能出报告，25 条先跑绿。没做完的 P1 卡，关掉开关，不再继续。

---

## 第 12 步：周日下午（13:00–16:00）

1. 你跑 real 模式评测（T25）：
   ```bash
   python -m app.eval.run --set text --provider real --llm <model> --out evalset/results/real_<ts>.json
   python -m app.eval.run --set audio --provider real --out evalset/results/audio_<ts>.json
   ```
   在 `evalset/labels.csv` 里人工标注失败用例属于哪一层。
2. 按评测结果修 bug（用下面的「修 bug 提示词」）。
3. **15:00 Opus 终审 T27**：

```text
/model opus
```

```text
Task card T27 from docs/TECH_PLAN.md §18.5. Do not add features.
Run `pytest -q` and `npm run build` (in frontend/) and paste the real output.
Review `git diff <G2 的提交号>..HEAD` for real problems only (same criteria as docs/review_2.md).
Write docs/known_limits.md from §20.2 and the eval results in evalset/results/: what works, what does not, measured numbers only.
```

4. **16:00 冻结**：之后只改演示中会碰到的 bug。

冻结前最后跑这三条，输出截图存到 `docs/`：

```bash
cd backend && pytest -q
python -m pytest tests/integration/test_demo_script.py -q
cd ../frontend && npm run build
git tag demo && git log --oneline | head -5
```

`git tag demo` 是你周一的安全绳：彩排时改坏了，`git checkout demo` 一行回到能演的状态。冻结之后每一次改动都要先说清楚"是演示路径上的 bug"，否则不动。

---

## 常用提示词

**修 bug**（先用 Sonnet；同一个 bug 失败两次就换 Opus，开新会话）

```text
Bug: <现象，一两句>
Repro: <命令或操作步骤>
Actual: <贴关键的几行输出>
Expected: <应该怎样，引用 TECH_PLAN 的章节，例如 §10.6>
First find the root cause and tell me in 3 lines before changing code.
Then make the smallest fix, add a regression test, rerun the repro, and paste the real output.
```

**模型说「通过了」但没贴输出**

```text
Run the acceptance command now and paste the raw output. Do not summarize it.
```

**模型想改契约或加依赖**

```text
Stop. Do not change the contract or add the dependency. Explain in 3 lines why you need it and what the plan says. I will decide.
```

**模型改了卡外的文件**

```text
You changed files outside this card: <文件>. Explain why. If it was not required by the card, revert only your own change to those files.
```

---

## 演示前（周日晚上、周一早上）

按 `TECH_PLAN.md` §19.1 的清单逐项检查，按 §19.2 的脚本彩排 3 次，录一段备份视频。

**周一 08:30 只检查五样**，别的都不要动：key 余额和限流、网络、耳机与音量、两个窗口（DeskView + Trace/Eval）、备份视频能播。

**现场降级四级阶梯**（从好到差，按顺序掉，每掉一级开场要多一句说明）：

1. 全部真实：ASR + LLM + TTS 都是真服务商。
2. 真实 ASR + 真实 TTS，LLM 换一个更稳的模型。
3. 文字输入 + 真实 TTS：放弃麦克风，保留声音输出。`demo.txt` 完全允许这个形态。
4. 全 mock + 备份视频：明说"周五用真 key 跑过 ASR/TTS，今天为了稳定用 mock 复现"，然后放视频。

**掉到第 3、4 级不是失败，是取舍讲得好不好。** 面试官要看的是"你知道自己掉到哪一级、为什么、代价是什么"，而不是"一次都没掉"。

## 面试时值得拿出来的两样东西

- `docs/build_log.md`：从 `git log --oneline` 抄任务卡提交，配上每张卡的验收命令输出截图，再加 2–3 条"审查意见改掉了什么设计"（来自 `docs/review_1.md`、`review_g1.md`）。**这是 JD 第三条的实物证据。**
- `docs/spike_results.md`：九项实测和服务商选择。**这是 JD 第五条"哪些疑问要先查清楚"的实物证据。**

这两份都是你本来就会产出的副产品，只需要在周日晚上各花十分钟整理，别在面试前现造。
