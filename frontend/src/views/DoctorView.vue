<template>
  <div class="vd-shell">
    <RoleSidebar subtitle="陈医生 · 内科" active="today" :items="nav" />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>今日门诊</h1>
        <div class="spacer" />
        <div class="who">
          <div class="avatar">陈</div>
          <span>陈医生 · 内科</span>
        </div>
      </div>

      <div class="doc-body">
        <div class="vd-card day-strip panel-badge-wrap">
          <DemoBadge />
          <span>今日 <strong>{{ doctorSummary.appointmentsTotal }}</strong> 位预约</span>
          <span class="sep">·</span>
          <span v-if="loading">加载中...</span>
        </div>

        <div class="doc-columns">
          <div class="vd-card schedule">
            <h2 class="vd-section-title">预约时段 · {{ appointments.length }} 位患者</h2>
            <div v-if="loading" class="empty">加载中...</div>
            <div v-else-if="appointments.length === 0" class="empty">暂无预约</div>
            <div
              v-else
              v-for="apt in appointments"
              :key="apt.ref"
              class="slot"
              :class="{ active: apt.ref === selectedId }"
              @click="selectedId = apt.ref"
            >
              <div class="time">{{ formatTime(apt.start) }}</div>
              <div class="meta">
                <div class="name-row">
                  <span class="name">{{ apt.patient_name }}</span>
                </div>
                <div class="cc">{{ apt.service_name }}</div>
              </div>
              <span class="vd-pill" :class="pillClass(apt.status)">
                {{ apt.status === 'booked' ? '已预约' : '已取消' }}
              </span>
            </div>
          </div>

          <div class="detail">
            <template v-if="current">
              <div class="vd-card patient-head">
                <div class="who">
                  <div class="avatar lg">{{ current.patient_name[0] }}</div>
                  <div>
                    <div class="name">{{ current.patient_name }}</div>
                    <div class="sub">
                      ****{{ current.phone_last4 }} · {{ current.ref }}
                    </div>
                  </div>
                </div>
                <div class="actions">
                  <button class="vd-btn primary" @click="markDoctorDone(current.ref)">确认诊断</button>
                  <button class="vd-btn ghost" @click="openDoctorReschedule(current.ref)">改约</button>
                </div>
              </div>

              <div class="vd-card panel panel-badge-wrap">
                <DemoBadge />
                <h2 class="vd-section-title">患者信息</h2>
                <p class="brief">
                  预约服务：{{ current.service_name }}<br/>
                  预约时间：{{ formatTime(current.start) }}<br/>
                  状态：{{ current.status === 'booked' ? '已预约' : '已取消' }}
                </p>
                <p class="brief-source">
                  真实数据 · 从数据库读取
                </p>
              </div>
            </template>
            <div v-else class="vd-card empty">请在左侧选择一位患者</div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="toastMessage" class="demo-toast">{{ toastMessage }}</div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";
import DemoBadge from "../components/DemoBadge.vue";

interface Appointment {
  ref: string;
  start: string;
  patient_name: string;
  phone_last4: string;
  service_name: string;
  status: 'booked' | 'cancelled';
  patient_id: string | null;
}

const nav = [
  { key: "today", label: "今日门诊", icon: "📅", hash: "/doctor" },
  { key: "history", label: "病历", icon: "📁", hash: "/doctor" },
  { key: "queue", label: "候诊队列", icon: "👥", hash: "/doctor" },
  { key: "settings", label: "排班", icon: "⚙", hash: "/doctor" },
];

const selectedId = ref<string | null>(null);
const appointments = ref<Appointment[]>([]);
const loading = ref(false);
const toastMessage = ref("");

// Mock doctor ID - 实际应用中从登录状态获取
const DOCTOR_ID = "d01";

const doctorSummary = computed(() => ({
  appointmentsTotal: appointments.value.filter(a => a.status === 'booked').length,
  previsitDone: 0, // TODO: 从session数据计算
  riskFlags: 0,
  minutesSaved: 0,
}));

const current = computed(() =>
  appointments.value.find((a) => a.ref === selectedId.value)
);

function formatTime(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

function pillClass(status: string) {
  switch (status) {
    case "booked":
      return "ok";
    case "cancelled":
      return "muted";
    default:
      return "muted";
  }
}

async function fetchAppointments() {
  loading.value = true;
  try {
    const response = await fetch(
      `http://localhost:8000/api/staff/doctor/${DOCTOR_ID}/appointments`
    );
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    appointments.value = data.appointments;

    // Auto-select first appointment
    if (appointments.value.length > 0 && !selectedId.value) {
      selectedId.value = appointments.value[0].ref;
    }
  } catch (e) {
    console.error('[DoctorView] Failed to fetch appointments:', e);
    toastMessage.value = "加载预约失败";
    setTimeout(() => toastMessage.value = "", 3000);
  } finally {
    loading.value = false;
  }
}

function markDoctorDone(ref: string) {
  toastMessage.value = `已标记 ${ref} 为完成`;
  setTimeout(() => toastMessage.value = "", 3000);
}

function openDoctorReschedule(ref: string) {
  toastMessage.value = `打开改约界面 ${ref}`;
  setTimeout(() => toastMessage.value = "", 3000);
}

onMounted(() => {
  fetchAppointments();
});
</script>

<style scoped>
.doc-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 24px;
  height: calc(100% - 60px);
  overflow: hidden;
}
.day-strip {
  padding: 14px 20px;
  font-size: 14px;
  color: var(--text-2);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  position: relative;
}
.day-strip strong {
  color: var(--text);
  font-weight: 700;
}
.day-strip .sep {
  color: var(--text-3);
}
.doc-columns {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 20px;
  flex: 1;
  min-height: 0;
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
.slot:hover {
  background: var(--surface-2);
}
.slot.active {
  background: var(--brand-soft);
  border-color: var(--brand);
}
.time {
  font-weight: 600;
  color: var(--brand);
  width: 48px;
}
.meta {
  flex: 1;
  min-width: 0;
}
.name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.name {
  font-weight: 600;
}
.sm-pill {
  font-size: 10px;
  padding: 1px 6px;
}
.cc {
  font-size: 12px;
  color: var(--text-3);
}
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
  flex-wrap: wrap;
  gap: 12px;
}
.who {
  display: flex;
  align-items: center;
  gap: 14px;
}
.avatar.lg {
  width: 48px;
  height: 48px;
  font-size: 20px;
}
.patient-head .name {
  font-size: 17px;
  font-weight: 600;
}
.sub {
  font-size: 13px;
  color: var(--text-3);
}
.actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.panel {
  padding: 18px 20px;
  position: relative;
}
.panel-badge-wrap {
  padding-top: 28px;
}
.brief-source {
  font-size: 12px;
  color: var(--text-3);
  margin: 0 0 10px;
}
.brief {
  color: var(--text-2);
  line-height: 1.7;
  margin: 0;
}
.suggest {
  padding-left: 18px;
  color: var(--text-2);
  line-height: 1.9;
  margin: 0;
}
.risk-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.empty {
  padding: 48px;
  text-align: center;
  color: var(--text-3);
}
.demo-toast {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  padding: 10px 18px;
  background: #173d37;
  color: #fff;
  font-size: 13px;
  border-radius: 10px;
  z-index: 30;
  box-shadow: var(--shadow-md);
}
@media (max-width: 1100px) {
  .doc-columns {
    grid-template-columns: 1fr;
    overflow: auto;
  }
}
</style>