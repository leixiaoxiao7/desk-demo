<template>
  <!--
    Receptionist live desk.
    Left: incoming queue (ringing / held / queued).
    Center: active call waveform + live transcript + quick actions.
    Right: pending confirmations to write to DB.
    Bottom strip: today's counters.

    This view mirrors the existing DeskView's live call; when you want the full
    audio pipeline, keep #/desk (DeskView) as the real call surface. This page
    is the redesigned receptionist cockpit that can bind to the same WS state.
  -->
  <div class="vd-shell">
    <RoleSidebar subtitle="Reception · 前台" active="live" :items="nav" />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>实时来电 · Live queue</h1>
        <div class="spacer" />
        <div class="who">
          <div class="avatar">前</div>
          <span>前台 A 岗</span>
        </div>
      </div>

      <div class="rec-body">
        <!-- Left: queue -->
        <div class="vd-card col">
          <h2 class="vd-section-title">来电队列 · Queue</h2>
          <div class="queue-group">
            <div class="group-label ringing">响铃 Ringing</div>
            <div v-for="q in ringing" :key="q.id" class="q-card ring">
              <div class="q-top">
                <strong>{{ q.phone }}</strong>
                <span class="vd-pill err">{{ q.wait }}s</span>
              </div>
              <div class="q-sub">{{ q.topic }}</div>
              <div class="q-actions">
                <button class="vd-btn primary sm">接听</button>
                <button class="vd-btn ghost sm">转医生</button>
              </div>
            </div>
          </div>
          <div class="queue-group">
            <div class="group-label held">保持 Held</div>
            <div v-for="q in held" :key="q.id" class="q-card">
              <div class="q-top">
                <strong>{{ q.phone }}</strong>
                <span class="vd-pill warn">{{ q.wait }}s</span>
              </div>
              <div class="q-sub">{{ q.topic }}</div>
            </div>
          </div>
          <div class="queue-group">
            <div class="group-label queued">排队 Queued</div>
            <div v-for="q in queued" :key="q.id" class="q-card">
              <div class="q-top">
                <strong>{{ q.phone }}</strong>
                <span class="vd-pill muted">第 {{ q.pos }} 位</span>
              </div>
              <div class="q-sub">{{ q.topic }}</div>
            </div>
          </div>
        </div>

        <!-- Center: active call -->
        <div class="vd-card col center">
          <div class="call-head">
            <div>
              <h2 class="vd-section-title" style="margin:0">通话中 · 09:32:14</h2>
              <div class="call-sub">对方 ****8821 · 粤语 · AI 正在代接</div>
            </div>
            <span class="vd-pill info calling">● LIVE</span>
          </div>

          <div class="wave">
            <div v-for="(h, i) in wave" :key="i" class="bar" :style="{ height: h + 'px' }"></div>
          </div>

          <div class="transcript">
            <div class="line user">
              <span class="who-tag">来电人</span>
              <span>喂，我想预约下星期二下午睇医生。</span>
            </div>
            <div class="line ai">
              <span class="who-tag ai">AI 前台</span>
              <span>好嘅，请问你想约边位医生、边个科？我帮你睇下边个时段有位。</span>
            </div>
            <div class="line user partial">
              <span class="who-tag">来电人</span>
              <span class="partial">我想约陈医生，下星期二下昼两点半……</span>
            </div>
          </div>

          <div class="quick-actions">
            <button class="vd-btn primary">结束通话</button>
            <button class="vd-btn ghost">转人工</button>
            <button class="vd-btn ghost">静音</button>
            <button class="vd-btn ghost">保持</button>
          </div>
        </div>

        <!-- Right: pending confirmations -->
        <div class="vd-card col">
          <h2 class="vd-section-title">待确认写库 · Pending</h2>
          <div v-for="p in pending" :key="p.id" class="p-card">
            <div class="p-title">{{ p.title }}</div>
            <div class="p-lines">
              <div v-for="(l, i) in p.lines" :key="i" class="p-line">
                <span class="k">{{ l.label }}</span>
                <span class="v">{{ l.value }}</span>
              </div>
            </div>
            <div class="p-actions">
              <button class="vd-btn primary sm">确认入库</button>
              <button class="vd-btn danger sm">作废</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Bottom counters -->
      <div class="rec-foot">
        <div><strong>{{ today.answered }}</strong><span>已接</span></div>
        <div><strong>{{ today.pending }}</strong><span>待处理</span></div>
        <div><strong>{{ today.handoff }}</strong><span>转医生</span></div>
        <div><strong>{{ today.failed }}</strong><span>失败</span></div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";

const nav = [
  { key: "live", label: "实时队列", icon: "📞", hash: "/reception" },
  { key: "history", label: "通话记录", icon: "🕘", hash: "/admin" },
  { key: "todo", label: "待办", icon: "📋", hash: "/reception" },
  { key: "settings", label: "线路设置", icon: "⚙", hash: "/reception" },
];

const ringing = ref([
  { id: 1, phone: "****0417", wait: 3, topic: "English · Re-schedule" },
]);
const held = ref([
  { id: 2, phone: "****3390", wait: 42, topic: "粤语 · 改约牙科" },
]);
const queued = ref([
  { id: 3, phone: "****7742", pos: 1, topic: "普通话 · 咨询疫苗" },
  { id: 4, phone: "****5560", pos: 2, topic: "English · Cancel appt" },
]);

const pending = ref([
  {
    id: 1,
    title: "新预约 · 王女士 → 陈医生 12/09 14:30",
    lines: [
      { label: "患者", value: "王女士 ****8821" },
      { label: "医生", value: "陈医生 · 内科" },
      { label: "时段", value: "2026-12-09 14:30" },
      { label: "服务", value: "复诊" },
    ],
  },
  {
    id: 2,
    title: "改约 · 陈太 牙科 → 12/09 14:30",
    lines: [
      { label: "原时段", value: "12/04 16:00" },
      { label: "新时段", value: "12/09 14:30" },
    ],
  },
]);

const wave = ref(Array.from({ length: 48 }, () => 8 + Math.random() * 28));

const today = ref({ answered: 38, pending: 6, handoff: 4, failed: 1 });

onMounted(async () => {
  try {
    const r = await fetch("/api/staff/overview");
    if (!r.ok) return;
    const j = await r.json();
    today.value.pending = (j.handoffs || []).filter((h: any) => h.status === "open").length + 6;
    pending.value = (j.appointments_today || []).slice(0, 4).map((a: any, i: number) => ({
      id: i + 1,
      title: `预约待确认 · ${a.patient_name} → ${a.doctor_name}`,
      lines: [
        { label: "Ref", value: a.ref },
        { label: "时间", value: new Date(a.start_time).toLocaleString("zh-HK") },
        { label: "服务", value: a.service_name },
      ],
    }));
  } catch { /* keep demo */ }
});
</script>

<style scoped>
.rec-body {
  display: grid;
  grid-template-columns: 300px 1fr 320px;
  gap: 16px;
  padding: 20px 20px 90px;
  height: calc(100% - 60px);
  overflow: hidden;
}
.col { padding: 16px; overflow-y: auto; }
.center { display: flex; flex-direction: column; }
.queue-group { margin-bottom: 18px; }
.group-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-3);
  margin-bottom: 8px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.group-label.ringing { color: var(--err); }
.group-label.held { color: var(--warn); }
.group-label.queued { color: var(--text-3); }
.q-card {
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  margin-bottom: 8px;
  background: var(--surface);
}
.q-card.ring { border-color: var(--err); }
.q-top { display: flex; justify-content: space-between; align-items: center; }
.q-sub { font-size: 12px; color: var(--text-3); margin: 4px 0 10px; }
.q-actions { display: flex; gap: 8px; }

.call-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.call-sub { color: var(--text-3); font-size: 13px; }
.wave {
  height: 80px;
  display: flex;
  align-items: center;
  gap: 3px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
}
.wave .bar {
  width: 4px;
  background: var(--brand);
  border-radius: 2px;
}
.transcript {
  flex: 1;
  overflow-y: auto;
  padding: 16px 4px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.line {
  display: flex;
  gap: 10px;
  font-size: 14px;
  line-height: 1.7;
}
.who-tag {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-3);
  padding-top: 2px;
  min-width: 56px;
}
.who-tag.ai { color: var(--brand); }
.line.partial .partial { color: var(--text-3); }
.quick-actions {
  display: flex;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}

.p-card {
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  margin-bottom: 10px;
}
.p-title { font-weight: 600; font-size: 14px; margin-bottom: 8px; }
.p-lines { margin-bottom: 10px; }
.p-line {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: var(--text-2);
  padding: 3px 0;
}
.p-line .k { color: var(--text-3); }
.p-actions { display: flex; gap: 8px; }

.rec-foot {
  position: fixed;
  bottom: 0;
  left: 232px;
  right: 0;
  background: var(--surface);
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: space-around;
  padding: 14px 0;
}
.rec-foot div {
  text-align: center;
  font-size: 13px;
  color: var(--text-3);
}
.rec-foot strong {
  display: block;
  font-size: 22px;
  color: var(--text);
}
@media (max-width: 1200px) {
  .rec-body { grid-template-columns: 1fr; overflow: auto; }
  .rec-foot { left: 0; }
}
</style>
