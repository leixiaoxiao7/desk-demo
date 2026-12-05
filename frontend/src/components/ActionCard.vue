<template>
  <div v-if="state.pending" class="action-card">
    <div class="action-header">
      <h3>{{ state.pending.title }}</h3>
      <span class="version">v{{ state.pending.version }}</span>
    </div>

    <div class="action-lines">
      <div v-for="(line, idx) in state.pending.lines" :key="idx" class="action-line">
        <span class="line-label">{{ line.label }}:</span>
        <span class="line-value">{{ line.value }}</span>
      </div>
    </div>

    <!-- Proxy authorization text for family profile_update -->
    <div v-if="showProxyAuth" class="proxy-auth">
      {{ proxyAuthText }}
    </div>

    <div v-if="state.pending.status === 'pending'" class="action-footer">
      <div class="expiry-timer" :class="{ warning: timeLeft < 60 }">
        Expires in {{ Math.floor(timeLeft / 60) }}:{{ String(timeLeft % 60).padStart(2, '0') }}
      </div>
      <div class="action-buttons">
        <button class="btn-cancel" @click="handleCancel">Cancel</button>
        <button class="btn-confirm" @click="handleConfirm">Confirm</button>
      </div>
    </div>

    <div v-else class="action-status">
      Status: {{ state.pending.status }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { state, confirmAction, cancelAction } from "../state/session";

const ACTION_TTL_S = 300; // per §13.4
const timeLeft = ref(ACTION_TTL_S);
let timer: number | null = null;

const showProxyAuth = computed(() => {
  if (!state.pending || state.pending.kind !== "profile_update") return false;
  // Check if this is a family member (target is not "self")
  const targetLine = state.pending.lines.find((l) => l.label === "Target" || l.label === "目標" || l.label === "目标");
  return targetLine && !targetLine.value.toLowerCase().includes("self") && !targetLine.value.includes("自己");
});

const proxyAuthText = computed(() => {
  // Determine language from reply_lang or fallback
  const lang = state.replyLang || "yue";
  const texts = {
    yue: "你確認有權代佢預約，並同意記住佢嘅名",
    en: "You confirm you may book for them and agree that we remember their name",
    zh: "您确认有权代其预约，并同意记住其名字",
  };
  return texts[lang] || texts.yue;
});

function updateTimer() {
  if (!state.pending || state.pending.status !== "pending") {
    if (timer !== null) {
      clearInterval(timer);
      timer = null;
    }
    return;
  }

  const expiresAt = new Date(state.pending.expires_at).getTime();
  const now = Date.now();
  const remaining = Math.max(0, Math.floor((expiresAt - now) / 1000));
  timeLeft.value = remaining;

  if (remaining === 0 && timer !== null) {
    clearInterval(timer);
    timer = null;
  }
}

function handleConfirm() {
  confirmAction();
}

function handleCancel() {
  cancelAction();
}

onMounted(() => {
  updateTimer();
  timer = window.setInterval(updateTimer, 1000);
});

onUnmounted(() => {
  if (timer !== null) {
    clearInterval(timer);
  }
});
</script>

<style scoped>
.action-card {
  background: white;
  border: 2px solid #3b82f6;
  border-radius: 8px;
  padding: 1rem;
  margin: 1rem 0;
}

.action-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1rem;
}

.action-header h3 {
  margin: 0;
  font-size: 1rem;
  color: #1e293b;
}

.version {
  font-size: 0.75rem;
  color: #64748b;
  background: #f1f5f9;
  padding: 0.125rem 0.5rem;
  border-radius: 4px;
}

.action-lines {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.action-line {
  display: flex;
  gap: 0.5rem;
}

.line-label {
  font-weight: 500;
  color: #64748b;
  min-width: 100px;
}

.line-value {
  color: #1e293b;
}

.proxy-auth {
  padding: 0.75rem;
  background: #fef3c7;
  border-left: 3px solid #f59e0b;
  font-size: 0.875rem;
  margin-bottom: 1rem;
  color: #92400e;
}

.action-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-top: 1rem;
  border-top: 1px solid #e2e8f0;
}

.expiry-timer {
  font-size: 0.875rem;
  color: #64748b;
}

.expiry-timer.warning {
  color: #dc2626;
  font-weight: 600;
}

.action-buttons {
  display: flex;
  gap: 0.5rem;
}

.btn-cancel,
.btn-confirm {
  padding: 0.5rem 1rem;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 0.875rem;
}

.btn-cancel {
  background: #f1f5f9;
  color: #475569;
}

.btn-cancel:hover {
  background: #e2e8f0;
}

.btn-confirm {
  background: #22c55e;
  color: white;
}

.btn-confirm:hover {
  background: #16a34a;
}

.action-status {
  padding: 0.5rem;
  text-align: center;
  color: #64748b;
  font-size: 0.875rem;
}
</style>
