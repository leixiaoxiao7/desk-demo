<template>
  <div class="text-input">
    <input
      v-model="text"
      type="text"
      placeholder="Type your message..."
      @keydown.enter="handleSend"
      :disabled="!state.connected"
    />
    <button @click="handleSend" :disabled="!text.trim() || !state.connected">
      Send
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { state, sendText } from "../state/session";
import audioPlayer from "../audio/player";

const text = ref("");

function handleSend() {
  if (!text.value.trim()) return;
  // Barge-in: sending text stops any assistant audio still playing.
  audioPlayer.interrupt();
  sendText(text.value);
  text.value = "";
}
</script>

<style scoped>
.text-input {
  display: flex;
  flex-shrink: 0;
  gap: 0.5rem;
  padding: 1rem;
  border-top: 1px solid #ddd;
}

input {
  flex: 1;
  padding: 0.5rem;
  border: 1px solid #ddd;
  border-radius: 4px;
  font-size: 1rem;
}

input:disabled {
  background: #f5f5f5;
  cursor: not-allowed;
}

button {
  padding: 0.5rem 1rem;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
}

button:hover:not(:disabled) {
  background: #2563eb;
}

button:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}
</style>
