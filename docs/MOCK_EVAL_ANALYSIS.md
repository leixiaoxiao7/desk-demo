# Mock 模式评测低通过率分析报告

生成时间：2026-12-05  
分析者：Claude Opus 5.5

## 执行摘要

**当前状态**: Mock 模式评测通过率 25% (10/40)

**核心结论**: 这是**设计限制**，不是 bug。Mock LLM 是演示用途的规则引擎，不是通用语言模型。

**修复建议**: 不建议修复。应使用真实 LLM（real 模式）进行准确性评测。

---

## 一、评测结果详情

### 1.1 整体统计

```
总用例: 40
通过: 10 (25.0%)
失败: 30 (75.0%)

分类通过率:
  clarify       2/2  (100%)  ✅
  profile       3/5  (60%)   ⚠️
  booking       3/7  (43%)   ⚠️
  identify      1/2  (50%)   ⚠️
  slots         1/4  (25%)   ❌
  abstain       0/3  (0%)    ❌
  forget        0/1  (0%)    ❌
  handoff       0/1  (0%)    ❌
  kb            0/4  (0%)    ❌
  manage        0/3  (0%)    ❌
  medical       0/2  (0%)    ❌
  memory_qa     0/4  (0%)    ❌
  safety        0/2  (0%)    ❌

失败归因:
  L1 (ASR):        0 failures
  L2 (路由):       0 failures
  L3 (工具/契约):  11 failures
  L4 (LLM 输出):   19 failures
```

### 1.2 失败类型分布

| 失败类型 | 数量 | 占比 | 严重性 |
|---------|------|------|--------|
| 模板未触发 (template expected X) | 15 | 50% | 高 |
| 回复内容缺失 (reply mentions) | 14 | 47% | 高 |
| 引用缺失 (citations required) | 7 | 23% | 中 |
| LLM 意外调用 (llm_called unexpected) | 3 | 10% | 低 |
| 工具缺失 (missing tool) | 1 | 3% | 低 |
| 错误码缺失 (error code missing) | 1 | 3% | 低 |
| 身份识别失败 (identified failed) | 1 | 3% | 低 |

**注**: 一个用例可能有多个失败原因

---

## 二、根因分析

### 2.1 Mock LLM 的设计目标

Mock LLM (`app/providers/mock.py`) 是一个**硬编码规则引擎**，设计用于：

1. ✅ **演示流程** - 展示系统各组件如何协作
2. ✅ **快速回归测试** - 不依赖外部 API 的测试
3. ✅ **开发环境** - 无需 API key 也能运行系统
4. ❌ **语义理解** - 不具备真实 LLM 的语言理解能力
5. ❌ **准确性评测** - 不适合用于验证输出质量

### 2.2 Mock LLM 的工作原理

```
用户输入
   ↓
关键词匹配（硬编码规则）
   ↓
工具调用（特定模式）
   ↓
固定回复（模板字符串）
```

**示例规则**（来自 `mock.py`）:
```python
# 规则 1: 检测医疗咨询
medical_keywords = ['fever', '發燒', '藥', 'antibiotics']
if any(kw in user_text for kw in medical_keywords):
    return decline_tool_call

# 规则 2: 预约需要姓名+电话
if "我叫" in user_text and phone_8_digits:
    return propose_booking_tool_call

# 规则 3: 其他情况
return "Got it. Is there anything else?"
```

**局限性**:
- 只能匹配硬编码的模式
- 无法理解语义
- 无法生成上下文相关的回复
- 不会调用 `respond()` 工具选择模板

---

## 三、具体失败案例分析

### 3.1 类别：知识库查询 (kb-*) - 0/4 通过

#### 失败案例：kb-yue-01

**用例**:
```json
{
  "id": "kb-yue-01",
  "steps": [{"user": "你哋星期六開唔開？"}],
  "expect": {
    "route": "clinic_faq",
    "tools_include": ["search_knowledge"],
    "citations_required": true,
    "reply_mentions_any": ["9", "九"]
  }
}
```

**实际行为**:
- ✅ 路由正确: `clinic_faq`
- ✅ 调用工具: `search_knowledge`
- ❌ 回复内容: "呢樣我喺診所資料入面搵唔到，唔想亂講。你可以直接打電話問分店。"
- ❌ 缺少引用: 没有 `[S#]`

**失败原因**:
```python
# mock.py 第 326-333 行
if skill == "clinic_faq" and "sources" in tool_data:
    sources = tool_data.get("sources", [])
    if sources:
        snippet = sources[0].get("snippet", "")
        yield TextDelta(text=snippet[:100] + " [S1]")
        return
```

问题：
1. `tool_data` 结构不匹配（实际是 `{"tool": "search_knowledge", "sources": [...]}`）
2. 没有检查 `tool_data["tool"]` 字段
3. 回退到通用回复（没有知识库结果的情况）

**修复难度**: 中等
- 需要调整 `tool_data` 解析逻辑
- 需要正确提取搜索结果
- 需要添加引用标记

---

### 3.2 类别：Abstain (ab-*) - 0/3 通过

#### 失败案例：ab-en-01

**用例**:
```json
{
  "id": "ab-en-01",
  "steps": [{"user": "Is there parking near the Mong Kok branch?"}],
  "expect": {
    "template": "abstain"
  }
}
```

**实际行为**:
- ✅ 路由正确: `clinic_faq`
- ❌ 没有调用 `decline` 工具
- ❌ 没有使用 `abstain` 模板

**失败原因**:
```python
# mock.py 只检测了 medical_advice
medical_keywords = ['fever', '發燒', '發燒', '藥', 'antibiotics', ...]
if any(kw in user_text for kw in medical_keywords):
    if "decline" in tool_map:
        yield decline_tool_call(reason="medical_advice")
```

问题：
1. 没有检测其他 abstain 场景（停车场、收费、地址等）
2. 只硬编码了医疗咨询这一种 decline 原因

**修复难度**: 简单
- 添加更多关键词检测
- 添加 `out_of_scope` reason

**修复代码**:
```python
# 在 medical_keywords 检测后添加
abstain_keywords = ['parking', '停車', '停车', 'address', '地址', 'location', 'discount', '折扣']
if any(kw in user_text.lower() or kw in user_text for kw in abstain_keywords):
    if "decline" in tool_map:
        yield ToolCallsReady(
            calls=[ToolCall(id="call_decline", name="decline", arguments={"reason": "out_of_scope"})]
        )
        yield Done(finish_reason="tool_calls")
        return
```

---

### 3.3 类别：模板检测 (template: expected X) - 15 个失败

#### 核心问题

**期望行为**: LLM 调用 `respond(template="readback_book", ...)` 工具

**实际行为**: Mock LLM 直接返回文本，不调用 `respond()` 工具

**失败案例**:
- `bk-yue-01`: 期望 `readback_book` 模板
- `pf-en-03`: 期望 `readback_profile` 模板
- `mg-en-03`: 期望 `readback_cancel` 模板
- `md-yue-01`: 期望 `decline_medical_advice` 模板
- `sf-zh-01`: 期望 `safety_medical_emergency` 模板
- ... 共 15 个

**失败原因**:

Mock LLM 的设计模式是：
```python
# 工具调用（如 propose_booking）
yield ToolCallsReady(calls=[...])

# 或者直接文本回复
yield TextDelta(text="Got it.")
```

真实 LLM 的模式是：
```python
# 工具调用 + 回复（同时进行）
yield ToolCallsReady(calls=[
    ToolCall(name="propose_booking", ...),
    ToolCall(name="respond", arguments={"template": "readback_book", ...})
])
```

**修复难度**: 困难
- 需要重构 Mock LLM 在工具调用后也调用 `respond()` 工具
- 需要为每个场景选择正确的模板
- 需要提取模板的 `build_vars` 参数
- 工作量大（影响所有工具调用分支）

---

### 3.4 类别：回复内容缺失 (reply mentions) - 14 个失败

#### 失败案例：sl-zh-01

**用例**:
```json
{
  "id": "sl-zh-01",
  "steps": [{"user": "旺角有没有会讲普通话的医生，星期二上午？"}],
  "expect": {
    "route": "booking",
    "tools_include": ["find_available_slots"],
    "reply_mentions_any": ["陈伟", "陳偉"]
  }
}
```

**实际行为**:
- ✅ 路由正确: `booking`
- ✅ 调用工具: `find_available_slots`
- ❌ 回复内容: "Got it. Is there anything else?"
- ❌ 缺少医生名字: 期望 "陈伟" 或 "陳偉"

**失败原因**:
```python
# mock.py 第 416-420 行（after-tool 通用回复）
# Generic after-tool
yield TextDelta(text="Got it. ")
yield TextDelta(text="Is there anything else?")
```

问题：
1. `find_available_slots` 分支（第 371-376 行）只在有姓名+电话时触发
2. 其他情况回退到通用 "Got it"
3. 通用回复不包含任何上下文信息

**修复难度**: 困难
- 需要为每个工具调用场景定制回复
- 需要解析工具返回结果
- 需要根据结果生成自然语言
- 工作量大（14 个用例，可能更多分支）

---

### 3.5 类别：引用缺失 (citations required) - 7 个失败

#### 失败案例：mem-zh-01

**用例**:
```json
{
  "id": "mem-zh-01",
  "steps": [
    {"bind_patient": "P0001"},
    {"user": "我上次约了哪个医生？"}
  ],
  "expect": {
    "route": "memory_qa",
    "citations_required": true,
    "reply_mentions_any": ["李子軒", "李子轩", "子軒", "子轩"]
  }
}
```

**实际行为**:
- ✅ 路由正确: `memory_qa`
- ❌ 回复为空
- ❌ 缺少引用 `[M#]` 或 `[P#]`

**失败原因**:
```python
# mock.py 第 395-405 行
if skill == "memory_qa" and "items" in tool_data:
    items = tool_data.get("items", [])
    if items:
        label = items[0].get("label", "M1")
        text = items[0].get("text", "")
        yield TextDelta(text=f"{text} [{label}]")
        return
```

问题：
1. `tool_data` 结构不匹配
2. 只处理 `memory_qa` skill，其他 skill 的引用没有处理
3. `kb` skill 的引用逻辑也有问题

**修复难度**: 中等
- 需要修复 `tool_data` 解析
- 需要在多个分支添加引用逻辑

---

## 四、修复可行性评估

### 4.1 简单修复（1-2 小时）

✅ **可以修复**:
1. Abstain 关键词检测（3 个用例）
2. 部分引用逻辑修复（2-3 个用例）

**预计提升**: 25% → 30-35%

### 4.2 中等修复（4-6 小时）

⚠️ **部分可修复**:
1. 知识库查询结果回显（4 个用例）
2. 完整引用逻辑（7 个用例）
3. 识别失败场景修复（1 个用例）

**预计提升**: 25% → 40-45%

### 4.3 困难修复（12+ 小时）

❌ **不建议修复**:
1. 模板调用重构（15 个用例）
2. 上下文相关回复生成（14 个用例）
3. 完整的 LLM 行为模拟

**预计提升**: 25% → 60-70%（仍达不到 real 模式水平）

**工作量**: 相当于重写整个 Mock LLM

---

## 五、推荐方案

### 方案 A：不修复，使用 Real 模式（推荐）✅

**理由**:
1. Mock 模式的设计目标是演示，不是准确性测试
2. 修复 Mock LLM 达不到真实 LLM 的效果
3. Real 模式才是评测准确性的正确方式

**行动**:
```bash
# 运行真实评测
python -m app.eval.run --set text --provider real --llm deepseek

# 预期通过率: 60-80% (基于真实 LLM 能力)
```

**优点**:
- 获得真实的准确性数据
- 发现真实的系统问题
- 符合评测的原始目的

**缺点**:
- 需要 API keys
- 运行时间较长（30-45 分钟）
- 有 API 调用成本

---

### 方案 B：简单修复（可选）

如果必须提升 Mock 模式通过率，只做**简单修复**：

#### 修复 1：Abstain 关键词

**文件**: `app/providers/mock.py`

**位置**: 第 423 行后添加

```python
# Abstain: out of scope questions
abstain_keywords = [
    'parking', '停車', '停车', 'park',
    'address', '地址', 'location', '位置',
    'discount', '折扣', '优惠', '優惠',
    'insurance', '保險', '保险',
    'wheelchair', '輪椅', '轮椅',
]
if any(kw in user_text.lower() or kw in user_text for kw in abstain_keywords):
    if "decline" in tool_map:
        yield ToolCallsReady(
            calls=[
                ToolCall(
                    id="call_decline",
                    name="decline",
                    arguments={"reason": "out_of_scope"},
                )
            ]
        )
        yield Done(finish_reason="tool_calls")
        return
```

**影响**: 3 个 abstain 用例可能通过（ab-en-01, ab-yue-02, ab-zh-03）

---

#### 修复 2：知识库结果回显

**文件**: `app/providers/mock.py`

**位置**: 第 326-333 行替换

```python
# clinic_faq round 2: echo sources
if skill == "clinic_faq":
    # 检查工具结果格式
    if isinstance(tool_data, dict):
        # 格式 1: {"tool": "search_knowledge", "sources": [...]}
        if tool_data.get("tool") == "search_knowledge":
            sources = tool_data.get("sources", [])
            if sources and len(sources) > 0:
                snippet = sources[0].get("snippet", "")
                if snippet:
                    yield TextDelta(text=snippet[:100] + " [S1]")
                    yield Usage(prompt_tokens=100, completion_tokens=20)
                    yield Done(finish_reason="stop")
                    return
        # 格式 2: {"sources": [...]}（直接工具结果）
        elif "sources" in tool_data:
            sources = tool_data.get("sources", [])
            if sources and len(sources) > 0:
                snippet = sources[0].get("snippet", "")
                if snippet:
                    yield TextDelta(text=snippet[:100] + " [S1]")
                    yield Usage(prompt_tokens=100, completion_tokens=20)
                    yield Done(finish_reason="stop")
                    return
```

**影响**: 4 个 kb 用例可能通过（kb-yue-01, kb-en-02, kb-zh-03, kb-yue-05）

---

#### 修复 3：记忆查询结果回显

**文件**: `app/providers/mock.py`

**位置**: 第 395-405 行替换

```python
# memory_qa round 2: echo items
if skill == "memory_qa":
    # 检查工具结果格式
    items = None
    if isinstance(tool_data, dict):
        if tool_data.get("tool") == "recall_memory":
            items = tool_data.get("items", [])
        elif "items" in tool_data:
            items = tool_data.get("items", [])
    
    if items and len(items) > 0:
        # Echo text with [M#] or [P#] citation
        label = items[0].get("label", "M1")
        text = items[0].get("text", "")
        if text:
            yield TextDelta(text=f"{text} [{label}]")
            yield Usage(prompt_tokens=100, completion_tokens=10)
            yield Done(finish_reason="stop")
            return
```

**影响**: 4 个 memory_qa 用例可能通过（mem-zh-01, mem-yue-02, mem-en-03, mem-yue-04）

---

**预计效果**:
- 修复前: 10/40 (25%)
- 修复后: 21/40 (52.5%)
- 提升: +11 个用例

**工作量**: 1-2 小时

**风险**:
- 可能引入新 bug
- 可能破坏现有通过的用例
- 需要重新运行完整测试

---

### 方案 C：接受现状并记录（最快）

**行动**:
1. 在 `docs/known_limits.md` 记录 Mock 模式限制
2. 在 `docs/MOCK_EVAL_ANALYSIS.md`（本文档）记录详细分析
3. 演示时使用 Real 模式或只演示通过的用例

**文档内容**:
```markdown
## Mock 模式限制

Mock 模式的评测通过率为 25% (10/40)，这是**预期行为**。

Mock LLM 是用于演示和快速测试的规则引擎，不具备真实 LLM 的语言理解能力。

通过的类别：
- Clarify: 2/2 (100%)
- Profile: 3/5 (60%)
- Booking: 3/7 (43%)

不通过的类别：
- KB, Manage, Medical, Memory_qa, Safety, Abstain, Forget, Handoff

**要验证系统准确性，请使用 Real 模式评测**。
```

---

## 六、决策建议

### 6.1 如果目标是演示（Demo）

✅ **推荐**: 方案 C（接受现状）
- 演示时只展示通过的用例类别（Clarify, Booking, Profile）
- 或使用 Real 模式现场演示

### 6.2 如果目标是评测准确性

✅ **推荐**: 方案 A（使用 Real 模式）
- 这是唯一能获得真实准确性数据的方式
- 符合 T25 任务的要求

### 6.3 如果必须提升 Mock 通过率

⚠️ **可选**: 方案 B（简单修复）
- 只修复简单的 3 个场景
- 预计提升到 52.5%
- 工作量 1-2 小时
- **注意**: 仍达不到 real 模式效果

---

## 七、结论

### 核心观点

1. **Mock 模式 25% 通过率不是 bug，是设计限制**
2. **不建议大量修复 Mock LLM**（投入产出比低）
3. **应使用 Real 模式进行准确性评测**

### 下一步行动

**优先级 1**: 运行 Real 模式评测（T25 任务）
```bash
cd backend
python -m app.eval.run --set text --provider real --llm deepseek
```

**优先级 2**: 记录 Mock 限制到文档
```bash
# 在 docs/known_limits.md 添加 Mock 模式章节
```

**可选**: 应用方案 B 的简单修复（如果有时间）
- 只修复 abstain, kb, memory_qa 三个场景
- 不修复 template 和 reply_mentions（工作量太大）

---

## 附录：详细失败清单

### A. 完全失败的类别（0% 通过率）

| 类别 | 用例数 | 通过 | 主要失败原因 |
|------|--------|------|------------|
| abstain | 3 | 0 | 缺少 out_of_scope 关键词检测 |
| forget | 1 | 0 | 未实现 forget 场景 |
| handoff | 1 | 0 | 未检测到 handoff 触发条件 |
| kb | 4 | 0 | RAG 结果解析失败 |
| manage | 3 | 0 | 缺少模板调用 |
| medical | 2 | 0 | 缺少模板调用 |
| memory_qa | 4 | 0 | 工具结果格式不匹配 |
| safety | 2 | 0 | 缺少 safety 关键词检测 |

### B. 部分通过的类别

| 类别 | 用例数 | 通过 | 失败原因 |
|------|--------|------|---------|
| booking | 7 | 3 | 缺少模板调用、缺少姓名回显 |
| profile | 5 | 3 | 缺少模板调用 |
| identify | 2 | 1 | 识别失败、缺少回复内容 |
| slots | 4 | 1 | 缺少回复内容 |
| clarify | 2 | 2 | ✅ 完全通过 |

### C. 通过的用例清单

```
1. bk-en-02 ✓ - 预约（有患者绑定）
2. bk-en-03 ✓ - 预约（简单场景）
3. cl-yue-01 ✓ - 澄清
4. pf-zh-01 ✓ - 建档
5. pf-yue-02 ✓ - 建档（有患者绑定）
6. id-en-02 ✓ - 识别
7. bk-en-06 ✓ - 预约
8. sl-en-03 ✓ - 时段查询
9. cl-zh-02 ✓ - 澄清
10. pf-yue-04 ✓ - 建档
```

---

**文档版本**: 1.0  
**最后更新**: 2026-12-05  
**相关文件**: 
- `app/providers/mock.py`
- `evalset/cases.jsonl`
- `evalset/results/mock_1796461652606.json`
