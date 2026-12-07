<template>
  <!-- Doubao-style minimalist strip for continuous (streamline) mode.
       It only renders the live audio state — listening / capturing / thinking /
       speaking — while transcripts land in the shared conversation card below. -->
  <div class="streamline-voice" :data-state="viz">
    <div v-if="!supported" class="sv-unsupported">当前服务端未开启连续对话能力</div>
    <!-- Mic guard: the mode can outlive the mic (page reload resume, server
         state sync). AudioContext needs a user gesture, so the loop can only
         be revived by a tap. -->
    <button
      v-else-if="showResume"
      type="button"
      class="sv-resume"
      @click="resumeMic"
    >
      ▶ 点击继续连续对话
    </button>
    <template v-else>
      <div class="sv-status" role="status" aria-live="polite">
        <span class="sv-dot"></span>
        <span>{{ statusText }}</span>
      </div>
      <div class="sv-wave" aria-hidden="true">
        <span v-for="i in BAR_COUNT" :key="i" class="sv-bar" :class="viz" :style="barStyle(i)"></span>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { setVoiceMode, state } from "../state/session";
import audioCapture from "../audio/capture";

const BAR_COUNT = 21;
const CENTER = (BAR_COUNT + 1) / 2;

/** 0..1 smoothed mic level pushed by audioCapture (~12 Hz while the mic is up). */
const micLevel = ref(0);
/** True between VAD speech_start and speech_end (streamline mode only). */
const userSpeaking = ref(false);
/** Mirror of audioCapture.isRecording (not reactive on the singleton), polled. */
const micActive = ref(false);
let micTimer: number | null = null;

const supported = computed(() => Boolean(state.helloAck.capabilities?.continuous_mode));

/** Mic is down while the session is in streamline mode: only a user gesture
 * can reopen it (browser rule), so offer the explicit resume button. */
const showResume = computed(
  () => supported.value && state.connected && !state.ended && !micActive.value,
);

async function resumeMic(): Promise<void> {
  // Re-asserts autoRestart=true and re-syncs the mode to the server.
  setVoiceMode("streamline");
  try {
    await audioCapture.restart(state.currentTurn.turnNo ?? 0);
    micActive.value = audioCapture.isRecording;
  } catch (err) {
    console.error("[StreamlineVoicePanel] Failed to resume the mic:", err);
  }
}

type Viz = "listening" | "capturing" | "thinking" | "speaking";

const viz = computed<Viz>(() => {
  if (state.phase === "speaking") return "speaking";
  if (
    state.phase === "thinking" ||
    state.phase === "processing" ||
    state.phase === "transcribing"
  ) {
    return "thinking";
  }
  if (userSpeaking.value) return "capturing";
  return "listening";
});

const statusText = computed(() => {
  switch (viz.value) {
    case "capturing":
      return "正在听你说…";
    case "thinking":
      return state.phase === "transcribing" ? "识别中…" : "思考中…";
    case "speaking":
      return "正在回答 · 可随时打断";
    default:
      return "正在聆听 · 直接说话，无需按键";
  }
});

/** Deterministic per-bar variance so the wave looks organic, not uniform. */
function barVariance(i: number): number {
  return 0.55 + ((i * 37) % 10) / 9;
}

function barStyle(i: number): Record<string, string> {
  const style: Record<string, string> = { "--i": String(i) };
  if (viz.value === "capturing") {
    // Center bars reach higher, edges stay low — like a real spectrum.
    const centerBoost = 1 - Math.abs(i - CENTER) / (CENTER + 2);
    const scale = 0.3 + micLevel.value * 2.4 * barVariance(i) * (0.5 + centerBoost);
    style.transform = `scaleY(${Math.min(scale, 1).toFixed(3)})`;
  }
  return style;
}

onMounted(() => {
  micActive.value = audioCapture.isRecording;
  micTimer = window.setInterval(() => {
    micActive.value = audioCapture.isRecording;
  }, 500);
  audioCapture.onLevel = (level) => {
    micLevel.value = level;
  };
  audioCapture.onSpeakingChange = (speaking) => {
    userSpeaking.value = speaking;
  };
});

onUnmounted(() => {
  if (micTimer !== null) {
    clearInterval(micTimer);
    micTimer = null;
  }
  audioCapture.onLevel = null;
  audioCapture.onSpeakingChange = null;
});
</script>

<style scoped>
.streamline-voice {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18px;
  padding: 30px 0 24px;
  margin-bottom: 12px;
}

.sv-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 14px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid #d4e4e0;
  font-size: 12px;
  font-weight: 600;
  color: #425b57;
}

.sv-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #10b981;
  animation: sv-breathe 2.2s ease-in-out infinite;
}

[data-state="capturing"] .sv-dot {
  background: #059669;
  animation-duration: 0.9s;
}

[data-state="thinking"] .sv-dot {
  background: #f59e0b;
  animation-duration: 1.1s;
}

[data-state="speaking"] .sv-dot {
  background: #0f766e;
  animation-duration: 0.8s;
}

@keyframes sv-breathe {
  0%,
  100% {
    opacity: 0.45;
  }
  50% {
    opacity: 1;
  }
}

.sv-wave {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 56px;
}

.sv-bar {
  width: 5px;
  height: 48px;
  border-radius: 2px;
  background: linear-gradient(180deg, #2bb39e 0%, #0f766e 100%);
  transform: scaleY(0.22);
  transition: transform 90ms linear;
}

/* listening: slow gentle ripple sweeping across the strip */
.sv-bar.listening {
  animation: sv-listen 2.6s ease-in-out infinite;
  animation-delay: calc(var(--i) * 90ms);
}

@keyframes sv-listen {
  0%,
  100% {
    transform: scaleY(0.2);
  }
  50% {
    transform: scaleY(0.42);
  }
}

/* capturing: no CSS animation — transform is driven inline by the mic level */
.sv-bar.capturing {
  animation: none;
}

/* thinking: tight, quick shimmer */
.sv-bar.thinking {
  animation: sv-think 1.1s ease-in-out infinite;
  animation-delay: calc(var(--i) * 55ms);
}

@keyframes sv-think {
  0%,
  100% {
    transform: scaleY(0.16);
  }
  50% {
    transform: scaleY(0.3);
  }
}

/* speaking: full-amplitude voice dance */
.sv-bar.speaking {
  animation: sv-speak 0.7s ease-in-out infinite;
  animation-delay: calc(var(--i) * 45ms);
}

@keyframes sv-speak {
  0%,
  100% {
    transform: scaleY(0.3);
  }
  50% {
    transform: scaleY(0.95);
  }
}

.sv-unsupported {
  font-size: 12px;
  color: #92400e;
  background: #fef3c7;
  padding: 8px 14px;
  border-radius: 10px;
}

.sv-resume {
  padding: 12px 28px;
  border: none;
  border-radius: 999px;
  background: linear-gradient(135deg, #25aa95 0%, #087268 100%);
  color: #fff;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  box-shadow: 0 4px 10px rgba(8, 118, 107, 0.25);
}

.sv-resume:active {
  transform: scale(0.97);
}
</style>
