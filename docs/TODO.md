# VoiceDesk 开发进度 TODO

> 实时更新：多终端并行时追踪各步骤。完成卡或检查点后更新此文件。

---

## 📊 整体进度

| 步骤 | 状态 | 说明 |
|------|------|------|
| 第0–4步 | ✅ 完成 | 方案、服务商选型、spike 脚本 |
| 第5步 T01–T15 | ✅ 完成 | 骨架、协议、providers、领域、ActionService 等 |
| 第6步 T16–T21 | ✅ 完成 | LangGraph 管线、真实/mock 集成、P0 检查点 |
| 第7步 T00 spike | ✅ 实质完成 | `docs/spike_results.md` 已填；G0 决策已写 |
| P1 T22–T26 | ✅ 已合并（默认关） | VAD / filler / calibrate / reschedule 靠环境变量开启 |
| T24 评测 | ✅ mock 40/40 | `backend/evalset/cases.jsonl` 40 条 |
| T25 录音评测 | ⏳ 人工 | 15 段录音 + `labels.csv` |
| T27 冻结文档 | 🟡 部分 | `docs/dev-progresses/known_limits.md` 有快照；主目录可同步 |
| 演示彩排 | ⏳ 待你做 | §19.1 清单 + 备份视频 |

**工程验收（2026-12-07）**：`pytest -q` → **859 passed**, 1 skipped；`npm run build` → 通过。

---

## 🚀 本地全面开展（推荐顺序）

### 1. Mock 演示（零外部 API，先跑通 UI）

```bash
# 终端 1
cd backend && source .venv/bin/activate
# .env 保持 PROVIDER_MODE=mock（默认）
python -m scripts.seed_db --reset
uvicorn app.main:app --port 8000 --reload

# 终端 2
cd frontend && npm run dev
```

浏览器打开 Vite 提示的地址（通常 `http://localhost:5173`）。DeskView 用文字轮次即可验证预约、档案、转人工等。

### 2. Mock 文本评测

```bash
cd backend && source .venv/bin/activate
python -m app.eval.run --provider mock
```

结果写入 `backend/evalset/results/`；前端 Eval 页可对比两次结果。

### 3. Real 语音（面试/demo）

前置（见 `backend/.env.example`）：

- `PROVIDER_MODE=real`
- Azure Speech（ASR/TTS）、DeepSeek（LLM）
- 本机 Ollama：`ollama pull bge-m3`（embedding / LocalMemory）

```bash
python -m scripts.seed_db --reset
python -m scripts.seed_memory   # 若使用软记忆种子
uvicorn app.main:app --port 8000 --reload
```

演示前对照 `docs/TECH_PLAN.md` **§19.1**（耳机、Chrome、额度、`DEMO_NOW` 等）。

### 4. 可选功能开关（默认不影响全量测试）

| 变量 | 作用 |
|------|------|
| `ENABLE_RESCHEDULE=true` | 改期 |
| `ENABLE_FILLER=true` | 过渡语 + 模板预合成 |
| `ENABLE_BARGE_IN_VAD=true` | VAD 自动送段 / 打断（建议戴耳机） |

---

## ⏳ 仍需要你本人完成的事项

- [ ] Spike 实录音：`backend/scripts/spike_audio/` 八个 WAV（见旧 §1a 列表），补全 `spike_results.md` 里 “TODO(user)” 项
- [ ] T25：15 段录音 + 标注；real 模式评测报告归档
- [ ] D3：粤语模板 / skill 示例母语核对（或注明交叉核对方式）
- [ ] 演示：按 §19.2 彩排 3 次，录备份视频
- [ ] （可选）`git tag g0` / `demo` — 仅在你确认冻结后

---

## 🔗 关键文件

| 文件 | 用途 |
|------|------|
| `README.md` | 安装与日常命令 |
| `docs/TECH_PLAN_INDEX.md` | 大文档行号索引 |
| `docs/spike_results.md` | G0 服务商决策 |
| `docs/dev-progresses/known_limits.md` | 能力边界与评测数字 |
| `docs/FINAL_SPRINT_PLAN.md` | P1 并行会话说明 |
| `CLAUDE.md` | AI 会话规则 |

---

## 📝 协作规则（摘要）

- 三终端目录所有权见 `.cursor/rules/voicedesk-dev.mdc`
- 单卡 90 分钟时间盒；验收命令必须真实跑过
- `.env` 永不提交；测试永不调真实服务商

---

**最后更新**: 2026-12-07（同步仓库实测：859 tests + frontend build）