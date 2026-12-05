# VoiceDesk 剩余开发工作清单

> 生成时间：2026-12-05
> 当前状态：已完成 T01–T21（P0 核心功能）
> 本文档：列出所有未完成的开发项（P1 功能、数据内容、测试补充）

---

## 一、P1 核心功能（T22–T27）

### T22：VAD 自动断句和打断（P1，可砍）

**状态**：❌ 未开始

**位置**：`backend/app/audio/vad.py`（新建）、`frontend/src/audio/vad.ts`（新建）

**要做的事**：

1. 前端 VAD：
   - 噪声底计算（开麦后前 500 ms 的 RMS）
   - 开始说话：连续 60 ms 超过阈值，发送 `audio_start` + 200 ms 预录音频
   - 插话打断：助手播放期间连续 200 ms 超过阈值，发送 `barge_in`
   - 说话结束：连续 700 ms 静音，发送 `audio_end`
2. 后端：接收并处理带预录音频的 `audio_start`
3. 开关：`ENABLE_BARGE_IN_VAD`（默认 false）
4. 单元测试：`tests/unit/test_vad.py`（前端逻辑用 Jest 或手动测）
5. 集成测试：`tests/integration/test_vad_auto_send.py`

**验收命令**：`pytest tests/unit/test_vad.py -q` 和手动在浏览器测试 VAD 触发

**依赖**：spike 第 6 步（浏览器回声消除对 Web Audio 是否有效）；spike 未通过时，只在戴耳机时启用

---

### T23：Unihan 读音校正（P1，可砍）

**状态**：❌ 未开始

**位置**：`backend/scripts/build_unihan.py`（新建）、`backend/data/unihan_readings.json`（生成）、`backend/app/domain/names.py`（扩展）

**要做的事**：

1. 写 `build_unihan.py`：
   - 从 Unicode Unihan 数据库下载 `kMandarin` 和 `kCantonese` 读音
   - 生成 `{字: {"mandarin": [...], "cantonese": [...]}}`，读音去掉声调
   - 保存到 `data/unihan_readings.json`
2. 在 `names.py` 的 `resolve_name` 第 3 步加读音对齐：
   - `rem` 和 `unc` 对不上时，按读音（去声调）匹配
   - 匹配上就映射，匹配不上再走规则 3c 和 3d
3. 单元测试：`tests/unit/test_names.py` 加 2 条读音校正用例
4. 下载失败时跳过，记进 trace `unihan_unavailable`

**验收命令**：`python -m scripts.build_unihan && pytest tests/unit/test_names.py::test_unihan_correction -q`

**依赖**：无

---

### T24：评测运行器和用例（P1，**不可砍**）

**状态**：⚠️ **部分完成**（metrics.py 和 calibrate.py 存在，但核心模块缺失）

**缺失的文件**：

1. ❌ `backend/app/eval/run.py`：主运行器
2. ❌ `backend/app/eval/attribute.py`：四层归因逻辑
3. ❌ `backend/evalset/cases.jsonl`：40 条文本用例（D2 第二批 13 条也没写）
4. ❌ `backend/evalset/audio/`：15 段评测音频（人工录制）
5. ❌ `backend/evalset/audio_cases.jsonl`：音频用例元数据
6. ❌ `backend/evalset/labels.csv`：人工标注失败归因
7. ❌ `backend/evalset/tts_names.csv`：TTS 读音人工核对表
8. ❌ `frontend/src/views/EvalView.vue`：评测结果查看页

**要做的事**：

#### `app/eval/run.py`

```python
# 命令行接口：python -m app.eval.run --set text|audio --provider mock|real [--llm model] [--out file]
# 1. 加载 cases.jsonl 或 audio_cases.jsonl
# 2. 对每条用例创建一个临时会话，跑完整轮次
# 3. 收集结果：route、template、tools、action_kind、error_code
# 4. 和用例期望比对（route_expected、template_expected、tools_include、error_code_expected）
# 5. 调用 attribute.py 归因
# 6. 调用 metrics.py 生成摘要
# 7. 保存到 evalset/results/<timestamp>.json
# 8. 打印表格摘要
```

#### `app/eval/attribute.py`

```python
# 四层归因（§16.5）：
# L1 = ASR：asr_confidence < threshold or asr_low_confidence
# L2 = 路由：route != route_expected
# L3 = 工具/契约：error_code in CONTRACT_ERRORS or missing tool
# L4 = LLM：其他
# 返回 {"layer": "L1"|"L2"|"L3"|"L4", "reason": str}
```

#### `evalset/cases.jsonl`

- 第一批 27 条已在计划 §16.2（D2 第一批）
- 第二批 13 条补全到 40 条，覆盖 §16.3 的类别分布
- 每条一行 JSON：`{id, category, user_text, lang, route_expected, template_expected?, tools_include?, error_code_expected?, notes?}`

#### `evalset/audio/`

- 15 段 WAV 文件（16 kHz 单声道），粤语、英文、普通话各 5 段
- 覆盖名字、号码、时间、医生、分店

#### `evalset/audio_cases.jsonl`

- 每条音频对应一行：`{id, audio_file, transcript_expected, ...同 cases.jsonl 的期望字段}`

#### `evalset/labels.csv`

- 人工标注：`case_id,passed,layer,notes`
- T25 跑完 real 模式后填写

#### `evalset/tts_names.csv`

- 人工核对：`name,lang,expected_reading,actual_pass`
- 例如：`曾美華,zh,增美華,true`

#### `frontend/src/views/EvalView.vue`

- GET `/api/eval/results` 返回 `evalset/results/` 下的文件列表
- 点击一个结果，显示：总通过率、各类别通过率、逐条用例（失败的高亮）、四层归因饼图
- 对比两次结果（两个 LLM）

**验收命令**：

```bash
# 文本集 mock 模式
python -m app.eval.run --set text --provider mock
# 应输出：40 cases, X passed, 表格按类别汇总

# 音频集 real 模式（需要先录音）
python -m app.eval.run --set audio --provider real --out evalset/results/audio_$(date +%s).json

# 前端
npm run dev
# 打开 http://localhost:5173/eval，能看到结果列表和详情
```

**依赖**：D2 第二批 13 条用例要先写完；音频由人录制

---

### T25：真实评测和人工标注（人工 + 脚本）

**状态**：❌ 未开始

**要做的事**：

1. 录制 15 段评测音频，放进 `backend/evalset/audio/`
2. 写 `audio_cases.jsonl`
3. 跑真实评测：
   ```bash
   python -m app.eval.run --set text --provider real --llm <model> --out evalset/results/real_<ts>.json
   python -m app.eval.run --set audio --provider real --out evalset/results/audio_<ts>.json
   ```
4. 在 `evalset/labels.csv` 里人工标注失败用例的归因层（L1–L4）
5. 听 TTS 读名字，填 `evalset/tts_names.csv`

**验收标准**：25 条全绿（40 条有余力再补）

**依赖**：T24 完成

---

### T26：改期（P1，可砍）

**状态**：❌ 未开始

**位置**：`backend/app/agent/tools.py`（扩展）、`backend/app/domain/actions.py`（扩展）、`backend/app/agent/templates.py`（已有模板）

**要做的事**：

1. `tools.py` 加 `propose_reschedule` 工具（已在 §7.7 定义参数模型）
2. `actions.py` 的 `ActionService.confirm()` 加 `reschedule` 分支：
   - 检查 `cancel_cutoff_minutes`
   - 更新预约记录的 `start`、`doctor_id`（可选）
3. `skills.py` 的加载器：`ENABLE_RESCHEDULE=true` 时，给 `manage_appointment.md` 追加 `find_available_slots` 和 `propose_reschedule` 工具
4. 单元测试：`tests/unit/test_actions.py` 加 `test_reschedule_*` 3 条
5. 集成测试：`tests/integration/test_reschedule.py`（新建）
6. 开关关闭时，`pytest -q` 必须全绿

**验收命令**：

```bash
ENABLE_RESCHEDULE=true pytest tests/unit/test_actions.py::test_reschedule_success -q
ENABLE_RESCHEDULE=false pytest -q  # 全绿
```

**依赖**：无

---

### T27：终审和已知限制文档（Opus，人工）

**状态**：❌ 未开始

**要做的事**：

1. 跑 `pytest -q` 和 `npm run build`，贴真实输出
2. 审查 G2 以来的 diff：`git diff <G2 提交号>..HEAD`
3. 写 `docs/known_limits.md`（§20.2 模板）：
   - 什么能工作（带数字）
   - 什么不能工作（带数字）
   - 只写实测结果，不写"未来可以"
4. 冻结前截图：`pytest -q`、`test_demo_script.py`、`npm run build` 的输出
5. 打 `git tag demo`

**验收标准**：`known_limits.md` 包含评测通过率、已知 bug、不支持的场景

**依赖**：T25 完成

---

## 二、数据内容卡（D 系列）

### D2 第二批：补全 13 条评测用例

**状态**：❌ 未完成（第一批 27 条已写，第二批 13 条缺失）

**位置**：`backend/evalset/cases.jsonl`

**要做的事**：

追加 13 条用例，使各类别匹配 §16.3 的分布：

| 类别 | 目标数量 | 第一批 | 要补 |
|---|---|---|---|
| `faq` | 6 | 4 | 2 |
| `booking` | 8 | 5 | 3 |
| `manage` | 4 | 3 | 1 |
| `profile` | 6 | 4 | 2 |
| `memory` | 4 | 2 | 2 |
| `clarify` | 4 | 3 | 1 |
| `decline` | 4 | 3 | 1 |
| `adversarial` | 4 | 5 | -1（已超，可不补） |
| **总计** | **40** | **27** | **13** |

**补充原则**：

- 只用 §10.1 和 §10.4 的数据（医生、分店、种子病人）
- 保持演示时段空闲（§10.4 `DEMO_SLOTS`）
- 语言混合约 40% yue, 30% en, 30% zh
- `route`、`template`、`tools_include` 必须可验证（T14/T15 已合并）

**验收命令**：

```bash
# 验证格式
python -c "
import json
with open('backend/evalset/cases.jsonl') as f:
    lines = [json.loads(line) for line in f]
print(f'Total: {len(lines)}')
from collections import Counter
print(Counter(c['category'] for c in lines))
"
# 应输出：Total: 40，各类别计数
```

**依赖**：T14/T15（路由和工具）已完成

---

### D3：粤语核对（人工）

**状态**：❌ 未开始

**要做的事**：

找粤语母语者核对：

1. `backend/app/agent/templates.py` 里所有 `"yue"` 模板的用词和语气
2. `backend/skills/*.md` 里的粤语 examples
3. `backend/evalset/cases.jsonl` 里的粤语用例
4. 危机热线号码（`safety_self_harm` 模板）

**验收标准**：列出修改意见，逐条应用

**依赖**：无

---

### D4：常见姓氏表

**状态**：✅ 已完成（`docs/d4_surnames.md` 和 `data/surname_splits.json` 已生成）

---

## 三、P1 次要功能（可砍）

### 过渡语和预合成

**状态**：❌ 未实现

**位置**：`backend/app/runtime/turn.py`（扩展）

**要做的事**：

1. 工具调用期间播过渡语（`filler_checking`），开关 `ENABLE_FILLER`
2. 启动时预合成固定模板的 TTS，缓存到内存

**验收命令**：手动测试，工具调用时听到「我幫你查一查」

**依赖**：无

---

### 职员页扩展

**状态**：⚠️ 最小版已完成（`StaffView.vue`），扩展功能缺失

**缺失的功能**：

1. 处理状态：转人工记录的 `status` 字段（`open` / `resolved`）
2. 需要核对的名字：`name_resolution.changed_from_heard=true` 的档案
3. 语音确认：`ENABLE_VOICE_CONFIRM=true` 时，复述后要求用户说「確認」

**验收命令**：前端界面能看到待处理转人工和待核对名字

**依赖**：无

---

### 流式 ASR 中间结果

**状态**：❌ 未实现

**位置**：`backend/app/providers/base.py`（扩展）、各 ASR 适配器

**要做的事**：

1. `ASRProvider` 加 `supports_streaming: bool` 和 `transcribe_stream()` 方法
2. 前端显示中间结果（灰色文字）
3. 只在服务商支持时做

**验收命令**：说话时前端实时显示文字（未确认状态）

**依赖**：spike ASR 服务商是否支持流式

---

## 四、测试补充

### 单元测试缺失项

**状态**：⚠️ 大部分已完成（约 540 条测试），但以下模块缺少测试：

1. ❌ `tests/unit/test_eval_run.py`（T24 的 run.py 完成后补）
2. ❌ `tests/unit/test_eval_attribute.py`（T24 的 attribute.py 完成后补）
3. ❌ `tests/unit/test_vad.py`（T22 完成后补）
4. ⚠️ `tests/unit/test_router.py`：需要加 §16.2 每条用例第一句话的断言（T14 要求）
5. ⚠️ `tests/unit/test_templates.py`：需要验证每个键三种语言都有、占位符完整对应
6. ⚠️ `tests/unit/test_seed.py`：需要验证 `DEMO_SLOTS` 保持空闲

**验收命令**：`pytest tests/unit -q`，覆盖率 > 85%

---

### 集成测试缺失项

**当前已有**：

- ✅ `test_ws_hello_text_turn.py`
- ✅ `test_voice_turn_mock.py`
- ✅ `test_barge_in_cancels.py`
- ✅ `test_session_resume.py`
- ✅ `test_demo_script.py`（§19.2 五幕）

**缺失**：

1. ❌ `tests/integration/test_reschedule.py`（T26）
2. ❌ `tests/integration/test_vad_auto_send.py`（T22）
3. ❌ `tests/integration/test_memory_isolation.py`（§16.8 跨病人泄漏必须为 0）

**验收命令**：`pytest tests/integration -q`

---

## 五、文档和演示准备

### 缺失的文档

1. ❌ `docs/known_limits.md`（T27）
2. ❌ `docs/build_log.md`（周日晚上整理）：
   - 任务卡提交历史（`git log --oneline`）
   - 每张卡的验收命令截图
   - 2–3 条审查意见改了什么设计
3. ✅ `docs/spike_results.md`（已完成）

---

### 演示检查清单（§19.1）

**状态**：❌ 未执行

**要做的事**：

1. 检查 key 余额和限流
2. 检查网络、耳机、音量
3. 准备两个窗口：DeskView + Trace/Eval
4. 录备份视频
5. 彩排 3 次（§19.2 五幕脚本）
6. 准备降级四级阶梯说辞

---

## 六、优先级排序（给 Sonnet 的建议）

**按这个顺序做，每完成一项就验收：**

| 顺序 | 任务 | 耗时估算 | 可否跳过 |
|---|---|---|---|
| 1 | **D2 第二批 13 条用例** | 30 分钟 | ❌ 不可跳 |
| 2 | **T24 评测运行器**（run.py + attribute.py） | 2 小时 | ❌ 不可跳 |
| 3 | **T24 EvalView 前端** | 1 小时 | ❌ 不可跳 |
| 4 | **T25 录音 + 真实评测** | 1 小时 | ❌ 不可跳 |
| 5 | **测试补充**（router、templates、seed、memory_isolation） | 1.5 小时 | ⚠️ 优先级高 |
| 6 | **T26 改期** | 1 小时 | ✅ 可砍 |
| 7 | **T27 终审 + known_limits.md** | 30 分钟 | ❌ 不可跳 |
| 8 | **T22 VAD** | 2 小时 | ✅ 可砍 |
| 9 | **T23 Unihan 读音** | 1 小时 | ✅ 可砍 |
| 10 | **D3 粤语核对** | 1 小时（找人） | ⚠️ 建议做 |
| 11 | 过渡语、职员页扩展、流式 ASR | 2 小时 | ✅ 可砍 |

**总计不可跳项：约 6.5 小时纯编码时间**（加上调试和验收，预计 8–10 小时）

---

## 七、验收标准（全部完成后）

### G3 检查点

```bash
# 1. 评测全绿
python -m app.eval.run --set text --provider mock
# 输出：40 cases, ≥25 passed

# 2. 单元测试全绿
pytest tests/unit -q

# 3. 集成测试全绿
pytest tests/integration -q

# 4. 前端构建通过
cd frontend && npm run build

# 5. 演示脚本通过
pytest tests/integration/test_demo_script.py -q
```

### Demo 冻结标准

```bash
# 1. 所有测试全绿
pytest -q

# 2. 五幕脚本通过
pytest tests/integration/test_demo_script.py -q

# 3. 前端构建通过
cd frontend && npm run build

# 4. 文档齐全
ls docs/known_limits.md docs/spike_results.md docs/build_log.md

# 5. 打标签
git tag demo
```

---

## 八、已知风险和退路

| 风险 | 表现 | 退路 |
|---|---|---|
| 评测通过率低于 25/40 | T25 real 模式大量失败 | 只演示通过的用例；标注失败归因层 |
| VAD 回声问题 | spike 第 6 步不通过 | 只在戴耳机时启用；或完全关闭 VAD |
| Unihan 数据下载失败 | `build_unihan.py` 超时 | 跳过读音校正，只用复述确认 |
| 改期与取消冲突 | 状态机复杂 | 关闭 `ENABLE_RESCHEDULE` |
| 粤语 TTS 读音错误 | 曾、區、冼等多音字 | 用普通话演示读音校正 |

---

## 九、给 Sonnet 的具体指令

### 会话 1：评测核心（最高优先级）

```text
Implement the evaluation system in this order:

1. Write the remaining 13 test cases in backend/evalset/cases.jsonl (see §16.3 category distribution, use only data from §10.1 and §10.4, keep DEMO_SLOTS free).

2. Implement backend/app/eval/run.py and backend/app/eval/attribute.py following §16.5 and §16.6. The run module must:
   - Accept CLI args: --set text|audio --provider mock|real [--llm model] [--out file]
   - Load cases.jsonl, run each in a temporary session
   - Compare results to expectations (route, template, tools, error_code)
   - Call attribute.py for 4-layer attribution (L1=ASR, L2=router, L3=contract, L4=LLM)
   - Call metrics.py to generate summary
   - Save to evalset/results/<timestamp>.json and print table

3. Implement frontend/src/views/EvalView.vue:
   - GET /api/eval/results to list result files
   - Display: pass rate, per-category breakdown, per-case details (failures highlighted), 4-layer attribution pie chart
   - Compare two results side-by-side

4. Add HTTP routes in backend/app/api/http.py:
   - GET /api/eval/results → list evalset/results/*.json
   - GET /api/eval/results/<filename> → return JSON content

Acceptance:
python -m app.eval.run --set text --provider mock
# Should output: 40 cases, summary table

Read TECH_PLAN.md §16 and DEV_STEPS.md T24 before coding.
```

---

### 会话 2：测试补充（第二优先级）

```text
Add missing unit and integration tests:

1. tests/unit/test_router.py: add assertions for the first user line of every case in TECH_PLAN §16.2 (card D2 batch 1)

2. tests/unit/test_templates.py: verify every key has all 3 languages (yue, en, zh) and that placeholders match build_vars() output

3. tests/unit/test_seed.py: verify DEMO_SLOTS from §10.4 remain unbooked after seed_db.py

4. tests/integration/test_memory_isolation.py: verify patient A's session cannot retrieve patient B's memories (§16.8 requirement: 0 leaks)

5. tests/unit/test_eval_run.py and test_eval_attribute.py once those modules exist

Acceptance: pytest tests/unit tests/integration -q (all green)
```

---

### 会话 3：改期和 VAD（P1 可砍项）

```text
Implement T26 (reschedule) and T22 (VAD) only if time permits:

T26 Reschedule:
- Add propose_reschedule tool in backend/app/agent/tools.py (params already defined in §7.7)
- Extend ActionService.confirm() to handle reschedule (check cancel_cutoff_minutes, update appointment)
- Loader in skills.py: when ENABLE_RESCHEDULE=true, append find_available_slots and propose_reschedule to manage_appointment.md tools
- Unit tests: test_reschedule_* (3 cases)
- Integration test: tests/integration/test_reschedule.py
- pytest -q must pass with ENABLE_RESCHEDULE=false

T22 VAD:
- Frontend: audio/vad.ts (noise floor, 60ms start threshold, 200ms barge-in threshold, 700ms silence end)
- Backend: accept audio_start with 200ms pre-recording
- Flag: ENABLE_BARGE_IN_VAD (default false)
- Unit tests: tests/unit/test_vad.py
- Integration test: tests/integration/test_vad_auto_send.py

Only proceed if eval system (会话 1) and test coverage (会话 2) are done.
```

---

### 会话 4：终审和文档（收尾）

```text
Task card T27 from docs/TECH_PLAN.md §18.5. Do not add features.

1. Run pytest -q and npm run build (in frontend/), paste real output
2. Review git diff <G2 commit>..HEAD for real problems only (same criteria as docs/review_2.md)
3. Write docs/known_limits.md from §20.2 template:
   - What works (with numbers from eval results)
   - What does not work (with numbers)
   - Known bugs
   - Unsupported scenarios
   - No "future can" statements, only measured facts
4. Take screenshots of pytest -q, test_demo_script.py, npm run build outputs and save to docs/
5. Run: git tag demo && git log --oneline | head -5

Acceptance: known_limits.md exists and contains eval pass rates and measured limitations.
```

---

## 十、时间分配建议（周日一天）

| 时间 | 会话 | 任务 | 验收 |
|---|---|---|---|
| 09:00–12:00 | 会话 1 | D2 第二批 + T24 评测系统 | `python -m app.eval.run --set text --provider mock` 输出 40 条通过率 |
| 12:00–13:00 | 人工 | 录 15 段音频，写 audio_cases.jsonl | `ls evalset/audio/*.wav | wc -l` 输出 15 |
| 13:00–14:00 | 会话 1 | T25 真实评测 + 人工标注 | `evalset/results/real_*.json` 和 `labels.csv` 存在 |
| 14:00–16:00 | 会话 2 | 测试补充 | `pytest tests/unit tests/integration -q` 全绿 |
| 16:00–17:00 | 会话 3（可选） | T26 改期 | `ENABLE_RESCHEDULE=true pytest -q` 通过 |
| 17:00–18:00 | 会话 4 | T27 终审 + known_limits.md | `git tag demo` 完成 |
| 18:00–20:00 | 人工 | 彩排 3 次 + 录备份视频 | 五幕脚本能完整演示 |

**如果周日时间不够**：砍掉会话 3（T26 改期和 T22 VAD），保证评测系统（会话 1）和测试覆盖（会话 2）完成。

---

## 十一、已完成的里程碑（供参考）

✅ **T01–T03**：骨架、协议、工具
✅ **T04–T06**：模板、ASR/TTS 管线、运行时
✅ **T07–T12**：领域逻辑、排班、记忆、RAG
✅ **T13**：Mem0 适配器（如果 spike 通过）
✅ **T14–T16**：路由、工具分派、LangGraph 图
✅ **T17–T19**：前端 WebSocket、UI 组件、音频播放
✅ **T20**：真实服务商适配器（Azure ASR/TTS、DeepSeek LLM、Ollama Embedding）
✅ **T21**：G2 检查点和代码审查

---

## 十二、常见问题

**Q: 为什么不先做 VAD？**  
A: VAD 是 P1 可砍项，而评测是 JD 明确要求的。面试官要看"测了什么、错在哪一层"，不是"能不能免按键"。

**Q: 40 条用例太多了？**  
A: 先跑绿 25 条。40 条全绿的报告比 60 条一半红的强十倍，而且现场可以逐条翻。

**Q: Unihan 数据下载失败怎么办？**  
A: 跳过，记进 `spike_results.md` 的限制一栏。P0 已有复述确认兜底。

**Q: 粤语母语者找不到？**  
A: D3 可以推迟到演示前一天。如果实在没有，就用普通话演示读音校正（曾 → 增）。

**Q: 评测通过率只有 15/40 怎么办？**  
A: 标注失败归因层（L1–L4），讲清楚哪些是 ASR 问题、哪些是路由问题。这本身就是工程能力的证明。

---

**文档结束。把这份清单交给 Sonnet，按会话 1 → 2 → 4 的顺序做（会话 3 时间不够就砍掉）。**
