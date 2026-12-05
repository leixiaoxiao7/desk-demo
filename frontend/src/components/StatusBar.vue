<template>
  <div class="status-bar">
    <span class="status-item" :class="{ connected: state.connected }">
      {{ state.connected ? "● Connected" : "○ Disconnected" }}
    </span>
    <span class="status-item phase" :class="'phase-' + state.phase">
      Phase: {{ state.phase }}
    </span>
    <span v-if="state.helloAck.providers.asr" class="status-item providers">
      {{ Object.keys(state.helloAck.providers).join(" · ") }}
    </span>
  </div>
</template>

<script setup lang="ts">
import { state } from "../state/session";
</script>

<style scoped>
.status-bar {
  display: flex;
  gap: 1rem;
  padding: 0.5rem 1rem;
  background: #f5f5f5;
  border-bottom: 1px solid #ddd;
  font-size: 0.875rem;
  color: #666;
}

.status-item {
  display: flex;
  align-items: center;
}

.status-item.connected {
  color: #22c55e;
}

.status-item.phase {
  font-weight: 500;
}

.phase-thinking,
.phase-speaking,
.phase-transcribing {
  color: #3b82f6;
}

.phase-idle {
  color: #64748b;
}

.providers {
  margin-left: auto;
  font-size: 0.75rem;
  opacity: 0.7;
}
</style>
