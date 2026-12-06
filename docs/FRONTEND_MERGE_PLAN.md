# VoiceDesk 前端合并方案

**版本**: v1.0  
**日期**: 2026-12-06  
**目标**: 合并病人语音页与信息页、前台监控页与工作台，形成两个完整的角色界面

---

## 执行摘要

### 范围
- ✅ 只改 `frontend/` 目录
- ✅ 不改后端、不新增依赖、不改协议
- ✅ 不改 WebSocket 事件名（以 `protocol.ts` 和 `session.ts` 为准）
- ✅ 保留所有现有功能设计
- ✅ 展示数据与会话数据分离，便于下一轮后端接入

### 结果
- **病人端**: `#/patient?sid=...` 合并信息展示 + 语音交互
- **前台端**: `#/reception?sid=...` 合并工作台 + 实时监控

### 路由变更
| 旧路由 | 新路由 | 行为 |
|--------|--------|------|
| `#/patient` | `#/patient?sid=<auto>` | 保留所有信息，新增语音交互 |
| `#/patient/voice?sid=...` | `#/patient?sid=...` | 重定向到合并页，保留 sid |
| `#/reception` | `#/reception?sid=<auto>` | 保留所有工作台，新增实时监控 |
| `#/reception/monitor?sid=...` | `#/reception?sid=...` | 重定向到合并页，保留 sid |

---

## 1. 病人端合并设计

### 1.1 页面结构（从上到下）

```
┌─────────────────────────────────────┐
│ Header (Logo + 连接状态 + 语言选择)   │
├─────────────────────────────────────┤
│ 个人问候区                            │
│ "王女士，早上好"                       │
│ 连接状态指示 (绿点/灰点 + 文字)        │
├─────────────────────────────────────┤
│ 最近预约卡片                          │
│ [日期时间 | 医生科室 | 诊所诊室]       │
│ [改约] [取消预约]                      │
├─────────────────────────────────────┤
│ 当前对话卡片 (绑定 session)           │
│ ┌─────────────────────────────────┐ │
│ │ 对话标题 "AI 预约助手"             │ │
│ │ [消息列表 - 滚动区域]             │ │
│ │ • 用户消息 (右对齐，蓝绿背景)      │ │
│ │ • AI 消息 (左对齐，浅绿背景)       │ │
│ │ • 音频播放状态 (波形动画)          │ │
│ └─────────────────────────────────┘ │
│ [文字输入框] [发送按钮]               │
├─────────────────────────────────────┤
│ 语音交互区 (大圆按钮)                 │
│       ⭕ 点按说话                     │
│   提示文字: 粤语/普通话/English       │
├─────────────────────────────────────┤
│ 待确认卡片 (当 state.pending 存在)    │
│ [图标] [标题 + 明细]                  │
│ [确认] [修改/取消]                     │
├─────────────────────────────────────┤
│ 快捷操作                              │
│ [预约门诊][改约][查报告]...           │
├─────────────────────────────────────┤
│ 最近通话列表                          │
│ • 通话主题 | 时间 | 语言 | 状态        │
├─────────────────────────────────────┤
│ Tab Bar                              │
│ [首页][我的预约][消息][我的]          │
└─────────────────────────────────────┘
```

### 1.2 功能清单与数据绑定

#### ✅ 保留的功能（来自 PatientView）

| 功能模块 | 数据来源 | 类型 |
|---------|---------|------|
| 称呼与问候 "王女士，早上好" | 展示数据 `greetingName` | 展示数据 |
| 最近预约卡片（日期、医生、科室、诊所、诊室） | 展示数据 `upcomingAppointment` | 展示数据 |
| 改约 / 取消预约按钮 | 本地方法（暂无后端） | 展示数据 |
| 最近通话列表（主题、时间、语言、状态） | 展示数据 `recentCalls[]` | 展示数据 |
| 底部 Tab Bar（首页、我的预约、消息、我的） | 本地导航 | UI |

#### ✅ 保留的功能（来自 PatientVoiceView）

| 功能模块 | 数据来源 | 类型 |
|---------|---------|------|
| 连接状态 | `state.connected` | 会话数据 |
| 语言选择（粤/普/EN） | `state.langMode` + `setLang()` | 会话数据 |
| 当前对话列表 | `state.conversation` | 会话数据 |
| 大圆语音按钮 | `isRecording` + `audioCapture` | 会话数据 |
| 按钮状态（idle/recording/processing/speaking） | `state.phase` + `isRecording.value` | 会话数据 |
| 文字输入并发送 | `sendText()` | 会话数据 |
| 待确认卡片 | `state.pending` | 会话数据 |
| 确认 / 修改待确认 | `confirmAction()` | 会话数据 |
| Barge-in 打断 | `bargeIn()` + `audioPlayer.stop()` | 会话数据 |
| 音频波形动画 | `state.phase === 'speaking'` | 会话数据 |
| 快捷操作（预约、改约、查报告、联系前台） | `sendText()` | 会话数据 |

#### 🔄 合并后的新增

- **当前对话卡片**：将 `state.conversation` 嵌入主页，取代独立的语音交互页
- **语音按钮位置**：在对话卡片下方，视觉重心居中
- **统一导航**：顶栏"病人"高亮，不再有独立的 `/patient/voice` 路由

### 1.3 视觉设计规则

#### 配色
- 主色：`#0f766e` (teal-700)
- 背景：`linear-gradient(135deg, #dcf3ed 0%, #f8fbfa 55%, #edf6f4 100%)`
- 卡片背景：`rgba(255, 255, 255, 0.95)`
- 用户消息气泡：`#0f766e`（白字）
- AI 消息气泡：`#eaf7f4`（深字）

#### 布局
- 移动端固定宽度：`max-width: 390px`
- 卡片圆角：`1.5rem`
- 间距：卡片间 `1.5rem`，内容区 `1.25rem`
- 大圆按钮：`9.25rem` 直径，双层光晕

#### 交互
- 对话列表自动滚动到底
- 长按语音按钮开始录音，松开发送
- AI 说话时按下按钮触发 barge-in
- 文字输入 Enter 键发送

### 1.4 路由处理

```typescript
// App.vue 中的路由逻辑
if (hash.startsWith('#/patient/voice')) {
  // 提取 sid 参数
  const urlParams = new URLSearchParams(location.search);
  const sid = urlParams.get('sid');
  
  // 重定向到合并页，保留 sid
  window.location.hash = `#/patient${sid ? `?sid=${sid}` : ''}`;
}

// 没有 sid 时自动生成（沿用 ws/client.ts 的逻辑）
if (!urlParams.get('sid')) {
  const autoSid = sessionStorage.getItem('sessionId') || crypto.randomUUID();
  sessionStorage.setItem('sessionId', autoSid);
  // 可选：更新 URL，但不强制重定向
}
```

### 1.5 实现文件

#### 修改文件
- `frontend/src/App.vue`：添加路由重定向逻辑
- `frontend/src/views/PatientView.vue`：合并两页内容

#### 删除文件（可选）
- `frontend/src/views/PatientVoiceView.vue`（功能已合并，可删除或保留作参考）

---

## 2. 前台端合并设计

### 2.1 页面结构（三区域布局）

```
┌────────────────────────────────────────────────────────────────┐
│ Header: [Logo] VoiceDesk 前台工作台 | 前台 A 岗 | [连接状态]    │
├──────┬──────────────────────────────────────┬──────────────────┤
│      │                                      │                  │
│ 左侧 │             中间主区域                │   右侧待确认      │
│ 导航 │                                      │   与 AI 透视     │
│      │                                      │                  │
│ [队列│  ┌───────────────────────────────┐  │ ┌──────────────┐ │
│ 记录 │  │ 当前通话                       │  │ │ 待确认写库    │ │
│ 待办 │  │ ⏱ 通话计时 | 对方 | 语言       │  │ │ [标题]       │ │
│ 设置]│  │ [AI 正在代接] [LIVE 🎙]       │  │ │ [患者/医生]   │ │
│      │  │                               │  │ │ [时段/服务]   │ │
│      │  │ 🎵 波形动画                    │  │ │ [确认][作废] │ │
│      │  │                               │  │ └──────────────┘ │
│      │  │ 实时转写 (滚动区域)             │  │                  │
│      │  │ 👤 来电人: ...                │  │ ┌──────────────┐ │
│      │  │ 🤖 AI 前台: ...               │  │ │ AI 透视      │ │
│      │  │ 💬 正在说: ...                │  │ │ Tab:         │ │
│      │  │                               │  │ │ [Trace]      │ │
│      │  └───────────────────────────────┘  │ │ [Memory]     │ │
│      │                                      │ │ [Sources]    │ │
│      │  [结束通话][转人工][静音][保持]      │ │              │ │
│      │                                      │ │ 链路信息...   │ │
│      │  接管对话:                            │ │              │ │
│      │  [输入框] [发送]                      │ └──────────────┘ │
│      │                                      │                  │
├──────┴──────────────────────────────────────┴──────────────────┤
│ 底栏统计: 已接 42 | 待处理 3 | 转医生 8 | 失败 1               │
└────────────────────────────────────────────────────────────────┘
```

**左侧固定宽度**: `240px`  
**右侧固定宽度**: `320px`  
**中间**: `flex-grow: 1`

### 2.2 功能清单与数据绑定

#### ✅ 保留的功能（来自 ReceptionistView）

| 功能模块 | 数据来源 | 类型 |
|---------|---------|------|
| 左侧角色栏（队列、记录、待办、设置） | 本地导航 | UI |
| 来电队列 - 响铃（号码、等待秒数、事由） | 展示数据 `ringingCalls[]` | 展示数据 |
| 来电队列 - 保持（号码、等待秒数、事由） | 展示数据 `onHoldCalls[]` | 展示数据 |
| 来电队列 - 排队（号码、位次、事由） | 展示数据 `queuedCalls[]` | 展示数据 |
| 接听按钮、转医生按钮 | 本地方法（暂无后端） | 展示数据 |
| 转人工、静音、保持按钮 | 本地方法（暂无后端） | 展示数据 |
| 右侧待确认写库卡片结构 | 展示数据 `pendingRecords[]` | 展示数据 |
| 确认入库、作废按钮 | 本地方法（暂无后端） | 展示数据 |
| 底栏统计（已接、待处理、转医生、失败） | 展示数据 `stats` | 展示数据 |

#### ✅ 保留的功能（来自 ReceptionistMonitorView）

| 功能模块 | 数据来源 | 类型 |
|---------|---------|------|
| 当前 sid | `getSessionId()` | 会话数据 |
| 连接状态 | `state.connected` | 会话数据 |
| 通话计时 | `sessionDuration` (setInterval) | 会话数据 |
| 语言模式 | `state.langMode` | 会话数据 |
| Phase 状态 | `state.phase` | 会话数据 |
| 实时转写 | `state.conversation` | 会话数据 |
| AI 透视 - Trace | `state.traces` | 会话数据 |
| AI 透视 - Memory | `state.memory` | 会话数据 |
| AI 透视 - Sources | `state.sources` | 会话数据 |
| 链路信息（ASR、LLM、TTS、延迟） | `state.currentTurn` 各字段 | 会话数据 |
| 待确认数据 | `state.pending` | 会话数据 |
| 确认待确认 | `confirmAction()` | 会话数据 |
| 接管对话 | `takeover()` + `sendText()` | 会话数据 |
| 结束通话 | `endCall()` | 会话数据 |

#### 🔄 合并后的新增

- **队列中高亮当前 sid**：响铃列表中当前正在监控的通话显示高亮边框
- **待确认写库绑定 session**：当 `state.pending` 存在时，右侧卡片内容改用会话数据
- **AI 透视位置**：在右侧待确认卡片下方，使用 Tab 切换 Trace/Memory/Sources
- **接管对话输入框**：在中间主区域底部，默认隐藏，点击"接管对话"后显示

### 2.3 视觉设计规则

#### 配色
- 主色：`#0f766e` (teal-700)
- 背景：`#f8faf9`
- 卡片背景：`#ffffff`
- 高亮边框（当前通话）：`2px solid #0f766e`
- 波形动画：`#29ad98`

#### 布局
- 整体宽度：适应桌面（推荐 `min-width: 1280px`）
- 卡片圆角：`0.75rem`
- 左侧导航宽度：`240px`
- 右侧面板宽度：`320px`
- 中间主区域：剩余空间

#### 交互
- 实时转写自动滚动到底
- 波形动画在 `state.phase === 'speaking'` 时显示
- 接管对话后，AI 消息停止更新，改为手动输入
- AI 透视 Tab 切换无动画，即时显示

### 2.4 队列与当前通话的关联

```typescript
// 展示数据结构
const ringingCalls = ref([
  { 
    id: 'call-001', 
    phone: '138****5678', 
    waitTime: 12, 
    reason: '预约门诊',
    isCurrentSession: false // 新增字段
  },
  // ... 更多来电
]);

// 监听当前 sid，高亮队列中的对应项
watch(() => state.helloAck?.sessionId, (currentSid) => {
  ringingCalls.value.forEach(call => {
    call.isCurrentSession = (call.id === currentSid);
  });
});
```

**视觉**：当 `isCurrentSession === true` 时，该来电项显示 `2px solid #0f766e` 边框。

### 2.5 AI 透视布局

```vue
<div class="ai-insight">
  <div class="tab-header">
    <button :class="{ active: activeTab === 'trace' }" @click="activeTab = 'trace'">
      Trace
    </button>
    <button :class="{ active: activeTab === 'memory' }" @click="activeTab = 'memory'">
      Memory
    </button>
    <button :class="{ active: activeTab === 'sources' }" @click="activeTab = 'sources'">
      Sources
    </button>
  </div>
  
  <div v-show="activeTab === 'trace'" class="tab-content">
    <div class="metric-row">
      <span class="label">ASR</span>
      <span class="value">{{ state.currentTurn.asrProvider || 'N/A' }}</span>
      <span class="latency">{{ state.currentTurn.asrLatencyMs || 0 }}ms</span>
    </div>
    <div class="metric-row">
      <span class="label">LLM</span>
      <span class="value">{{ state.currentTurn.llmModel || 'N/A' }}</span>
      <span class="latency">{{ state.currentTurn.llmLatencyMs || 0 }}ms</span>
    </div>
    <div class="metric-row">
      <span class="label">TTS</span>
      <span class="value">{{ state.currentTurn.ttsProvider || 'N/A' }}</span>
      <span class="latency">{{ state.currentTurn.ttsLatencyMs || 0 }}ms</span>
    </div>
    <div class="metric-row">
      <span class="label">Total</span>
      <span class="latency">{{ state.currentTurn.totalLatencyMs || 0 }}ms</span>
    </div>
  </div>
  
  <div v-show="activeTab === 'memory'" class="tab-content">
    <div v-for="mem in state.memory" :key="mem.id" class="memory-item">
      <span class="key">{{ mem.key }}</span>
      <span class="value">{{ mem.value }}</span>
    </div>
    <div v-if="state.memory.length === 0" class="empty-state">
      暂无记忆数据
    </div>
  </div>
  
  <div v-show="activeTab === 'sources'" class="tab-content">
    <div v-for="src in state.sources" :key="src.id" class="source-item">
      <a :href="src.url" target="_blank">{{ src.title }}</a>
    </div>
    <div v-if="state.sources.length === 0" class="empty-state">
      暂无来源数据
    </div>
  </div>
</div>
```

### 2.6 路由处理

```typescript
// App.vue 中的路由逻辑
if (hash.startsWith('#/reception/monitor')) {
  const urlParams = new URLSearchParams(location.search);
  const sid = urlParams.get('sid');
  
  // 重定向到合并页，保留 sid
  window.location.hash = `#/reception${sid ? `?sid=${sid}` : ''}`;
}
```

### 2.7 实现文件

#### 修改文件
- `frontend/src/App.vue`：添加路由重定向逻辑
- `frontend/src/views/ReceptionistView.vue`：合并两页内容

#### 删除文件（可选）
- `frontend/src/views/ReceptionistMonitorView.vue`（功能已合并，可删除或保留作参考）

---

## 3. 实施步骤

### Step 1: 准备工作
1. 读取所有相关文件：
   - `frontend/src/App.vue`
   - `frontend/src/views/PatientView.vue`
   - `frontend/src/views/PatientVoiceView.vue`
   - `frontend/src/views/ReceptionistView.vue`
   - `frontend/src/views/ReceptionistMonitorView.vue`
   - `frontend/src/state/session.ts`
   - `frontend/src/protocol.ts`
   - `docs/ui/patient-voice-view.txt`
   - `docs/ui/receptionist-monitor-view.txt`

### Step 2: 合并病人端
1. 在 `PatientView.vue` 中：
   - 导入 `audioCapture`、`audioPlayer`、`bargeIn`
   - 添加 `isRecording`、`isStarting` 状态
   - 添加 `startVoice()`、`stopVoice()` 方法
   - 在 `onMounted` 中初始化音频
   - 在 `onUnmounted` 中释放音频资源
   - 在对话卡片下方插入大圆语音按钮
   - 修改对话列表数据源为 `state.conversation`
   - 修改待确认卡片数据源为 `state.pending`
   - 添加连接状态指示
   - 保留所有展示数据（问候、预约、通话列表）

2. 在 `App.vue` 中：
   - 添加 `#/patient/voice` → `#/patient` 重定向逻辑

### Step 3: 合并前台端
1. 在 `ReceptionistView.vue` 中：
   - 导入 `audioPlayer`
   - 添加 `sessionDuration`、`activeTab` 状态
   - 添加 `takeover()`、`endCall()` 方法
   - 在 `onMounted` 中初始化音频和计时器
   - 在 `onUnmounted` 中清理计时器和音频资源
   - 修改实时转写数据源为 `state.conversation`
   - 修改待确认数据源为 `state.pending`
   - 在右侧面板添加 AI 透视 Tab
   - 在中间区域底部添加接管对话输入框
   - 保留所有展示数据（队列、底栏统计）
   - 添加队列项的 `isCurrentSession` 高亮逻辑

2. 在 `App.vue` 中：
   - 添加 `#/reception/monitor` → `#/reception` 重定向逻辑

### Step 4: 验收
启动服务后访问：
- `http://localhost:5173/#/patient?sid=demo001`
- `http://localhost:5173/#/patient/voice?sid=demo001` → 应重定向到 `#/patient?sid=demo001`
- `http://localhost:5173/#/reception?sid=demo001`
- `http://localhost:5173/#/reception/monitor?sid=demo001` → 应重定向到 `#/reception?sid=demo001`

检查：
- ✅ 顶栏"病人"/"前台"高亮正确
- ✅ 病人页能看到问候、预约、对话、语音按钮、待确认、快捷操作、通话列表
- ✅ 前台页能看到队列三组、实时转写、待确认写库、AI 透视、底栏统计
- ✅ sid 参数在重定向后保留
- ✅ `state.conversation`、`state.pending` 显示正确
- ✅ 语音按钮、barge-in、接管对话功能正常

---

## 4. 后端下一轮接入字段清单

### 4.1 病人端 `#/patient?sid=...`

| 界面块 | 当前数据来源 | 类型 | session.ts 字段 | 后端需提供 |
|--------|------------|------|----------------|-----------|
| 称呼问候 | `greetingName` | 展示数据 | - | 用户姓名 API |
| 最近预约卡片 | `upcomingAppointment` | 展示数据 | - | 预约列表 API |
| 改约/取消按钮 | 本地方法 | 展示数据 | - | 预约操作 API |
| 连接状态 | `state.connected` | 会话数据 | `state.connected` | ✅ 已接入 |
| 语言选择 | `state.langMode` | 会话数据 | `state.langMode` | ✅ 已接入 |
| 当前对话 | `state.conversation` | 会话数据 | `state.conversation[]` | ✅ 已接入 |
| 大圆按钮状态 | `state.phase` + `isRecording` | 会话数据 | `state.phase` | ✅ 已接入 |
| 音频录音 | `audioCapture` | 会话数据 | - | ✅ 已接入 |
| 音频播放 | `audioPlayer` | 会话数据 | - | ✅ 已接入 |
| 待确认卡片 | `state.pending` | 会话数据 | `state.pending` | ✅ 已接入 |
| 确认/修改 | `confirmAction()` | 会话数据 | - | ✅ 已接入 |
| 快捷操作 | `sendText()` | 会话数据 | - | ✅ 已接入 |
| 最近通话列表 | `recentCalls[]` | 展示数据 | - | 通话历史 API |

**后端待接入**：
1. 用户姓名与问候语（GET `/api/user/profile`）
2. 预约列表（GET `/api/appointments`）
3. 预约操作（POST `/api/appointments/{id}/reschedule`、DELETE `/api/appointments/{id}`）
4. 通话历史（GET `/api/calls/history`）

### 4.2 前台端 `#/reception?sid=...`

| 界面块 | 当前数据来源 | 类型 | session.ts 字段 | 后端需提供 |
|--------|------------|------|----------------|-----------|
| 左侧角色栏导航 | 本地导航 | UI | - | - |
| 来电队列 - 响铃 | `ringingCalls[]` | 展示数据 | - | 队列状态 API |
| 来电队列 - 保持 | `onHoldCalls[]` | 展示数据 | - | 队列状态 API |
| 来电队列 - 排队 | `queuedCalls[]` | 展示数据 | - | 队列状态 API |
| 接听/转医生 | 本地方法 | 展示数据 | - | 通话操作 API |
| 当前 sid | `getSessionId()` | 会话数据 | `state.helloAck.sessionId` | ✅ 已接入 |
| 连接状态 | `state.connected` | 会话数据 | `state.connected` | ✅ 已接入 |
| 通话计时 | `sessionDuration` | 会话数据 | - | ✅ 已接入（本地计算） |
| 语言模式 | `state.langMode` | 会话数据 | `state.langMode` | ✅ 已接入 |
| Phase 状态 | `state.phase` | 会话数据 | `state.phase` | ✅ 已接入 |
| 实时转写 | `state.conversation` | 会话数据 | `state.conversation[]` | ✅ 已接入 |
| 转人工/静音/保持 | 本地方法 | 展示数据 | - | 通话操作 API |
| 接管对话 | `takeover()` + `sendText()` | 会话数据 | - | ✅ 已接入 |
| 结束通话 | `endCall()` | 会话数据 | - | ✅ 已接入 |
| 待确认写库 | `state.pending` | 会话数据 | `state.pending` | ✅ 已接入 |
| 确认入库/作废 | `confirmAction()` | 会话数据 | - | ✅ 已接入 |
| AI 透视 - Trace | `state.traces` + `state.currentTurn` | 会话数据 | `state.traces[]`, `state.currentTurn.*` | ✅ 已接入 |
| AI 透视 - Memory | `state.memory` | 会话数据 | `state.memory[]` | ✅ 已接入 |
| AI 透视 - Sources | `state.sources` | 会话数据 | `state.sources[]` | ✅ 已接入 |
| 底栏统计 | `stats` | 展示数据 | - | 统计 API |

**后端待接入**：
1. 实时队列状态（WebSocket 推送或轮询 `/api/queue/status`）
2. 通话操作（POST `/api/calls/{id}/answer`、POST `/api/calls/{id}/transfer`、POST `/api/calls/{id}/mute`、POST `/api/calls/{id}/hold`）
3. 底栏统计（GET `/api/stats/daily`）

---

## 5. 代码组织建议

### 5.1 展示数据与会话数据分离

```typescript
// PatientView.vue
const displayData = {
  greetingName: ref("王女士"),
  upcomingAppointment: ref({
    date: "2026-12-08",
    time: "14:30",
    doctor: "李医生",
    department: "内科",
    clinic: "中心诊所",
    room: "301"
  }),
  recentCalls: ref([
    { topic: "预约门诊", time: "12-05 10:30", lang: "粤语", status: "已办理" },
    { topic: "查询报告", time: "12-04 15:20", lang: "普通话", status: "已办理" },
  ])
};

// 会话数据直接从 session.ts 导入
import { state, getSessionId, sendText, confirmAction } from "../state/session";
```

**注释标记**：
```typescript
// 【展示数据】下一轮接入用户 API 替换
const greetingName = ref("王女士");

// 【会话数据】已接入 WebSocket
const conversation = computed(() => state.conversation);
```

### 5.2 组件拆分（可选，不强制）

如果单个文件过大（> 500 行），可拆分为：
- `PatientView.vue`（主容器）
- `PatientVoiceButton.vue`（大圆按钮组件）
- `PatientConversationCard.vue`（对话卡片）

但这轮不强制拆分，保持单文件也可以。

---

## 6. 视觉一致性检查清单

### 病人端与前台端的共性
- ✅ 主色 `#0f766e`
- ✅ 卡片圆角 `0.75rem` - `1.5rem`
- ✅ 连接状态指示（绿点/灰点 + 文字）
- ✅ 语言选择样式一致（前台端只显示，不提供切换）
- ✅ 待确认卡片结构一致（图标 + 标题 + 明细 + 按钮）
- ✅ 按钮样式统一（主按钮实心，次按钮描边）
- ✅ 字体：Inter、PingFang SC

### 病人端特有
- 移动端宽度 `max-width: 390px`
- 大圆按钮 `9.25rem` 直径，双层光晕
- 底部 Tab Bar
- 气泡对话样式

### 前台端特有
- 桌面宽度 `min-width: 1280px`
- 三栏布局（左 240px + 中间 flex-grow + 右 320px）
- 队列列表样式
- AI 透视 Tab
- 底栏统计

---

## 7. 未改动的路由

以下路由这轮不动：
- `#/desk`（调试工作台，仍指向 DeskView.vue）
- `#/admin`（管理员页）
- `#/doctor`（医生页）
- `#/staff`（员工页）
- `#/eval`（评估页）

---

## 8. 验收标准

### 功能验收
- [ ] 病人页：所有 PatientView 的信息仍然可见
- [ ] 病人页：所有 PatientVoiceView 的交互功能正常（语音按钮、文字输入、待确认、barge-in）
- [ ] 病人页：对话列表绑定 `state.conversation`
- [ ] 病人页：连接状态绑定 `state.connected`
- [ ] 病人页：路由 `#/patient/voice?sid=...` 重定向到 `#/patient?sid=...`
- [ ] 前台页：所有 ReceptionistView 的信息仍然可见
- [ ] 前台页：所有 ReceptionistMonitorView 的交互功能正常（实时转写、AI 透视、接管、结束通话）
- [ ] 前台页：实时转写绑定 `state.conversation`
- [ ] 前台页：待确认绑定 `state.pending`
- [ ] 前台页：AI 透视显示 Trace/Memory/Sources
- [ ] 前台页：路由 `#/reception/monitor?sid=...` 重定向到 `#/reception?sid=...`
- [ ] 顶栏导航高亮正确（病人页高亮"病人"，前台页高亮"前台"）
- [ ] sid 参数在所有重定向后保留

### 代码质量
- [ ] 展示数据与会话数据分离，注释标记清晰
- [ ] 无 TypeScript 编译错误
- [ ] 无 console 错误
- [ ] 前端构建成功（`npm run build`）

### 视觉验收
- [ ] 病人页与前台页配色统一
- [ ] 卡片、按钮、间距风格一致
- [ ] 移动端与桌面端响应式正常
- [ ] 对话列表、队列列表滚动流畅

---

## 9. 实施时间估算

| 任务 | 预估时间 |
|-----|---------|
| 读取相关文件 | 15 分钟 |
| 合并病人端（PatientView.vue） | 45 分钟 |
| 修改 App.vue 路由（病人端） | 5 分钟 |
| 合并前台端（ReceptionistView.vue） | 60 分钟 |
| 修改 App.vue 路由（前台端） | 5 分钟 |
| 验收测试 | 15 分钟 |
| 生成后端接入清单 | 10 分钟 |
| **总计** | **~2.5 小时** |

---

## 10. 交付物

1. **修改后的文件**：
   - `frontend/src/App.vue`
   - `frontend/src/views/PatientView.vue`
   - `frontend/src/views/ReceptionistView.vue`

2. **验收报告**（回复中包含）：
   - 功能清单逐项勾对
   - 后端接入字段清单
   - 验收截图（可选）

3. **不新增的文件**：
   - 不新建文档
   - 不修改后端代码
   - 不修改 `protocol.ts`（事件名不变）
   - 不新增 npm 依赖

---

## 11. 风险与缓解

| 风险 | 影响 | 缓解措施 |
|-----|------|---------|
| 合并后单文件代码量过大（> 600 行） | 可维护性降低 | 保留原有文件作参考，标记可拆分的组件边界 |
| 展示数据与会话数据混淆 | 后端接入时遗漏字段 | 代码注释清晰标记【展示数据】和【会话数据】 |
| 路由重定向丢失 sid | 双视角同步失效 | 重定向时显式拼接 `?sid=${sid}` |
| AI 透视布局挤压待确认卡片 | 视觉拥挤 | AI 透视使用可折叠 Tab，默认显示 Trace |

---

## 附录：关键代码片段

### A. 病人端路由重定向（App.vue）

```typescript
// 在 App.vue 的 setup 或 onMounted 中
const hash = window.location.hash;
if (hash.startsWith('#/patient/voice')) {
  const urlParams = new URLSearchParams(window.location.search);
  const sid = urlParams.get('sid');
  window.location.hash = `#/patient${sid ? `?sid=${sid}` : ''}`;
}
```

### B. 前台端队列高亮（ReceptionistView.vue）

```typescript
// 展示数据
const ringingCalls = ref([
  { id: 'call-001', phone: '138****5678', waitTime: 12, reason: '预约门诊' },
  { id: 'call-002', phone: '139****1234', waitTime: 8, reason: '查询报告' },
]);

// 监听当前 sid
const currentSessionId = computed(() => state.helloAck?.sessionId);

// 判断是否为当前会话
function isCurrentSession(callId: string): boolean {
  return callId === currentSessionId.value;
}
```

```vue
<div
  v-for="call in ringingCalls"
  :key="call.id"
  :class="['call-item', { 'current-session': isCurrentSession(call.id) }]"
>
  {{ call.phone }} | {{ call.waitTime }}s | {{ call.reason }}
</div>
```

```css
.call-item.current-session {
  border: 2px solid #0f766e;
  background: rgba(15, 118, 110, 0.05);
}
```

### C. AI 透视 Tab 切换（ReceptionistView.vue）

```typescript
const activeTab = ref<'trace' | 'memory' | 'sources'>('trace');
```

```vue
<div class="ai-insight">
  <div class="tab-header">
    <button
      :class="{ active: activeTab === 'trace' }"
      @click="activeTab = 'trace'"
    >
      Trace
    </button>
    <button
      :class="{ active: activeTab === 'memory' }"
      @click="activeTab = 'memory'"
    >
      Memory
    </button>
    <button
      :class="{ active: activeTab === 'sources' }"
      @click="activeTab = 'sources'"
    >
      Sources
    </button>
  </div>
  
  <div v-show="activeTab === 'trace'" class="tab-content">
    <!-- Trace 内容 -->
  </div>
  <div v-show="activeTab === 'memory'" class="tab-content">
    <!-- Memory 内容 -->
  </div>
  <div v-show="activeTab === 'sources'" class="tab-content">
    <!-- Sources 内容 -->
  </div>
</div>
```

---

**方案结束**  
准备好后，交给 Sonnet 实施 ✅
