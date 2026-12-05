<template>
  <div ref="panelEl" class="conversation-panel">
    <div v-if="state.conversation.length === 0" class="empty-state">
      Start a conversation...
    </div>
    <div v-for="(msg, idx) in state.conversation" :key="idx" class="message" :class="msg.role">
      <div class="message-bubble">
        <div class="message-text">{{ msg.text }}</div>
        <div v-if="msg.sourceLabels && msg.sourceLabels.length > 0" class="source-labels">
          <span v-for="label in msg.sourceLabels" :key="label" class="source-label">{{ label }}</span>
        </div>
      </div>
    </div>
    <div v-if="state.currentTurn.transcriptPartial" class="message user">
      <div class="message-bubble partial">
        <div class="message-text">{{ state.currentTurn.transcriptPartial }}</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { state } from "../state/session";

const panelEl = ref<HTMLElement | null>(null);

// Keep the latest bubbles in view as messages stream in.
watch(
  () => [state.conversation.length, state.currentTurn.transcriptPartial],
  async () => {
    await nextTick();
    const el = panelEl.value;
    if (el) el.scrollTop = el.scrollHeight;
  }
);
</script>

<style scoped>
.conversation-panel {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.empty-state {
  text-align: center;
  color: #999;
  padding: 2rem;
}

.message {
  display: flex;
}

.message.user {
  justify-content: flex-end;
}

.message.assistant {
  justify-content: flex-start;
}

.message-bubble {
  max-width: 70%;
  padding: 0.75rem;
  border-radius: 12px;
}

.message.user .message-bubble {
  background: #3b82f6;
  color: white;
}

.message.assistant .message-bubble {
  background: #f1f5f9;
  color: #1e293b;
}

.message-bubble.partial {
  opacity: 0.6;
  font-style: italic;
}

.message-text {
  word-wrap: break-word;
}

.source-labels {
  display: flex;
  gap: 0.25rem;
  margin-top: 0.5rem;
  flex-wrap: wrap;
}

.source-label {
  font-size: 0.75rem;
  padding: 0.125rem 0.375rem;
  background: #cbd5e1;
  color: #475569;
  border-radius: 4px;
}
</style>
