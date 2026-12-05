<template>
  <!-- Patient mobile web: my appointment, big voice button, quick chips, history, tab bar. -->
  <div class="phone-shell">
    <div class="phone-top">
      <h1>王女士，早上好 👋</h1>
      <p>有什么可以帮您？</p>
    </div>

    <div class="phone-body">
      <!-- Upcoming appointment card -->
      <div class="vd-card appt">
        <div class="appt-tag">最近预约 Upcoming</div>
        <div class="appt-main">
          <div class="when">12 月 09 日 · 周二 14:30</div>
          <div class="who">陈医生 · 内科复诊</div>
          <div class="addr">尖沙咀诊所 · 3 号诊室</div>
        </div>
        <div class="appt-actions">
          <button class="vd-btn ghost sm">改约</button>
          <button class="vd-btn danger sm">取消</button>
        </div>
      </div>

      <!-- Big voice button -->
      <div class="voice-zone">
        <button class="voice-btn" :class="{ calling: listening }" @click="toggle">
          <span class="mic">{{ listening ? "⏸" : "🎙" }}</span>
        </button>
        <div class="hint">{{ listening ? "正在聆听，请说话…" : "点我说话，粤语 / 普通话 / English 都得" }}</div>
      </div>

      <!-- Quick chips -->
      <div class="chips">
        <button v-for="c in chips" :key="c" class="chip" @click="ask(c)">{{ c }}</button>
      </div>

      <!-- Last call record -->
      <h2 class="vd-section-title" style="margin-top:24px">最近通话 Recent</h2>
      <div v-for="h in history" :key="h.id" class="vd-card h-card">
        <div class="h-row">
          <strong>{{ h.topic }}</strong>
          <span class="vd-pill" :class="h.ok ? 'ok' : 'err'">{{ h.ok ? "已办理" : "未完成" }}</span>
        </div>
        <div class="h-sub">{{ h.time }} · {{ h.lang }}</div>
      </div>
    </div>

    <!-- Tab bar -->
    <div class="phone-tabbar">
      <button class="active"><span class="icon">🏠</span>首页</button>
      <button><span class="icon">📅</span>我的预约</button>
      <button><span class="icon">💬</span>消息</button>
      <button><span class="icon">👤</span>我的</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";

const listening = ref(false);

const chips = [
  "我要预约",
  "改约",
  "取消预约",
  "查报告",
  "诊所地址",
  "营业时间",
];

function ask(text: string) {
  // In production this routes into the same WS session as DeskView.
  // For the demo we just flash the prompt into the voice hint.
  listening.value = true;
  setTimeout(() => (listening.value = false), 2500);
  console.log("patient asks:", text);
}

function toggle() {
  listening.value = !listening.value;
}

const history = ref([
  { id: 1, topic: "预约陈医生复诊", time: "昨天 18:02", lang: "粤语", ok: true },
  { id: 2, topic: "咨询疫苗接种", time: "11/28", lang: "普通话", ok: false },
]);
</script>

<style scoped>
.appt {
  padding: 18px;
  margin-bottom: 18px;
}
.appt-tag {
  font-size: 12px;
  color: var(--brand);
  font-weight: 600;
}
.appt-main { margin: 10px 0; }
.when { font-size: 18px; font-weight: 700; }
.who { color: var(--text-2); margin-top: 4px; }
.addr { color: var(--text-3); font-size: 13px; margin-top: 2px; }
.appt-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
.voice-zone {
  text-align: center;
  padding: 28px 0 18px;
}
.voice-btn {
  width: 128px;
  height: 128px;
  border-radius: 50%;
  border: none;
  background: var(--brand);
  color: #fff;
  font-size: 48px;
  cursor: pointer;
  box-shadow: var(--shadow-lg);
}
.voice-btn.calling {
  animation: vd-pulse 1.6s infinite;
}
.hint {
  margin-top: 14px;
  color: var(--text-3);
  font-size: 14px;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.chip {
  padding: 8px 14px;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border);
  font-size: 14px;
  color: var(--text-2);
  cursor: pointer;
}
.chip:hover { background: var(--brand-soft); color: var(--brand); }
.h-card {
  padding: 14px;
  margin-bottom: 10px;
}
.h-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.h-sub {
  color: var(--text-3);
  font-size: 12px;
  margin-top: 4px;
}
</style>
