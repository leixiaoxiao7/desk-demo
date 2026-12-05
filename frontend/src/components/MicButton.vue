<template>
  <div class="mic-button">
    <button
      type="button"
      class="btn-mic"
      :class="{ recording: isRecording, speaking: isSpeaking }"
      @pointerdown="handlePointerDown"
      @pointerup="handlePointerUp"
      @pointercancel="handlePointerUp"
      :disabled="!state.connected"
    >
      {{ buttonText }}
    </button>
    <p v-if="errorText" class="mic-error">{{ errorText }}</p>
    <button
      v-if="canInterrupt"
      class="btn-barge-in"
      @click="handleBargeIn"
      title="Interrupt"
    >
      ⏸ Stop
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { state, bargeIn } from "../state/session";
import audioCapture from "../audio/capture";
import audioPlayer from "../audio/player";

const isRecording = ref(false);
const isStarting = ref(false);
const errorText = ref("");

const isSpeaking = computed(() => {
  return state.phase === "speaking";
});

const canInterrupt = computed(() => {
  return isSpeaking.value && state.currentTurn.turnNo !== null;
});

const buttonText = computed(() => {
  if (isStarting.value) return "🎤 Starting microphone...";
  if (isRecording.value) return "🎤 Recording... Release to send";
  if (isSpeaking.value) return "🎤 Press to Interrupt";
  return "🎤 Push to Talk";
});

async function handlePointerDown(event: PointerEvent) {
  if (!state.connected || isStarting.value || isRecording.value) return;

  const button = event.currentTarget as HTMLButtonElement;
  button.setPointerCapture(event.pointerId);
  errorText.value = "";

  // If assistant is speaking, barge in first
  if (isSpeaking.value && state.currentTurn.turnNo !== null) {
    audioPlayer.stop();
    bargeIn(state.currentTurn.turnNo);
    console.log("[MicButton] Barge-in triggered");
  }

  const turnNo = state.currentTurn.turnNo || 0;
  isStarting.value = true;
  try {
    await audioCapture.startRecording(turnNo);
    isRecording.value = audioCapture.isRecording;
  } catch (err) {
    errorText.value = err instanceof Error ? err.message : "Microphone failed";
    console.error("[MicButton] startRecording failed:", err);
    isRecording.value = false;
  } finally {
    isStarting.value = false;
  }
}

function handlePointerUp() {
  if (isStarting.value || isRecording.value) {
    audioCapture.stopRecording();
  }
  isRecording.value = audioCapture.isRecording;
}

function handleBargeIn() {
  if (canInterrupt.value && state.currentTurn.turnNo !== null) {
    audioPlayer.stop();
    bargeIn(state.currentTurn.turnNo);
    console.log("[MicButton] Manual barge-in");
  }
}

onMounted(() => {
  // Initialize capture on mount
  audioCapture.initialize().catch((err) => {
    console.error("[MicButton] Failed to initialize capture:", err);
  });
});

onUnmounted(() => {
  if (isRecording.value || isStarting.value) {
    audioCapture.cancelRecording();
    isRecording.value = false;
  }
});
</script>

<style scoped>
.mic-button {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 0.5rem;
  padding: 1rem;
}

.mic-error {
  flex-basis: 100%;
  margin: 0;
  color: #b91c1c;
  font-size: 0.875rem;
}

.btn-mic,
.btn-barge-in {
  padding: 0.75rem 1.5rem;
  border: none;
  border-radius: 8px;
  font-size: 1rem;
  cursor: pointer;
}

.btn-mic {
  background: #3b82f6;
  color: white;
  flex: 1;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
}

.btn-mic:hover:not(:disabled) {
  background: #2563eb;
}

.btn-mic:disabled {
  background: #cbd5e1;
  color: #64748b;
  cursor: not-allowed;
}

.btn-mic.recording {
  background: #dc2626;
  animation: pulse 1s infinite;
}

.btn-mic.speaking {
  background: #f59e0b;
}

@keyframes pulse {
  0%, 100% {
    opacity: 1;
  }
  50% {
    opacity: 0.7;
  }
}

.btn-barge-in {
  background: #ef4444;
  color: white;
}

.btn-barge-in:hover {
  background: #dc2626;
}
</style>
