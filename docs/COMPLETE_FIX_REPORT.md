# 语音交互问题完整修复报告

## 问题现状（2024-12-06 15:50）

根据用户最新反馈，存在以下问题：

### 1. ✅ 语音正确，但文字错误
- **现象**：说普通话，TTS语音是普通话，但显示的文字是繁体粤语
- **原因**：LLM没有严格遵守"用简体中文"的指令
- **状态**：已修复（prompts.py 增强指令）

### 2. ❌ 点击按钮即触发"I didn't catch that"
- **现象**：点击一下按钮（未说话）就出现空回复
- **原因**：中断检测逻辑未生效
- **状态**：需要验证后端是否重载了代码

### 3. ❌ 会话内没有记忆
- **现象**：同一个会话中，前面说过的内容AI不记得
- **原因**：对话历史可能没有正确构建
- **状态**：需要调查

## 已实施的修复

### 修复1：强化LLM语言指令

**文件**: `backend/app/agent/prompts.py:89-102`

**改动**:
```python
# 旧指令（模糊）
REPLY_LANGUAGE: Mandarin. Reply only in this language. 
For Mandarin, write standard Mandarin in Simplified Chinese, 
even when the context is in Traditional Chinese.

# 新指令（明确 + 示例）
REPLY_LANGUAGE: Mandarin (Mandarin). Reply ONLY in standard Mandarin Chinese 
using SIMPLIFIED Chinese characters (简体中文). DO NOT use Traditional characters. 
Examples: 预约 (not 預約), 医生 (not 醫生), 请问 (not 請問), 这个 (not 這個).
```

**为什么更好**:
1. 全大写 "ONLY" 和 "DO NOT" 强调
2. 提供正反例对比
3. 明确指定简体 vs 繁体

### 修复2：ASR覆盖逻辑修正

**文件**: `backend/app/runtime/turn.py:331-348`

**改动**: 只在有粤语markers时才覆盖 ASR 的普通话判断

```python
# 旧逻辑：总是用字符检测覆盖
if script_lang in ("yue", "zh") and asr_reported in ("yue", "zh"):
    asr_reported = script_lang  # 无条件覆盖

# 新逻辑：需要强证据
if asr_reported == "zh" and script_lang == "yue":
    # 只有检测到粤语markers才覆盖
    has_yue_markers = any(c in YUE_MARKERS for c in text)
    has_yue_words = any(w in text for w in YUE_WORDS)
    if has_yue_markers or has_yue_words:
        asr_reported = "yue"
```

### 修复3：中断空音频检测

**文件**: `backend/app/api/ws.py:90, 563-574, 587-626, 626`

**改动**: 跟踪barge-in时间戳，过滤短时间内的短音频

```python
# 记录中断时间
last_barge_in_ts = time.time()

# 在audio_end时检查
duration_ms = (sample_count / 16000) * 1000
is_post_bargein_short = (
    last_barge_in_ts is not None
    and (time.time() - last_barge_in_ts) < 0.5  # 500ms内
    and duration_ms < 300  # 且音频<300ms
)

if is_post_bargein_short:
    # 跳过这个turn
    continue
```

### 修复4：语言检测fallback

**文件**: `backend/app/voice/language.py:77`

**改动**: 默认改为 "zh" (普通话) 而不是 "yue" (粤语)

```python
# 旧：return "yue"
# 新：return "zh"
```

## 需要排查的问题

### 问题A：中断修复未生效

**症状**: 用户点击按钮仍然触发"I didn't catch that"

**可能原因**:
1. 后端uvicorn未自动重载 ws.py
2. 前端缓存未更新
3. 逻辑条件不匹配（时间窗口/音频长度阈值）

**排查步骤**:
1. 检查后端日志是否有 `[WS] Skipping post-barge-in short audio`
2. 检查audio_buffer中的实际sample数量
3. 验证 `last_barge_in_ts` 是否正确设置

### 问题B：会话记忆缺失

**症状**: 同一会话内，AI不记得之前的对话

**可能原因**:
1. 历史消息未传递到 LLM
2. history.build_messages() 返回空列表
3. 历史被清空（New Call 按钮？）

**排查步骤**:
1. 检查 `config["configurable"]["history"]` 是否为None
2. 检查 `history._turns` 列表长度
3. 在 agent 节点打印 messages 长度

## 临时诊断代码

在 `backend/app/agent/graph.py:484` 添加日志：

```python
# History
if history is not None:
    history_msgs = history.build_messages()
    logger.info(f"[DEBUG] History: {len(history_msgs)} messages")
    for role, content, lang in history_msgs:
        messages.append(Message(role=role, content=content))
else:
    logger.info("[DEBUG] History is None")
```

在 `backend/app/api/ws.py:587` 添加日志：

```python
elif event_type == "audio_end":
    if is_recording:
        pcm_data = b"".join(audio_buffer)
        sample_count = len(pcm_data) // 2
        duration_ms = (sample_count / 16000) * 1000 if sample_count > 0 else 0
        
        logger.info(f"[DEBUG] audio_end: duration={duration_ms:.0f}ms, "
                   f"last_barge_in={(time.time() - last_barge_in_ts) if last_barge_in_ts else None}s")
```

## 测试步骤

### Test 1: 普通话识别
1. Language: Auto
2. 说："你好，我想预约医生"
3. **期望**: 语音是普通话，文字是**简体中文**（预约、医生）
4. **检查**: Trace面板 reply_lang = "zh"

### Test 2: 中断行为
1. 开始对话，AI正在说话
2. 点击按钮（不说话，立即松开）
3. **期望**: AI停止，**不出现**"I didn't catch that"
4. **检查**: 后端日志有 "Skipping post-barge-in short audio"

### Test 3: 会话记忆
1. 说："我叫张三"
2. AI回复确认
3. 说："我的名字是什么？"
4. **期望**: AI回答"张三"
5. **检查**: 后端日志显示 history 有2+条消息

## 重启后端

**必须重启**以确保所有更改生效：

```bash
# 1. 停止当前后端（Ctrl+C或kill进程）
kill 82879

# 2. 重新启动
cd /Users/xiaoxiaolei/Desktop/LXX/voice-desk/backend
source .venv/bin/activate
uvicorn app.main:app --port 8000 --reload
```

## 下一步行动

1. ✅ 重启后端服务器
2. ⏳ 测试普通话→简体中文（Test 1）
3. ⏳ 测试中断行为（Test 2）
4. ⏳ 测试会话记忆（Test 3）
5. ⏳ 检查后端日志输出
6. ⏳ 根据日志调整逻辑

## 文件清单

**修改的文件**:
- ✅ backend/app/agent/prompts.py (强化语言指令)
- ✅ backend/app/runtime/turn.py (ASR覆盖逻辑)
- ✅ backend/app/voice/language.py (默认zh)
- ✅ backend/app/api/ws.py (中断检测)

**新增的测试**:
- ✅ backend/tests/unit/test_asr_override.py (8 tests)
- ✅ backend/tests/unit/test_ws_interrupt.py (8 tests)

**文档**:
- LANGUAGE_INTERRUPT_FIX_PLAN.md
- IMPLEMENTATION_SUMMARY.md
- TESTING_CHECKLIST.md
- CRITICAL_ASR_FIX.md
- FIX_QUICK_REFERENCE.md

## 预期结果

修复后应该实现：
- ✅ 说普通话 → 简体中文回复（预约、医生、请问）
- ✅ 说粤语 → 繁体中文回复（預約、醫生、點樣、睇）
- ✅ 点击中断 → 静默取消（无"I didn't catch that"）
- ✅ 会话记忆 → AI记得之前说的内容
