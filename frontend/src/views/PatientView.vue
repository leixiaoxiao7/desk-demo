<template>
  <!-- Patient mobile web: merged information + voice interaction -->
  <div class="phone-shell">
    <!-- Header -->
    <header class="voice-header">
      <div class="logo">
        <div class="icon-box"></div>
        <h1>VoiceDesk</h1>
      </div>
      <div class="status">
        <span class="dot" :class="{ online: state.connected }"></span>
        <span class="text">{{ state.connected ? '已连接' : '未连接' }}</span>
      </div>
      <div class="lang-selector">
        <button :class="{ active: state.langMode === 'yue' }" @click="setLang('yue')">粤</button>
        <button :class="{ active: state.langMode === 'zh' }" @click="setLang('zh')">普</button>
        <button :class="{ active: state.langMode === 'en' }" @click="setLang('en')">EN</button>
      </div>
    </header>

    <div class="phone-top">
      <h1>{{ greetingName }}，下午好 👋</h1>
      <p>有什么可以帮您？</p>
    </div>

    <div class="phone-body">
      <div v-if="upcoming" class="vd-card appt appt-wrap">
        <DemoBadge />
        <div class="appt-tag">最近预约</div>
        <div class="appt-main">
          <div v-if="upcoming.status === 'cancelled'" class="when muted">预约已取消</div>
          <div v-else class="when">
            {{ upcoming.date }} {{ upcoming.weekday }} · {{ upcoming.time }}
          </div>
          <div class="who">{{ upcoming.doctor }} · {{ upcoming.dept }}</div>
          <div class="addr">{{ upcoming.clinic }} · {{ upcoming.room }}</div>
        </div>
        <div v-if="upcoming.status !== 'cancelled'" class="appt-actions">
          <button class="vd-btn ghost sm" type="button" @click="onReschedule">改约</button>
          <button class="vd-btn danger sm" type="button" @click="onCancel">取消</button>
        </div>
      </div>

      <!-- Voice Circle Button -->
      <div class="voice-zone voice-zone-compact">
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

      <div class="conversation-card">
        <div class="card-header">
          <span class="title">当前对话</span>
          <span class="status"><span class="dot online"></span> AI 在线</span>
        </div>
        <div class="messages">
          <div
            v-for="(msg, idx) in recentMessages"
            :key="idx"
            :class="['message', msg.role]"
          >
            <div class="bubble">{{ msg.text }}</div>
            <span class="meta">{{ msg.role === 'user' ? 'VOICE' : 'AUDIO' }}</span>
          </div>

          <!-- AI Audio Playing Status -->
          <div v-if="state.phase === 'speaking'" class="audio-status">
            <div class="waveform">
              <div v-for="i in 12" :key="i" class="bar" :style="{ animationDelay: `${i * 0.1}s` }"></div>
            </div>
            <span class="text">正在播放</span>
          </div>
        </div>

        <!-- Text Input -->
        <div class="text-input-row">
          <input
            v-model="textInput"
            placeholder="输入文字..."
            @keyup.enter="sendTextInput"
          />
          <button class="send-btn" @click="sendTextInput">➤</button>
        </div>
      </div>

      <!-- Appointment Confirmation Card (if pending action) -->
      <!-- 【会话数据】已接入 WebSocket -->
      <div v-if="state.pending" class="appointment-card">
        <div class="card-icon">
          <svg viewBox="0 0 24 24" fill="none" stroke="#0f766e" stroke-width="1.6" stroke-linecap="round">
            <rect x="3" y="4" width="18" height="18" rx="2"/>
            <path d="M3 10h18M9 2v4M15 2v4"/>
          </svg>
        </div>
        <div class="card-content">
          <p class="tag">待确认 · {{ state.pending.kind }}</p>
          <h3 class="datetime">{{ state.pending.title }}</h3>
          <p class="details">{{ state.pending.lines.map(l => `${l.label}: ${l.value}`).join(' · ') }}</p>
        </div>
        <div class="card-actions">
          <button class="btn-confirm" @click="confirmAction">确认预约</button>
          <button class="btn-modify" @click="modifyAction">修改时间</button>
        </div>
      </div>

      <!-- Quick chips -->
      <div class="chips">
        <button v-for="action in quickActions" :key="action" class="chip" @click="quickAsk(action)">
          {{ action }}
        </button>
      </div>

      <div class="recent-wrap">
        <h2 class="vd-section-title">最近通话</h2>
        <DemoBadge />
        <div v-for="h in recentCalls" :key="h.id" class="vd-card h-card">
          <div class="h-row">
            <strong>{{ h.topic }}</strong>
            <span class="vd-pill" :class="h.result === 'success' ? 'ok' : 'err'">
              {{ h.result === "success" ? "已办理" : "未完成" }}
            </span>
          </div>
          <div class="h-sub">{{ h.timeAgo }} · {{ h.lang }}</div>
        </div>
      </div>
    </div>

    <div v-if="toastMessage" class="demo-toast">{{ toastMessage }}</div>

    <nav class="phone-tabbar">
      <button type="button" class="active">
        <span class="icon">🏠</span>首页
      </button>
      <button type="button" @click="onOtherTab">
        <span class="icon">📅</span>我的预约
      </button>
      <button type="button" @click="onOtherTab">
        <span class="icon">💬</span>消息
      </button>
      <button type="button" @click="onOtherTab">
        <span class="icon">👤</span>我的
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId, sendText, confirmAction as confirm, bargeIn } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import DemoBadge from "../components/DemoBadge.vue";
import {
  cancelPatientAppointment,
  patientProfile,
  patientRecentCalls,
  patientUpcoming,
  reschedulePatientAppointment,
  showToast,
  toastMessage,
} from "../demo/store";

const greetingName = computed(() => patientProfile.value?.name ?? "您好");
const upcoming = patientUpcoming;
const recentCalls = patientRecentCalls;
function onReschedule() {
  reschedulePatientAppointment();
}

function onCancel() {
  if (window.confirm("确定取消预约？")) {
    cancelPatientAppointment();
  }
}

function onOtherTab() {
  showToast("演示版暂未开放");
}

// 【会话数据】已接入 WebSocket
const textInput = ref("");
const quickActions = ["预约门诊", "改约", "查报告", "联系前台"];
const isRecording = ref(false);
const isStarting = ref(false);

// Recent 5 messages
const recentMessages = computed(() => state.conversation.slice(-5));

// Voice button state
const voiceState = computed(() => {
  if (isRecording.value) return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "processing") return "processing";
  return "idle";
});

function setLang(lang: "auto" | "yue" | "en" | "zh") {
  state.langMode = lang;
}

async function startVoice(event: PointerEvent) {
  if (!state.connected || isStarting.value || isRecording.value) return;

  const button = event.currentTarget as HTMLButtonElement;
  button.setPointerCapture(event.pointerId);

  // Barge-in if AI is speaking
  if (state.phase === "speaking" && state.currentTurn.turnNo !== null) {
    audioPlayer.stop();
    bargeIn(state.currentTurn.turnNo);
    console.log("[PatientView] Barge-in triggered");
  }

  const turnNo = state.currentTurn.turnNo || 0;
  isStarting.value = true;
  try {
    await audioCapture.startRecording(turnNo);
    isRecording.value = audioCapture.isRecording;
  } catch (err) {
    console.error("[PatientView] startRecording failed:", err);
    isRecording.value = false;
  } finally {
    isStarting.value = false;
  }
}

function stopVoice() {
  if (isStarting.value || isRecording.value) {
    audioCapture.stopRecording();
  }
  isRecording.value = audioCapture.isRecording;
}

function sendTextInput() {
  if (!textInput.value.trim()) return;
  sendText(textInput.value);
  textInput.value = "";
}

function quickAsk(action: string) {
  textInput.value = action;
  sendTextInput();
}

function confirmAction() {
  if (!state.pending) return;
  confirm();
}

function modifyAction() {
  // TODO: 修改时间逻辑
  console.log("修改时间");
}

onMounted(async () => {
  connectSession();

  // Initialize audio
  await audioPlayer.initialize();
  await audioCapture.initialize().catch((err) => {
    console.error("[PatientView] Failed to initialize capture:", err);
  });

  console.log(`[PatientView] Connected to session: ${getSessionId()}`);
});

onUnmounted(() => {
  // Release audio resources
  if (isRecording.value || isStarting.value) {
    audioCapture.cancelRecording();
    isRecording.value = false;
  }
  audioCapture.release();
  audioPlayer.release();
});
</script>

<style scoped>
/* Merged styles from PatientView + PatientVoiceView */
.phone-shell {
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
  background: #94a3b8;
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

.phone-top {
  padding: 0.9375rem 1.375rem 0.625rem;
}

.phone-top h1 {
  font-size: 1.6875rem;
  font-weight: 760;
  color: #112d29;
  margin: 0 0 0.5rem;
}

.phone-top p {
  color: var(--text-2);
  margin: 0;
}

.phone-body {
  padding: 0 1.125rem 1.875rem;
  flex: 1;
}

.vd-card {
  background: rgba(255, 255, 255, 0.95);
  border-radius: 1.5rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
}

.appt {
  padding: 18px;
  margin-bottom: 12px;
}
.appt-wrap {
  position: relative;
  padding-top: 26px;
}
.when.muted {
  color: var(--text-3);
  font-size: 16px;
}
.voice-zone-compact {
  margin: 1rem 0 1.25rem;
}
.recent-wrap {
  position: relative;
  margin-top: 20px;
}
.recent-badge {
  position: absolute;
  top: 0;
  right: 0;
}
.recent-wrap :deep(.demo-badge) {
  position: absolute;
  top: 0;
  right: 0;
}
.demo-toast {
  position: fixed;
  bottom: 5.5rem;
  left: 50%;
  transform: translateX(-50%);
  max-width: 340px;
  padding: 10px 16px;
  background: #173d37;
  color: #fff;
  font-size: 12px;
  border-radius: 10px;
  z-index: 40;
  text-align: center;
  box-shadow: var(--shadow-md);
}
.appt-tag {
  font-size: 12px;
  color: #0f766e;
  font-weight: 600;
}
.appt-main { margin: 10px 0; }
.when { font-size: 18px; font-weight: 700; }
.who { color: var(--text-2); margin-top: 4px; }
.addr { color: var(--text-3); font-size: 13px; margin-top: 2px; }
.appt-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

.vd-btn {
  padding: 0.5rem 1rem;
  border-radius: 0.78125rem;
  font-size: 0.6875rem;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.2s;
}

.vd-btn.ghost {
  background: #fff;
  color: #0f766e;
  border: 1px solid #0f766e;
}

.vd-btn.danger {
  background: #fff5f5;
  color: #c73737;
  border: 1px solid #ef9b9b;
}

.vd-btn.sm {
  padding: 0.5rem 1rem;
  font-size: 0.65625rem;
}

.conversation-card {
  padding: 1.5625rem 1.25rem;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 1.5rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
  margin-bottom: 1.875rem;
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
  max-height: 200px;
  overflow-y: auto;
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
  margin: 0 0 1.5rem;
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
  flex-shrink: 0;
}

.card-icon svg {
  width: 1.0625rem;
  height: 1.0625rem;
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
  flex-direction: column;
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
  white-space: nowrap;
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

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0;
  overflow-x: auto;
  scrollbar-width: none;
}

.chips::-webkit-scrollbar {
  display: none;
}

.chip {
  padding: 0.5rem 1rem;
  background: #fff;
  border: 1px solid #d8e6e3;
  border-radius: 0.875rem;
  font-size: 0.65625rem;
  color: #425b57;
  white-space: nowrap;
  cursor: pointer;
}

.chip:hover {
  background: rgba(15, 118, 110, 0.08);
  color: #0f766e;
}

.vd-section-title {
  font-size: 0.875rem;
  font-weight: 750;
  color: #112d29;
  margin: 0 0 0.75rem;
}

.h-card {
  padding: 14px;
  margin-bottom: 10px;
}
.h-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.h-sub {
  color: var(--text-3);
  font-size: 12px;
  margin-top: 4px;
}

.vd-pill {
  padding: 0.25rem 0.5rem;
  font-size: 0.625rem;
  font-weight: 700;
  border-radius: 0.625rem;
}

.vd-pill.ok {
  background: #e9f8f5;
  color: #0f766e;
}

.vd-pill.err {
  background: #fff5f5;
  color: #c73737;
}

.phone-tabbar {
  display: flex;
  justify-content: space-around;
  padding: 0.75rem 0;
  background: rgba(255, 255, 255, 0.97);
  border-top: 1px solid #dce8e6;
  margin-top: auto;
}

.phone-tabbar button {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
  border: none;
  background: transparent;
  color: #91a29f;
  cursor: pointer;
  font-size: 0.59375rem;
}

.phone-tabbar button.active {
  color: #0f766e;
  font-weight: 700;
}

.phone-tabbar .icon {
  font-size: 1.125rem;
}
</style>
