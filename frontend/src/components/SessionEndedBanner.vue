<template>
  <div v-if="state.ended" class="session-ended-banner ended-active">
    <span>{{ activeBannerText }}</span>
  </div>
  <div v-else-if="lastEndedNotice" class="session-ended-banner ended-notice">
  <span>{{ noticeBannerText }}</span>
    <button type="button" class="dismiss-btn" aria-label="关闭" @click="dismiss">×</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { lastEndedNotice, state } from "../state/session";

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

const activeBannerText = computed(() => {
  const info = state.ended;
  if (!info) return "";
  const time = formatTime(info.endedAt);
  if (info.endedBy === "staff") {
    return `前台已结束会话 · ${time} · 等待新会话…`;
  }
  return `患者已结束会话 · ${time} · 等待新会话…`;
});

const noticeBannerText = computed(() => {
  const n = lastEndedNotice.value;
  if (!n) return "";
  const who = n.endedBy === "staff" ? "前台" : "患者";
  const time = formatTime(n.endedAt);
  return `上一通会话已由${who}于 ${time} 结束 · ${n.messageCount} 条 · 已存档 · 新会话已接入`;
});

function dismiss(): void {
  lastEndedNotice.value = null;
}
</script>

<style scoped>
.session-ended-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.625rem 0.875rem;
  border-radius: 0.625rem;
  font-size: 0.75rem;
  font-weight: 600;
  margin-bottom: 0.75rem;
}

.ended-active {
  background: #fef2f2;
  border: 1px solid #fca5a5;
  color: #b91c1c;
}

.ended-notice {
  background: #f1f5f9;
  border: 1px solid #cbd5e1;
  color: #475569;
}

.dismiss-btn {
  flex-shrink: 0;
  width: 1.5rem;
  height: 1.5rem;
  border: none;
  border-radius: 0.375rem;
  background: transparent;
  color: #64748b;
  font-size: 1.125rem;
  line-height: 1;
  cursor: pointer;
}

.dismiss-btn:hover {
  background: rgba(0, 0, 0, 0.06);
}
</style>