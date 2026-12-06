<template>
  <div class="desk-view">
    <StatusBar />

    <div class="desk-main">
      <!-- Left: Conversation -->
      <div class="conversation-section">
        <div class="conversation-header">
          <h2>VoiceDesk</h2>
          <div class="controls">
            <LanguageSelect />
            <NewCallButton />
          </div>
        </div>

        <HandoffBanner />
        <SessionEndedBanner />
        <ActionCard />
        <ConversationPanel />
        <MicButton />
        <TextInput />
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
import { ref, onMounted, onUnmounted, watch } from "vue";
import { archivedCalls, connectSession, state } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";
import StatusBar from "../components/StatusBar.vue";
import LanguageSelect from "../components/LanguageSelect.vue";
import NewCallButton from "../components/NewCallButton.vue";
import ConversationPanel from "../components/ConversationPanel.vue";
import TextInput from "../components/TextInput.vue";
import MicButton from "../components/MicButton.vue";
import ActionCard from "../components/ActionCard.vue";
import HandoffBanner from "../components/HandoffBanner.vue";
import SessionEndedBanner from "../components/SessionEndedBanner.vue";
import SourcesPanel from "../components/SourcesPanel.vue";
import MemoryPanel from "../components/MemoryPanel.vue";
import TraceInspector from "../components/TraceInspector.vue";
import CallHistoryPanel from "../components/CallHistoryPanel.vue";

const tabs = ["Sources", "Memory", "Trace", "History"];
const activeTab = ref("Sources");

function getBadgeCount(tab: string): number {
  if (tab === "Sources") return state.sources.length;
  if (tab === "Memory") return state.memory.length;
  if (tab === "Trace") return state.traces.length;
  if (tab === "History") return archivedCalls.value.length;
  return 0;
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
  }
);

watch(
  () => state.ended,
  (ended) => {
    if (ended) audioPlayer.stop();
  },
);

onMounted(async () => {
  connectSession();
  lastTraceCount = state.traces.length;

  // Initialize audio player
  await audioPlayer.initialize();
});

onUnmounted(() => {
  // Release audio resources
  audioCapture.release();
  audioPlayer.release();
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

.desk-main {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.conversation-section {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: white;
  border-right: 1px solid #e5e7eb;
  overflow: hidden;
}

.conversation-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem;
  border-bottom: 1px solid #e5e7eb;
}

.conversation-header h2 {
  margin: 0;
  font-size: 1.5rem;
  color: #1e293b;
}

.controls {
  display: flex;
  gap: 1rem;
  align-items: center;
}

.sidebar-section {
  width: 400px;
  display: flex;
  flex-direction: column;
  background: #f9fafb;
}

.tabs {
  display: flex;
  border-bottom: 1px solid #e5e7eb;
  background: white;
}

.tabs button {
  flex: 1;
  padding: 0.75rem;
  border: none;
  background: none;
  cursor: pointer;
  font-size: 0.875rem;
  color: #64748b;
  border-bottom: 2px solid transparent;
  position: relative;
}

.tabs button .badge {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0.125rem 0.5rem;
  background: #3b82f6;
  color: white;
  border-radius: 10px;
  font-size: 0.75rem;
  font-weight: 600;
  min-width: 1.25rem;
  text-align: center;
}

.tabs button.active .badge {
  background: #2563eb;
}

.tabs button.active {
  color: #3b82f6;
  border-bottom-color: #3b82f6;
  font-weight: 600;
}

.tabs button:hover {
  background: #f8fafc;
}

.tab-content {
  flex: 1;
  overflow-y: auto;
  padding: 1rem;
}

@media (max-width: 1024px) {
  .desk-main {
    flex-direction: column;
  }

  .sidebar-section {
    width: 100%;
    max-height: 50vh;
  }
}
</style>
