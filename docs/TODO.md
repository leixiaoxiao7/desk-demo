# VoiceDesk 开发进度 TODO

> 实时更新：用于多终端并行开发时追踪各步骤进度。每个模型会话在完成任务卡后更新此文件。

---

## 📊 整体进度

| 步骤 | 状态 | 负责人 | 完成时间 |
|------|------|--------|---------|
| 第0步 | ✅ 完成 | 你 | 2026-12-05 |
| 第1步 | ✅ 完成 | 你 | 2026-12-05 |
| 第2步 | ✅ 完成 | Opus | 2026-12-05 |
| 第3步 | ✅ 完成 | Sonnet | 2026-12-05 |
| 第4步 | ✅ 完成 | Haiku | 2026-12-05 |
| 第5步 | ⏳ 待开始 | — | — |
| 第6步 | ⏳ 待开始 | — | — |
| 第7步 | ⏳ 待开始 | 你 | — |

---

## ⏳ 周五晚间待办（优先级排序）

### 🔴 高优先级 - 今晚必须完成

#### 1. 第7步：Spike 音频录制与测试 - 你负责
**状态**: ⏳ 待开始
**时间**: 周五 22:00–24:00（180分钟）
**前置条件**: 第4步完成 ✅

```
TODO：
[ ] 1a. 录制8个WAV音频文件到 backend/scripts/spike_audio/
    - [ ] yue_name.wav（粤语名字，16kHz单声道）
    - [ ] en_name.wav（英文名字）
    - [ ] zh_name.wav（普通话名字）
    - [ ] yue_number.wav（粤语号码）
    - [ ] en_number.wav（英文号码）
    - [ ] zh_number.wav（普通话号码）
    - [ ] mix1.wav（中英混说句子1）
    - [ ] mix2.wav（中英混说句子2）
    转换命令: afconvert -f WAVE -d LEI16@16000 -c 1 input.m4a output.wav

[ ] 1b. 下载bge-m3模型（可选，当前用nomic-embed也行）
    ollama pull bge-m3

[ ] 1c. 运行spike脚本验证各服务商
    source backend/.venv/bin/activate
    python -m scripts.spike_asr     # 40分钟
    python -m scripts.spike_tts     # 30分钟
    python -m scripts.spike_llm     # 30分钟
    python -m scripts.spike_embed   # 15分钟
    python -m scripts.spike_graph   # 30分钟
    python -m scripts.spike_mem0    # 40分钟（需privacy.filter）

[ ] 1d. 填写 docs/spike_results.md
    - 每个spike脚本输出结果填入对应部分
    
[ ] 1e. G0决策：在spike_results.md最后写下
    - 粤语ASR能用吗？
    - USE_LANGGRAPH=true/false?
    - MEMORY_BACKEND=mem0/local?

[ ] 1f. Git提交
    git add backend/scripts docs/spike_results.md
    git commit -m "T00: spike scripts and results"
```

---

#### 2. 第5、6步：三终端并行工作
**时间**: 周五 20:40–23:30（180分钟）
**说明**: T01→T02→T03 并行 D1→D4→D2 和 spike脚本

| 终端 | 任务 | 模型 | 状态 |
|------|------|------|------|
| A | T01→T02→T03 | Sonnet | ⏳ 待开始 |
| B | spike脚本 | Sonnet | ✅ 已准备 |
| C | D1→D4→D2(27条) | Sonnet | ⏳ 待开始 |

```
TODO (终端A) - T01骨架：
[ ] 创建virtualenv
[ ] 安装requirements
[ ] pytest -q 能跑
[ ] curl localhost:8000/health 返回200
[ ] npm run build 通过
[ ] git commit -m "T01: FastAPI skeleton..."

TODO (终端A) - T02协议：
[ ] protocol/events.py 包含 hello_ack.restored, handoff_created
[ ] protocol/errors.py 包含 SLOT_NOT_OFFERED
[ ] pytest tests/unit/test_frames.py tests/unit/test_events.py -q
[ ] git commit -m "T02: WebSocket protocol..."

TODO (终端A) - T03提供商：
[ ] providers/base.py 完整
[ ] providers/mock.py 完整
[ ] providers/factory.py 完整
[ ] pytest -q 通过
[ ] git commit -m "T03: provider protocols..."

TODO (终端B) - spike脚本：
[ ] ✅ spike_asr.py
[ ] ✅ spike_tts.py
[ ] ✅ spike_llm.py
[ ] ✅ spike_graph.py
[ ] ✅ spike_mem0.py
[ ] ✅ spike_embed.py
[ ] ✅ docs/spike_results.md 模板
[ ] 等待你录音和运行

TODO (终端C) - D1知识库：
[ ] 7个.md文件写入 backend/data/kb/
[ ] 只用clinic.json和§11.1的事实
[ ] 每个文件有"## 中文"和"## English"
[ ] 标记虚构的价格和地址
[ ] git commit -m "D1: knowledge base..."

TODO (终端C) - D4拆字表：
[ ] 扩展 backend/data/surname_splits.json
[ ] 写 docs/d4_surnames.md（120个常见姓氏）
[ ] 20个名字测试行
[ ] git commit -m "D4: surname splits..."

TODO (终端C) - D2用例(27条)：
[ ] backend/evalset/cases.jsonl 写入27条
[ ] 22个示例 + 5个对抗性用例
[ ] 每行JSON格式正确
[ ] git commit -m "D2: 27 eval cases..."
```

---

### 🟡 中优先级 - 周五完成但不紧急

#### 3. 第4步补充 - 可选
**状态**: ✅ 实质完成（需要可选操作）

```
TODO：
[ ] 可选：ollama pull bge-m3（当前用nomic-embed也能跑）
[ ] 可选：去https://speech.microsoft.com/portal/voicegallery试听TTS音色
[ ] 可选：确认Azure账户有余额/免费额度
```

---

## 📋 检查点（Checkpoint）

### G0 检查点 - 周五 23:30–24:00
**负责**: 你
**目标**: spike完成，做出架构决策

```
[ ] spike_results.md 所有项填写完成
[ ] 决定 USE_LANGGRAPH（true/false）
[ ] 决定 MEMORY_BACKEND（mem0/local）
[ ] 决定粤语ASR方案
[ ] git tag g0
```

---

## 🔗 相关文件

- **主文档**: `docs/TECH_PLAN.md`
- **步骤指南**: `docs/DEV_STEPS.md`
- **服务商配置**: `docs/STEP4_PROVIDERS.md`
- **Spike脚本**: `backend/scripts/spike_*.py`
- **Spike结果**: `docs/spike_results.md`
- **配置文件**: `backend/.env`（已创建）

---

## 📝 备注

- **并行原则**: 三终端独立工作区，每张卡自己提交
- **时间盒**: 单卡超90分钟卡住→写progress_文件→清空上下文→换卡
- **提交规范**: 只提交该卡的文件，不用 `git add .`
- **密钥安全**: `.env` 被 `.gitignore` 排除，永不提交

---

**最后更新**: 2026-12-05 Haiku 5.5
**下一次更新时机**: 周六09:00（第8步开始）
