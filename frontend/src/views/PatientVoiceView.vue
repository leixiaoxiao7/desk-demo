<template>
  <div class="patient-voice-view">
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

    <h2 class="page-title">AI 预约助手</h2>

    <VoiceModeSwitch />

    <!-- Traditional: dialog + push-to-talk -->
    <template v-if="state.voiceMode === 'traditional'">
    <div class="conversation-card">
      <div class="card-header">
        <span class="title">对话</span>
        <span class="status"><span class="dot online"></span> AI 在线</span>
      </div>
      <div class="messages">
        <div
          v-for="(msg, idx) in recentMessages"
          :key="idx"
          :class="['message', msg.role, msg.senderType]"
        >
          <div class="bubble">{{ msg.text }}</div>
          <span class="meta">{{ messageLabel(msg) }}</span>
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
          @keyup.enter="sendTextInput"
        />
        <button class="send-btn" @click="sendTextInput">➤</button>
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
    </template>

    <div v-else-if="state.voiceMode === 'streamline'" class="streamline-panel">
      <h3>连续对话模式（开发中）</h3>
      <p class="streamline-hint">自动拾音，无需按键；助理说完后会自动重新监听。</p>
      <div class="conversation-card streamline-messages">
        <div class="messages">
          <div
            v-for="(msg, idx) in recentMessages"
            :key="idx"
            :class="['message', msg.role, msg.senderType]"
          >
            <div class="bubble">{{ msg.text }}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- Appointment Card (if pending action) -->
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

    <!-- Quick Actions -->
    <div class="quick-actions">
      <button v-for="action in quickActions" :key="action" @click="quickAsk(action)">
        {{ action }}
      </button>
    </div>

    <!-- Tab Bar -->
    <nav class="tab-bar">
      <button class="tab active">
        <svg class="icon" viewBox="0 0 24 24" fill="currentColor">
          <path d="M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z"/>
        </svg>
        <span>首页</span>
      </button>
      <button class="tab">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <rect x="3" y="6" width="18" height="15" rx="2"/><path d="M3 10h18M8 3v6M16 3v6"/>
        </svg>
        <span>预约</span>
      </button>
      <button class="tab">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M12 1v22M3 12c0 5 4 9 9 9s9-4 9-9M3 12c0-5 4-9 9-9s9 4 9 9"/>
        </svg>
        <span>语音</span>
      </button>
      <button class="tab">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <rect x="3" y="2" width="18" height="20" rx="2"/><path d="M7 8h10M7 12h10M7 16h6"/>
        </svg>
        <span>病历</span>
      </button>
      <button class="tab">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <circle cx="12" cy="8" r="5"/><path d="M3 21c2-6 14-6 18 0"/>
        </svg>
        <span>我的</span>
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { connectSession, state, getSessionId, sendText, confirmAction as confirm, bargeIn } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import VoiceModeSwitch from "../components/VoiceModeSwitch.vue";

const textInput = ref("");
const quickActions = ["预约门诊", "改约", "查报告", "联系前台"];
const isRecording = ref(false);
const isStarting = ref(false);

// Recent 5 messages
const recentMessages = computed(() => state.conversation.slice(-5));

function messageLabel(msg: { role: string; senderType?: string }): string {
  if (msg.role === "user") return "VOICE";
  if (msg.senderType === "human") return "Human Service";
  return "Agent";
}

// Voice button state
const voiceState = computed(() => {
  if (isRecording.value) return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "processing") return "processing";
  return "idle";
});

const audioProgress = computed(() => {
  // TODO: 实际播放进度
  return "0:03 / 0:08";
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
    console.log("[PatientVoice] Barge-in triggered");
  }

  const turnNo = state.currentTurn.turnNo || 0;
  isStarting.value = true;
  try {
    await audioCapture.startRecording(turnNo);
    isRecording.value = audioCapture.isRecording;
  } catch (err) {
    console.error("[PatientVoice] startRecording failed:", err);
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
    console.error("[PatientVoice] Failed to initialize capture:", err);
  });

  console.log(`[PatientVoice] Connected to session: ${getSessionId()}`);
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

.message.assistant.human .bubble {
  background: #f3f7ff;
  border-color: #c5d4f5;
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
