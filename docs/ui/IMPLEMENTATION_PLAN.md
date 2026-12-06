# 双视角语音交互 - 技术实现方案

> **目标**：40 行核心代码实现 session 共享，让病人端和前台端连接到同一个 WebSocket session

---

## 一、核心改动清单

### 改动概览
| 文件 | 改动内容 | 行数 | 优先级 |
|------|---------|------|--------|
| `frontend/src/state/session.ts` | URL 参数解析 session_id | ~15 | P0 |
| `backend/app/runtime/websocket.py` | 支持 `?sid=` 查询参数 | ~10 | P0 |
| `backend/app/runtime/session.py` | 多连接广播机制 | ~30 | P0 |
| `frontend/src/views/PatientVoiceView.vue` | 病人语音界面 | ~150 | P0 |
| `frontend/src/views/ReceptionistMonitorView.vue` | 前台监控界面 | ~200 | P0 |
| `frontend/src/components/VoiceCircleButton.vue` | 大圆语音按钮 | ~80 | P1 |
| `frontend/src/main.ts` | 路由配置 | ~10 | P0 |

---

## 二、P0 核心实现（演示必需）

### 2.1 前端：URL Session Sharing

#### 文件：`frontend/src/state/session.ts`

```typescript
// ===== 现有代码 =====
const SESSION_ID_KEY = "voicedesk_session_id";
let sessionId = sessionStorage.getItem(SESSION_ID_KEY) || generateId();

// ===== 修改为 =====
const SESSION_ID_KEY = "voicedesk_session_id";

/**
 * 从 URL 参数读取 session_id，支持多视角共享同一个 session
 * @returns session_id 字符串
 */
function getOrCreateSessionId(): string {
  // 1. 优先从 URL 参数读取（监控模式）
  const urlParams = new URLSearchParams(window.location.search);
  const urlSessionId = urlParams.get('sid');
  
  if (urlSessionId) {
    console.log('[Session] Using session from URL:', urlSessionId);
    return urlSessionId;
  }
  
  // 2. 否则从 sessionStorage 读取或生成新的（病人模式）
  let storedId = sessionStorage.getItem(SESSION_ID_KEY);
  if (!storedId) {
    storedId = generateId();
    sessionStorage.setItem(SESSION_ID_KEY, storedId);
    console.log('[Session] Created new session:', storedId);
  } else {
    console.log('[Session] Restored session from storage:', storedId);
  }
  
  return storedId;
}

let sessionId = getOrCreateSessionId();

// ===== 新增：判断当前角色 =====
export function getSessionRole(): 'patient' | 'receptionist' | 'debug' {
  const hash = window.location.hash;
  if (hash.includes('/patient')) return 'patient';
  if (hash.includes('/reception')) return 'receptionist';
  return 'debug';
}

// ===== 导出 session_id 供外部使用 =====
export function getSessionId(): string {
  return sessionId;
}

// ===== 现有的 connectSession 函数保持不变 =====
// WebSocket 连接时会自动使用上面的 sessionId
```

**关键点**：
1. URL 参数 `?sid=xxx` 优先级最高
2. 如果没有 URL 参数，使用 sessionStorage（单 tab 模式）
3. 病人端自动生成，前台端通过 URL 加入

---

### 2.2 后端：WebSocket 支持 URL 参数

#### 文件：`backend/app/runtime/websocket.py`

```python
# ===== 在文件顶部添加导入 =====
from fastapi import Query

# ===== 修改 websocket_endpoint 函数签名 =====
@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    sid: str | None = Query(None, description="Session ID for multi-client sharing")
):
    await websocket.accept()
    logger.info(f"WebSocket connection accepted (sid={sid})")
    
    # 1. 优先使用 URL 参数中的 session_id
    if sid:
        session_id = sid
        logger.info(f"Using session_id from URL: {session_id}")
    else:
        # 2. 否则等待 hello 消息
        try:
            data = await websocket.receive_json()
            session_id = data.get("session_id")
            if not session_id:
                session_id = generate_id()
                logger.info(f"Generated new session_id: {session_id}")
        except Exception as e:
            logger.error(f"Failed to receive hello: {e}")
            await websocket.close()
            return
    
    # 3. 注册连接到 SessionManager（支持多客户端）
    session_manager.add_connection(session_id, websocket)
    
    try:
        # 现有的消息循环保持不变
        async for message in websocket.iter_json():
            # ... 处理消息 ...
            pass
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected (session={session_id})")
    finally:
        session_manager.remove_connection(session_id, websocket)
```

**关键点**：
1. `sid: str | None = Query(None)` 支持 `?sid=xxx` 查询参数
2. URL 参数优先于 hello 消息
3. 向后兼容：没有 URL 参数时，仍然等待 hello 消息

---

### 2.3 后端：多连接广播机制

#### 文件：`backend/app/runtime/session.py`

```python
# ===== 在 SessionManager 类中添加 =====
class SessionManager:
    def __init__(self):
        self.sessions: dict[str, Session] = {}
        # 新增：一个 session 可以有多个 WebSocket 连接
        self.connections: dict[str, list[WebSocket]] = {}
    
    def add_connection(self, session_id: str, ws: WebSocket):
        """注册一个 WebSocket 连接到指定 session"""
        if session_id not in self.connections:
            self.connections[session_id] = []
        self.connections[session_id].append(ws)
        logger.info(f"Added connection to session {session_id} (total: {len(self.connections[session_id])})")
    
    def remove_connection(self, session_id: str, ws: WebSocket):
        """移除一个 WebSocket 连接"""
        if session_id in self.connections:
            try:
                self.connections[session_id].remove(ws)
                logger.info(f"Removed connection from session {session_id} (remaining: {len(self.connections[session_id])})")
                # 如果没有连接了，清理空列表
                if not self.connections[session_id]:
                    del self.connections[session_id]
            except ValueError:
                pass
    
    async def broadcast(self, session_id: str, event: dict):
        """
        广播事件给所有连接到此 session 的客户端
        替换原有的 send_json 单播
        """
        if session_id not in self.connections:
            logger.warning(f"No connections for session {session_id}")
            return
        
        dead_connections = []
        for ws in self.connections[session_id]:
            try:
                await ws.send_json(event)
            except Exception as e:
                logger.error(f"Failed to send to connection: {e}")
                dead_connections.append(ws)
        
        # 清理死连接
        for ws in dead_connections:
            self.remove_connection(session_id, ws)
    
    async def broadcast_binary(self, session_id: str, data: bytes):
        """广播二进制数据（TTS 音频）"""
        if session_id not in self.connections:
            return
        
        dead_connections = []
        for ws in self.connections[session_id]:
            try:
                await ws.send_bytes(data)
            except Exception as e:
                logger.error(f"Failed to send binary: {e}")
                dead_connections.append(ws)
        
        for ws in dead_connections:
            self.remove_connection(session_id, ws)

# ===== 修改所有发送事件的地方 =====
# 将原来的 `await websocket.send_json(event)` 
# 改为 `await session_manager.broadcast(session_id, event)`

# 例如：
# 原来：
await websocket.send_json({"event": "turn_start", "turn_no": turn_no})

# 改为：
await session_manager.broadcast(session_id, {"event": "turn_start", "turn_no": turn_no})
```

**关键点**：
1. `connections` 字典存储 `session_id → list[WebSocket]` 映射
2. `broadcast()` 向所有连接发送相同事件
3. 自动清理断开的连接
4. 病人端和前台端都会收到所有事件

---

### 2.4 前端：路由配置

#### 文件：`frontend/src/main.ts`

```typescript
// ===== 在现有路由配置中添加 =====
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

// 路由匹配逻辑保持不变
function getView() {
  const hash = window.location.hash.slice(1) || "/admin";
  return routes[hash] || routes["/admin"];
}
```

---

## 三、视图实现（骨架代码）

### 3.1 PatientVoiceView.vue（病人语音界面）

```vue
<template>
  <div class="patient-voice-view">
    <!-- 顶栏 -->
    <div class="voice-header">
      <h1>🏥 预约助手</h1>
      <div class="lang-pills">
        <span :class="{ active: lang === 'yue' }">粤</span>
        <span :class="{ active: lang === 'zh' }">普</span>
        <span :class="{ active: lang === 'en' }">EN</span>
      </div>
    </div>

    <!-- ActionCard（如有） -->
    <ActionCard v-if="state.actionCard" />

    <!-- 对话区域（简化版） -->
    <div class="conversation-scroll">
      <div
        v-for="msg in recentMessages"
        :key="msg.id"
        :class="['message', msg.role]"
      >
        <div class="bubble">{{ msg.text }}</div>
        <span class="time">{{ msg.duration }}</span>
      </div>
    </div>

    <!-- 大圆语音按钮 -->
    <div class="voice-zone">
      <button
        class="voice-circle"
        :class="voiceState"
        @pointerdown="startRecording"
        @pointerup="stopRecording"
      >
        <span class="icon">{{ voiceIcon }}</span>
      </button>
      <p class="hint">{{ voiceHint }}</p>
    </div>

    <!-- 快捷操作 -->
    <div class="quick-chips">
      <button v-for="chip in chips" :key="chip" @click="quickAsk(chip)">
        {{ chip }}
      </button>
    </div>

    <!-- Tab Bar -->
    <div class="phone-tabbar">
      <button class="active">🏠 首页</button>
      <button>📅 我的预约</button>
      <button>💬 消息</button>
      <button>👤 我的</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import ActionCard from "../components/ActionCard.vue";

const lang = ref("yue");
const chips = ["我要预约", "改约", "取消预约", "查报告", "诊所地址"];

// 只显示最近 5 条消息
const recentMessages = computed(() => state.messages.slice(-5));

// 语音按钮状态
const voiceState = computed(() => {
  if (audioCapture.isRecording) return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "processing") return "processing";
  return "idle";
});

const voiceIcon = computed(() => {
  switch (voiceState.value) {
    case "recording": return "⏺";
    case "speaking": return "🔊";
    case "processing": return "⏳";
    default: return "🎙️";
  }
});

const voiceHint = computed(() => {
  switch (voiceState.value) {
    case "recording": return "录音中...";
    case "speaking": return "AI 回复中（点按打断）";
    case "processing": return "思考中...";
    default: return "点按说话，粤语/普通话/English 都得";
  }
});

async function startRecording(event: PointerEvent) {
  const button = event.currentTarget as HTMLButtonElement;
  button.setPointerCapture(event.pointerId);
  
  // 如果 AI 正在说话，先打断
  if (state.phase === "speaking") {
    audioPlayer.stop();
    // 发送 barge_in 由 MicButton 逻辑处理
  }
  
  await audioCapture.startRecording(state.currentTurn.turnNo || 0);
}

function stopRecording() {
  audioCapture.stopRecording();
}

function quickAsk(text: string) {
  // 模拟点击快捷按钮 = 自动"说出"这句话
  // TODO: 实现文字输入模式
  console.log("Quick ask:", text);
}

onMounted(async () => {
  // 连接到 WebSocket（自动使用 URL 中的 ?sid= 参数）
  await connectSession();
  await audioCapture.initialize();
  await audioPlayer.initialize();
  
  console.log(`[PatientVoice] Connected to session: ${getSessionId()}`);
});

onUnmounted(() => {
  // 清理资源
  if (audioCapture.isRecording) {
    audioCapture.cancelRecording();
  }
});
</script>

<style scoped>
.patient-voice-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f8fafb;
  max-width: 390px;
  margin: 0 auto;
}

.voice-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem;
  background: white;
  border-bottom: 1px solid #e2e8ec;
}

.conversation-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 1rem;
}

.message {
  margin-bottom: 1rem;
}

.message.user .bubble {
  background: #0f766e;
  color: white;
  margin-left: auto;
}

.message.assistant .bubble {
  background: white;
  border: 1px solid #e2e8ec;
}

.bubble {
  max-width: 75%;
  padding: 0.75rem 1rem;
  border-radius: 16px;
  word-wrap: break-word;
}

.voice-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 2rem 1rem;
}

.voice-circle {
  width: 168px;
  height: 168px;
  border-radius: 50%;
  border: none;
  background: #3b82f6;
  color: white;
  font-size: 3rem;
  cursor: pointer;
  transition: all 0.3s;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.voice-circle.recording {
  background: #ef4444;
  animation: pulse 1s infinite;
}

.voice-circle.speaking {
  background: #f59e0b;
  animation: wave 0.8s infinite;
}

.voice-circle.processing {
  background: #94a3b8;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.05); opacity: 0.8; }
}

@keyframes wave {
  0%, 100% { transform: scale(1); }
  25% { transform: scale(1.08); }
  75% { transform: scale(0.95); }
}

.quick-chips {
  display: flex;
  gap: 0.5rem;
  padding: 0 1rem;
  overflow-x: auto;
}

.quick-chips button {
  padding: 0.5rem 1rem;
  border: 1px solid #e2e8ec;
  border-radius: 20px;
  background: white;
  white-space: nowrap;
}

.phone-tabbar {
  display: flex;
  justify-content: space-around;
  padding: 0.75rem;
  background: white;
  border-top: 1px solid #e2e8ec;
}
</style>
```

---

### 3.2 ReceptionistMonitorView.vue（前台监控界面）

```vue
<template>
  <div class="monitor-view">
    <!-- 顶栏 -->
    <div class="monitor-header">
      <h1>VoiceDesk 前台工作台</h1>
      <div class="session-info">
        <span>Session: {{ sessionId }}</span>
        <span>⏱ {{ formatDuration(sessionDuration) }}</span>
        <span>{{ callerName }} · {{ language }}</span>
        <button class="btn-danger" @click="endCall">结束通话</button>
      </div>
    </div>

    <div class="monitor-body">
      <!-- 左栏：来电队列 -->
      <div class="queue-sidebar">
        <h2>来电队列</h2>
        <div
          v-for="call in callQueue"
          :key="call.sessionId"
          :class="['queue-item', { active: call.sessionId === sessionId }]"
          @click="switchSession(call.sessionId)"
        >
          <span class="status-dot" :class="call.status"></span>
          <div>
            <strong>{{ call.caller }}</strong>
            <small>{{ formatDuration(call.duration) }} · {{ call.language }}</small>
          </div>
        </div>
        
        <div class="queue-stats">
          <h3>统计 (今日)</h3>
          <p>◉ 进行中: {{ stats.active }}</p>
          <p>✓ 已完成: {{ stats.completed }}</p>
          <p>⏸ 转接中: {{ stats.transferred }}</p>
        </div>
      </div>

      <!-- 中栏：当前通话 -->
      <div class="conversation-main">
        <h2>🎙️ 实时对话</h2>
        <div class="conversation-scroll">
          <ConversationPanel :read-only="true" />
        </div>

        <!-- AI 回复状态 -->
        <div v-if="state.phase === 'speaking'" class="audio-status">
          <div class="waveform">▁▂▃▅▆▇█▇▆▅▃▂▁</div>
          <p>AI 正在回复...</p>
        </div>

        <!-- 待确认操作 -->
        <div v-if="state.actionCard" class="pending-action">
          <h3>📋 待确认操作</h3>
          <ActionCard />
        </div>

        <!-- 快捷操作 -->
        <div class="quick-actions">
          <button @click="takeOver" :disabled="isTakenOver">
            💬 {{ isTakenOver ? "已接管" : "接管对话" }}
          </button>
          <button @click="transfer">👤 转人工</button>
          <button @click="addNote">📝 加标注</button>
          <button @click="endCall" class="btn-danger">⏹ 结束通话</button>
        </div>

        <!-- 前台消息输入 -->
        <div v-if="isTakenOver" class="takeover-input">
          <input
            v-model="takeoverMessage"
            placeholder="接管模式：输入消息替代 AI..."
            @keyup.enter="sendTakeoverMessage"
          />
          <button @click="sendTakeoverMessage">发送并朗读</button>
        </div>
      </div>

      <!-- 右栏：AI 透视 -->
      <div class="insight-sidebar">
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
          <TraceInspector v-show="activeTab === 'Trace'" />
          <MemoryPanel v-show="activeTab === 'Memory'" />
          <SourcesPanel v-show="activeTab === 'Sources'" />
        </div>

        <!-- 告警监控 -->
        <div class="health-monitor">
          <h3>⚠️ 告警监控</h3>
          <div class="health-item">
            <span :class="getHealthClass(health.asr)">🟢 ASR</span>
            <small>{{ health.asr }}ms</small>
          </div>
          <div class="health-item">
            <span :class="getHealthClass(health.llm)">🟢 LLM</span>
            <small>{{ health.llm }}ms</small>
          </div>
          <div class="health-item">
            <span :class="getHealthClass(health.tts)">🟢 TTS</span>
            <small>{{ health.tts }}ms</small>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId, getWSClient } from "../state/session";
import ConversationPanel from "../components/ConversationPanel.vue";
import ActionCard from "../components/ActionCard.vue";
import TraceInspector from "../components/TraceInspector.vue";
import MemoryPanel from "../components/MemoryPanel.vue";
import SourcesPanel from "../components/SourcesPanel.vue";

const sessionId = ref(getSessionId());
const sessionDuration = ref(0);
const isTakenOver = ref(false);
const takeoverMessage = ref("");
const activeTab = ref("Trace");
const tabs = ["Trace", "Memory", "Sources"];

// 模拟来电队列（实际应从后端获取）
const callQueue = ref([
  { sessionId: sessionId.value, caller: "王女士", duration: 134, language: "粤语", status: "active" },
  { sessionId: "demo002", caller: "李先生", duration: 0, language: "EN", status: "queued" },
]);

const stats = ref({ active: 1, completed: 12, transferred: 2 });

const callerName = computed(() => {
  return callQueue.value.find(c => c.sessionId === sessionId.value)?.caller || "未知";
});

const language = computed(() => {
  return callQueue.value.find(c => c.sessionId === sessionId.value)?.language || "-";
});

const health = ref({ asr: 900, llm: 1200, tts: 800 });

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function getHealthClass(latency: number): string {
  if (latency < 2000) return "ok";
  if (latency < 5000) return "warn";
  return "err";
}

function switchSession(sid: string) {
  // TODO: 重新连接到新的 session
  console.log("Switch to session:", sid);
}

function takeOver() {
  isTakenOver.value = true;
  console.log("[Monitor] Taking over conversation");
}

function sendTakeoverMessage() {
  if (!takeoverMessage.value.trim()) return;
  
  const ws = getWSClient();
  ws.send("text_message", { text: takeoverMessage.value });
  
  takeoverMessage.value = "";
  console.log("[Monitor] Sent takeover message");
}

function transfer() {
  console.log("[Monitor] Transfer to human");
  alert("转人工功能：标记此会话需要医生接手");
}

function addNote() {
  const note = prompt("记录特殊情况:");
  if (note) {
    console.log("[Monitor] Added note:", note);
  }
}

function endCall() {
  if (confirm("确定结束此通话？")) {
    const ws = getWSClient();
    ws.send("session_end", {});
    console.log("[Monitor] Ended call");
  }
}

onMounted(async () => {
  await connectSession();
  console.log(`[Monitor] Monitoring session: ${sessionId.value}`);
  
  // 更新会话时长
  setInterval(() => {
    sessionDuration.value++;
  }, 1000);
});
</script>

<style scoped>
.monitor-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f4f7f7;
}

.monitor-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem 2rem;
  background: white;
  border-bottom: 1px solid #e2e8ec;
}

.monitor-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

.queue-sidebar {
  width: 280px;
  background: #0f766e;
  color: white;
  padding: 1rem;
  overflow-y: auto;
}

.queue-item {
  display: flex;
  gap: 0.5rem;
  padding: 0.75rem;
  margin-bottom: 0.5rem;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  cursor: pointer;
}

.queue-item.active {
  background: rgba(255, 255, 255, 0.2);
  border: 2px solid white;
}

.status-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
}

.status-dot.active {
  background: #ef4444;
}

.status-dot.queued {
  background: #f59e0b;
}

.conversation-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 1rem;
  overflow-y: auto;
}

.quick-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
}

.insight-sidebar {
  width: 540px;
  background: white;
  border-left: 1px solid #e2e8ec;
  display: flex;
  flex-direction: column;
}

.tabs {
  display: flex;
  border-bottom: 1px solid #e2e8ec;
}

.tabs button {
  flex: 1;
  padding: 1rem;
  border: none;
  background: none;
  cursor: pointer;
}

.tabs button.active {
  border-bottom: 2px solid #0f766e;
  font-weight: 600;
}

.tab-content {
  flex: 1;
  overflow-y: auto;
  padding: 1rem;
}
</style>
```

---

## 四、演示操作流程

### 准备环境
```bash
# 1. 确保后端运行
cd backend
source .venv/bin/activate
uvicorn app.main:app --port 8000 --reload

# 2. 确保前端运行
cd frontend
npm run dev
# 访问 http://localhost:5173
```

### 演示步骤
```
1. 打开两个浏览器窗口（或两台设备）

   左窗口（病人端）:
   http://localhost:5173/#/patient/voice?sid=demo123
   
   右窗口（前台端）:
   http://localhost:5173/#/reception/monitor?sid=demo123

2. 左窗口：点击大圆按钮，说"我想预约陈医生"
   → 右窗口立即显示转写

3. 右窗口：Trace 面板显示 ASR、实体解析、LLM 调用
   → Memory 面板高亮更新"常看医生"

4. 左窗口：听到 AI 回复，看到 ActionCard
   → 右窗口：同步显示待确认操作

5. 左窗口：点击"确认预约"
   → 右窗口：Memory 更新"下次预约"

6. 演示完成：展示"同一通电话，两个视角"
```

---

## 五、测试清单

### 功能测试
- [ ] 病人端生成新 session，前台端通过 URL 加入
- [ ] 病人端说话，前台端实时看到转写
- [ ] 病人端听到 AI 回复，前台端看到 Trace
- [ ] 病人端确认 ActionCard，前台端看到 Memory 更新
- [ ] 前台端点击"接管对话"，发送消息到病人端
- [ ] 前台端点击"结束通话"，两端都断开

### 边缘情况
- [ ] 刷新浏览器后，URL 参数 `?sid=` 仍然有效
- [ ] 其中一端断开连接，另一端继续工作
- [ ] 同时打开 3 个前台端，都能收到事件
- [ ] session 不存在时，后端返回错误提示

---

## 六、FAQ

### Q1: 如果病人端断开，前台端会怎样？
A: 前台端仍然连接，可以查看历史记录。如果病人端重新连接（使用相同 `?sid=`），前台端会继续接收新事件。

### Q2: 能否同时打开多个前台端监控同一个 session？
A: 可以。后端的 `broadcast()` 机制会将事件发送给所有连接到此 session 的客户端。

### Q3: 前台端会播放 TTS 音频吗？
A: 默认会。如果不需要，可以在前台端的 `audioPlayer.initialize()` 中添加判断，根据角色决定是否连接到 `destination`。

### Q4: session 会过期吗？
A: 目前没有过期机制。可以在后端添加 TTL（如 10 分钟无活动自动清理）。

---

## 七、下一步优化（P1/P2）

### P1 功能增强
- [ ] VoiceCircleButton 组件（封装动画逻辑）
- [ ] CallQueueSidebar 组件（真实队列数据）
- [ ] 前台端"不播放音频"模式
- [ ] 移动端样式适配

### P2 生产就绪
- [ ] 多 session 队列管理（前台看到所有活跃通话）
- [ ] 权限控制（前台只能监控，管理员可接管）
- [ ] 音频回放（回听录音）
- [ ] 通话摘要导出

---

**总结**：核心改动只需 ~55 行代码（前端 25 + 后端 30），即可实现双视角演示。剩余 300+ 行是两个新视图的 UI 实现，可以复用现有组件，快速完成。
