<template>
  <button type="button" class="voice-mode-switch" @click="toggleMode">
    <span v-if="currentMode === 'traditional'">🎙️ 切换到连续对话</span>
    <span v-else>⬅️ 返回传统模式</span>
  </button>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { state, setVoiceMode } from "../state/session";
import audioCapture from "../audio/capture";

const currentMode = computed(() => state.voiceMode);

function toggleMode() {
  const newMode = currentMode.value === "traditional" ? "streamline" : "traditional";
  setVoiceMode(newMode);
  if (newMode === "streamline") {
    if (state.helloAck.capabilities?.continuous_mode) {
      void audioCapture.restart(state.currentTurn.turnNo ?? 0).catch((err) => {
        console.error("[VoiceMode] Failed to open the mic:", err);
      });
    }
    return;
  }
  if (audioCapture.isRecording) {
    audioCapture.stopRecording();
  }
}
</script>

<style scoped>
.voice-mode-switch {
  padding: 12px 24px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 8px;
  cursor: pointer;
  font-size: 16px;
  margin: 16px 0;
  width: 100%;
  max-width: 360px;
}

.voice-mode-switch:hover {
  background: #2563eb;
}
</style>