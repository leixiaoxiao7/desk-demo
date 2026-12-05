<template>
  <div v-if="state.handoff" class="handoff-banner">
    <span class="icon">📞</span>
    <div class="handoff-content">
      <div class="handoff-title">Handoff to Staff</div>
      <div class="handoff-reason">{{ state.handoff.reason }}</div>
      <div class="handoff-id">ID: {{ state.handoff.handoffId }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { state } from "../state/session";
</script>

<style scoped>
.handoff-banner {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 1rem;
  background: #fef3c7;
  border: 2px solid #f59e0b;
  border-radius: 8px;
  margin: 1rem 0;
}

.icon {
  font-size: 2rem;
}

.handoff-content {
  flex: 1;
}

.handoff-title {
  font-weight: 600;
  color: #92400e;
  margin-bottom: 0.25rem;
}

.handoff-reason {
  font-size: 0.875rem;
  color: #78350f;
}

.handoff-id {
  font-size: 0.75rem;
  color: #a16207;
  margin-top: 0.25rem;
  font-family: monospace;
}
</style>
