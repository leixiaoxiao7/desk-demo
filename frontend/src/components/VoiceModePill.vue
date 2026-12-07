<template>
  <!-- Read-only voice-mode marker shared by staff surfaces (前台 queue rows,
       语音通话 chips / banners). Mode is owned by the participant; these
       views only display it. -->
  <span class="voice-mode-pill" :class="mode === 'streamline' ? 'streamline' : 'traditional'">
    {{ mode === "streamline" ? "连续" : "传统" }}
  </span>
</template>

<script setup lang="ts">
import type { VoiceMode } from "../protocol";

defineProps<{ mode?: VoiceMode | null }>();
</script>

<style scoped>
.voice-mode-pill {
  display: inline-block;
  padding: 0.1rem 0.45rem;
  border-radius: 999px;
  font-size: 0.625rem;
  font-weight: 700;
  line-height: 1.4;
  white-space: nowrap;
}

.voice-mode-pill.streamline {
  background: #e9f8f5;
  color: #0f766e;
}

.voice-mode-pill.traditional {
  background: #f1f5f9;
  color: #64748b;
}
</style>
