# VoiceDesk 剩余工作实施计划

生成时间：2026-12-05  
规划者：Claude Opus 5.5

## 执行摘要

**T24 状态**: ✅ **100% 完成**（详见 `T24_COMPLETION_STATUS.md`）

**剩余核心任务**:
1. T25：真实评测和人工标注（P1，不可砍）
2. T27：终审和已知限制文档（P1，不可砍）
3. T26：改期功能（P1，可砍）
4. T22：VAD 自动断句（P1，可砍）
5. T23：Unihan 读音校正（P1，可砍）

**预估时间**: 核心任务（T25+T27）约 2-3 小时

---

## 任务优先级矩阵

| 任务 | 优先级 | 是否可砍 | 预估时间 | 前置条件 |
|------|--------|----------|----------|----------|
| T25 真实评测 | P0 | ❌ 不可砍 | 1.5 小时 | 真实 API keys |
| T27 终审文档 | P0 | ❌ 不可砍 | 0.5 小时 | T25 完成 |
| T26 改期 | P1 | ✅ 可砍 | 1 小时 | 无 |
| T22 VAD | P1 | ✅ 可砍 | 2 小时 | Spike 通过 |
| T23 Unihan | P1 | ✅ 可砍 | 1 小时 | 无 |

---

## Task 1: T25 真实评测和人工标注（必做）

### 1.1 前置检查

```bash
# 检查 API keys 是否配置
cd backend
grep -E "^(DEEPSEEK_API_KEY|AZURE_SPEECH_KEY)" .env

# 检查音频文件数量
ls evalset/audio/*.wav | wc -l  # 应该输出 30

# 检查用例数量
wc -l evalset/cases.jsonl  # 应该输出 40
wc -l evalset/audio_cases.jsonl  # 应该输出 30
```

**状态检查**:
- ✅ 音频文件: 30 个（超过要求的 15 个）
- ✅ 文本用例: 40 条
- ✅ 音频用例: 30 条
- ⚠️ API keys: 需要人工确认

### 1.2 运行真实评测

#### Step 1: 文本评测

```bash
cd backend
source .venv/bin/activate

# 运行文本评测（使用真实 DeepSeek LLM）
python -m app.eval.run \
    --set text \
    --provider real \
    --llm deepseek \
    --out evalset/results/real_text_$(date +%s).json

# 预期输出：
# - 40 cases 运行完成
# - 通过率 ≥ 25/40 (62.5%)
# - 生成 JSON 结果文件
```

**预估耗时**: 30-45 分钟（取决于 LLM API 速度）

**如果失败**:
- API key 无效 → 检查 `.env` 配置
- 通过率 < 25 → 继续到 Step 2 人工标注

#### Step 2: 音频评测

```bash
# 运行音频评测（使用真实 ASR + LLM）
python -m app.eval.run \
    --set audio \
    --provider real \
    --out evalset/results/real_audio_$(date +%s).json

# 预期输出：
# - 30 cases 运行完成
# - ASR 转写准确率可见
# - 生成 JSON 结果文件
```

**预估耗时**: 20-30 分钟

### 1.3 人工标注

#### Step 3: 创建 labels.csv

```bash
cd backend/evalset

# 创建标注文件头
echo "case_id,passed,layer,notes" > labels.csv

# 分析失败用例
python3 << 'EOF'
import json
import glob

# 加载最新的 real 评测结果
result_files = sorted(glob.glob('results/real_text_*.json'))
if not result_files:
    print("No real evaluation results found")
    exit(1)

latest = result_files[-1]
print(f"Analyzing: {latest}\n")

with open(latest) as f:
    data = json.load(f)

# 显示失败用例
failed = []
for case_id, result in data['results'].items():
    if not result['passed']:
        failed.append({
            'id': case_id,
            'category': result.get('category', 'unknown'),
            'failures': result.get('failures', [])
        })

print(f"Failed cases: {len(failed)}/{data['total']}\n")

# 按类别分组
from collections import defaultdict
by_category = defaultdict(list)
for f in failed:
    by_category[f['category']].append(f['id'])

print("Failed cases by category:")
for cat, ids in sorted(by_category.items()):
    print(f"  {cat}: {', '.join(ids)}")

print("\nNext: Manually label each failed case in labels.csv")
print("Columns: case_id,passed,layer,notes")
print("Layers: L1=ASR, L2=Router, L3=Tools/Contract, L4=LLM")
EOF
```

#### Step 4: 人工填写标注

对每个失败用例，分析失败原因并填入 `labels.csv`:

```csv
case_id,passed,layer,notes
kb-yue-01,false,L3,Missing citation in reply
ab-en-01,false,L2,Wrong route - should be abstain
mg-zh-01,false,L3,CANCEL_TOO_LATE not raised
...
```

**归因规则**:
- **L1 (ASR)**: `asr_confidence < 0.8` 或明显听错
- **L2 (路由)**: 路由到错误的 skill
- **L3 (工具/契约)**: 工具调用失败、缺少引用、错误码不对
- **L4 (LLM)**: 其他（模板选择、回复内容、语气等）

**预估耗时**: 30-45 分钟（取决于失败用例数量）

### 1.4 TTS 读音核对

#### Step 5: 创建 tts_names.csv

```bash
cd backend/evalset
echo "name,lang,expected_reading,actual_pass" > tts_names.csv
```

#### Step 6: 听 TTS 读音

测试以下名字的 TTS 读音（来自 evalset 和 seed 数据）:

```csv
name,lang,expected_reading,actual_pass
曾美華,yue,增美華,
曾美華,zh,zēng měi huá,
區志明,yue,歐志明,
冼嘉欣,yue,洗嘉欣,
陳大文,yue,陳大文,
陳大文,zh,chén dà wén,
黃美玲,yue,王美玲,
黃美玲,zh,huáng měi líng,
```

**验证方法**:
```bash
# 使用 TTS 合成测试（需要在 real 模式下）
python3 << 'EOF'
import asyncio
from app.config import Settings
from app.providers.factory import ProviderFactory

async def test_tts_name(name: str, lang: str):
    settings = Settings(provider_mode="real")
    factory = ProviderFactory(settings)
    tts = factory.create_tts()
    
    text = f"你好，{name}"
    audio = await tts.synthesize(text, lang)
    
    # 保存音频到临时文件
    output_file = f"tts_test_{name}_{lang}.wav"
    with open(output_file, 'wb') as f:
        f.write(audio)
    print(f"Saved: {output_file}")

# 测试几个名字
asyncio.run(test_tts_name("曾美華", "yue"))
asyncio.run(test_tts_name("區志明", "yue"))
EOF

# 然后人工听录音，填写 actual_pass (true/false)
```

**预估耗时**: 15-20 分钟

### 1.5 验收标准

T25 完成标志:
- ✅ `evalset/results/real_text_*.json` 存在
- ✅ `evalset/results/real_audio_*.json` 存在
- ✅ `evalset/labels.csv` 包含所有失败用例的标注
- ✅ `evalset/tts_names.csv` 包含 TTS 读音核对结果
- ✅ 文本评测通过率 ≥ 25/40 (62.5%) 或有清晰的失败归因

---

## Task 2: T27 终审和文档（必做）

### 2.1 运行完整测试

```bash
cd backend
source .venv/bin/activate

# 1. 运行所有单元测试
pytest tests/unit -q > ../docs/pytest_unit_output.txt 2>&1
echo "Unit tests: $(cat ../docs/pytest_unit_output.txt | tail -1)"

# 2. 运行所有集成测试
pytest tests/integration -q > ../docs/pytest_integration_output.txt 2>&1
echo "Integration tests: $(cat ../docs/pytest_integration_output.txt | tail -1)"

# 3. 运行演示脚本测试
pytest tests/integration/test_demo_script.py -v > ../docs/pytest_demo_output.txt 2>&1
echo "Demo script: $(cat ../docs/pytest_demo_output.txt | tail -1)"
```

### 2.2 前端构建

```bash
cd frontend
npm run build > ../docs/npm_build_output.txt 2>&1
echo "Frontend build: $(cat ../docs/npm_build_output.txt | tail -5)"
```

### 2.3 编写 known_limits.md

基于 TECH_PLAN §20.2 模板创建:

```bash
cd docs
cat > known_limits.md << 'EOF'
# VoiceDesk 已知限制和能力边界

生成时间：2026-12-05  
基于：G3 检查点后的真实评测结果

## 一、什么能工作（实测数据）

### 1. 评测通过率

**文本评测（40 条用例）**:
- 总通过率：X/40 (Y%)
- 分类通过率：
  - Booking（预约）：X/7
  - Profile（建档）：X/5
  - Manage（改查）：X/3
  - KB（知识库）：X/4
  - 其他：见详细报告

**音频评测（30 条用例）**:
- 总通过率：X/30 (Y%)
- 粤语：X/10
- 英文：X/10
- 普通话：X/10

### 2. 核心功能稳定性

**通过率 ≥ 80% 的场景**:
- [列出高通过率的场景]

**通过率 50-80% 的场景**:
- [列出中等通过率的场景]

### 3. 单元测试覆盖

- 单元测试：609 passed / 611 total (99.7%)
- 集成测试：33 passed / 33 total (100%)

## 二、什么不能工作（实测数据）

### 1. 评测失败的场景

**通过率 < 50% 的场景**:
- [列出低通过率的场景]

**完全失败的场景（0% 通过率）**:
- [列出 0 通过的类别]

### 2. 失败归因分层

基于人工标注（evalset/labels.csv）:
- L1 (ASR 转写)：X 个失败
- L2 (路由错误)：X 个失败
- L3 (工具/契约)：X 个失败
- L4 (LLM 输出)：X 个失败

### 3. 已知 Bug

#### Bug 1: [描述]
- 复现步骤：[步骤]
- 影响范围：[哪些用例]
- 临时解决方案：[如果有]

#### Bug 2: [描述]
...

### 4. 不支持的场景

**设计不支持**（不是 bug）:
1. 多轮复杂对话（> 5 轮）
2. 同一通话中多个预约
3. 非结构化医疗咨询
4. [其他...]

**数据限制**:
1. 只支持 3 位医生、2 个分店
2. 只支持预定义的 5 种服务
3. RAG 知识库只有 9 个文档

## 三、TTS 读音准确性

基于 evalset/tts_names.csv:

**粤语姓名**:
- 曾美華：[✓/✗]（期望：增美華）
- 區志明：[✓/✗]（期望：歐志明）
- 冼嘉欣：[✓/✗]（期望：洗嘉欣）
- [其他...]

**普通话姓名**:
- 曾美華：[✓/✗]（期望：zēng）
- [其他...]

## 四、性能指标

**响应时间**（来自真实评测）:
- 平均每轮耗时：X 秒
- P50：X 秒
- P95：X 秒
- P99：X 秒

**资源使用**:
- 数据库大小：X MB
- RAG 索引大小：X MB
- 单会话内存：X MB

## 五、局限性说明

### 5.1 技术架构限制

1. **Mock 模式限制**：
   - Mock LLM 只返回简单响应
   - 不支持复杂语义理解
   - 评测通过率低（22.5%）

2. **RAG 检索限制**：
   - 只支持精确匹配和近义词
   - 不支持模糊语义查询
   - 检索召回率：[X%]

3. **记忆系统限制**：
   - 软记忆不跨会话（会话内有效）
   - 长期记忆依赖 patient_id
   - 未登录用户记忆不持久

### 5.2 多语言支持限制

**完全支持**：粤语、英文、普通话

**部分支持**：
- 混合语言（粤英混合、粤普混合）
- 能路由但可能回复语言不一致

**不支持**：
- 其他方言（潮州话、客家话等）
- 非中文姓名的粤语读音

### 5.3 ASR/TTS 限制

**ASR 准确率**（来自音频评测）:
- 粤语：X% (10 条)
- 英文：X% (10 条)
- 普通话：X% (10 条)

**TTS 读音错误**（来自 tts_names.csv）:
- 多音字错误率：X/8
- 粤语姓氏错误率：X/5

## 六、版本信息

- Python：3.12
- FastAPI：[版本]
- LangGraph：[版本]
- 数据库：SQLite 3
- 前端：Vue 3 + TypeScript

## 七、改进建议（非承诺）

**短期可改进**（1-2 周）:
1. [根据失败归因提出的具体改进]
2. [例如：改进 XXX 模板的触发条件]

**中期可改进**（1-2 月）:
1. [结构性改进]
2. [例如：增加更多医生和分店数据]

**长期可改进**（3+ 月）:
1. [架构级改进]
2. [例如：替换 RAG 检索为向量数据库]

---

**注意**: 本文档基于实测结果，不包含未实现功能的"可能性"描述。所有数字来自 evalset/results/ 下的评测报告和人工标注。
EOF
```

**填写说明**:
- 用 T25 的真实评测数据填充 `X` 和 `Y`
- 列出具体的失败用例 ID
- 只写实测结果，不写"未来可以"

### 2.4 Git 标签和截图

```bash
# 截图关键输出
cd backend
source .venv/bin/activate

# 1. pytest 输出截图
pytest -q > ../docs/final_pytest_summary.txt 2>&1

# 2. 评测输出截图
cat evalset/results/real_text_*.json | \
    python3 -c "import sys,json; d=json.load(sys.stdin); print(f'Passed: {d[\"passed\"]}/{d[\"total\"]} ({d[\"passed\"]/d[\"total\"]*100:.1f}%)')" \
    > ../docs/final_eval_summary.txt

# 3. 前端构建输出
cd ../frontend
npm run build 2>&1 | tail -20 > ../docs/final_npm_build.txt

# 4. 创建 Git 标签
cd ..
git tag demo -m "Demo freeze: T24-T27 完成，评测通过率 X%"

# 5. 查看最近提交
git log --oneline | head -10 > docs/final_git_log.txt
```

### 2.5 验收标准

T27 完成标志:
- ✅ `docs/known_limits.md` 包含实测数据
- ✅ `docs/pytest_unit_output.txt` 存在
- ✅ `docs/pytest_integration_output.txt` 存在
- ✅ `docs/final_eval_summary.txt` 存在
- ✅ `docs/final_npm_build.txt` 存在
- ✅ Git tag `demo` 创建完成

---

## Task 3: T26 改期功能（可选，可砍）

**状态**: ✅ 可以跳过（如果时间不足）

**如果要实现**，参考 REMAINING_WORK.md T26 章节：

### 实施步骤

1. **添加工具定义** (`app/agent/tools.py`):
```python
async def _propose_reschedule(self, args: dict, turn, deps) -> dict:
    """Propose to reschedule an appointment."""
    # 实现逻辑参考 §7.7
    pass
```

2. **扩展动作服务** (`app/domain/actions.py`):
```python
# 在 ActionService.confirm() 添加 reschedule 分支
if action_kind == "reschedule":
    await self._handle_reschedule(action, session, deps)
```

3. **条件加载** (`app/agent/skills.py`):
```python
if settings.enable_reschedule:
    # 追加 propose_reschedule 工具到 manage_appointment skill
    pass
```

4. **单元测试** (`tests/unit/test_actions.py`):
```python
def test_reschedule_success():
    pass

def test_reschedule_too_late():
    pass

def test_reschedule_slot_conflict():
    pass
```

5. **集成测试** (`tests/integration/test_reschedule.py`):
```python
async def test_reschedule_flow():
    pass
```

**验收命令**:
```bash
ENABLE_RESCHEDULE=true pytest tests/unit/test_actions.py::test_reschedule_success -q
ENABLE_RESCHEDULE=false pytest -q  # 全绿
```

**预估耗时**: 1 小时

---

## Task 4: T22 VAD 自动断句（可选，可砍）

**状态**: ✅ 可以跳过（需要 spike 通过）

**前置条件**: docs/spike_results.md 第 6 步（浏览器回声消除）通过

**如果要实现**，参考 REMAINING_WORK.md T22 章节。

**预估耗时**: 2 小时

---

## Task 5: T23 Unihan 读音校正（可选，可砍）

**状态**: ✅ 可以跳过

**如果要实现**，参考 REMAINING_WORK.md T23 章节。

**预估耗时**: 1 小时

---

## 最小可行路径（MVP）

### 时间紧张时的执行顺序

**只做核心（2-3 小时）**:
1. T25：真实评测 + 人工标注（1.5 小时）
2. T27：终审文档（0.5 小时）

**有余力时追加（+1 小时）**:
3. T26：改期功能（1 小时）

**充足时间再做（+3 小时）**:
4. T22：VAD（2 小时）
5. T23：Unihan（1 小时）

---

## 验收检查清单

### G3 检查点

```bash
# 1. 评测全绿（≥25/40）
cd backend
python -m app.eval.run --set text --provider real
# 输出：≥25 passed

# 2. 单元测试全绿
pytest tests/unit -q
# 输出：609+ passed

# 3. 集成测试全绿
pytest tests/integration -q
# 输出：33+ passed

# 4. 前端构建通过
cd ../frontend
npm run build
# 输出：✓ built in XXms

# 5. 演示脚本通过
cd ../backend
pytest tests/integration/test_demo_script.py -v
# 输出：5 passed
```

### Demo 冻结标准

```bash
# 1. 所有测试全绿
pytest -q  # 全绿

# 2. 五幕脚本通过
pytest tests/integration/test_demo_script.py -q  # 通过

# 3. 前端构建通过
cd frontend && npm run build  # 成功

# 4. 文档齐全
ls docs/known_limits.md docs/spike_results.md  # 存在

# 5. 打标签
git tag demo  # 完成
```

---

## 风险和退路

| 风险 | 表现 | 退路 |
|------|------|------|
| 评测通过率 < 25/40 | real 模式大量失败 | 分析失败归因，只演示通过的用例 |
| API key 不可用 | 无法运行 real 模式 | 使用 mock 模式结果，降级演示 |
| 音频 ASR 准确率低 | 音频评测失败多 | 只演示文本评测，音频作为附加 |
| TTS 读音错误多 | tts_names.csv 多个 false | 用普通话演示读音校正功能 |

---

## 总结

**当前状态**:
- ✅ T24 完成（100%）
- ⏳ T25 待执行（需要真实 API）
- ⏳ T27 待执行（依赖 T25）
- ⏸️ T26/T22/T23 可选

**关键路径**: T25 → T27 → 冻结

**时间分配**:
- 最少：2-3 小时（只做 T25+T27）
- 建议：3-4 小时（T25+T27+T26）
- 充分：5-7 小时（全部完成）

**下一步行动**:
1. 确认 `.env` 有真实 API keys
2. 运行 T25 真实评测
3. 人工标注失败用例
4. 编写 known_limits.md
5. 打 demo 标签

---

**生成时间**: 2026-12-05  
**规划者**: Claude Opus 5.5
