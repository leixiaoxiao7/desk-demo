<template>
  <!--
    Receptionist merged view: live queue + current call monitoring + AI insight + pending confirmations
  -->
  <div class="monitor-view">
    <!-- Top Bar -->
    <header class="monitor-header">
      <div class="logo">
        <div class="icon-box"></div>
        <h1>VoiceDesk 前台工作台</h1>
      </div>
      <div class="session-info">
        <div class="info-box">
          <span class="dot" :class="{ online: state.connected && !state.ended }"></span>
          <div class="text">
            <small>SESSION</small>
            <strong>{{ displaySessionId }}</strong>
          </div>
        </div>
        <div class="info-box">
          <strong>{{ formatDuration(sessionDuration) }}</strong>
        </div>
        <button class="btn-end" :disabled="!!state.ended" @click="endCall">结束通话</button>
      </div>
    </header>

    <div class="monitor-body">
      <!-- Left: Call Queue -->
      <aside class="queue-sidebar">
        <div class="sidebar-header">
          <h2>来电队列</h2>
          <span class="badge">{{ queueTotal }} 通</span>
        </div>

        <div class="queue-group">
          <div class="group-label ringing">响铃</div>
          <div
            v-for="q in ringingCalls"
            :key="q.id"
            :class="['queue-item', { active: isCurrentSession(q.id) }]"
          >
            <div class="side-bar active"></div>
            <div class="caller-avatar">*</div>
            <span v-if="q.handling === 'ai'" class="status-dot active"></span>
            <div class="call-info">
              <strong>****{{ q.phoneLast4 }}</strong>
              <small>{{ q.waitSec }}s · {{ q.lang }}</small>
              <p class="intent">意向：{{ q.intent }}</p>
              <span class="queue-pill" :class="handlingClass(q)">{{ handlingLabel(q) }}</span>
              <button
                v-if="q.handling === 'ai'"
                type="button"
                class="queue-btn"
                @click="takeOverQueueItem(q.id)"
              >
                接手
              </button>
            </div>
          </div>
        </div>

        <div class="queue-group">
          <div class="group-label held">保持</div>
          <div v-for="q in onHoldCalls" :key="q.id" class="queue-item">
            <div class="side-bar warning"></div>
            <div class="caller-avatar">*</div>
            <div class="call-info">
              <strong>****{{ q.phoneLast4 }}</strong>
              <small>保持 {{ q.waitSec }}s · {{ q.lang }}</small>
              <p class="intent">意向：{{ q.intent }}</p>
              <div class="queue-actions">
                <button type="button" class="queue-btn" @click="transferToHuman(q.id)">转人工</button>
                <button type="button" class="queue-btn ghost" @click="releaseHold(q.id)">放回</button>
              </div>
            </div>
          </div>
        </div>

        <div class="queue-group">
          <div class="group-label queued">排队</div>
          <div v-for="q in queuedCalls" :key="q.id" class="queue-item">
            <div class="caller-avatar">*</div>
            <div class="call-info">
              <strong>****{{ q.phoneLast4 }}</strong>
              <small>第 {{ q.position }} 位 · {{ q.lang }}</small>
              <p class="intent">意向：{{ q.intent }}</p>
            </div>
          </div>
        </div>

        <div class="stats stats-badge-wrap">
          <DemoBadge />
          <h3>今日统计</h3>
          <div class="stat-item">
            <span class="dot active"></span>
            <span class="label">进行中（AI 处理中）</span>
            <strong class="value">{{ deskStats.inProgress }}</strong>
          </div>
          <div class="stat-item">
            <span class="dot completed"></span>
            <span class="label">已完成</span>
            <strong class="value">{{ deskStats.completed }}</strong>
          </div>
          <div class="stat-item sub">
            <span class="label">AI 自动完成</span>
            <strong class="value">{{ deskStats.autoCompleted }}</strong>
          </div>
          <div class="stat-item sub">
            <span class="label">转人工</span>
            <strong class="value">{{ deskStats.handedOff }}</strong>
          </div>
        </div>
      </aside>

      <!-- Middle: Current Call -->
      <main class="conversation-main">
        <div class="main-header">
          <div class="view-tabs">
            <button
              v-for="v in viewTabs"
              :key="v.key"
              type="button"
              :class="['view-tab', { active: currentView === v.key }]"
              @click="currentView = v.key"
            >
              {{ v.label }}
            </button>
          </div>
          <span v-if="currentView === 'call' && state.phase === 'speaking'" class="ai-status">
            <span class="dot online"></span> AI 正在回复
          </span>
        </div>

        <div v-show="currentView === 'call'" class="call-view">
        <div class="conversation-box">
          <div class="box-header">
            <span class="title">实时对话</span>
            <span class="meta">自动滚动 · Turn {{ state.currentTurn.turnNo || 0 }}</span>
          </div>
          <SessionEndedBanner />
          <!-- 【会话数据】已接入 WebSocket -->
          <div class="messages">
            <div
              v-for="(msg, idx) in state.conversation"
              :key="idx"
              :class="['message', msg.role, msg.senderType]"
            >
              <div class="bubble">{{ msg.text }}</div>
              <span class="meta">{{ getMessageLabel(msg) }}</span>
            </div>

            <!-- Audio Status -->
            <div v-if="state.phase === 'speaking'" class="audio-playing">
              <div class="waveform">
                <div v-for="i in 12" :key="i" class="bar"></div>
              </div>
              <span class="text">正在播放</span>
              <span class="time">播放中</span>
            </div>
          </div>
        </div>

        <!-- 【会话数据】已接入 WebSocket -->
        <div class="pending-action" v-if="state.pending">
          <h3>待确认操作</h3>
          <div class="action-card">
            <div class="side-bar warning"></div>
            <div class="card-content">
              <p class="tag">{{ state.pending.kind }}</p>
              <h4>{{ state.pending.title }}</h4>
              <p class="details">{{ state.pending.lines.map(l => `${l.label}: ${l.value}`).join(' · ') }}</p>
            </div>
            <div class="card-actions">
              <button class="btn-write" :disabled="!!state.ended" @click="confirmAction">写入档案</button>
              <button class="btn-modify" :disabled="!!state.ended" @click="cancelPending">取消</button>
            </div>
          </div>
        </div>

        <div class="quick-actions">
          <h3>快捷操作</h3>
          <div class="action-buttons">
            <button
              class="btn-takeover"
              :class="{ active: isTakenOver }"
              :disabled="!!state.ended"
              @click="takeOver"
            >
              接管对话
            </button>
            <button class="btn-end-danger" :disabled="!!state.ended" @click="endCall">结束通话</button>
          </div>
        </div>

        <!-- 【会话数据】已接入 WebSocket -->
        <div v-if="isTakenOver" class="takeover-input">
          <p class="label">前台消息（接管后发送并朗读）</p>
          <div class="input-row">
            <input
              v-model="takeoverMessage"
              placeholder="输入消息替代 AI..."
              @keyup.enter="sendTakeoverMessage"
            />
            <button class="btn-send" @click="sendTakeoverMessage">发送</button>
          </div>
        </div>
        </div>

        <!-- 预约 / 患者 / 医生排班：均读取 SQLite 真实数据 -->
        <div v-show="currentView === 'appointments'" class="view-panel">
          <AppointmentsPanel />
        </div>

        <div v-show="currentView === 'search'" class="view-panel">
          <PatientSearchPanel />
        </div>

        <div v-show="currentView === 'doctors'" class="view-panel">
          <DoctorsPanel />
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

        <!-- 【会话数据】已接入 WebSocket -->
        <div class="tab-content">
          <!-- Trace Panel -->
          <div v-show="activeTab === 'Trace'" class="trace-panel">
            <div class="panel-header">
              <h3>本轮处理链路</h3>
              <span class="turn-badge">Turn {{ state.currentTurn.turnNo || 0 }}</span>
            </div>
            <div class="trace-data">
              <div class="trace-row">
                <span class="key">phase</span>
                <span class="value">{{ state.phase }}</span>
              </div>
              <div class="trace-row">
                <span class="key">lang_mode</span>
                <span class="value">{{ state.langMode }}</span>
              </div>
              <div class="trace-row">
                <span class="key">reply_lang</span>
                <span class="value">{{ state.replyLang || 'null' }}</span>
              </div>
            </div>
          </div>

          <!-- Memory Panel -->
          <div v-show="activeTab === 'Memory'" class="memory-panel">
            <div class="panel-header">
              <h3>Memory · 本次更新</h3>
            </div>
            <div v-for="(item, idx) in state.memory" :key="idx" class="memory-item">
              <span class="dot new"></span>
              <span class="label">{{ item.kind }}</span>
              <span class="value">{{ item.text }}</span>
            </div>
            <p v-if="state.memory.length === 0" class="empty-hint">暂无记忆数据</p>
          </div>

          <!-- Sources Panel -->
          <div v-show="activeTab === 'Sources'" class="sources-panel">
            <div class="panel-header">
              <h3>Sources · 知识库引用</h3>
            </div>
            <div v-for="(source, i) in state.sources" :key="i" class="source-item">
              <span class="source-label">S{{ i + 1 }}</span>
              <span class="source-text">{{ source.title || source.doc_id }}</span>
              <span class="source-score">{{ source.score?.toFixed(2) || 'N/A' }}</span>
            </div>
            <p v-if="state.sources.length === 0" class="empty-hint">暂无引用来源</p>
          </div>
        </div>

        <div class="health-monitor">
          <h3>服务健康</h3>
          <div class="health-items">
            <div class="health-item">
              <span class="dot online"></span>
              <span class="label">连接正常</span>
            </div>
          </div>
        </div>
      </aside>
    </div>

    <!-- Status Bar -->
    <div v-if="toastMessage" class="demo-toast">{{ toastMessage }}</div>

    <footer class="status-bar">
      <span class="dot" :class="{ online: state.connected && !state.ended }"></span>
      <span class="text">{{ connectionStatusText }}</span>
      <span class="text muted">后端 ws://localhost:8000</span>
      <span class="text muted">Session {{ displaySessionId }}</span>
      <span class="text muted sync-hint">同一会话 · 患者端实时同步</span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import { connectSession, state, getSessionId, sendHumanMessage, confirmAction as confirm, cancelAction, setHumanTakeover } from "../state/session";
import audioPlayer from "../audio/player";
import DemoBadge from "../components/DemoBadge.vue";
import SessionEndedBanner from "../components/SessionEndedBanner.vue";
import AppointmentsPanel from "../components/AppointmentsPanel.vue";
import PatientSearchPanel from "../components/PatientSearchPanel.vue";
import DoctorsPanel from "../components/DoctorsPanel.vue";
import {
  deskStats,
  queue,
  releaseHold,
  takeOverQueueItem,
  toastMessage,
  transferToHuman,
} from "../demo/store";
import type { QueueItem } from "../demo/types";

const ringingCalls = computed(() => queue.filter((q) => q.status === "ringing"));
const onHoldCalls = computed(() => queue.filter((q) => q.status === "held"));
const queuedCalls = computed(() => queue.filter((q) => q.status === "queued"));
const queueTotal = computed(() => queue.length);

function handlingLabel(q: QueueItem): string {
  if (q.handling === "human") return "人工处理中";
  if (q.handling === "suggest_human") return "建议转人工";
  return "AI 接听中";
}

function handlingClass(q: QueueItem): string {
  if (q.handling === "human") return "human";
  if (q.handling === "suggest_human") return "warn";
  return "ai";
}

// 【会话数据】已接入 WebSocket
const sessionDuration = ref(0);
const isTakenOver = ref(false);
const takeoverMessage = ref("");
const activeTab = ref("Trace");
const tabs = ["Trace", "Memory", "Sources"];
let durationTimer: number | null = null;

type MainView = "call" | "appointments" | "search" | "doctors";
const currentView = ref<MainView>("call");
const viewTabs: { key: MainView; label: string }[] = [
  { key: "call", label: "当前通话" },
  { key: "appointments", label: "预约列表" },
  { key: "search", label: "患者列表" },
  { key: "doctors", label: "医生排班" },
];

const displaySessionId = computed(() => {
  const sid = getSessionId();
  return sid ? sid.substring(0, 8) : 'N/A';
});

const connectionStatusText = computed(() => {
  if (state.ended) return "会话已结束";
  return state.connected ? "已连接" : "未连接";
});

function isCurrentSession(_callId: string): boolean {
  // 演示队列 Q-001 对应当前王女士会话；与 WebSocket session id 解耦
  return _callId === "Q-001";
}

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function getMessageLabel(msg: any): string {
  if (msg.role === "user") return "VOICE";
  if (msg.senderType === "human") return "Human Service";
  return "Agent";
}

function takeOver() {
  isTakenOver.value = true;
  setHumanTakeover(true);  // Notify backend
  console.log("[ReceptionistView] Taking over conversation");
}

function sendTakeoverMessage() {
  if (!takeoverMessage.value.trim()) return;

  // Send as human message - backend bypasses AI, emits assistant_sentence
  // with sender_type="human" (rendered on the agent/left side) and TTS audio.
  // No optimistic push: the server echo is the single source of truth.
  sendHumanMessage(takeoverMessage.value);
  takeoverMessage.value = "";
}

function endCall() {
  if (window.confirm("确定结束此通话？")) {
    console.log("[ReceptionistView] Ended call");
    // TODO: 实际结束通话逻辑
  }
}

function confirmAction() {
  if (!state.pending) return;
  confirm();
}

function cancelPending() {
  cancelAction();
}

watch(
  () => state.ended,
  (ended) => {
    if (ended) {
      audioPlayer.stop();
      isTakenOver.value = false;
    }
  },
);

watch(
  () => state.helloAck.sessionId,
  () => {
    sessionDuration.value = 0;
    isTakenOver.value = false;
    takeoverMessage.value = "";
  },
);

onMounted(async () => {
  connectSession();

  // Initialize audio player (for monitoring audio status)
  await audioPlayer.initialize();

  console.log(`[ReceptionistView] Monitoring session: ${getSessionId()}`);

  // Update session duration
  durationTimer = window.setInterval(() => {
    sessionDuration.value++;
  }, 1000);
});

onUnmounted(() => {
  if (durationTimer !== null) {
    clearInterval(durationTimer);
  }
  // Release audio resources
  audioPlayer.release();
});
</script>

<style scoped>
/* Receptionist Merged View Styles */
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

.queue-group {
  margin-bottom: 1.25rem;
}

.group-label {
  font-size: 0.65625rem;
  font-weight: 750;
  margin-bottom: 0.625rem;
  opacity: 0.8;
  text-transform: uppercase;
}

.group-label.ringing {
  color: #ffd4d4;
}

.group-label.held {
  color: #ffe4b8;
}

.group-label.queued {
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
  box-shadow: 0 0.25rem 0.5rem rgba(23, 75, 67, 0.15);
  border: 2px solid #0f766e;
  background: rgba(15, 118, 110, 0.05);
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

.queue-item .side-bar.warning {
  background: #f59e0b;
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

.stat-item .label {
  flex: 1;
  color: #dcfff8;
}

.stat-item .value {
  font-size: 0.9375rem;
  font-weight: 800;
  color: #fff;
}

.stat-item.sub {
  padding-left: 1.25rem;
  opacity: 0.92;
}

.stat-item.sub .label {
  font-size: 0.625rem;
}

.stats-badge-wrap {
  position: relative;
  padding-top: 1.75rem;
}

.stats-badge-wrap :deep(.demo-badge) {
  color: #dcfff8;
  background: rgba(255, 255, 255, 0.12);
}

.queue-pill {
  display: inline-block;
  margin-top: 0.35rem;
  padding: 0.15rem 0.5rem;
  border-radius: 999px;
  font-size: 0.625rem;
  font-weight: 700;
}

.queue-pill.ai {
  background: #e9f8f5;
  color: #0f766e;
}

.queue-pill.warn {
  background: #fef3c7;
  color: #92400e;
}

.queue-pill.human {
  background: #dbeafe;
  color: #1e40af;
}

.queue-btn {
  margin-top: 0.5rem;
  padding: 0.35rem 0.65rem;
  border-radius: 0.5rem;
  border: none;
  background: #0f766e;
  color: #fff;
  font-size: 0.625rem;
  font-weight: 700;
  cursor: pointer;
}

.queue-btn.ghost {
  background: #fff;
  color: #0f766e;
  border: 1px solid #0f766e;
}

.queue-actions {
  display: flex;
  gap: 0.35rem;
  flex-wrap: wrap;
}

.demo-toast {
  position: fixed;
  bottom: 4rem;
  left: 50%;
  transform: translateX(-50%);
  padding: 0.65rem 1.25rem;
  background: #173d37;
  color: #fff;
  font-size: 0.75rem;
  border-radius: 0.75rem;
  z-index: 30;
  box-shadow: var(--shadow-md);
}

.conversation-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.main-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1.25rem;
  flex: none;
}

.main-header h2 {
  font-size: 1.0625rem;
  font-weight: 750;
  color: #102a26;
  margin: 0;
}

.view-tabs {
  display: flex;
  gap: 0.375rem;
  padding: 0.3125rem;
  background: #f2f7f6;
  border-radius: 0.8125rem;
}

.view-tab {
  padding: 0.5rem 0.9375rem;
  border: none;
  background: transparent;
  color: #617a75;
  font-size: 0.75rem;
  font-weight: 700;
  border-radius: 0.625rem;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}

.view-tab.active {
  background: #fff;
  color: #0f766e;
  border: 1px solid #0f766e;
}

.call-view {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.view-panel {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border: 1px solid #dce8e5;
  border-radius: 1.0625rem;
  overflow: hidden;
}

.view-panel > * {
  flex: 1;
  min-height: 0;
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
  max-height: 400px;
  overflow-y: auto;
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

/* Human receptionist messages - blue border */
.message.assistant.human .bubble {
  background: #f8fbff;
  border: 1px solid #dbe4f3;
  border-left: 0.25rem solid #3b82f6;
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

.card-actions button:disabled,
.action-buttons button:disabled,
.btn-end:disabled {
  opacity: 0.45;
  cursor: not-allowed;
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
  background: #0f766e;
  color: #fff;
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

.turn-badge {
  padding: 0.3125rem 0.75rem;
  border-radius: 0.71875rem;
  font-size: 0.59375rem;
  font-weight: 700;
  background: #e7f8f3;
  color: #0f766e;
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

.empty-hint {
  font-size: 0.75rem;
  color: #899b98;
  text-align: center;
  padding: 2rem 0;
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

.dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 50%;
  background: #94a3b8;
}

.dot.online {
  background: #10b981;
}

.status-bar {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1.5rem;
  background: #fff;
  border-top: 1px solid #dbe7e4;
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
