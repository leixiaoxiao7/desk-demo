<template>
  <div v-if="showModal" class="speaker-warning-overlay">
    <div class="speaker-warning-card" role="dialog" aria-labelledby="speaker-warning-title">
      <div class="warning-icon">⚠️</div>

      <h3 id="speaker-warning-title">检测到说话人变化</h3>

      <p class="warning-message">
        系统检测到当前说话人可能与之前不同。
      </p>

      <div class="similarity-info">
        <span class="label">相似度：</span>
        <span class="value">{{ percent }}%</span>
      </div>

      <div class="actions">
        <button class="btn-primary" type="button" @click="confirmSpeaker">
          确认是我，继续对话
        </button>
        <button class="btn-secondary" type="button" @click="handoffToStaff">
          转人工处理
        </button>
      </div>
    </div>
  </div>

  <div v-else-if="mismatch" class="speaker-log-banner" role="status">
    <span>已记录说话人变化（相似度 {{ percent }}%），对话继续</span>
    <button type="button" @click="dismiss">知道了</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import {
  confirmSpeakerIdentity,
  dismissSpeakerMismatch,
  requestHandoff,
  state,
} from "../state/session";

const mismatch = computed(() => state.speakerMismatch);
const showModal = computed(() => {
  const action = mismatch.value?.action;
  return action === "warn_user" || action === "block";
});
const percent = computed(() => ((mismatch.value?.similarity ?? 0) * 100).toFixed(1));

function confirmSpeaker() {
  confirmSpeakerIdentity();
}

function handoffToStaff() {
  requestHandoff("speaker_mismatch");
}

function dismiss() {
  dismissSpeakerMismatch();
}
</script>

<style scoped>
.speaker-warning-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.speaker-warning-card {
  background: white;
  padding: 32px;
  border-radius: 12px;
  max-width: 400px;
  text-align: center;
  box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1);
}

.warning-icon {
  font-size: 48px;
  margin-bottom: 16px;
}

.speaker-warning-card h3 {
  margin: 0 0 12px 0;
  font-size: 20px;
  color: #111827;
}

.warning-message {
  margin: 0 0 20px 0;
  font-size: 14px;
  color: #6b7280;
  line-height: 1.5;
}

.similarity-info {
  background: #f3f4f6;
  padding: 12px;
  border-radius: 6px;
  margin-bottom: 24px;
}

.similarity-info .label {
  font-size: 14px;
  color: #6b7280;
  margin-right: 8px;
}

.similarity-info .value {
  font-size: 18px;
  font-weight: bold;
  color: #ef4444;
}

.actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.btn-primary,
.btn-secondary {
  padding: 12px 24px;
  border: none;
  border-radius: 6px;
  font-size: 16px;
  cursor: pointer;
}

.btn-primary {
  background: #3b82f6;
  color: white;
}

.btn-secondary {
  background: #e5e7eb;
  color: #111827;
}

.speaker-log-banner {
  position: fixed;
  top: 12px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 1000;
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: min(520px, calc(100% - 24px));
  padding: 10px 14px;
  background: #fef3c7;
  color: #92400e;
  border-radius: 8px;
  font-size: 14px;
}

.speaker-log-banner button {
  border: none;
  background: transparent;
  color: #92400e;
  font-weight: 600;
  cursor: pointer;
}
</style>
