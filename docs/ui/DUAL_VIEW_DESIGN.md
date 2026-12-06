# VoiceDesk 双视角设计方案

> **演示场景**：一个 session，两个视角同时展示 —— 左屏病人说话，右屏前台实时看到 AI 处理全过程

---

## 一、设计目标

### 核心演示价值
- **病人端**：自然的语音交互体验，无技术细节暴露
- **前台端**：AI 工作过程的"透视窗"，展示理解 → 决策 → 响应全链路
- **同步性**：两个视角实时同步，证明系统真实运作

### 技术约束
- 同一个 WebSocket session，通过 URL `?sid=xxx` 共享
- 病人端：移动端优先（390×844），仅语音 + 关键信息
- 前台端：桌面端（1440×900），全功能监控

---

## 二、病人语音界面（PatientVoiceView）

### 布局结构
```
┌─────────────────────────────────┐
│  🏥 预约助手                      │ ← 顶栏：简化品牌
├─────────────────────────────────┤
│                                 │
│   【当前待处理卡片】              │ ← ActionCard（如有）
│   ┌───────────────────────┐     │
│   │ 📅 确认预约            │     │
│   │ 12月09日 14:30        │     │
│   │ 陈医生 · 内科          │     │
│   │ [确认] [修改]          │     │
│   └───────────────────────┘     │
│                                 │
│   【对话区域】                    │
│   You: 我想预约陈医生             │
│   AI: 好的，陈医生下周二...        │
│   You: 下午三点可以吗？           │
│   AI: [语音回复中...] 🔊          │
│                                 │
├─────────────────────────────────┤
│          ┌─────────┐            │
│          │   🎙    │            │ ← 大圆按钮（主交互）
│          │  Press  │            │   - 未激活：蓝色
│          └─────────┘            │   - 录音中：红色脉冲
│   点按说话，粤语/普通话/English    │   - AI说话：橙色动画
├─────────────────────────────────┤
│  [我要预约] [改约] [查报告]       │ ← 快捷操作
├─────────────────────────────────┤
│  🏠 首页  📅 预约  💬 消息  👤 我的│ ← Tab Bar
└─────────────────────────────────┘
```

### 关键特性
1. **极简对话流**
   - 只显示当前轮次的关键交互（最近 3-5 条消息）
   - 滚动到底部，自动跟随
   - AI 回复时显示语音波形动画

2. **大圆按钮状态**
   ```
   状态          颜色        图标    说明
   idle         蓝色        🎙      "点按说话"
   recording    红色脉冲    ⏺      "录音中..."
   processing   灰色        ⏳      "AI 思考中"
   speaking     橙色动画    🔊      "AI 回复中"（可打断）
   ```

3. **ActionCard 集成**
   - 需要确认时，卡片从顶部滑入
   - 包含 [确认] [修改] 按钮
   - 确认后淡出，记录显示在对话中

4. **语言提示**
   - 底部小字："支持粤语、普通话、English"
   - 自动检测语言，无需切换

---

## 三、前台监控界面（ReceptionistMonitorView）

### 布局结构（三栏）
```
┌───────────────────────────────────────────────────────────────────┐
│  VoiceDesk 前台工作台          Session: abc123    ⏱ 00:02:34       │
├─────────────┬────────────────────────┬──────────────────────────────┤
│ 【来电队列】 │  【当前通话】            │  【AI 透视】                  │
│             │                        │                              │
│ ◉ 王女士     │  🎙 实时转写            │  📊 Trace (本轮)             │
│   00:02:34  │  ┌──────────────────┐  │  ┌────────────────────────┐ │
│   粤语       │  │ User: 我想预约... │  │  │ asr_lang: yue         │ │
│             │  │ AI: 好的，陈医生... │  │  │ reply_lang: yue       │ │
│ ○ 李先生     │  └──────────────────┘  │  │ asr_confidence: 0.94  │ │
│   排队中     │                        │  │ hints_used: true      │ │
│             │  🔊 AI 正在回复         │  │ doctor_resolved: ✓    │ │
│ ○ 张医生     │  ┌──────────────────┐  │  │ llm_tokens: 234       │ │
│   已转接     │  │ [音频波形动画]    │  │  └────────────────────┘ │
│             │  └──────────────────┘  │                              │
│             │                        │  💾 Memory (本次更新)         │
│ [刷新队列]   │  📋 待确认操作          │  ┌────────────────────────┐ │
│             │  ┌──────────────────┐  │  │ 偏好语言: yue          │ │
│             │  │ ✓ 预约确认        │  │  │ 常看医生: 陈医生        │ │
│             │  │ 12/09 14:30      │  │  │ 上次就诊: 2026-11-15   │ │
│             │  │ 陈医生·内科       │  │  └────────────────────┘ │
│             │  │ [写入档案]        │  │                              │
│             │  └──────────────────┘  │  📚 Sources (引用)           │
│             │                        │  ┌────────────────────────┐ │
│             │  ⚡ 快捷操作            │  │ [S1] 陈医生排班表       │ │
│             │  [接管对话] [转人工]   │  │ [S2] 内科服务说明       │ │
│             │  [结束通话] [加标注]   │  │ confidence: 0.89       │ │
│             │                        │  └────────────────────┘    │
└─────────────┴────────────────────────┴──────────────────────────────┘
```

### 关键特性

#### 1. 左栏：来电队列
```typescript
interface CallQueueItem {
  sessionId: string;
  callerName: string;      // 识别出的病人姓名
  status: 'active' | 'queued' | 'transferred' | 'ended';
  duration: number;         // 秒
  language: 'yue' | 'zh' | 'en';
  turnCount: number;        // 当前轮次
}
```
- 实时显示所有活跃会话
- 点击切换监控目标
- 状态用颜色区分（绿/黄/灰）

#### 2. 中栏：当前通话
- **实时转写**：滚动显示对话历史
- **AI 回复状态**：语音波形 + "正在思考/正在合成/正在播放"
- **待确认操作**：ActionCard 预览，可代为确认或拒绝
- **快捷操作**：
  - [接管对话]：前台发消息（文字 + TTS）
  - [转人工]：标记需要医生介入
  - [结束通话]：主动挂断
  - [加标注]：记录特殊情况

#### 3. 右栏：AI 透视
- **Trace 面板**（继承现有 TraceInspector）
  - ASR 语言选择、置信度
  - 实体解析结果
  - LLM 调用耗时 + tokens
  - 危机检测标记
  
- **Memory 面板**（继承现有 MemoryPanel）
  - 本次会话更新的记忆
  - 高亮新增字段
  
- **Sources 面板**（继承现有 SourcesPanel）
  - 知识库引用
  - 置信度评分

---

## 四、技术实现方案

### 1. URL Session Sharing

#### 当前问题
```typescript
// frontend/src/state/session.ts (当前)
const SESSION_ID_KEY = "voicedesk_session_id";
let sessionId = sessionStorage.getItem(SESSION_ID_KEY) || generateId();
sessionStorage.setItem(SESSION_ID_KEY, sessionId);
```
两个 tab 的 `sessionStorage` 隔离 → 生成不同的 session_id

#### 解决方案
```typescript
// 1. 从 URL 参数读取 session_id
const urlParams = new URLSearchParams(window.location.search);
const urlSessionId = urlParams.get('sid');

let sessionId: string;
if (urlSessionId) {
  // URL 指定了 session，使用它（监控模式）
  sessionId = urlSessionId;
} else {
  // 新建 session（病人模式）
  sessionId = sessionStorage.getItem(SESSION_ID_KEY) || generateId();
  sessionStorage.setItem(SESSION_ID_KEY, sessionId);
}

// 2. WebSocket 连接时带上 session_id
function connectSession(existingSessionId?: string) {
  const sid = existingSessionId || sessionId;
  const ws = new WebSocket(`ws://localhost:8000/ws?sid=${sid}`);
  // ...
}
```

#### 演示操作流程
```bash
# 1. 病人端（手机/左屏）
http://localhost:5173/#/patient
→ 自动生成 session: abc123

# 2. 前台端（电脑/右屏）
http://localhost:5173/#/reception?sid=abc123
→ 连接到同一个 session

# 或者：病人端 URL 也明确指定（方便演示刷新）
http://localhost:5173/#/patient?sid=demo001
http://localhost:5173/#/reception?sid=demo001
```

---

### 2. 后端改动（minimal）

#### 2.1 WebSocket 连接
```python
# backend/app/runtime/websocket.py (当前)
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    # 等待 hello 消息中的 session_id
    data = await websocket.receive_json()
    session_id = data.get("session_id", generate_id())
```

改为：
```python
@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    sid: str | None = Query(None)  # URL 参数
):
    await websocket.accept()
    
    # 优先使用 URL 参数，否则等待 hello 消息
    if sid:
        session_id = sid
    else:
        data = await websocket.receive_json()
        session_id = data.get("session_id", generate_id())
    
    # 后续逻辑不变...
```

#### 2.2 Session 多客户端支持
```python
# backend/app/runtime/session.py
class SessionManager:
    def __init__(self):
        self.sessions: dict[str, Session] = {}
        self.connections: dict[str, list[WebSocket]] = {}  # 一个 session 多个连接
    
    async def broadcast(self, session_id: str, event: dict):
        """广播事件给所有监听此 session 的客户端"""
        if session_id in self.connections:
            dead_ws = []
            for ws in self.connections[session_id]:
                try:
                    await ws.send_json(event)
                except:
                    dead_ws.append(ws)
            # 清理断开的连接
            for ws in dead_ws:
                self.connections[session_id].remove(ws)
```

---

### 3. 前端视图路由

#### 3.1 新增路由
```typescript
// frontend/src/main.ts
const routes = {
  '/admin': AdminView,
  '/doctor': DoctorView,
  '/reception': ReceptionistView,          // 现有（工作台外壳）
  '/reception/monitor': ReceptionistMonitorView,  // 新增（监控模式）
  '/patient': PatientView,                 // 现有（静态演示）
  '/patient/voice': PatientVoiceView,      // 新增（真实语音）
  '/desk': DeskView,                       // 现有（完整调试界面）
  // ...
};
```

#### 3.2 视图分工
| 路由 | 用途 | WebSocket | 音频 | 说明 |
|-----|------|-----------|------|------|
| `/desk` | 开发调试 | ✓ | ✓ | 保留现有完整功能 |
| `/patient/voice` | 病人端演示 | ✓ | ✓ 录音+播放 | 简化界面，仅语音交互 |
| `/reception/monitor` | 前台监控演示 | ✓ | ✗ 仅监听 | 只读模式，不录音 |
| `/patient` | 静态演示 | ✗ | ✗ | 保留作 UI 展示 |

---

### 4. 组件复用

#### 复用现有组件
```
PatientVoiceView (新)
├─ ConversationPanel     (复用，简化样式)
├─ MicButton             (复用，调整样式)
├─ ActionCard            (复用)
└─ 新增：VoiceCircleButton (大圆按钮，包装 MicButton)

ReceptionistMonitorView (新)
├─ ConversationPanel     (复用，只读)
├─ TraceInspector        (复用)
├─ MemoryPanel           (复用)
├─ SourcesPanel          (复用)
└─ 新增：CallQueueSidebar
```

#### 新组件清单
```typescript
// 1. VoiceCircleButton.vue
// 大圆语音按钮，封装 MicButton 逻辑 + 动画
interface Props {
  state: 'idle' | 'recording' | 'processing' | 'speaking';
}

// 2. CallQueueSidebar.vue
// 来电队列侧栏，显示活跃 session 列表
interface CallItem {
  sessionId: string;
  caller: string;
  duration: number;
  status: string;
}

// 3. MonitorConversation.vue
// 只读对话面板，附带"接管对话"按钮
```

---

### 5. 状态同步机制

#### 5.1 前端状态管理
```typescript
// frontend/src/state/session.ts
export interface SessionState {
  connected: boolean;
  sessionId: string;
  role: 'patient' | 'receptionist' | 'debug';  // 新增角色字段
  
  // 现有字段...
  phase: SessionPhase;
  currentTurn: TurnState;
  messages: Message[];
  sources: Source[];
  memory: Memory[];
  traces: Trace[];
  
  // 新增：前台监控专用
  isMonitoring: boolean;        // 是否为监控模式
  canControl: boolean;          // 是否可控制（接管对话）
}

// 根据路由初始化角色
function initRole(): 'patient' | 'receptionist' | 'debug' {
  const hash = window.location.hash;
  if (hash.includes('patient')) return 'patient';
  if (hash.includes('reception')) return 'receptionist';
  return 'debug';
}
```

#### 5.2 权限控制
```typescript
// 病人端：可录音、可确认 ActionCard
if (state.role === 'patient') {
  enableMicrophone();
  enableActionCardButtons();
}

// 前台端：只读，但可"接管"
if (state.role === 'receptionist') {
  disableMicrophone();
  enableTakeoverButton();  // 点击后切换为可控模式
}
```

---

## 五、演示流程设计

### 准备阶段
```bash
# 1. 启动后端
cd backend && uvicorn app.main:app --port 8000

# 2. 启动前端
cd frontend && npm run dev

# 3. 打开两个浏览器窗口（或两台设备）
# 左：病人端（手机尺寸，Chrome DevTools 切到 iPhone 14）
http://localhost:5173/#/patient/voice?sid=demo001

# 右：前台端（全屏）
http://localhost:5173/#/reception/monitor?sid=demo001
```

### 演示脚本
```
┌──────────────────────┬──────────────────────────────┐
│  病人端（左屏）        │  前台端（右屏）                │
├──────────────────────┼──────────────────────────────┤
│ 1. 点击大圆按钮       │ 队列出现"未知来电"             │
│    按住说话           │                              │
├──────────────────────┼──────────────────────────────┤
│ 2. "我想预约陈医生"   │ 实时转写出现                   │
│    （粤语）           │ Trace 显示：asr_lang=yue      │
│                      │ Memory 更新：常看医生=陈医生   │
├──────────────────────┼──────────────────────────────┤
│ 3. 听到 AI 回复：     │ Sources 显示：陈医生排班表     │
│    "好的，陈医生下周  │ Trace 显示：doctor_resolved   │
│     二至五都有..."    │ 音频波形动画                  │
├──────────────────────┼──────────────────────────────┤
│ 4. "下周二下午三点"   │ 实时转写 + 时段解析            │
│                      │ Trace: slot_available=true    │
├──────────────────────┼──────────────────────────────┤
│ 5. 顶部弹出确认卡片：  │ 待确认操作出现：               │
│    [确认预约]         │ ✓ 预约 12/09 14:30           │
│    点击 [确认]        │ 前台可代为点击                │
├──────────────────────┼──────────────────────────────┤
│ 6. 卡片消失，AI 说：   │ Memory 更新：                 │
│    "预约成功，到时候  │ 下次预约: 2026-12-09 14:30   │
│     提前 15 分钟到"   │ 队列状态变为"已完成"           │
└──────────────────────┴──────────────────────────────┘
```

### 演示亮点
1. **同步性**：左边说话，右边瞬间显示 → 证明真实连接
2. **透明性**：右边展示 AI 的"思考过程"（Trace）→ 可解释
3. **协作性**：前台可监控、可接管 → 人机协作
4. **多语言**：切换到普通话/英文，右边 Trace 实时显示语言切换

---

## 六、实现优先级

### P0（演示必需，~40 行代码）
- [ ] URL `?sid=xxx` 参数解析
- [ ] 后端 WebSocket 支持 `?sid=` 查询参数
- [ ] 后端 Session 多连接广播机制
- [ ] PatientVoiceView 基础布局（复用现有组件）
- [ ] ReceptionistMonitorView 基础布局（复用现有组件）

### P1（增强体验，~80 行）
- [ ] VoiceCircleButton 大圆按钮 + 动画
- [ ] CallQueueSidebar 来电队列（先用静态数据）
- [ ] 前台"接管对话"功能（发送文字 + TTS）
- [ ] 病人端简化样式（移除调试元素）

### P2（后续优化）
- [ ] 多 session 队列（真实接听场景）
- [ ] 前台标注功能（记录特殊情况）
- [ ] 音频回放（回听录音）
- [ ] 移动端适配优化

---

## 七、文件清单

### 新增文件
```
frontend/src/views/PatientVoiceView.vue          # 病人语音界面
frontend/src/views/ReceptionistMonitorView.vue  # 前台监控界面
frontend/src/components/VoiceCircleButton.vue   # 大圆语音按钮
frontend/src/components/CallQueueSidebar.vue    # 来电队列
frontend/src/components/MonitorConversation.vue # 只读对话面板
```

### 修改文件
```
frontend/src/state/session.ts                   # + URL 参数解析
frontend/src/main.ts                             # + 新路由
backend/app/runtime/websocket.py                # + Query 参数
backend/app/runtime/session.py                  # + 多连接广播
```

### 预估代码量
- 前端新增：~300 行（2 个视图 + 3 个组件）
- 前端修改：~30 行（session.ts + main.ts）
- 后端修改：~50 行（websocket.py + session.py）
- **总计：~380 行**

---

## 八、风险与备选方案

### 风险 1：WebSocket 多连接冲突
**现象**：两个客户端连接同一个 session，后端状态混乱
**方案**：
- 主客户端（病人端）：可发送 `audio_start`、`text_message`
- 从客户端（前台端）：只接收，不发送音频（除非"接管"）
- 后端用 `is_primary` 字段标记主连接

### 风险 2：音频播放冲突
**现象**：前台端也播放 TTS 音频
**方案**：
- 前台端初始化 `audioPlayer` 时不连接到 destination
- 或者在 URL 参数中加 `?audio=false`，前台端不播放

### 风险 3：演示时 session 过期
**现象**：刷新后 session 丢失
**方案**：
- URL 参数 `?sid=` 持久化，刷新后仍然有效
- 后端 session 保留 10 分钟（演示足够）

---

## 九、总结

### 核心改动
1. **URL Session Sharing**：20 行（前端 15 + 后端 5）
2. **多连接广播**：30 行（后端）
3. **PatientVoiceView**：120 行（新视图 + 样式）
4. **ReceptionistMonitorView**：150 行（新视图 + 队列组件）

### 演示效果
> **一个病人打进来，前台和 AI 在同一份数据上协作**

左边看到的是**流畅的语音对话**，右边看到的是**AI 的透视图**：
- ASR 识别 → 实体解析 → LLM 推理 → 知识库检索 → TTS 合成
- 记忆更新、引用溯源、决策过程，一目了然

这个设计不仅是演示工具，也是**真实的前台工作台原型** —— 未来前台接到电话，就是这样监控 AI 助手、必要时接管对话。
