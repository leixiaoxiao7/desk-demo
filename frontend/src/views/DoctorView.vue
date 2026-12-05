<template>
  <!-- Doctor portal: today's schedule on the left, selected patient + AI brief on the right. -->
  <div class="vd-shell">
    <RoleSidebar subtitle="Dr. Chan · 门诊" active="today" :items="nav" />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>今日门诊 · Today's clinic</h1>
        <div class="spacer" />
        <div class="who">
          <div class="avatar">陈</div>
          <span>陈医生 · 内科</span>
        </div>
      </div>

      <div class="doc-body">
        <!-- Left: schedule list -->
        <div class="vd-card schedule">
          <h2 class="vd-section-title">预约时段 · {{ slots.length }} 位患者</h2>
          <div
            v-for="s in slots"
            :key="s.id"
            class="slot"
            :class="{ active: s.id === selectedId }"
            @click="selectedId = s.id"
          >
            <div class="time">{{ s.time }}</div>
            <div class="meta">
              <div class="name">{{ s.name }}</div>
              <div class="cc">{{ s.complaint }}</div>
            </div>
            <span class="vd-pill" :class="pillClass(s.status)">{{ s.statusLabel }}</span>
          </div>
        </div>

        <!-- Right: patient detail + AI brief -->
        <div class="detail">
          <template v-if="current">
            <div class="vd-card patient-head">
              <div class="who">
                <div class="avatar lg">{{ current.name[0] }}</div>
                <div>
                  <div class="name">{{ current.name }}</div>
                  <div class="sub">****{{ current.phone }} · 复诊 {{ current.revisit ? "是" : "否" }}</div>
                </div>
              </div>
              <div class="actions">
                <button class="vd-btn primary">确认诊断</button>
                <button class="vd-btn ghost">修改处方</button>
                <button class="vd-btn ghost">改约</button>
              </div>
            </div>

            <div class="vd-card panel">
              <h2 class="vd-section-title">AI 通话摘要 · Call brief</h2>
              <p class="brief">{{ current.brief }}</p>
            </div>

            <div class="vd-card panel">
              <h2 class="vd-section-title">AI 建议处置 · Suggested action</h2>
              <ul class="suggest">
                <li v-for="(sug, i) in current.suggestions" :key="i">{{ sug }}</li>
              </ul>
            </div>

            <div class="vd-card panel" v-if="current.risks?.length">
              <h2 class="vd-section-title">风险标记 · Risk flags</h2>
              <div class="risk-row">
                <span
                  v-for="r in current.risks"
                  :key="r"
                  class="vd-pill err"
                >⚠ {{ r }}</span>
              </div>
            </div>
          </template>
          <div v-else class="vd-card empty">请在左侧选择一位患者</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";

const nav = [
  { key: "today", label: "今日门诊", icon: "📅", hash: "/doctor" },
  { key: "history", label: "病历", icon: "📁", hash: "/doctor" },
  { key: "queue", label: "候诊队列", icon: "👥", hash: "/doctor" },
  { key: "settings", label: "排班", icon: "⚙", hash: "/doctor" },
];

interface Slot {
  id: number;
  time: string;
  name: string;
  phone: string;
  complaint: string;
  status: "done" | "now" | "wait" | "late";
  statusLabel: string;
  revisit: boolean;
  brief: string;
  suggestions: string[];
  risks: string[];
}

const slots = ref<Slot[]>([
  {
    id: 1, time: "09:00", name: "王女士", phone: "8821",
    complaint: "咳嗽 3 天，有痰", status: "done", statusLabel: "已完成", revisit: true,
    brief: "患者主诉咳嗽 3 天、黄痰，无发热；既往哮喘史。AI 已确认其上周来过门诊。",
    suggestions: ["开具止咳化痰 7 天量", "建议多喝水，7 天后复诊", "如发热 >38.5℃ 急诊"],
    risks: ["哮喘史"],
  },
  {
    id: 2, time: "09:30", name: "林先生", phone: "0417",
    complaint: "血压复查", status: "now", statusLabel: "就诊中", revisit: true,
    brief: "高血压复诊，上周自测 152/95；要求调整用药。",
    suggestions: ["复测血压", "如仍偏高加用氨氯地平", "2 周后复测"],
    risks: [],
  },
  {
    id: 3, time: "10:00", name: "陈太", phone: "3390",
    complaint: "改约牙科", status: "wait", statusLabel: "待就诊", revisit: false,
    brief: "本次来电只为把周四的牙科改到下周二，未提新症状。",
    suggestions: ["确认新时段 12/09 14:30", "无需处方"],
    risks: [],
  },
  {
    id: 4, time: "10:30", name: "黄伯伯", phone: "7742",
    complaint: "失眠 2 周", status: "wait", statusLabel: "待就诊", revisit: false,
    brief: "72 岁，近 2 周入睡困难，担心用药依赖；无抑郁自伤表述。",
    suggestions: ["先建议睡眠卫生", "必要时短期非苯二氮䓬类", "复诊 4 周"],
    risks: ["老年", "失眠评估"],
  },
  {
    id: 5, time: "11:00", name: "Ms. Lee", phone: "5560",
    complaint: "Cancel follow-up", status: "late", statusLabel: "迟到", revisit: true,
    brief: "Patient called to postpone follow-up; requested next week slot.",
    suggestions: ["改约下周", "保留既往处方"],
    risks: [],
  },
]);

const selectedId = ref(2);
const current = computed(() => slots.value.find((s) => s.id === selectedId.value));

function pillClass(status: Slot["status"]) {
  switch (status) {
    case "done": return "ok";
    case "now": return "info";
    case "late": return "warn";
    default: return "muted";
  }
}

onMounted(async () => {
  // Optional: hydrate from /api/staff/overview appointments_today when available.
  try {
    const r = await fetch("/api/staff/overview");
    if (!r.ok) return;
    const j = await r.json();
    const list = j.appointments_today || [];
    if (list.length) {
      slots.value = list.slice(0, 8).map((a: any, i: number) => ({
        id: i + 1,
        time: new Date(a.start_time).toLocaleTimeString("zh-HK", { hour: "2-digit", minute: "2-digit" }),
        name: a.patient_name,
        phone: a.phone_last4,
        complaint: a.service_name,
        status: i === 0 ? "now" : "wait",
        statusLabel: i === 0 ? "就诊中" : "待就诊",
        revisit: false,
        brief: "（AI 通话摘要待生成，接通话后自动写入。）",
        suggestions: ["待 AI 生成建议"],
        risks: [],
      }));
      selectedId.value = 1;
    }
  } catch { /* keep demo data */ }
});
</script>

<style scoped>
.doc-body {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 20px;
  padding: 24px;
  height: calc(100% - 60px);
  overflow: hidden;
}
.schedule {
  padding: 16px;
  overflow-y: auto;
}
.slot {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border-radius: 10px;
  cursor: pointer;
  margin-bottom: 8px;
  border: 1px solid transparent;
}
.slot:hover { background: var(--surface-2); }
.slot.active {
  background: var(--brand-soft);
  border-color: var(--brand);
}
.time {
  font-weight: 600;
  color: var(--brand);
  width: 48px;
}
.meta { flex: 1; }
.name { font-weight: 600; }
.cc { font-size: 12px; color: var(--text-3); }
.detail {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.patient-head {
  padding: 18px 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.who { display: flex; align-items: center; gap: 14px; }
.avatar.lg {
  width: 48px; height: 48px; font-size: 20px;
}
.name { font-size: 17px; font-weight: 600; }
.sub { font-size: 13px; color: var(--text-3); }
.actions { display: flex; gap: 8px; }
.panel { padding: 18px 20px; }
.brief { color: var(--text-2); line-height: 1.7; }
.suggest { padding-left: 18px; color: var(--text-2); line-height: 1.9; }
.risk-row { display: flex; gap: 8px; flex-wrap: wrap; }
.empty {
  padding: 48px;
  text-align: center;
  color: var(--text-3);
}
@media (max-width: 1100px) {
  .doc-body { grid-template-columns: 1fr; overflow: auto; }
}
</style>
