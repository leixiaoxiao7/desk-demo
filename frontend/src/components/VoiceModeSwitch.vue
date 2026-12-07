<template>
  <button type="button" class="voice-mode-switch" :class="{ compact }" @click="toggleMode">
    <span v-if="currentMode === 'traditional'">🎙️ 切换到连续对话</span>
    <span v-else>⬅️ 返回传统模式</span>
  </button>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { state, setVoiceMode } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";

/** compact: inline auto-width for toolbar rows (语音通话); default is the
 * full-width block used on the patient home tab. */
defineProps<{ compact?: boolean }>();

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
  // Stop the in-flight reply's voice right now without cancelling the turn:
  // the answer text keeps streaming until it is fully printed.
  audioPlayer.muteActiveTurn();
}
</script>

<style scoped>
.voice-mode-switch {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  padding: 11px 16px;
  background: #ffffff;
  color: #0f766e;
  border: 1px solid #bfdcd6;
  border-radius: 12px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 700;
  box-shadow: 0 2px 6px rgba(23, 75, 67, 0.06);
  transition: background 0.15s ease, border-color 0.15s ease;
}

.voice-mode-switch.compact {
  width: auto;
  padding: 6px 12px;
  font-size: 12px;
  gap: 6px;
  white-space: nowrap;
}

.voice-mode-switch:hover {
  background: #eef7f5;
  border-color: #0f766e;
}

.voice-mode-switch:active {
  transform: scale(0.99);
}
</style>