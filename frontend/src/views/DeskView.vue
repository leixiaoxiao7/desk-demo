<template>
  <div class="desk-view">
    <StatusBar />

    <div class="session-switcher" v-if="otherLiveSessions.length > 0 || isReadonly">
      <button
        type="button"
        class="session-chip"
        :class="{ active: !isReadonly }"
        @click="switchToOwn"
      >
        本机调试
        <VoiceModePill :mode="state.voiceMode" />
        <span v-if="ownBusy" class="chip-phase-dot" title="对话进行中"></span>
      </button>
      <button
        v-for="live in otherLiveSessions"
        :key="live.summary.session_id"
        type="button"
        class="session-chip"
        :class="{ active: isReadonly && focusedForeignSessionId === live.summary.session_id }"
        @click="switchToPatient(live.summary.session_id)"
      >
        <PatientTag
          :profile="live.handle.state.patient"
          :summary="live.summary"
          size="sm"
        />
        <VoiceModePill :mode="live.handle.state.voiceMode" />
        <span v-if="live.summary.ref" class="chip-ref">{{ live.summary.ref }}</span>
        <span v-if="live.summary.busy" class="chip-phase-dot" title="对话进行中"></span>
        <span v-if="live.unread > 0" class="chip-unread">{{ live.unread }}</span>
      </button>
    </div>

    <div class="desk-main">
      <!-- Left: Conversation -->
      <div class="conversation-section">
        <div class="conversation-header">
          <div class="header-title">
            <h2>VoiceDesk</h2>
            <div class="header-tags">
              <PatientTag
                :profile="state.patient"
                :summary="headerSummary"
              />
              <span v-if="!isReadonly && !state.patient" class="desk-debug-pill">
                本机调试
              </span>
              <VoiceModePill :mode="state.voiceMode" />
              <span v-if="state.helloAck.sessionRef" class="session-ref">
                编号 {{ state.helloAck.sessionRef }}
              </span>
            </div>
          </div>
          <div v-if="!isReadonly" class="controls">
            <VoiceModeSwitch compact />
            <LanguageSelect />
            <NewCallButton />
          </div>
        </div>

        <div
          v-if="!isReadonly && state.voiceMode === 'streamline'"
          class="voice-debug-strip"
        >
          <span class="dbg-title">连续模式调试</span>
          <span>phase: {{ state.phase }}</span>
          <span>autoRestart: {{ state.autoRestart }}</span>
          <span>
            continuous_mode:
            {{ state.helloAck.capabilities?.continuous_mode ? "on" : "off" }}
          </span>
          <span v-if="state.helloAck.vadConfig">
            VAD ×{{ state.helloAck.vadConfig.noise_floor_multiplier }} · end
            {{ state.helloAck.vadConfig.speech_end_ms }}ms · play ×{{
              state.helloAck.vadConfig.playback_threshold_multiplier ?? "—"
            }}
          </span>
        </div>

        <p v-if="isReadonly" class="readonly-banner">
          正在查看 {{ readonlyPatientLabel }} 的通话（只读） ·
          <VoiceModePill :mode="state.voiceMode" /> · 相位 {{ phaseLabel(state.phase) }}
        </p>

        <HandoffBanner />
        <SpeakerWarning />
        <SessionEndedBanner />
        <ActionCard />
        <ConversationPanel />
        <!-- Input area follows the session's voice mode: PTT in traditional,
             the continuous VAD strip in streamline. Text turns work in both
             and stay available for debugging. -->
        <template v-if="!isReadonly">
          <StreamlineVoicePanel v-if="state.voiceMode === 'streamline'" />
          <MicButton v-else />
          <TextInput />
        </template>
      </div>

      <!-- Right: Sidebars -->
      <div class="sidebar-section">
        <div class="tabs">
          <button
            v-for="tab in tabs"
            :key="tab"
            :class="{ active: activeTab === tab }"
            @click="activeTab = tab"
          >
            {{ tab }}
            <span v-if="getBadgeCount(tab) > 0" class="badge">{{ getBadgeCount(tab) }}</span>
          </button>
        </div>

        <div class="tab-content">
          <SourcesPanel v-show="activeTab === 'Sources'" />
          <MemoryPanel v-show="activeTab === 'Memory'" />
          <TraceInspector v-show="activeTab === 'Trace'" />
          <CallHistoryPanel v-show="activeTab === 'History'" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import {
  archivedCalls,
  connectSession,
  state,
  focusSession,
  focusOwnSession,
  focusedForeignSessionId,
  type SessionPhase,
} from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import PatientTag from "../components/PatientTag.vue";
import VoiceModePill from "../components/VoiceModePill.vue";
import VoiceModeSwitch from "../components/VoiceModeSwitch.vue";
import StreamlineVoicePanel from "../components/StreamlineVoicePanel.vue";
import StatusBar from "../components/StatusBar.vue";
import LanguageSelect from "../components/LanguageSelect.vue";
import NewCallButton from "../components/NewCallButton.vue";
import ConversationPanel from "../components/ConversationPanel.vue";
import TextInput from "../components/TextInput.vue";
import MicButton from "../components/MicButton.vue";
import ActionCard from "../components/ActionCard.vue";
import HandoffBanner from "../components/HandoffBanner.vue";
import SpeakerWarning from "../components/SpeakerWarning.vue";
import SessionEndedBanner from "../components/SessionEndedBanner.vue";
import SourcesPanel from "../components/SourcesPanel.vue";
import MemoryPanel from "../components/MemoryPanel.vue";
import TraceInspector from "../components/TraceInspector.vue";
import CallHistoryPanel from "../components/CallHistoryPanel.vue";
import {
  liveSessions,
  selectedLiveSessionId,
  startLiveSessions,
  stopLiveSessions,
  markRead,
} from "../state/liveSessions";

const tabs = ["Sources", "Memory", "Trace", "History"];
const activeTab = ref("Sources");
const ownSessionId = ref<string | null>(null);

const isReadonly = computed(() => focusedForeignSessionId.value !== null);

const otherLiveSessions = computed(() =>
  liveSessions.value.filter(
    (l) => l.summary.session_id !== ownSessionId.value,
  ),
);

const ownBusy = computed(
  () =>
    liveSessions.value.find((l) => l.summary.session_id === ownSessionId.value)
      ?.summary.busy ?? false,
);

const headerSummary = computed(() => {
  const sid = state.helloAck.sessionId;
  if (!sid) return null;
  return (
    liveSessions.value.find((l) => l.summary.session_id === sid)?.summary ?? null
  );
});

const readonlyPatientLabel = computed(() => {
  const name =
    state.patient?.name ||
    state.patient?.name_en ||
    headerSummary.value?.patient_name;
  return name || "该患者";
});

const PHASE_LABELS: Record<string, string> = {
  idle: "空闲",
  listening: "聆听中",
  capturing: "收音中",
  thinking: "思考中",
  speaking: "播放中",
  transcribing: "转写中",
  processing: "处理中",
  handoff: "转人工",
};

function phaseLabel(phase: SessionPhase): string {
  return PHASE_LABELS[phase] ?? phase;
}

watch(
  () => state.helloAck.sessionId,
  (sid) => {
    if (sid && focusedForeignSessionId.value === null) {
      ownSessionId.value = sid;
    }
  },
);

function getBadgeCount(tab: string): number {
  if (tab === "Sources") return state.sources.length;
  if (tab === "Memory") return state.memory.length;
  if (tab === "Trace") return state.traces.length;
  if (tab === "History") return archivedCalls.value.length;
  return 0;
}

function switchToPatient(sid: string): void {
  audioPlayer.stop();
  focusSession(sid);
  selectedLiveSessionId.value = sid;
  markRead(sid);
}

function switchToOwn(): void {
  audioPlayer.stop();
  focusOwnSession();
  if (ownSessionId.value) {
    selectedLiveSessionId.value = ownSessionId.value;
    markRead(ownSessionId.value);
  } else {
    selectedLiveSessionId.value = null;
  }
}

// Auto-select Trace tab when new turn_summary arrives
let lastTraceCount = 0;
watch(
  () => state.traces.length,
  (newCount) => {
    if (newCount > lastTraceCount && lastTraceCount > 0) {
      activeTab.value = "Trace";
    }
    lastTraceCount = newCount;
  },
);

watch(
  () => state.ended,
  (ended) => {
    if (ended) audioPlayer.stop();
  },
);

onMounted(async () => {
  // The desk's own session belongs to the local debugger (anonymous), never
  // to a patient: a patient call running in this tab becomes detached here
  // and resumes when the patient view reconnects. Patients are tracked
  // read-only via the session chips, so New Call always starts a fresh
  // debugger session instead of hijacking the patient's.
  connectSession("auto", null);
  startLiveSessions();
  lastTraceCount = state.traces.length;
  if (state.helloAck.sessionId) {
    ownSessionId.value = state.helloAck.sessionId;
  }

  await audioPlayer.initialize();
});

onUnmounted(() => {
  if (focusedForeignSessionId.value !== null) {
    focusOwnSession();
  }
  stopLiveSessions();
  audioCapture.release();
});
</script>

<style scoped>
.desk-view {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: #f9fafb;
}

.session-switcher {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
}

.session-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.35rem 0.65rem;
  border: 1px solid #d1d5db;
  border-radius: 999px;
  background: #f9fafb;
  font-size: 0.75rem;
  cursor: pointer;
}

.session-chip.active {
  border-color: #0f766e;
  background: #ecfdf5;
}

.chip-phase-dot {
  width: 0.4rem;
  height: 0.4rem;
  border-radius: 50%;
  background: #22c55e;
}

.chip-unread {
  min-width: 1rem;
  padding: 0 0.25rem;
  border-radius: 999px;
  background: #ef4444;
  color: #fff;
  font-size: 0.625rem;
  font-weight: 700;
}

.desk-main {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 1rem;
  padding: 1rem;
}

.conversation-section {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: white;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  overflow: hidden;
}

.conversation-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 1rem 1.5rem;
  border-bottom: 1px solid #e5e7eb;
}

.header-title {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.header-tags {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.desk-debug-pill {
  display: inline-block;
  padding: 0.1rem 0.45rem;
  border-radius: 999px;
  font-size: 0.625rem;
  font-weight: 700;
  line-height: 1.4;
  white-space: nowrap;
  background: #eef2ff;
  color: #4338ca;
}

.session-ref,
.chip-ref {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.625rem;
  color: #6b7280;
  white-space: nowrap;
}

.voice-debug-strip {
  display: flex;
  align-items: center;
  gap: 0.9rem;
  flex-wrap: wrap;
  padding: 0.4rem 1.5rem;
  background: #f0fdfa;
  border-bottom: 1px solid #ccfbf1;
  color: #115e59;
  font-size: 0.6875rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.voice-debug-strip .dbg-title {
  font-weight: 800;
  font-family: inherit;
}

.conversation-header h2 {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 600;
}

.controls {
  display: flex;
  gap: 0.5rem;
}

.readonly-banner {
  margin: 0;
  padding: 0.65rem 1.5rem;
  background: #eff6ff;
  color: #1e40af;
  font-size: 0.875rem;
  font-weight: 500;
  border-bottom: 1px solid #dbeafe;
}

.sidebar-section {
  width: 360px;
  min-width: 280px;
  display: flex;
  flex-direction: column;
  background: white;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  overflow: hidden;
}

.tabs {
  display: flex;
  border-bottom: 1px solid #e5e7eb;
}

.tabs button {
  flex: 1;
  padding: 0.75rem 0.5rem;
  border: none;
  background: transparent;
  font-size: 0.8125rem;
  cursor: pointer;
  color: #6b7280;
}

.tabs button.active {
  color: #0f766e;
  font-weight: 600;
  box-shadow: inset 0 -2px 0 #0f766e;
}

.tabs .badge {
  margin-left: 0.25rem;
  padding: 0 0.35rem;
  border-radius: 999px;
  background: #e5e7eb;
  font-size: 0.65rem;
}

.tab-content {
  flex: 1;
  overflow: auto;
  padding: 0.75rem;
}
</style>