<template>
  <button
    class="new-call-button"
    :disabled="!state.helloAck.sessionId || !!state.ended"
    @click="onNewCall"
  >
    New Call
  </button>
</template>

<script setup lang="ts">
import { endSession, state } from "../state/session";

function onNewCall() {
  // Ends the debugger's own session and opens a fresh one. Confirm first:
  // a stray click must not kill the call currently being debugged.
  if (!window.confirm("结束当前通话并开启新会话？")) return;
  endSession("staff");
}
</script>

<style scoped>
.new-call-button {
  padding: 0.5rem 1rem;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 0.875rem;
  cursor: pointer;
}

.new-call-button:hover:not(:disabled) {
  background: #2563eb;
}

.new-call-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
</style>
