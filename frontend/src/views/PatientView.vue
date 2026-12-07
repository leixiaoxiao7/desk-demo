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
    </header>

    <div class="phone-top">
      <h1>{{ pageTitle }}</h1>
      <p>{{ pageSubtitle }}</p>
    </div>

    <div v-if="activeTab === 'home'" class="phone-body">
      <VoiceModeSwitch class="voice-mode-switch-wrap" />

      <!-- 最近预约 / 语音按钮 / 当前对话 are traditional-mode modules. In
           streamline mode they stay hidden; the shared session state renders
           them again on switching back. -->
      <template v-if="state.voiceMode === 'traditional'">
      <!-- Next real appointment; the demo card is the fallback when the
           patient record has no booking. -->
      <div
        v-if="nextAppointment"
        class="vd-card appt appt-wrap tappable"
        @click="activeTab = 'appointments'"
      >
        <div class="appt-tag">最近预约</div>
        <div class="appt-main">
          <div class="when">{{ formatSlot(nextAppointment.start) }}</div>
          <div class="who">{{ nextAppointment.doctor_name }} · {{ nextAppointment.service_name }}</div>
          <div class="addr">{{ nextAppointment.branch_name }} · 编号 {{ nextAppointment.ref }}</div>
        </div>
        <div class="appt-foot">
          就诊人 {{ nextAppointment.patient_name }}（{{ relationLabel(nextAppointment.relation) }}） · 点按查看全部
        </div>
      </div>

      <div v-else-if="upcoming" class="vd-card appt appt-wrap has-badge">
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

      </template>

      <!-- Streamline: minimalist Doubao-style voice strip. Transcripts keep
           accumulating in the shared session state and show in the
           traditional-mode conversation card on switching back. -->
      <StreamlineVoicePanel v-else-if="state.voiceMode === 'streamline'" />

      <div v-if="state.voiceMode === 'traditional'" class="conversation-card">
        <div class="card-header">
          <div class="card-header-top">
            <span class="title">当前对话</span>
            <span class="status"><span class="dot online"></span> AI 在线</span>
          </div>
          <div class="card-header-actions">
            <span v-if="state.helloAck.sessionRef" class="ref-tag">
              编号 {{ state.helloAck.sessionRef }}
            </span>
            <div class="session-btns">
              <button
                class="new-session-btn"
                type="button"
                :disabled="!state.connected || !!state.ended"
                @click="onNewSession"
              >
                新会话
              </button>
              <button
                class="new-session-btn end"
                type="button"
                :disabled="!state.connected || !!state.ended"
                @click="onEndSession"
              >
                结束会话
              </button>
            </div>
          </div>
        </div>
        <div ref="messagesEl" class="messages">
          <div
            v-for="(msg, idx) in recentMessages"
            :key="idx"
          :class="['message', msg.role, msg.senderType]"
        >
          <div class="bubble">{{ msg.text }}</div>
          <span class="meta">{{ messageLabel(msg) }}</span>
          </div>

          <!-- Live ASR partial: ghost user bubble while speech is recognized -->
          <div v-if="state.currentTurn.transcriptPartial" class="message user partial">
            <div class="bubble">{{ state.currentTurn.transcriptPartial }}</div>
            <span class="meta">识别中…</span>
          </div>

          <!-- AI Audio Playing Status -->
          <div v-if="state.phase === 'speaking'" class="audio-status">
            <div class="waveform">
              <div v-for="i in 12" :key="i" class="bar" :style="{ animationDelay: `${i * 0.1}s` }"></div>
            </div>
            <span class="text">正在播放</span>
          </div>
        </div>

        <!-- Doubao-style input bar: hold-to-talk mic lives in the right slot
             and swaps to a send button once text is entered. -->
        <div class="input-bar">
          <input
            v-model="textInput"
            placeholder="输入文字，或按住麦克风说话"
            @keyup.enter="sendTextInput"
          />
          <button v-if="textInput.trim()" class="send-btn" type="button" @click="sendTextInput">➤</button>
          <button
            v-else
            type="button"
            class="mic-btn"
            :class="voiceState"
            :disabled="!state.connected || !!state.ended"
            @pointerdown="startVoice"
            @pointerup="stopVoice"
            @pointercancel="stopVoice"
          >
            <svg class="mic-icon" viewBox="0 0 32 42">
              <rect x="8" y="0" width="16" height="28" rx="8" fill="none" stroke="currentColor" stroke-width="3"/>
              <path d="M2 19c0 18 28 18 28 0M16 36v8M9 44h14" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
            </svg>
          </button>
        </div>
        <p class="voice-hint" :class="{ active: isRecording }">{{ voiceHint }}</p>
        <div class="chips">
          <button v-for="action in quickActions" :key="action" class="chip" @click="quickAsk(action)">
            {{ action }}
          </button>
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

    </div>

    <!-- 我的预约: live rows from the appointments table -->
    <div v-else-if="activeTab === 'appointments'" class="phone-body">
      <div v-if="patientDataError" class="vd-card notice error">
        读取预约失败：{{ patientDataError }}
      </div>
      <div v-else-if="patientDataLoading && patientAppointments.length === 0" class="vd-card notice">
        加载中…
      </div>
      <div v-else-if="patientAppointments.length === 0" class="vd-card notice">
        还没有预约记录，可以直接语音说「我想预约」。
      </div>

      <section v-for="group in appointmentGroups" :key="group.key" class="appt-group">
        <h2 class="vd-section-title">{{ group.title }} · {{ group.items.length }}</h2>
        <div
          v-for="appt in group.items"
          :key="appt.ref"
          class="vd-card appt-item"
          :class="{ cancelled: appt.status === 'cancelled' }"
        >
          <div class="appt-item-head">
            <strong>{{ appt.service_name }} · {{ appt.doctor_name }}</strong>
            <span class="vd-pill" :class="appt.created_by === 'assistant' ? 'ai' : 'ok'">
              {{ appt.created_by === "assistant" ? "AI 预约" : "诊所记录" }}
            </span>
          </div>
          <div class="appt-item-when">{{ formatSlot(appt.start) }}</div>
          <div class="appt-item-line">{{ appt.branch_name }}</div>
          <div v-if="appt.branch_address" class="appt-item-sub">{{ appt.branch_address }}</div>
          <div class="appt-item-meta">
            <span>就诊人 {{ appt.patient_name }}（{{ relationLabel(appt.relation) }}）</span>
            <span class="ref">编号 {{ appt.ref }}</span>
          </div>
        </div>
      </section>
    </div>

    <!-- 消息: call history moved off the home screen -->
    <div v-else-if="activeTab === 'messages'" class="phone-body">
      <div class="recent-wrap">
        <h2 class="vd-section-title">最近通话</h2>

        <div v-if="archivedCalls.length === 0" class="vd-card notice">
          结束一通会话后，记录会出现在这里。
        </div>

        <!-- Calls ended by 新会话 on this device -->
        <div v-for="call in archivedCalls" :key="call.endedAt" class="vd-card h-card archived">
          <button class="h-row as-button" type="button" @click="toggleCall(call.endedAt)">
            <strong>{{ callTopic(call) }}</strong>
            <span class="vd-pill ok">{{ expandedCall === call.endedAt ? "收起" : "查看" }}</span>
          </button>
          <div class="h-sub">
            {{ callTimeLabel(call) }} · {{ call.messages.length }} 条消息
            <span v-if="call.ref" class="ref-tag">{{ call.ref }}</span>
            <span v-if="call.endedBy" class="vd-pill end-by">{{ call.endedBy === "staff" ? "前台结束" : "您结束" }}</span>
          </div>
          <div v-if="expandedCall === call.endedAt" class="h-transcript">
            <div
              v-for="(msg, idx) in call.messages"
              :key="idx"
              class="h-line"
              :class="msg.role"
            >
              <span class="h-role">{{
                msg.role === "user"
                  ? "您"
                  : msg.senderType === "human"
                    ? "前台"
                    : "AI"
              }}</span>
              <span class="h-text">{{ msg.text }}</span>
            </div>
          </div>
        </div>

        <div class="demo-group">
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
    </div>

    <!-- 我的: patient record, family and appointment counts -->
    <div v-else class="phone-body">
      <div v-if="patientDataError" class="vd-card notice error">
        读取档案失败：{{ patientDataError }}
      </div>
      <div v-else-if="!patientRecord" class="vd-card notice">加载中…</div>

      <template v-else>
        <div class="vd-card profile-card">
          <h2 class="vd-section-title">基本信息</h2>
          <div class="info-row"><span class="k">称呼</span><span class="v">{{ patientRecord.preferred_call || "—" }}</span></div>
          <div class="info-row"><span class="k">姓名</span><span class="v">{{ patientRecord.name_zh || "—" }}<em v-if="patientRecord.name_en"> · {{ patientRecord.name_en }}</em></span></div>
          <div class="info-row"><span class="k">电话</span><span class="v">{{ patientRecord.phone_masked || "—" }}</span></div>
          <div class="info-row"><span class="k">偏好语言</span><span class="v">{{ langLabel(patientRecord.lang_pref) }}</span></div>
          <div class="info-row">
            <span class="k">记忆授权</span>
            <span class="v">
              <span class="vd-pill" :class="patientRecord.consent_memory ? 'ok' : 'err'">
                {{ patientRecord.consent_memory ? "已授权" : "未授权" }}
              </span>
            </span>
          </div>
          <div class="info-row"><span class="k">档案编号</span><span class="v mono">{{ patientRecord.patient_id }}</span></div>
        </div>

        <div class="vd-card profile-card">
          <h2 class="vd-section-title">家属关系</h2>
          <div v-if="patientRecord.family.length === 0" class="info-empty">暂无家属记录</div>
          <div v-for="member in patientRecord.family" :key="member.relation + (member.name_zh || '')" class="info-row">
            <span class="k">{{ relationLabel(member.relation) }}</span>
            <span class="v">
              {{ member.name_zh || member.name_en || "—" }}
              <span v-if="member.proxy_confirmed" class="vd-pill ok">可代预约</span>
            </span>
          </div>
        </div>

        <div class="vd-card profile-card">
          <h2 class="vd-section-title">历史预约</h2>
          <div class="stat-row">
            <button type="button" class="stat" @click="activeTab = 'appointments'">
              <strong>{{ patientRecord.stats.upcoming }}</strong><span>即将到来</span>
            </button>
            <button type="button" class="stat" @click="activeTab = 'appointments'">
              <strong>{{ patientRecord.stats.past }}</strong><span>已完成</span>
            </button>
            <button type="button" class="stat" @click="activeTab = 'appointments'">
              <strong>{{ patientRecord.stats.cancelled }}</strong><span>已取消</span>
            </button>
          </div>
        </div>
      </template>
    </div>

    <div v-if="toastMessage" class="demo-toast">{{ toastMessage }}</div>
    <SpeakerWarning />

    <nav class="phone-tabbar">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        :class="{ active: activeTab === tab.key }"
        @click="activeTab = tab.key"
      >
        <span class="icon-wrap">
          <span class="icon">{{ tab.icon }}</span>
          <span v-if="tab.key === 'messages' && hasNewArchive" class="tab-dot" />
        </span>{{ tab.label }}
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onUnmounted, watch } from "vue";
import {
  archivedCalls,
  confirmAction as confirm,
  connectSession,
  endSession,
  getSessionId,
  lastEndedNotice,
  sendText,
  state,
  type ArchivedCall,
} from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import DemoBadge from "../components/DemoBadge.vue";
import SpeakerWarning from "../components/SpeakerWarning.vue";
import StreamlineVoicePanel from "../components/StreamlineVoicePanel.vue";
import VoiceModeSwitch from "../components/VoiceModeSwitch.vue";
import {
  cancelPatientAppointment,
  patientProfile,
  patientRecentCalls,
  patientUpcoming,
  reschedulePatientAppointment,
  showToast,
  toastMessage,
} from "../demo/store";
import {
  loadPatientData,
  patientAppointments,
  patientDataError,
  patientDataLoading,
  patientRecord,
} from "../api/patient";
import { readUrlParam } from "../ws/client";

/**
 * The portal stands in for a signed-in patient, so the agent gets that
 * patient's profile and soft memories from the first turn. `?patient=<id>`
 * in the URL overrides it; the id must exist in the backend `patients` table.
 */
const SIGNED_IN_PATIENT_ID = "P0002";

function activePatientId(): string {
  return readUrlParam("patient") ?? SIGNED_IN_PATIENT_ID;
}

const greetingName = computed(
  () =>
    patientRecord.value?.preferred_call ??
    state.patient?.name ??
    patientProfile.value?.name ??
    "您好",
);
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

type TabKey = "home" | "appointments" | "messages" | "profile";

const tabs: Array<{ key: TabKey; label: string; icon: string }> = [
  { key: "home", label: "首页", icon: "🏠" },
  { key: "appointments", label: "我的预约", icon: "📅" },
  { key: "messages", label: "消息", icon: "💬" },
  { key: "profile", label: "我的", icon: "👤" },
];

const activeTab = ref<TabKey>("home");
const hasNewArchive = ref(false);
let lastToastNoticeSid: string | null = null;

const pageTitle = computed(() => {
  switch (activeTab.value) {
    case "appointments":
      return "我的预约";
    case "messages":
      return "消息";
    case "profile":
      return "我的";
    default:
      return `${greetingName.value}，下午好 👋`;
  }
});

const pageSubtitle = computed(() => {
  switch (activeTab.value) {
    case "appointments":
      return `共 ${patientAppointments.value.length} 条记录`;
    case "messages":
      return "通话记录与转写";
    case "profile":
      return patientRecord.value?.name_zh ?? "档案与家属";
    default:
      return "有什么可以帮您？";
  }
});

// ===== Appointments (appointments table) =====

const nextAppointment = computed(
  () => patientAppointments.value.find((appt) => appt.is_upcoming) ?? null,
);

const appointmentGroups = computed(() => {
  const groups = [
    {
      key: "upcoming",
      title: "即将到来",
      items: patientAppointments.value.filter((a) => a.is_upcoming),
    },
    {
      key: "past",
      title: "已完成",
      items: patientAppointments.value.filter(
        (a) => a.status === "booked" && !a.is_upcoming,
      ),
    },
    {
      key: "cancelled",
      title: "已取消",
      items: patientAppointments.value.filter((a) => a.status === "cancelled"),
    },
  ];
  return groups.filter((group) => group.items.length > 0);
});

const RELATION_LABELS: Record<string, string> = {
  self: "本人",
  son: "儿子",
  daughter: "女儿",
  spouse: "配偶",
  husband: "丈夫",
  wife: "妻子",
  mother: "母亲",
  father: "父亲",
};

function relationLabel(relation: string | null): string {
  if (!relation) return "家属";
  return RELATION_LABELS[relation] ?? relation;
}

const LANG_LABELS: Record<string, string> = {
  yue: "粤语",
  zh: "普通话",
  en: "English",
};

function langLabel(lang: string | null): string {
  if (!lang) return "未设置";
  return LANG_LABELS[lang] ?? lang;
}

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

/** "2026-12-10T14:00" (clinic local time) → "12月10日 周四 14:00". */
function formatSlot(start: string): string {
  const parsed = new Date(start);
  if (Number.isNaN(parsed.getTime())) return start;
  const time = start.includes("T") ? start.split("T")[1].slice(0, 5) : "";
  return `${parsed.getMonth() + 1}月${parsed.getDate()}日 ${WEEKDAYS[parsed.getDay()]} ${time}`.trim();
}

function refreshPatientData() {
  loadPatientData(activePatientId());
}

const expandedCall = ref<number | null>(null);

function stopActiveAudio() {
  if (isRecording.value || isStarting.value) {
    audioCapture.cancelRecording();
    isRecording.value = false;
  }
  audioPlayer.stop();
}

// 新会话 rides the same end_session flow: the current call is formally
// ended (so 前台/语音通话 follow), archived, and a fresh session starts.
function onNewSession() {
  if (!window.confirm("开启新会话？当前对话将存档到「消息」，并自动结束。")) {
    return;
  }
  stopActiveAudio();
  expandedCall.value = null;
  endSession("patient");
}

function onEndSession() {
  if (!window.confirm("结束本次会话？对话将存档到「消息」，并为您开启新会话。")) {
    return;
  }
  stopActiveAudio();
  endSession("patient");
}

function toggleCall(endedAt: number) {
  expandedCall.value = expandedCall.value === endedAt ? null : endedAt;
}

function callTopic(call: ArchivedCall): string {
  const firstUser = call.messages.find((m) => m.role === "user");
  const text = firstUser?.text.trim();
  if (!text) return "语音通话";
  return text.length > 18 ? `${text.slice(0, 18)}…` : text;
}

function callTimeLabel(call: ArchivedCall): string {
  const ended = new Date(call.endedAt);
  const time = ended.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  const today = new Date();
  const yesterday = new Date(today.getTime() - 24 * 60 * 60 * 1000);

  if (ended.toDateString() === today.toDateString()) return `今天 ${time}`;
  if (ended.toDateString() === yesterday.toDateString()) return `昨天 ${time}`;
  return `${ended.getMonth() + 1}月${ended.getDate()}日 ${time}`;
}

// 【会话数据】已接入 WebSocket
const textInput = ref("");
const quickActions = ["预约门诊", "改约", "查报告", "联系前台"];
const isRecording = ref(false);
const isStarting = ref(false);

// Recent 5 messages
const recentMessages = computed(() => state.conversation.slice(-5));

// Keep the latest bubbles in view as messages and ASR partials stream in.
const messagesEl = ref<HTMLElement | null>(null);
watch(
  () => [state.conversation.length, state.currentTurn.transcriptPartial],
  async () => {
    await nextTick();
    const el = messagesEl.value;
    if (el) el.scrollTop = el.scrollHeight;
  },
);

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

// Hint line under the input bar, mirroring the current voice state.
const voiceHint = computed(() => {
  if (isRecording.value) return "正在录音… 松开结束";
  if (state.phase === "speaking") return "AI 正在回答… 按住麦克风可打断";
  return "按住麦克风说话 · 支持粤语 / 普通话 / EN";
});

async function startVoice(event: PointerEvent) {
  if (!state.connected || isStarting.value || isRecording.value) return;

  const button = event.currentTarget as HTMLButtonElement;
  button.setPointerCapture(event.pointerId);

  // Barge-in: stop assistant audio / in-flight turn as soon as the user
  // pushes to talk, even if the server already finished streaming.
  audioPlayer.interrupt();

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
  // Barge-in: typing a new message stops the assistant's voice immediately.
  audioPlayer.interrupt();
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

// Reopening a data tab re-reads the tables, so a booking made by voice
// shows up without a page reload.
watch(activeTab, (tab) => {
  if (tab === "appointments" || tab === "profile") refreshPatientData();
  if (tab === "messages") hasNewArchive.value = false;
});

watch(
  () => state.helloAck.sessionId,
  (sid) => {
    if (!sid) return;
    const n = lastEndedNotice.value;
    if (!n || n.sessionId === sid || n.sessionId === lastToastNoticeSid) return;
    showToast(
      n.endedBy === "staff"
        ? "前台已结束本次会话，已存档到「消息」"
        : "会话已结束，已存档到「消息」",
    );
    hasNewArchive.value = true;
    lastToastNoticeSid = n.sessionId;
  },
);

watch(
  () => state.ended,
  (ended) => {
    if (ended) audioPlayer.stop();
  },
);

// A pending action that disappears was just confirmed or cancelled, which is
// exactly when the appointments table changed.
watch(
  () => state.pending,
  (now, before) => {
    if (before && !now) refreshPatientData();
  },
);

onMounted(async () => {
  connectSession("auto", activePatientId());
  refreshPatientData();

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
  // Playback is app-owned: this session keeps streaming TTS after the patient
  // screen is closed, and releasing here silenced it.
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
  padding: 1.125rem 1.25rem 0.5rem;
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

.phone-top {
  padding: 0.75rem 1.25rem 0.875rem;
}

.phone-top h1 {
  font-size: 1.6875rem;
  font-weight: 760;
  color: #112d29;
  margin: 0 0 0.25rem;
}

.phone-top p {
  color: var(--text-2);
  margin: 0;
}

/* Bottom padding clears the fixed tab bar so nothing scrolls beneath it. */
.phone-body {
  padding: 0 1.25rem calc(84px + env(safe-area-inset-bottom, 0px));
  flex: 1;
}

.vd-card {
  background: rgba(255, 255, 255, 0.95);
  border-radius: 1.5rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
}

.appt {
  padding: 16px 18px;
  margin-bottom: 12px;
}
.appt-wrap {
  position: relative;
}
/* Only the demo-fallback card carries a badge; the real appointment card
   keeps a normal top padding instead of reserving badge space. */
.appt-wrap.has-badge {
  padding-top: 26px;
}
.voice-mode-switch-wrap {
  display: block;
  margin-bottom: 12px;
}
.when.muted {
  color: var(--text-3);
  font-size: 16px;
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
  padding: 1.125rem 1.125rem 1.25rem;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 1.5rem;
  box-shadow: 0 0.375rem 0.5625rem rgba(23, 75, 67, 0.11);
  margin-bottom: 12px;
}

.card-header {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.card-header-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.card-header-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  min-width: 0;
}

.card-header .title {
  font-size: 0.8125rem;
  font-weight: 750;
  color: #112d29;
  flex: none;
}

.card-header .status {
  display: flex;
  align-items: center;
  gap: 0.3125rem;
  font-size: 0.625rem;
  color: #6f8581;
  flex: none;
  white-space: nowrap;
}

.session-btns {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  flex: none;
}

.new-session-btn {
  padding: 0.3125rem 0.625rem;
  border: 1px solid #0f766e;
  border-radius: 0.6875rem;
  background: #fff;
  color: #0f766e;
  font-size: 0.625rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  line-height: 1.2;
}

.new-session-btn:active:not(:disabled) {
  background: rgba(15, 118, 110, 0.1);
}

.new-session-btn.end {
  border-color: #e3a3a3;
  color: #c73737;
}

.new-session-btn.end:active:not(:disabled) {
  background: #fff5f5;
}

.new-session-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.icon-wrap {
  position: relative;
  display: inline-flex;
}

.tab-dot {
  position: absolute;
  top: -2px;
  right: -4px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ef4444;
}

.h-sub .vd-pill.end-by {
  margin-left: 6px;
  vertical-align: middle;
}

.ref-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.59375rem;
  color: #6f8581;
  margin-left: 6px;
}

.card-header .ref-tag {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.messages {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-bottom: 1rem;
  height: 220px;
  min-height: 220px;
  max-height: 220px;
  overflow-y: auto;
  /* Room for the thin scrollbar so it never overlays right-aligned bubbles,
     and keep wheel events inside the card instead of chaining to the page. */
  padding-right: 6px;
  overscroll-behavior: contain;
}

.messages::-webkit-scrollbar {
  width: 4px;
}

.messages::-webkit-scrollbar-thumb {
  background: #c6dcd7;
  border-radius: 2px;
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

/* Ghost bubble for the in-flight ASR partial. */
.message.user.partial .bubble {
  opacity: 0.55;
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

/* Doubao-style input bar: pill container, big round mic button in the right
   slot that swaps to a send button when text is present. */
.input-bar {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.375rem 0.375rem 0.375rem 0.9375rem;
  background: #f8faf9;
  border: 1px solid #d9e5e2;
  border-radius: 999px;
}

.input-bar input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  font-size: 0.84375rem;
  color: #112d29;
  outline: none;
}

.input-bar input::placeholder {
  color: #92a29f;
}

.send-btn,
.mic-btn {
  width: 2.5rem;
  height: 2.5rem;
  flex: none;
  border: none;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.send-btn {
  background: #0f766e;
  color: #fff;
  font-size: 0.9375rem;
}

.mic-btn {
  background: linear-gradient(135deg, #25aa95 0%, #087268 100%);
  color: #fff;
  box-shadow: 0 0.25rem 0.5rem rgba(8, 118, 107, 0.22);
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}

.mic-btn .mic-icon {
  width: 1.0625rem;
  height: 1.375rem;
}

.mic-btn:active {
  transform: scale(0.92);
}

.mic-btn.recording {
  background: linear-gradient(135deg, #e05b5b 0%, #c73737 100%);
  animation: mic-pulse 1s infinite;
}

@keyframes mic-pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(224, 91, 91, 0.45); }
  60% { box-shadow: 0 0 0 10px rgba(224, 91, 91, 0); }
}

.mic-btn.speaking,
.mic-btn.processing {
  opacity: 0.85;
}

.mic-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.voice-hint {
  margin: 0.5rem 0 0;
  text-align: center;
  font-size: 0.65625rem;
  color: #6f8581;
}

.voice-hint.active {
  color: #c73737;
  font-weight: 600;
}

.appointment-card {
  margin: 0 0 12px;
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

/* Inside the conversation card, below the voice hint. */
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0.625rem 0 0;
  justify-content: center;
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
.h-card.archived {
  border-left: 3px solid #0f766e;
}
.h-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.h-row.as-button {
  width: 100%;
  padding: 0;
  border: none;
  background: none;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.h-transcript {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #e4efec;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 200px;
  overflow-y: auto;
}
.h-line {
  display: flex;
  gap: 8px;
  font-size: 12px;
  line-height: 1.5;
}
.h-role {
  flex: 0 0 1.5rem;
  font-weight: 700;
  color: #6f8581;
}
.h-line.user .h-role {
  color: #0f766e;
}
.h-text {
  color: #3f5752;
  word-break: break-word;
}
.demo-group {
  position: relative;
  padding-top: 18px;
}

.tappable {
  cursor: pointer;
}

.appt-foot {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid #e4efec;
  font-size: 11px;
  color: var(--text-3);
}

.notice {
  padding: 16px;
  margin-bottom: 10px;
  font-size: 13px;
  color: var(--text-2);
  text-align: center;
}

.notice.error {
  color: #c73737;
}

.appt-group {
  margin-bottom: 18px;
}

.appt-item {
  padding: 14px;
  margin-bottom: 10px;
  border-left: 3px solid #0f766e;
}

.appt-item.cancelled {
  border-left-color: #cbd5e1;
  opacity: 0.7;
}

.appt-item-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.appt-item-head strong {
  font-size: 14px;
  color: #112d29;
}

.appt-item-when {
  margin-top: 8px;
  font-size: 17px;
  font-weight: 700;
  color: #112d29;
}

.appt-item.cancelled .appt-item-when {
  text-decoration: line-through;
  color: var(--text-3);
}

.appt-item-line {
  margin-top: 4px;
  color: var(--text-2);
  font-size: 13px;
}

.appt-item-sub {
  margin-top: 2px;
  color: var(--text-3);
  font-size: 11px;
}

.appt-item-meta {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid #e4efec;
  font-size: 11px;
  color: var(--text-3);
}

.appt-item-meta .ref {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.vd-pill.ai {
  background: #eef2ff;
  color: #4338ca;
}

.profile-card {
  padding: 16px;
  margin-bottom: 12px;
}

.profile-card .vd-section-title {
  margin-bottom: 10px;
}

.info-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid #eef4f3;
  font-size: 13px;
}

.info-row:first-of-type {
  border-top: none;
}

.info-row .k {
  color: var(--text-3);
  flex: 0 0 auto;
}

.info-row .v {
  color: #112d29;
  text-align: right;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.info-row .v em {
  font-style: normal;
  color: var(--text-3);
}

.info-row .v.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
}

.info-empty {
  padding: 8px 0;
  font-size: 13px;
  color: var(--text-3);
}

.stat-row {
  display: flex;
  gap: 8px;
}

.stat {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 10px 6px;
  border: 1px solid #e4efec;
  border-radius: 14px;
  background: #f8faf9;
  cursor: pointer;
}

.stat strong {
  font-size: 20px;
  color: #0f766e;
}

.stat span {
  font-size: 11px;
  color: var(--text-3);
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

/* Explicitly fixed + opaque: the global .phone-tabbar in style.css is
   position:fixed, and the old scoped style left that in place while making
   the bar translucent — content ghosted through it while scrolling. */
.phone-tabbar {
  position: fixed;
  bottom: 0;
  left: 50%;
  transform: translateX(-50%);
  width: 100%;
  max-width: 390px;
  z-index: 30;
  display: flex;
  justify-content: space-around;
  padding: 0.625rem 0 calc(0.625rem + env(safe-area-inset-bottom, 0px));
  background: #ffffff;
  border-top: 1px solid #dce8e6;
  box-shadow: 0 -4px 16px rgba(23, 75, 67, 0.06);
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
