<template>
  <div class="history-panel">
    <h3>History</h3>

    <div v-if="archivedCalls.length === 0" class="empty-state">
      Past calls appear here after you click New Call
    </div>

    <div v-for="(call, idx) in archivedCalls" :key="call.endedAt" class="call-item">
      <button class="call-header" @click="toggle(idx)">
        <span class="call-time">{{ formatTime(call.endedAt) }}</span>
        <span class="call-meta">{{ call.messages.length }} msgs</span>
        <span class="call-caret">{{ expanded === idx ? "−" : "+" }}</span>
      </button>

      <div v-if="expanded === idx" class="call-body">
        <div class="call-session">{{ call.sessionId || "unknown session" }}</div>
        <div
          v-for="(msg, msgIdx) in call.messages"
          :key="msgIdx"
          class="history-message"
          :class="msg.role"
        >
          <span class="role">{{ msg.role === "user" ? "U" : "A" }}</span>
          <span class="text">{{ msg.text }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { archivedCalls } from "../state/session";

const expanded = ref<number | null>(null);

function toggle(idx: number): void {
  expanded.value = expanded.value === idx ? null : idx;
}

function formatTime(ts: number): string {
  return new Date(ts).toLocaleString();
}
</script>

<style scoped>
.history-panel {
  background: white;
  border-radius: 8px;
  padding: 1rem;
  max-height: 400px;
  overflow-y: auto;
}

h3 {
  margin: 0 0 1rem 0;
  font-size: 1rem;
  color: #1e293b;
}

.empty-state {
  text-align: center;
  color: #999;
  padding: 1rem;
  font-size: 0.875rem;
  line-height: 1.5;
}

.call-item {
  margin: 0.5rem 0;
  background: #f8fafc;
  border-left: 3px solid #94a3b8;
  border-radius: 4px;
}

.call-header {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  width: 100%;
  padding: 0.5rem 0.75rem;
  border: none;
  background: none;
  cursor: pointer;
  text-align: left;
}

.call-time {
  flex: 1;
  font-size: 0.875rem;
  color: #1e293b;
}

.call-meta {
  font-size: 0.75rem;
  color: #64748b;
}

.call-caret {
  font-size: 0.875rem;
  color: #64748b;
  width: 1rem;
  text-align: center;
}

.call-body {
  padding: 0 0.75rem 0.75rem;
}

.call-session {
  font-size: 0.75rem;
  color: #94a3b8;
  font-family: monospace;
  margin-bottom: 0.5rem;
  word-break: break-all;
}

.history-message {
  display: flex;
  gap: 0.5rem;
  font-size: 0.875rem;
  line-height: 1.5;
  margin: 0.25rem 0;
}

.history-message .role {
  flex: 0 0 1rem;
  font-weight: 600;
  color: #64748b;
}

.history-message.user .role {
  color: #3b82f6;
}

.history-message .text {
  color: #475569;
  word-wrap: break-word;
}
</style>
