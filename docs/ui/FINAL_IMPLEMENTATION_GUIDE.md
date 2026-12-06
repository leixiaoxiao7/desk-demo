# VoiceDesk 双视角实施指南

> **给 Sonnet 的实施指令**：基于 `patient-voice-ai-interaction.svg` 和 `receptionist-ai-monitor.svg` 设计，打通前后端实现双视角语音交互

---

## 一、目标效果

### 演示场景
```
病人端 (左屏/手机):  http://localhost:5173/#/patient/voice?sid=demo001
前台端 (右屏/桌面):  http://localhost:5173/#/reception/monitor?sid=demo001

→ 同一个 session，实时同步
→ 病人说话 → 前台立即看到转写 + Trace + Memory 更新
→ AI 回复 → 两端同时显示文字 + 病人端播放语音
```

### 核心改动
1. **前端**：URL 参数 `?sid=` 解析，共享 session_id
2. **后端**：WebSocket 支持多客户端连接同一 session，广播事件
3. **UI**：两个新视图，复用现有组件

---

## 二、后端改动（P0 核心）

### 2.1 WebSocket 支持 URL 参数

**文件**：`backend/app/api/ws.py`

**改动位置**：第 62-63 行

**现有代码**：
```python
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
```

**改为**：
```python
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, status

@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    sid: str | None = Query(None, description="Session ID for multi-client sharing")
):
    await websocket.accept()
```

**改动位置**：第 174-250 行（hello 消息处理）

**在 `if event_type == "hello":` 块的开头，第 181 行后添加**：

```python
            # Handle hello (must be first message)
            if event_type == "hello":
                if hello_received:
                    await send_error(ErrorCode.BAD_EVENT, "Hello already received")
                    continue

                hello_received = True

                # ===== 新增：优先使用 URL 参数中的 session_id =====
                requested_session_id = sid or payload.session_id
                # ===== 修改结束 =====

                # Check for session resume
                if requested_session_id:
                    existing = _registry.get_detached(requested_session_id)
                    if existing:
                        # Resume session
                        session = existing
                        _registry.register(requested_session_id, session)
                        
                        # ===== 新增：关联此 WebSocket 到 session =====
                        session.outbox.add_websocket(websocket)
                        # ===== 修改结束 =====
                        
                        logger.info(f"Session {requested_session_id} resumed")
                        # ... 其余代码保持不变
```

**说明**：
- `sid` 参数来自 URL `?sid=xxx`
- 优先使用 URL 参数，否则使用 hello 消息中的 `session_id`
- 向后兼容：没有 URL 参数时，行为与现在一致

---

### 2.2 Outbox 支持多 WebSocket 连接

**文件**：`backend/app/runtime/outbox.py`

**改动位置**：第 1-30 行（整个 Outbox 类）

**现有代码**（大致结构）：
```python
class Outbox:
    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None

    async def send_json(self, data: dict):
        await self._queue.put(("json", data))

    async def send_bytes(self, data: bytes):
        await self._queue.put(("bytes", data))

    async def _worker(self):
        while True:
            msg_type, data = await self._queue.get()
            if msg_type == "json":
                await self.websocket.send_json(data)
            elif msg_type == "bytes":
                await self.websocket.send_bytes(data)
```

**改为**：
```python
class Outbox:
    """Outbox manages sending messages to multiple WebSocket clients."""

    def __init__(self, websocket: WebSocket | None = None):
        """Initialize outbox.
        
        Args:
            websocket: Initial WebSocket (optional for multi-client mode).
        """
        self._websockets: list[WebSocket] = [websocket] if websocket else []
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None

    def add_websocket(self, ws: WebSocket):
        """Add a WebSocket client to this outbox."""
        if ws not in self._websockets:
            self._websockets.append(ws)
            logger.info(f"Added WebSocket to outbox (total: {len(self._websockets)})")

    def remove_websocket(self, ws: WebSocket):
        """Remove a WebSocket client from this outbox."""
        if ws in self._websockets:
            self._websockets.remove(ws)
            logger.info(f"Removed WebSocket from outbox (remaining: {len(self._websockets)})")

    async def send_json(self, data: dict):
        """Queue a JSON message for all connected clients."""
        await self._queue.put(("json", data))

    async def send_bytes(self, data: bytes):
        """Queue a binary message for all connected clients."""
        await self._queue.put(("bytes", data))

    async def _worker(self):
        """Background worker that broadcasts messages to all clients."""
        while True:
            msg_type, data = await self._queue.get()
            
            dead_sockets = []
            for ws in self._websockets:
                try:
                    if msg_type == "json":
                        await ws.send_json(data)
                    elif msg_type == "bytes":
                        await ws.send_bytes(data)
                except Exception as e:
                    logger.error(f"Failed to send to WebSocket: {e}")
                    dead_sockets.append(ws)
            
            # Clean up dead connections
            for ws in dead_sockets:
                self.remove_websocket(ws)
            
            self._queue.task_done()

    def start(self):
        """Start the outbox worker."""
        if self._task is None:
            self._task = asyncio.create_task(self._worker())

    def stop(self):
        """Stop the outbox worker."""
        if self._task:
            self._task.cancel()
            self._task = None
```

**说明**：
- `_websockets` 从单个变成列表
- `send_json` 和 `send_bytes` 广播给所有连接
- 自动清理断开的连接

---

### 2.3 WebSocket 断开时移除连接

**文件**：`backend/app/api/ws.py`

**改动位置**：第 584-586 行（finally 块）

**现有代码**：
```python
    finally:
        # Detach session (keep it for resume)
        if session:
            await _registry.detach(session.state.session_id)
```

**改为**：
```python
    finally:
        # Remove this WebSocket from the outbox
        if session:
            session.outbox.remove_websocket(websocket)
            
            # Only detach if no more clients connected
            if len(session.outbox._websockets) == 0:
                await _registry.detach(session.state.session_id)
                logger.info(f"Session {session.state.session_id} detached (no clients)")
```

**说明**：
- 移除断开的 WebSocket
- 只有当所有客户端都断开时，才 detach session

---

## 三、前端改动（P0 核心）

### 3.1 URL 参数解析 session_id

**文件**：`frontend/src/state/session.ts`

**改动位置**：第 103-107 行

**现有代码**：
```typescript
const SESSION_ID_KEY = "voicedesk_session_id";

// Generate or restore session_id
let sessionId = sessionStorage.getItem(SESSION_ID_KEY);
if (!sessionId) {
  sessionId = crypto.randomUUID();
  sessionStorage.setItem(SESSION_ID_KEY, sessionId);
}
```

**改为**：
```typescript
const SESSION_ID_KEY = "voicedesk_session_id";

/**
 * Get or create session ID, with URL parameter priority.
 */
function getOrCreateSessionId(): string {
  // 1. Priority: URL parameter ?sid=xxx (for monitoring mode)
  const urlParams = new URLSearchParams(window.location.search);
  const urlSessionId = urlParams.get('sid');
  
  if (urlSessionId) {
    console.log('[Session] Using session from URL:', urlSessionId);
    return urlSessionId;
  }
  
  // 2. Otherwise: sessionStorage or generate new
  let storedId = sessionStorage.getItem(SESSION_ID_KEY);
  if (!storedId) {
    storedId = crypto.randomUUID();
    sessionStorage.setItem(SESSION_ID_KEY, storedId);
    console.log('[Session] Created new session:', storedId);
  } else {
    console.log('[Session] Restored session from storage:', storedId);
  }
  
  return storedId;
}

let sessionId = getOrCreateSessionId();

// Export session ID
export function getSessionId(): string {
  return sessionId;
}

// Determine current role based on route
export function getSessionRole(): 'patient' | 'receptionist' | 'debug' {
  const hash = window.location.hash;
  if (hash.includes('/patient')) return 'patient';
  if (hash.includes('/reception')) return 'receptionist';
  return 'debug';
}
```

**说明**：
- URL 参数 `?sid=` 优先级最高
- 病人端自动生成，前台端通过 URL 加入
- 导出 `getSessionId()` 和 `getSessionRole()` 供视图使用

---

### 3.2 路由配置

**文件**：`frontend/src/main.ts`

**改动位置**：在现有路由对象中添加

**现有代码**：
```typescript
const routes: Record<string, Component> = {
  "/admin": AdminView,
  "/doctor": DoctorView,
  "/reception": ReceptionistView,
  "/patient": PatientView,
  "/desk": DeskView,
  "/staff": StaffView,
  "/eval": EvalView,
};
```

**改为**：
```typescript
import PatientVoiceView from "./views/PatientVoiceView.vue";
import ReceptionistMonitorView from "./views/ReceptionistMonitorView.vue";

const routes: Record<string, Component> = {
  "/admin": AdminView,
  "/doctor": DoctorView,
  "/reception": ReceptionistView,
  "/reception/monitor": ReceptionistMonitorView,  // 新增：前台监控
  "/patient": PatientView,
  "/patient/voice": PatientVoiceView,             // 新增：病人语音
  "/desk": DeskView,
  "/staff": StaffView,
  "/eval": EvalView,
};
```

---

## 四、前端视图实现

### 4.1 PatientVoiceView.vue（病人语音界面）

**文件**：`frontend/src/views/PatientVoiceView.vue`（新建）

**参考设计**：`docs/ui/patient-voice-ai-interaction.svg`

**关键元素**：
1. **顶部栏**：VoiceDesk logo + 语言切换（粤/普/EN）+ 连接状态
2. **对话卡片**：
   - 显示最近 5 条消息
   - 用户消息：右对齐，深青色背景（#0f766e）
   - AI 消息：左对齐，浅绿色背景（#eaf7f4）+ 语音播放进度条
   - 文字输入框（底部）
3. **大圆语音按钮**（主交互）：
   - 位置：中央，直径 148px（外圈 168px）
   - 渐变背景：`#25aa95` → `#087268`
   - 状态：idle（蓝绿）/ recording（脉冲动画）/ speaking（波形动画）
   - 文字："点按说话" + 提示"也可以直接输入文字 · 支持粤语/普通话/EN"
4. **预约卡片**（待确认）：
   - 白色卡片 + 阴影
   - 日历图标 + 日期时间 + 医生/科室/地点
   - [确认预约] 按钮（深青色）+ [修改时间] 按钮（白底青边）
5. **快捷操作**：横向滚动的 chip 按钮（预约门诊/改约/查报告/联系前台）
6. **底部 Tab Bar**：首页（激活）/ 预约 / 语音 / 病历 / 我的

**核心代码骨架**：
```vue
<template>
  <div class="patient-voice-view">
    <!-- Header -->
    <header class="voice-header">
      <div class="logo">
        <div class="icon-box"></div>
        <h1>VoiceDesk</h1>
      </div>
      <div class="status">
        <span class="dot online"></span>
        <span class="text">已连接</span>
      </div>
      <div class="lang-selector">
        <button :class="{ active: langMode === 'yue' }" @click="setLang('yue')">粤</button>
        <button :class="{ active: langMode === 'zh' }" @click="setLang('zh')">普</button>
        <button :class="{ active: langMode === 'en' }" @click="setLang('en')">EN</button>
      </div>
    </header>

    <h2 class="page-title">AI 预约助手</h2>

    <!-- Conversation Card -->
    <div class="conversation-card">
      <div class="card-header">
        <span class="title">对话</span>
        <span class="status"><span class="dot online"></span> AI 在线</span>
      </div>
      <div class="messages">
        <div
          v-for="msg in recentMessages"
          :key="msg.id"
          :class="['message', msg.role]"
        >
          <div class="bubble">{{ msg.text }}</div>
          <span class="meta">{{ msg.meta }}</span>
        </div>
        
        <!-- AI Audio Playing Status -->
        <div v-if="state.phase === 'speaking'" class="audio-status">
          <div class="waveform">
            <div v-for="i in 12" :key="i" class="bar" :style="{ animationDelay: `${i * 0.1}s` }"></div>
          </div>
          <span class="text">正在播放</span>
          <span class="time">{{ audioProgress }}</span>
        </div>
      </div>
      
      <!-- Text Input -->
      <div class="text-input-row">
        <input
          v-model="textInput"
          placeholder="输入文字..."
          @keyup.enter="sendText"
        />
        <button class="send-btn" @click="sendText">➤</button>
      </div>
    </div>

    <!-- Voice Circle Button -->
    <div class="voice-zone">
      <button
        class="voice-circle"
        :class="voiceState"
        @pointerdown="startVoice"
        @pointerup="stopVoice"
      >
        <svg class="mic-icon" viewBox="0 0 32 42">
          <rect x="8" y="0" width="16" height="28" rx="8" fill="none" stroke="currentColor" stroke-width="3"/>
          <path d="M2 19c0 18 28 18 28 0M16 36v8M9 44h14" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
        </svg>
      </button>
      <p class="hint-main">点按说话</p>
      <p class="hint-sub">也可以直接输入文字 · 支持粤语 / 普通话 / EN</p>
    </div>

    <!-- Appointment Card (if pending action) -->
    <div v-if="state.pending" class="appointment-card">
      <div class="card-icon">
        <svg viewBox="0 0 24 24"><!-- 日历图标 --></svg>
      </div>
      <div class="card-content">
        <p class="tag">待确认 · 预约</p>
        <h3 class="datetime">{{ state.pending.datetime }}</h3>
        <p class="details">{{ state.pending.details }}</p>
      </div>
      <div class="card-actions">
        <button class="btn-confirm" @click="confirmAction">确认预约</button>
        <button class="btn-modify" @click="modifyAction">修改时间</button>
      </div>
    </div>

    <!-- Quick Actions -->
    <div class="quick-actions">
      <button v-for="action in quickActions" :key="action" @click="quickAsk(action)">
        {{ action }}
      </button>
    </div>

    <!-- Tab Bar -->
    <nav class="tab-bar">
      <button class="tab active">
        <svg class="icon"><!-- 首页图标 --></svg>
        <span>首页</span>
      </button>
      <button class="tab">
        <svg class="icon"><!-- 预约图标 --></svg>
        <span>预约</span>
      </button>
      <button class="tab">
        <svg class="icon"><!-- 语音图标 --></svg>
        <span>语音</span>
      </button>
      <button class="tab">
        <svg class="icon"><!-- 病历图标 --></svg>
        <span>病历</span>
      </button>
      <button class="tab">
        <svg class="icon"><!-- 我的图标 --></svg>
        <span>我的</span>
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId, getWSClient } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";

const langMode = ref("auto");
const textInput = ref("");
const quickActions = ["预约门诊", "改约", "查报告", "联系前台"];

// Recent 5 messages
const recentMessages = computed(() => state.conversation.slice(-5));

// Voice button state
const voiceState = computed(() => {
  if (audioCapture.isRecording) return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "processing") return "processing";
  return "idle";
});

const audioProgress = computed(() => {
  // TODO: 实际播放进度
  return "0:03 / 0:08";
});

function setLang(lang: string) {
  langMode.value = lang;
  const ws = getWSClient();
  ws.send("set_lang_mode", { lang_mode: lang });
}

async function startVoice(event: PointerEvent) {
  const button = event.currentTarget as HTMLButtonElement;
  button.setPointerCapture(event.pointerId);
  
  // Barge-in if AI is speaking
  if (state.phase === "speaking") {
    audioPlayer.stop();
    getWSClient().send("barge_in", { turn_no: state.currentTurn.turnNo });
  }
  
  await audioCapture.startRecording(state.currentTurn.turnNo || 0);
}

function stopVoice() {
  audioCapture.stopRecording();
}

function sendText() {
  if (!textInput.value.trim()) return;
  const ws = getWSClient();
  ws.send("text_input", { text: textInput.value });
  textInput.value = "";
}

function quickAsk(action: string) {
  textInput.value = action;
  sendText();
}

function confirmAction() {
  if (!state.pending) return;
  const ws = getWSClient();
  ws.send("action_confirm", { action_id: state.pending.action_id });
}

function modifyAction() {
  // TODO: 修改时间逻辑
  console.log("修改时间");
}

onMounted(async () => {
  await connectSession();
  await audioCapture.initialize();
  await audioPlayer.initialize();
  console.log(`[PatientVoice] Connected to session: ${getSessionId()}`);
});

onUnmounted(() => {
  if (audioCapture.isRecording) {
    audioCapture.cancelRecording();
  }
});
</script>

<style scoped>
/* 参考 patient-voice-ai-interaction.svg 的配色和布局 */
.patient-voice-view {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  max-width: 390px;
  margin: 0 auto;
  background: linear-gradient(135deg, #dcf3ed 0%, #f8fbfa 55%, #edf6f4 100%);
  font-family: Inter, "PingFang SC", "Microsoft YaHei", sans-serif;
}

.voice-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1.375rem 1.375rem 0.5rem;
}

.logo {
  display: flex;
  align-items: center;
  gap: 0.6875rem;
}

.icon-box {
  width: 2rem;
  height: 2rem;
  background: #0f766e;
  border-radius: 0.5625rem;
  position: relative;
}

.icon-box::before,
.icon-box::after {
  content: "";
  position: absolute;
  background: #fff;
  border-radius: 0.21875rem;
}

.icon-box::before {
  width: 0.4375rem;
  height: 1.375rem;
  top: 0.3125rem;
  left: 0.78125rem;
}

.icon-box::after {
  width: 1.375rem;
  height: 0.4375rem;
  top: 0.78125rem;
  left: 0.3125rem;
}

.logo h1 {
  font-size: 1.3125rem;
  font-weight: 750;
  color: #0b534c;
  margin: 0;
}

.status {
  display: flex;
  align-items: center;
  gap: 0.3125rem;
}

.dot {
  width: 0.25rem;
  height: 0.25rem;
  border-radius: 50%;
}

.dot.online {
  background: #10b981;
}

.status .text {
  font-size: 0.65625rem;
  color: #6f8581;
}

.lang-selector {
  display: flex;
  gap: 0.3125rem;
  padding: 0.1875rem;
  background: #fff;
  border: 1px solid #d4e4e0;
  border-radius: 0.90625rem;
}

.lang-selector button {
  padding: 0.3125rem 0.5rem;
  border: none;
  background: transparent;
  font-size: 0.71875rem;
  font-weight: 750;
  color: #92a29f;
  cursor: pointer;
  border-radius: 0.5rem;
}

.lang-selector button.active {
  color: #0f766e;
  background: rgba(15, 118, 110, 0.08);
}

.page-title {
  margin: 0.9375rem 1.375rem 0.625rem;
  font-size: 1.6875rem;
  font-weight: 760;
  color: #112d29;
}

.conversation-card {
  margin: 0 1.125rem 1.875rem;
  padding: 1.5625rem 1.25rem;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 1.5rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1rem;
}

.card-header .title {
  font-size: 0.8125rem;
  font-weight: 750;
  color: #112d29;
}

.card-header .status {
  display: flex;
  align-items: center;
  gap: 0.3125rem;
  font-size: 0.625rem;
  color: #6f8581;
}

.messages {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-bottom: 1rem;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.message.user {
  align-items: flex-end;
}

.message.user .bubble {
  background: #0f766e;
  color: #fff;
  border-radius: 1.0625rem 1.0625rem 0.25rem 1.0625rem;
}

.message.assistant .bubble {
  background: #eaf7f4;
  border: 1px solid #c6e4dd;
  border-radius: 1.125rem 1.125rem 1.125rem 0.25rem;
}

.bubble {
  padding: 0.75rem 1rem;
  font-size: 0.84375rem;
  font-weight: 620;
  max-width: 80%;
  word-wrap: break-word;
}

.meta {
  margin-top: 0.25rem;
  font-size: 0.53125rem;
  color: #6f8581;
}

.audio-status {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.5rem 0.75rem;
  background: #edf8f5;
  border-radius: 0.75rem;
}

.waveform {
  display: flex;
  gap: 0.375rem;
  align-items: flex-end;
  height: 1.4375rem;
}

.waveform .bar {
  width: 0.15625rem;
  background: #29ad98;
  border-radius: 0.0625rem;
  animation: wave 1s infinite ease-in-out;
}

@keyframes wave {
  0%, 100% { height: 0.5rem; }
  50% { height: 1.4375rem; }
}

.audio-status .text {
  font-size: 0.65625rem;
  font-weight: 700;
  color: #0f766e;
}

.audio-status .time {
  margin-left: auto;
  font-size: 0.625rem;
  color: #7e928e;
}

.text-input-row {
  display: flex;
  gap: 0.625rem;
  padding: 0.5rem 0.8125rem;
  background: #f8faf9;
  border: 1px solid #d9e5e2;
  border-radius: 0.78125rem;
}

.text-input-row input {
  flex: 1;
  border: none;
  background: transparent;
  font-size: 0.71875rem;
  color: #112d29;
  outline: none;
}

.text-input-row input::placeholder {
  color: #92a29f;
}

.send-btn {
  width: 1.3125rem;
  height: 1.3125rem;
  border: none;
  background: #0f766e;
  color: #fff;
  border-radius: 50%;
  font-size: 0.875rem;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.voice-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin: 2rem 0;
}

.voice-circle {
  position: relative;
  width: 9.25rem;
  height: 9.25rem;
  border: none;
  border-radius: 50%;
  background: linear-gradient(135deg, #25aa95 0%, #087268 100%);
  box-shadow: 0 0.5rem 0.75rem rgba(8, 118, 107, 0.28);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: transform 0.2s;
}

.voice-circle::before {
  content: "";
  position: absolute;
  inset: -0.6875rem;
  border: 0.5rem solid rgba(43, 180, 158, 0.16);
  border-radius: 50%;
}

.voice-circle::after {
  content: "";
  position: absolute;
  inset: -1.375rem;
  border: 0.625rem solid rgba(43, 180, 158, 0.08);
  border-radius: 50%;
}

.voice-circle:active {
  transform: scale(0.95);
}

.voice-circle.recording {
  animation: pulse 1s infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.05); }
}

.voice-circle.speaking {
  animation: speaking 0.8s infinite;
}

@keyframes speaking {
  0%, 100% { transform: scale(1); }
  25% { transform: scale(1.08); }
  75% { transform: scale(0.95); }
}

.mic-icon {
  width: 2rem;
  height: 2.625rem;
  color: #fff;
  z-index: 1;
}

.hint-main {
  margin: 1.0625rem 0 0.3125rem;
  font-size: 1.0625rem;
  font-weight: 760;
  color: #112d29;
}

.hint-sub {
  margin: 0;
  font-size: 0.65625rem;
  color: #6f8581;
}

.appointment-card {
  margin: 0 1.125rem 1.5rem;
  padding: 1.125rem;
  background: #fff;
  border-radius: 1.25rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
  display: flex;
  gap: 0.75rem;
}

.card-icon {
  width: 2.1875rem;
  height: 2.1875rem;
  background: #e5f6f2;
  border-radius: 0.6875rem;
  display: flex;
  align-items: center;
  justify-content: center;
}

.card-icon svg {
  width: 1.0625rem;
  height: 1.0625rem;
  stroke: #0f766e;
  stroke-width: 1.6;
}

.card-content {
  flex: 1;
}

.tag {
  font-size: 0.6875rem;
  font-weight: 750;
  color: #0f766e;
  margin: 0 0 0.3125rem;
}

.datetime {
  font-size: 0.90625rem;
  font-weight: 760;
  color: #112d29;
  margin: 0 0 0.375rem;
}

.details {
  font-size: 0.65625rem;
  color: #6f8581;
  margin: 0;
}

.card-actions {
  display: flex;
  gap: 0.625rem;
  margin-top: 0.625rem;
}

.btn-confirm,
.btn-modify {
  padding: 0.5rem 1.25rem;
  border-radius: 0.78125rem;
  font-size: 0.6875rem;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-confirm {
  background: #0f766e;
  color: #fff;
  border: none;
}

.btn-modify {
  background: #fff;
  color: #0f766e;
  border: 1px solid #0f766e;
}

.quick-actions {
  display: flex;
  gap: 0.5rem;
  padding: 0 1.5rem 1.5rem;
  overflow-x: auto;
  scrollbar-width: none;
}

.quick-actions::-webkit-scrollbar {
  display: none;
}

.quick-actions button {
  padding: 0.5rem 1rem;
  background: #fff;
  border: 1px solid #d8e6e3;
  border-radius: 0.875rem;
  font-size: 0.65625rem;
  color: #425b57;
  white-space: nowrap;
  cursor: pointer;
}

.tab-bar {
  display: flex;
  justify-content: space-around;
  padding: 0.75rem 0;
  background: rgba(255, 255, 255, 0.97);
  border-top: 1px solid #dce8e6;
  margin-top: auto;
}

.tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
  border: none;
  background: transparent;
  color: #91a29f;
  cursor: pointer;
}

.tab.active {
  color: #0f766e;
  font-weight: 700;
}

.tab .icon {
  width: 1.125rem;
  height: 1.125rem;
}

.tab span {
  font-size: 0.59375rem;
}
</style>
```

---

### 4.2 ReceptionistMonitorView.vue（前台监控界面）

**文件**：`frontend/src/views/ReceptionistMonitorView.vue`（新建）

**参考设计**：`docs/ui/receptionist-ai-monitor.svg`

**关键元素**：
1. **顶部栏**：Logo + Session ID + 时长 + 来电人 + [结束通话] 按钮
2. **三栏布局**：
   - **左栏（来电队列）**：262px 宽，深青色背景（#0e8176 → #075f58）
     - 活跃通话（白色卡片 + 左侧红色条）
     - 排队中（半透明白色卡片）
     - 已转接（灰色卡片）
     - 底部统计：进行中/已完成/转接中/失败
   - **中栏（当前通话）**：636px 宽
     - 实时对话（滚动区域）
     - AI 音频状态（波形动画）
     - 待确认操作（ActionCard）
     - 快捷操作：接管对话/转人工/加标注/结束通话
     - 前台消息输入（接管后启用）
   - **右栏（AI 透视）**：470px 宽
     - Tab 切换：Trace / Memory / Sources
     - Trace: 本轮处理链路（ASR/实体/LLM/RAG/TTS）
     - Memory: 本次更新（黄色背景高亮）
     - Sources: 知识库引用（置信度）
     - 服务健康：ASR/LLM/TTS/Memory 状态
3. **底部状态栏**：连接状态 + 后端地址 + Session ID + 延迟 + 同步提示

**核心代码骨架**：
```vue
<template>
  <div class="monitor-view">
    <!-- Top Bar -->
    <header class="monitor-header">
      <div class="logo">
        <div class="icon-box"></div>
        <h1>VoiceDesk 前台工作台</h1>
      </div>
      <div class="session-info">
        <div class="info-box">
          <span class="dot online"></span>
          <div class="text">
            <small>SESSION</small>
            <strong>{{ sessionId }}</strong>
          </div>
        </div>
        <div class="info-box">
          <svg class="icon-clock"><!-- 时钟图标 --></svg>
          <strong>{{ formatDuration(sessionDuration) }}</strong>
        </div>
        <div class="info-box caller">
          <div class="avatar">{{ callerInitial }}</div>
          <strong>{{ callerName }} · {{ language }}</strong>
        </div>
        <button class="btn-end" @click="endCall">结束通话</button>
      </div>
    </header>

    <div class="monitor-body">
      <!-- Left: Call Queue -->
      <aside class="queue-sidebar">
        <div class="sidebar-header">
          <h2>来电队列</h2>
          <span class="badge">{{ callQueue.length }} 通</span>
        </div>

        <div
          v-for="call in callQueue"
          :key="call.sessionId"
          :class="['queue-item', call.status, { active: call.sessionId === sessionId }]"
          @click="switchSession(call.sessionId)"
        >
          <div class="side-bar" :class="call.status"></div>
          <div class="caller-avatar">{{ call.callerInitial }}</div>
          <span class="status-dot" :class="call.status"></span>
          <div class="call-info">
            <strong>{{ call.caller }}</strong>
            <small>{{ formatDuration(call.duration) }} · {{ call.language }}</small>
            <p class="intent">{{ call.intent }}</p>
            <span v-if="call.status === 'active'" class="ai-badge">AI 接听中</span>
            <span v-if="call.status === 'queued'" class="queue-time">等候 {{ formatDuration(call.queueTime) }}</span>
            <span v-if="call.status === 'transferred'" class="transfer-info">医生接手</span>
          </div>
          <button v-if="call.status === 'queued'" class="btn-answer">接听</button>
        </div>

        <div class="sidebar-actions">
          <button class="btn-refresh">刷新队列</button>
          <button class="btn-view-all">查看全部</button>
        </div>

        <div class="stats">
          <h3>今日统计</h3>
          <div class="stat-item">
            <span class="dot active"></span>
            <span class="label">进行中</span>
            <strong class="value">{{ stats.active }}</strong>
          </div>
          <div class="stat-item">
            <span class="dot completed"></span>
            <span class="label">已完成</span>
            <strong class="value">{{ stats.completed }}</strong>
          </div>
          <div class="stat-item">
            <span class="dot transferred"></span>
            <span class="label">转接中</span>
            <strong class="value">{{ stats.transferred }}</strong>
          </div>
          <div class="stat-item">
            <span class="dot failed"></span>
            <span class="label">失败</span>
            <strong class="value">{{ stats.failed }}</strong>
          </div>
        </div>

        <div class="metrics">
          <div class="metric">
            <small>平均响应</small>
            <strong>1.2s</strong>
          </div>
          <div class="metric">
            <small>接通率</small>
            <strong>98.6%</strong>
          </div>
        </div>
      </aside>

      <!-- Middle: Current Call -->
      <main class="conversation-main">
        <div class="main-header">
          <h2>当前通话</h2>
          <span v-if="state.phase === 'speaking'" class="ai-status">
            <span class="dot online"></span> AI 正在回复
          </span>
        </div>

        <div class="conversation-box">
          <div class="box-header">
            <span class="title">实时对话</span>
            <span class="meta">自动滚动 · Turn {{ state.currentTurn.turnNo }}</span>
          </div>
          <div class="messages">
            <!-- 复用 ConversationPanel 组件或自己实现 -->
            <div
              v-for="msg in state.conversation"
              :key="msg.id"
              :class="['message', msg.role]"
            >
              <div class="bubble">{{ msg.text }}</div>
              <span class="meta">{{ msg.role === 'user' ? 'VOICE 00:03' : 'AUDIO 00:08' }}</span>
            </div>

            <!-- Audio Status -->
            <div v-if="state.phase === 'speaking'" class="audio-playing">
              <svg class="icon-speaker"><circle cx="9" cy="9" r="9" fill="#0f766e"/></svg>
              <div class="waveform">
                <div v-for="i in 12" :key="i" class="bar"></div>
              </div>
              <span class="text">正在播放</span>
              <span class="time">2.3s / 5.1s</span>
            </div>
          </div>
        </div>

        <div class="pending-action" v-if="state.pending">
          <h3>待确认操作</h3>
          <div class="action-card">
            <div class="side-bar warning"></div>
            <div class="card-icon">
              <svg><!-- 日历图标 --></svg>
            </div>
            <div class="card-content">
              <p class="tag">预约确认</p>
              <h4>{{ state.pending.datetime }}</h4>
              <p class="details">{{ state.pending.details }}</p>
            </div>
            <div class="card-actions">
              <button class="btn-write" @click="confirmAction">写入档案</button>
              <button class="btn-modify" @click="modifyAction">修改</button>
              <button class="btn-reject" @click="rejectAction">拒绝</button>
            </div>
          </div>
        </div>

        <div class="quick-actions">
          <h3>快捷操作</h3>
          <div class="action-buttons">
            <button class="btn-takeover" :class="{ active: isTakenOver }" @click="takeOver">
              接管对话
            </button>
            <button class="btn-transfer" @click="transfer">转人工</button>
            <button class="btn-annotate" @click="annotate">加标注</button>
            <button class="btn-end-danger" @click="endCall">结束通话</button>
          </div>
        </div>

        <div v-if="isTakenOver" class="takeover-input">
          <p class="label">前台消息（接管后发送并朗读）</p>
          <div class="input-row">
            <input
              v-model="takeoverMessage"
              placeholder="输入消息替代 AI..."
              @keyup.enter="sendTakeoverMessage"
            />
            <button class="btn-send" @click="sendTakeoverMessage">发送并朗读</button>
          </div>
        </div>
      </main>

      <!-- Right: AI Insight -->
      <aside class="insight-sidebar">
        <div class="sidebar-header">
          <h2>AI 透视</h2>
          <span class="health-status">
            <span class="dot online"></span> 全链路正常
          </span>
        </div>

        <div class="tabs">
          <button
            v-for="tab in tabs"
            :key="tab"
            :class="{ active: activeTab === tab }"
            @click="activeTab = tab"
          >
            {{ tab }}
          </button>
        </div>

        <div class="tab-content">
          <!-- Trace Panel -->
          <div v-show="activeTab === 'Trace'" class="trace-panel">
            <div class="panel-header">
              <h3>本轮处理链路</h3>
              <span class="turn-badge">Turn {{ state.currentTurn.turnNo }}</span>
            </div>
            <div v-if="currentTrace" class="trace-data">
              <div class="trace-row">
                <span class="key">asr_lang</span>
                <span class="value">{{ currentTrace.asr_lang }}</span>
              </div>
              <div class="trace-row">
                <span class="key">asr_confidence</span>
                <span class="value">{{ currentTrace.asr_confidence }}</span>
              </div>
              <div class="trace-row">
                <span class="key">doctor_resolved</span>
                <span class="value success">{{ currentTrace.doctor_resolved }}</span>
              </div>
              <div class="trace-row">
                <span class="key">slot_available</span>
                <span class="value success">{{ currentTrace.slot_available }}</span>
              </div>
              <div class="trace-row">
                <span class="key">llm_latency</span>
                <span class="value">{{ currentTrace.llm_latency }}</span>
              </div>
              <div class="trace-row">
                <span class="key">tts_latency</span>
                <span class="value">{{ currentTrace.tts_latency }}</span>
              </div>
            </div>
            <div class="pipeline-status">
              <span class="dot online"></span>
              <span class="text">ASR - Entity - LLM - RAG - TTS</span>
            </div>
          </div>

          <!-- Memory Panel -->
          <div v-show="activeTab === 'Memory'" class="memory-panel">
            <div class="panel-header">
              <h3>Memory · 本次更新</h3>
              <span class="new-badge">{{ memoryUpdates.length }} 项新增</span>
            </div>
            <div v-for="item in memoryUpdates" :key="item.key" class="memory-item">
              <span class="dot new"></span>
              <span class="label">{{ item.label }}</span>
              <span class="value">{{ item.value }}</span>
            </div>
          </div>

          <!-- Sources Panel -->
          <div v-show="activeTab === 'Sources'" class="sources-panel">
            <div class="panel-header">
              <h3>Sources · 知识库引用</h3>
            </div>
            <div v-for="(source, i) in state.sources" :key="source.id" class="source-item">
              <span class="source-label">S{{ i + 1 }}</span>
              <span class="source-text">{{ source.title }} / {{ source.file }}</span>
              <span class="source-score">{{ source.score }}</span>
            </div>
          </div>
        </div>

        <div class="health-monitor">
          <h3>服务健康</h3>
          <div class="health-items">
            <div class="health-item">
              <span class="dot online"></span>
              <span class="label">ASR 0.9s</span>
            </div>
            <div class="health-item">
              <span class="dot online"></span>
              <span class="label">LLM 1.2s</span>
            </div>
            <div class="health-item">
              <span class="dot online"></span>
              <span class="label">TTS 0.8s</span>
            </div>
            <div class="health-item">
              <span class="dot online"></span>
              <span class="label">Memory</span>
            </div>
          </div>
          <div class="health-bar">
            <div class="health-fill" :style="{ width: '92%' }"></div>
          </div>
        </div>
      </aside>
    </div>

    <!-- Status Bar -->
    <footer class="status-bar">
      <span class="dot online"></span>
      <span class="text">已连接</span>
      <span class="text muted">后端 ws://localhost:8000</span>
      <span class="text muted">Session {{ sessionId }}</span>
      <span class="text muted">延迟 45ms</span>
      <span class="text muted sync-hint">同一会话 · 病人端实时同步</span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId, getWSClient } from "../state/session";

const sessionId = ref(getSessionId());
const sessionDuration = ref(0);
const isTakenOver = ref(false);
const takeoverMessage = ref("");
const activeTab = ref("Trace");
const tabs = ["Trace", "Memory", "Sources"];

// Mock call queue
const callQueue = ref([
  {
    sessionId: sessionId.value,
    caller: "王女士",
    callerInitial: "王",
    duration: 154,
    language: "粤语",
    status: "active",
    intent: "意图：预约陈医生",
  },
  {
    sessionId: "demo002",
    caller: "李先生",
    callerInitial: "李",
    duration: 0,
    queueTime: 42,
    language: "English",
    status: "queued",
    intent: "咨询疫苗 · 等候 00:42",
  },
  {
    sessionId: "demo003",
    caller: "陈小姐",
    callerInitial: "陈",
    duration: 0,
    language: "普通话",
    status: "transferred",
    intent: "查询报告 · 医生接手",
  },
]);

const stats = ref({
  active: 1,
  completed: 12,
  transferred: 2,
  failed: 0,
});

const callerName = computed(() => {
  return callQueue.value.find((c) => c.sessionId === sessionId.value)?.caller || "未知";
});

const callerInitial = computed(() => {
  return callQueue.value.find((c) => c.sessionId === sessionId.value)?.callerInitial || "?";
});

const language = computed(() => {
  return callQueue.value.find((c) => c.sessionId === sessionId.value)?.language || "-";
});

const currentTrace = computed(() => {
  return state.traces.length > 0 ? state.traces[state.traces.length - 1] : null;
});

const memoryUpdates = computed(() => {
  // Filter recently updated memory items
  return [
    { key: "lang_pref", label: "偏好语言", value: "粤语" },
    { key: "preferred_doctor", label: "常看医生", value: "DOC001" },
  ];
});

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function switchSession(sid: string) {
  console.log("[Monitor] Switch to session:", sid);
  // TODO: 重新连接到新 session
}

function takeOver() {
  isTakenOver.value = true;
  console.log("[Monitor] Taking over conversation");
}

function sendTakeoverMessage() {
  if (!takeoverMessage.value.trim()) return;
  const ws = getWSClient();
  ws.send("text_input", { text: takeoverMessage.value });
  takeoverMessage.value = "";
}

function transfer() {
  console.log("[Monitor] Transfer to human");
}

function annotate() {
  const note = prompt("记录特殊情况:");
  if (note) {
    console.log("[Monitor] Added note:", note);
  }
}

function endCall() {
  if (confirm("确定结束此通话？")) {
    // TODO: 发送 session_end 事件
    console.log("[Monitor] Ended call");
  }
}

function confirmAction() {
  if (!state.pending) return;
  const ws = getWSClient();
  ws.send("action_confirm", { action_id: state.pending.action_id });
}

function modifyAction() {
  console.log("[Monitor] Modify action");
}

function rejectAction() {
  if (!state.pending) return;
  const ws = getWSClient();
  ws.send("action_cancel", { action_id: state.pending.action_id });
}

onMounted(async () => {
  await connectSession();
  console.log(`[Monitor] Monitoring session: ${sessionId.value}`);

  // Update session duration
  setInterval(() => {
    sessionDuration.value++;
  }, 1000);
});
</script>

<style scoped>
/* 参考 receptionist-ai-monitor.svg 的配色和布局 */
.monitor-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f3f7f6;
  font-family: Inter, "PingFang SC", "Microsoft YaHei", sans-serif;
}

.monitor-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1.25rem 1.5rem;
  background: linear-gradient(90deg, #eaf7f4 0%, #fff 50%, #f6fbfa 100%);
  border-bottom: 1px solid #dce8e5;
}

.logo {
  display: flex;
  align-items: center;
  gap: 0.875rem;
}

.icon-box {
  width: 2.5rem;
  height: 2.5rem;
  background: #0f766e;
  border-radius: 0.75rem;
  position: relative;
}

.icon-box::before,
.icon-box::after {
  content: "";
  position: absolute;
  background: #fff;
  border-radius: 0.25rem;
}

.icon-box::before {
  width: 0.5rem;
  height: 1.75rem;
  top: 0.375rem;
  left: 1rem;
}

.icon-box::after {
  width: 1.75rem;
  height: 0.5rem;
  top: 1rem;
  left: 0.375rem;
}

.logo h1 {
  font-size: 1.4375rem;
  font-weight: 750;
  color: #102a26;
  margin: 0;
}

.session-info {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.info-box {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.625rem 0.875rem;
  background: #fff;
  border: 1px solid #dbe8e5;
  border-radius: 0.75rem;
}

.info-box .text {
  display: flex;
  flex-direction: column;
}

.info-box small {
  font-size: 0.625rem;
  color: #78908b;
}

.info-box strong {
  font-size: 0.75rem;
  font-weight: 700;
  color: #173d37;
}

.info-box.caller {
  gap: 0.5rem;
}

.info-box .avatar {
  width: 1.625rem;
  height: 1.625rem;
  background: #d9efe9;
  color: #0f766e;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.6875rem;
  font-weight: 800;
}

.btn-end {
  padding: 0.625rem 1.25rem;
  background: #fff5f5;
  border: 1px solid #ef9b9b;
  border-radius: 0.75rem;
  color: #c73737;
  font-size: 0.78125rem;
  font-weight: 700;
  cursor: pointer;
}

.monitor-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

.queue-sidebar {
  width: 16.375rem;
  background: linear-gradient(135deg, #0e8176 0%, #075f58 100%);
  padding: 1.25rem;
  overflow-y: auto;
  color: #fff;
  box-shadow: 0 0.3125rem 0.5625rem rgba(23, 75, 67, 0.09);
  border-radius: 1.375rem;
  margin: 0.75rem 0 0.75rem 1.25rem;
}

.sidebar-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1.25rem;
}

.sidebar-header h2 {
  font-size: 1.0625rem;
  font-weight: 750;
  margin: 0;
}

.sidebar-header .badge {
  padding: 0.3125rem 0.75rem;
  background: rgba(255, 255, 255, 0.15);
  border-radius: 0.75rem;
  font-size: 0.65625rem;
  color: #dcfff8;
}

.queue-item {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 0.625rem;
  padding: 1rem 0.875rem;
  margin-bottom: 0.75rem;
  background: #fff;
  border-radius: 1rem;
  cursor: pointer;
  transition: all 0.2s;
}

.queue-item.active {
  background: #fff;
  box-shadow: 0 0.25rem 0.5rem rgba(23, 75, 67, 0.15);
}

.queue-item:not(.active) {
  background: rgba(255, 255, 255, 0.96);
}

.queue-item .side-bar {
  position: absolute;
  left: 0;
  top: 0;
  width: 0.3125rem;
  height: 100%;
  border-radius: 0.15625rem 0 0 0.15625rem;
}

.queue-item .side-bar.active {
  background: #54d6bd;
}

.queue-item .side-bar.queued {
  background: #f59e0b;
}

.queue-item .side-bar.transferred {
  background: #94a3b8;
}

.caller-avatar {
  width: 2.125rem;
  height: 2.125rem;
  background: #dff6f1;
  color: #0f766e;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.75rem;
  font-weight: 800;
  flex-shrink: 0;
}

.status-dot {
  position: absolute;
  top: 1.125rem;
  right: 0.9375rem;
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
}

.status-dot.active {
  background: #ef4444;
}

.status-dot.queued {
  background: #f59e0b;
}

.status-dot.transferred {
  background: #94a3b8;
}

.call-info {
  flex: 1;
  color: #173d37;
}

.call-info strong {
  font-size: 0.875rem;
  font-weight: 750;
}

.call-info small {
  display: block;
  margin-top: 0.3125rem;
  font-size: 0.6875rem;
  color: #6a817c;
}

.call-info .intent {
  margin: 0.5rem 0;
  font-size: 0.6875rem;
  color: #536c67;
}

.call-info .ai-badge,
.call-info .queue-time,
.call-info .transfer-info {
  display: inline-block;
  padding: 0.25rem 0.5rem;
  font-size: 0.625rem;
  font-weight: 700;
  border-radius: 0.625rem;
}

.call-info .ai-badge {
  background: #e9f8f5;
  color: #0f766e;
}

.call-info .queue-time {
  background: rgba(245, 158, 11, 0.1);
  color: #d98b0b;
}

.call-info .transfer-info {
  background: rgba(148, 163, 184, 0.1);
  color: #57739b;
}

.btn-answer {
  padding: 0.5rem 1rem;
  background: #0f766e;
  color: #fff;
  border: none;
  border-radius: 0.75rem;
  font-size: 0.65625rem;
  font-weight: 700;
  cursor: pointer;
  flex-shrink: 0;
}

.sidebar-actions {
  display: flex;
  gap: 0.625rem;
  margin: 1.5rem 0;
}

.sidebar-actions button {
  flex: 1;
  padding: 0.5625rem;
  background: rgba(255, 255, 255, 0.12);
  border: 1px solid rgba(255, 255, 255, 0.24);
  border-radius: 0.75rem;
  color: #fff;
  font-size: 0.6875rem;
  font-weight: 650;
  cursor: pointer;
}

.stats {
  margin-top: 1.5rem;
  padding-top: 1.5rem;
  border-top: 1px solid rgba(255, 255, 255, 0.2);
}

.stats h3 {
  font-size: 0.875rem;
  font-weight: 750;
  margin: 0 0 1rem;
}

.stat-item {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 0.875rem;
  font-size: 0.6875rem;
}

.stat-item .dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
}

.stat-item .dot.active {
  background: #5ee8c8;
}

.stat-item .dot.completed {
  background: #bff8e9;
}

.stat-item .dot.transferred {
  background: #ffd47a;
}

.stat-item .dot.failed {
  background: #ff9b9b;
}

.stat-item .label {
  flex: 1;
  color: #dcfff8;
}

.stat-item .value {
  font-size: 0.9375rem;
  font-weight: 800;
  color: #fff;
}

.metrics {
  display: flex;
  gap: 1.125rem;
  margin-top: 1.25rem;
  padding: 0.9375rem;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 0.875rem;
}

.metric {
  flex: 1;
}

.metric small {
  display: block;
  font-size: 0.625rem;
  color: #aef4e5;
  margin-bottom: 0.3125rem;
}

.metric strong {
  font-size: 0.9375rem;
  font-weight: 750;
  color: #fff;
}

.conversation-main {
  flex: 1;
  padding: 1.5rem;
  overflow-y: auto;
}

.main-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1.25rem;
}

.main-header h2 {
  font-size: 1.0625rem;
  font-weight: 750;
  color: #102a26;
  margin: 0;
}

.ai-status {
  display: flex;
  align-items: center;
  gap: 0.4375rem;
  padding: 0.5rem 0.875rem;
  background: #e8f8f4;
  border-radius: 0.84375rem;
  font-size: 0.65625rem;
  font-weight: 700;
  color: #0f766e;
}

.conversation-box {
  padding: 1.25rem;
  background: #f8fbfa;
  border: 1px solid #e0eae8;
  border-radius: 1.0625rem;
  margin-bottom: 1.5rem;
}

.box-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1rem;
}

.box-header .title {
  font-size: 0.75rem;
  font-weight: 700;
  color: #42625c;
}

.box-header .meta {
  font-size: 0.625rem;
  color: #899b98;
}

.messages {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.message {
  display: flex;
  flex-direction: column;
}

.message.user {
  align-items: flex-end;
}

.message.user .bubble {
  background: #0f766e;
  color: #fff;
  border-radius: 1rem 1rem 0.25rem 1rem;
}

.message.assistant {
  align-items: flex-start;
}

.message.assistant .bubble {
  background: #fff;
  border: 1px solid #dbe8e5;
  border-left: 0.25rem solid #2bb49e;
  border-radius: 1rem 1rem 1rem 0.25rem;
}

.bubble {
  padding: 0.875rem 1.125rem;
  font-size: 0.84375rem;
  font-weight: 600;
  max-width: 75%;
  word-wrap: break-word;
}

.message .meta {
  margin-top: 0.3125rem;
  font-size: 0.59375rem;
  color: #829691;
}

.audio-playing {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5625rem 0.875rem;
  background: #edf8f5;
  border-radius: 0.75rem;
}

.waveform {
  display: flex;
  gap: 0.375rem;
  align-items: flex-end;
  height: 1.125rem;
}

.waveform .bar {
  width: 0.15625rem;
  background: #29ad98;
  border-radius: 0.0625rem;
  animation: wave 1s infinite ease-in-out;
}

@keyframes wave {
  0%, 100% { height: 0.3125rem; }
  50% { height: 1.125rem; }
}

.audio-playing .text {
  font-size: 0.65625rem;
  font-weight: 700;
  color: #0f766e;
}

.audio-playing .time {
  margin-left: auto;
  font-size: 0.625rem;
  color: #7e928e;
}

.pending-action {
  margin-bottom: 1.5rem;
}

.pending-action h3 {
  font-size: 0.9375rem;
  font-weight: 750;
  color: #102a26;
  margin: 0 0 0.9375rem;
}

.action-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
  padding: 1.3125rem;
  background: #fff;
  border: 1px solid #d8e6e3;
  border-radius: 1.0625rem;
}

.action-card .side-bar {
  position: absolute;
  left: 0;
  top: 0;
  width: 0.375rem;
  height: 100%;
  border-radius: 0.1875rem 0 0 0.1875rem;
}

.action-card .side-bar.warning {
  background: #f59e0b;
}

.card-icon {
  width: 2.375rem;
  height: 2.375rem;
  background: #fff3d9;
  border-radius: 0.6875rem;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.card-content {
  flex: 1;
}

.card-content .tag {
  font-size: 0.65625rem;
  font-weight: 800;
  color: #0f766e;
  margin: 0 0 0.375rem;
}

.card-content h4 {
  font-size: 1.0625rem;
  font-weight: 760;
  color: #152e2a;
  margin: 0 0 0.5rem;
}

.card-content .details {
  font-size: 0.75rem;
  color: #5e7772;
  margin: 0;
}

.card-actions {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.card-actions button {
  padding: 0.5rem 1.25rem;
  border-radius: 0.75rem;
  font-size: 0.71875rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
}

.btn-write {
  background: #0f766e;
  color: #fff;
  border: none;
}

.btn-modify {
  background: #fff;
  color: #0f766e;
  border: 1px solid #0f766e;
}

.btn-reject {
  background: #fff;
  color: #5e7772;
  border: 1px solid #d9e5e3;
}

.quick-actions h3 {
  font-size: 0.875rem;
  font-weight: 750;
  color: #102a26;
  margin: 0 0 0.75rem;
}

.action-buttons {
  display: flex;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.action-buttons button {
  padding: 0.75rem 1.5rem;
  border-radius: 0.8125rem;
  font-size: 0.71875rem;
  font-weight: 700;
  cursor: pointer;
}

.btn-takeover {
  background: #0f766e;
  color: #fff;
  border: none;
}

.btn-takeover.active {
  background: #0a5a52;
}

.btn-transfer,
.btn-annotate {
  background: #fff;
  color: #385a54;
  border: 1px solid #d7e4e1;
}

.btn-end-danger {
  background: #fff6f6;
  color: #c84141;
  border: 1px solid #efb0b0;
}

.takeover-input {
  margin-top: 1rem;
}

.takeover-input .label {
  font-size: 0.6875rem;
  font-weight: 700;
  color: #607873;
  margin: 0 0 0.5rem;
}

.input-row {
  display: flex;
  gap: 0.75rem;
}

.input-row input {
  flex: 1;
  padding: 0.875rem;
  background: #f7faf9;
  border: 1px solid #d8e5e2;
  border-radius: 0.875rem;
  font-size: 0.75rem;
  color: #112d29;
  outline: none;
}

.input-row input::placeholder {
  color: #93a39f;
}

.btn-send {
  padding: 0 1.5rem;
  background: #dfe8e6;
  color: #78908b;
  border: none;
  border-radius: 0.875rem;
  font-size: 0.71875rem;
  font-weight: 700;
  cursor: pointer;
}

.insight-sidebar {
  width: 29.375rem;
  background: #fff;
  padding: 1.25rem;
  overflow-y: auto;
  box-shadow: 0 0.3125rem 0.5625rem rgba(23, 75, 67, 0.09);
  border-radius: 1.375rem;
  margin: 0.75rem 1.25rem 0.75rem 0;
}

.insight-sidebar .sidebar-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1rem;
}

.insight-sidebar h2 {
  font-size: 1.0625rem;
  font-weight: 750;
  color: #102a26;
  margin: 0;
}

.health-status {
  display: flex;
  align-items: center;
  gap: 0.3125rem;
  font-size: 0.65625rem;
  color: #56736d;
}

.tabs {
  display: flex;
  padding: 0.4375rem;
  background: #f2f7f6;
  border-radius: 0.8125rem;
  margin-bottom: 1.25rem;
}

.tabs button {
  flex: 1;
  padding: 0.625rem;
  border: none;
  background: transparent;
  color: #617a75;
  font-size: 0.71875rem;
  cursor: pointer;
  border-radius: 0.625rem;
  transition: all 0.2s;
}

.tabs button.active {
  background: #fff;
  color: #0f766e;
  font-weight: 750;
  border: 1px solid #0f766e;
}

.tab-content {
  min-height: 25rem;
}

.trace-panel,
.memory-panel,
.sources-panel {
  padding: 1rem;
  background: #f9fbfb;
  border: 1px solid #dce8e5;
  border-radius: 1rem;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1.125rem;
}

.panel-header h3 {
  font-size: 0.78125rem;
  font-weight: 750;
  color: #173d37;
  margin: 0;
}

.turn-badge,
.new-badge {
  padding: 0.3125rem 0.75rem;
  border-radius: 0.71875rem;
  font-size: 0.59375rem;
  font-weight: 700;
}

.turn-badge {
  background: #e7f8f3;
  color: #0f766e;
}

.new-badge {
  background: #fff1c8;
  color: #a76700;
}

.trace-data {
  margin-bottom: 1rem;
}

.trace-row {
  display: flex;
  justify-content: space-between;
  margin-bottom: 0.75rem;
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 0.65625rem;
}

.trace-row .key {
  color: #718984;
}

.trace-row .value {
  color: #173d37;
  font-weight: 700;
}

.trace-row .value.success {
  color: #0f8a77;
}

.pipeline-status {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding-top: 0.75rem;
  border-top: 1px solid #e2ece9;
}

.pipeline-status .text {
  font-size: 0.625rem;
  color: #607873;
}

.memory-item,
.source-item {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.75rem;
  background: #fff;
  border: 1px solid #e0e9e7;
  border-radius: 0.625rem;
  margin-bottom: 0.5rem;
}

.memory-item .dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
  flex-shrink: 0;
}

.memory-item .dot.new {
  background: #f59e0b;
}

.memory-item .label {
  flex: 1;
  font-size: 0.6875rem;
  color: #6c5a32;
}

.memory-item .value {
  font-size: 0.6875rem;
  font-weight: 750;
  color: #173d37;
}

.source-item .source-label {
  padding: 0.25rem 0.5rem;
  background: #e9f8f4;
  color: #0f766e;
  border-radius: 0.375rem;
  font-size: 0.65625rem;
  font-weight: 750;
  flex-shrink: 0;
}

.source-item .source-text {
  flex: 1;
  font-size: 0.65625rem;
  color: #334f4a;
}

.source-item .source-score {
  font-size: 0.625rem;
  font-weight: 750;
  color: #0f8a77;
}

.health-monitor {
  margin-top: 1.5rem;
}

.health-monitor h3 {
  font-size: 0.78125rem;
  font-weight: 750;
  color: #173d37;
  margin: 0 0 0.875rem;
}

.health-items {
  display: flex;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}

.health-item {
  display: flex;
  align-items: center;
  gap: 0.3125rem;
  font-size: 0.65625rem;
  color: #4d6963;
}

.health-item .dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
}

.health-item .dot.online {
  background: #10b981;
}

.health-bar {
  height: 0.625rem;
  background: #e5efed;
  border-radius: 0.3125rem;
  overflow: hidden;
}

.health-fill {
  height: 100%;
  background: #35b79f;
  border-radius: 0.3125rem;
}

.status-bar {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1.5rem;
  background: #fff;
  border-top: 1px solid #dbe7e4;
}

.status-bar .dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
}

.status-bar .dot.online {
  background: #10b981;
}

.status-bar .text {
  font-size: 0.65625rem;
  color: #496761;
}

.status-bar .text.muted {
  color: #899a97;
}

.status-bar .sync-hint {
  margin-left: auto;
}
</style>
```

---

## 五、测试和验证

### 5.1 本地测试步骤

```bash
# 1. 启动后端
cd backend
source .venv/bin/activate
uvicorn app.main:app --port 8000 --reload

# 2. 启动前端
cd frontend
npm run dev

# 3. 打开两个浏览器窗口

# 窗口 1（病人端，建议用 Chrome DevTools 切到 iPhone 14 模式）:
http://localhost:5173/#/patient/voice?sid=demo001

# 窗口 2（前台端，全屏）:
http://localhost:5173/#/reception/monitor?sid=demo001

# 4. 测试同步
# - 病人端：点击大圆按钮说话
# - 前台端：应该立即看到转写出现
# - 病人端：听到 AI 回复
# - 前台端：同步显示 Trace、Memory 更新
```

### 5.2 验收标准

- [ ] 病人端和前台端使用相同的 `?sid=` 参数时，连接到同一个 session
- [ ] 病人端说话，前台端实时看到转写
- [ ] 病人端听到 AI 回复，前台端同步显示文字和 Trace
- [ ] 病人端确认 ActionCard，前台端看到 Memory 更新
- [ ] 前台端点击"接管对话"，发送的消息出现在病人端
- [ ] 刷新浏览器后，URL 参数 `?sid=` 仍然有效，可以重新连接

---

## 六、常见问题

### Q1: Outbox 改动会影响现有功能吗？
A: 不会。改动是向后兼容的：
- 单客户端模式：行为与现在一致（列表中只有 1 个 WebSocket）
- 多客户端模式：自动广播给所有连接

### Q2: 如何调试多客户端广播？
A: 在 `Outbox._worker()` 中添加日志：
```python
logger.info(f"Broadcasting {msg_type} to {len(self._websockets)} clients")
```

### Q3: 前台端会播放 TTS 音频吗？
A: 会。如果不需要，可以在 `ReceptionistMonitorView.vue` 的 `onMounted` 中：
```typescript
// 不初始化 audioPlayer（前台只看不听）
// await audioPlayer.initialize();  // 注释掉
```

---

## 七、下一步扩展（可选）

### P1 功能增强
- [ ] VoiceCircleButton 组件（封装动画逻辑）
- [ ] CallQueueSidebar 组件（真实队列数据）
- [ ] 前台端"不播放音频"选项
- [ ] 移动端样式适配

### P2 生产就绪
- [ ] 多 session 队列管理（前台看到所有活跃通话）
- [ ] 权限控制（前台只能监控，管理员可接管）
- [ ] 音频回放（回听录音）
- [ ] 通话摘要导出

---

**总结**：核心改动只需 ~100 行代码（后端 55 行 + 前端 45 行），即可实现双视角演示。两个新视图约 600 行（PatientVoiceView 300 + ReceptionistMonitorView 300），复用现有组件和状态管理，快速实现。

**给 Sonnet 的指令**：
1. 按照 §2 实施后端改动（WebSocket + Outbox）
2. 按照 §3 实施前端改动（session.ts + main.ts）
3. 按照 §4 创建两个新视图（PatientVoiceView + ReceptionistMonitorView）
4. 按照 §5.1 测试，确保满足 §5.2 验收标准
