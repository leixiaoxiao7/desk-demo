<template>
  <div class="vd-shell">
    <RoleSidebar :subtitle="doctorLabel" active="today" :items="nav" />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>今日门诊</h1>
        <div class="spacer" />
        <select v-model="doctorId" class="doctor-select" @change="onDoctorChange">
          <option v-for="doc in doctors" :key="doc.id" :value="doc.id">
            {{ doc.name }} · {{ doc.branch_name }}
          </option>
        </select>
        <div class="who">
          <div class="avatar">{{ doctorInitial }}</div>
          <span>{{ doctorLabel }}</span>
        </div>
      </div>

      <div class="doc-body">
        <div class="vd-card day-strip panel-badge-wrap">
          <DemoBadge />
          <span>未来7天 <strong>{{ doctorSummary.appointmentsTotal }}</strong> 位预约</span>
          <span class="sep">·</span>
          <button @click="fetchAppointments" class="refresh-btn">刷新</button>
          <span v-if="loading" class="loading-text">加载中...</span>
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
              <div class="time-col">
                <div class="date-sm">{{ formatDate(apt.start) }}</div>
                <div class="time">{{ formatTime(apt.start) }}</div>
              </div>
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
                  <button
                    class="vd-btn ghost"
                    :disabled="current.status === 'cancelled'"
                    @click="openDoctorReschedule(current.ref)"
                  >改约</button>
                  <button
                    class="vd-btn ghost danger"
                    :disabled="current.status === 'cancelled'"
                    @click="cancelAppointment(current.ref)"
                  >取消预约</button>
                </div>
              </div>

              <div v-if="rescheduleRef" class="vd-card panel">
                <h2 class="vd-section-title">选择新时段 · {{ rescheduleRef }}</h2>
                <div v-if="rescheduleLoading" class="empty">加载空闲时段...</div>
                <template v-else>
                  <div v-for="day in freeDays" :key="day.date">
                    <div v-if="day.freeSlots.length > 0" class="rs-day">
                      <div class="rs-day-label">{{ weekdayLabel(day.weekday) }} {{ day.date.slice(5).replace('-', '/') }}</div>
                      <div class="rs-slots">
                        <button
                          v-for="s in day.freeSlots"
                          :key="s.start"
                          class="rs-chip"
                          @click="confirmReschedule(s.start)"
                        >
                          {{ s.time }}
                        </button>
                      </div>
                    </div>
                  </div>
                  <p v-if="!hasFreeSlots" class="brief">本周暂无空闲时段</p>
                </template>
                <button class="vd-btn ghost" @click="rescheduleRef = null">收起</button>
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

interface Doctor {
  id: string;
  name: string;
  branch_name: string;
  specialty: string;
}

interface FreeSlot {
  start: string;
  time: string;
}

interface FreeDay {
  date: string;
  weekday: string;
  freeSlots: FreeSlot[];
}

const nav = [
  { key: "today", label: "今日门诊", icon: "📅", hash: "/doctor" },
  { key: "history", label: "病历", icon: "📁", hash: "/doctor" },
  { key: "queue", label: "候诊队列", icon: "👥", hash: "/doctor" },
  { key: "settings", label: "排班", icon: "⚙", hash: "/doctor" },
];

const selectedId = ref<string | null>(null);
const appointments = ref<Appointment[]>([]);
const doctors = ref<Doctor[]>([]);
const doctorId = ref("dr_chan_tm");
const loading = ref(false);
const toastMessage = ref("");
const rescheduleRef = ref<string | null>(null);
const rescheduleLoading = ref(false);
const freeDays = ref<FreeDay[]>([]);

const BASE_URL = 'http://localhost:8000';

const doctorSummary = computed(() => ({
  appointmentsTotal: appointments.value.filter(a => a.status === 'booked').length,
  previsitDone: 0,
  riskFlags: 0,
  minutesSaved: 0,
}));

const current = computed(() =>
  appointments.value.find((a) => a.ref === selectedId.value)
);

const selectedDoctor = computed(() =>
  doctors.value.find((d) => d.id === doctorId.value)
);

const doctorInitial = computed(() => selectedDoctor.value?.name?.[0] ?? "医");

const doctorLabel = computed(() => {
  const doc = selectedDoctor.value;
  return doc ? `${doc.name} · ${specialtyLabel(doc.specialty)}` : "医生";
});

const hasFreeSlots = computed(() =>
  freeDays.value.some((d) => d.freeSlots.length > 0)
);

function specialtyLabel(specialty: string): string {
  const map: Record<string, string> = {
    "family medicine": "家庭医学",
    "paediatrics": "儿科",
    "health check and vaccination": "体检及疫苗",
  };
  return map[specialty] || specialty;
}

function weekdayLabel(weekday: string): string {
  const map: Record<string, string> = {
    mon: "周一", tue: "周二", wed: "周三", thu: "周四",
    fri: "周五", sat: "周六", sun: "周日",
  };
  return map[weekday] || weekday;
}

function showToast(msg: string) {
  toastMessage.value = msg;
  setTimeout(() => (toastMessage.value = ""), 3000);
}

function formatTime(isoString: string): string {
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return isoString;
    return date.toLocaleTimeString('zh-CN', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    });
  } catch (e) {
    return isoString;
  }
}

function formatDate(isoString: string): string {
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return '';
    return date.toLocaleDateString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
    });
  } catch (e) {
    return '';
  }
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
      `${BASE_URL}/api/staff/doctor/${doctorId.value}/appointments`
    );
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();
    appointments.value = data.appointments || [];

    console.log('[DoctorView] Loaded appointments:', appointments.value.length);

    if (appointments.value.length > 0 && !selectedId.value) {
      selectedId.value = appointments.value[0].ref;
    }
  } catch (e: any) {
    console.error('[DoctorView] Failed to fetch appointments:', e);
    toastMessage.value = `加载预约失败: ${e.message}`;
    setTimeout(() => toastMessage.value = "", 3000);
  } finally {
    loading.value = false;
  }
}

async function fetchDoctors() {
  try {
    const response = await fetch(`${BASE_URL}/api/staff/doctors`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();
    doctors.value = data.doctors || [];
  } catch (e: any) {
    console.error('[DoctorView] Failed to fetch doctors:', e);
    showToast(`加载医生列表失败: ${e.message}`);
  }
}

function onDoctorChange() {
  selectedId.value = null;
  rescheduleRef.value = null;
  fetchAppointments();
}

function markDoctorDone(ref: string) {
  // 演示按钮：appointments.status 契约仅有 booked/cancelled，无"已诊断"状态
  showToast(`已标记 ${ref} 为完成`);
}

async function cancelAppointment(ref: string) {
  try {
    const response = await fetch(`${BASE_URL}/api/staff/appointments/${ref}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: 'cancelled' }),
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    showToast(`已取消预约 ${ref}`);
    await fetchAppointments();
  } catch (e: any) {
    console.error('[DoctorView] Failed to cancel appointment:', e);
    showToast(`取消失败: ${e.message}`);
  }
}

async function openDoctorReschedule(ref: string) {
  rescheduleRef.value = ref;
  rescheduleLoading.value = true;
  freeDays.value = [];
  try {
    const response = await fetch(`${BASE_URL}/api/staff/doctors/${doctorId.value}/week`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();

    // 只提供将来的空闲时段（start 格式 YYYY-MM-DDTHH:MM，字典序即可比较）
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    const nowKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;

    freeDays.value = (data.days || []).map((d: any) => ({
      date: d.date,
      weekday: d.weekday,
      freeSlots: (d.slots || []).filter((s: any) => !s.booked && s.start > nowKey),
    }));
  } catch (e: any) {
    console.error('[DoctorView] Failed to fetch free slots:', e);
    showToast(`加载空闲时段失败: ${e.message}`);
  } finally {
    rescheduleLoading.value = false;
  }
}

async function confirmReschedule(newStart: string) {
  const ref = rescheduleRef.value;
  if (!ref) return;
  try {
    const response = await fetch(`${BASE_URL}/api/staff/appointments/${ref}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ start: newStart }),
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    showToast(`已改约 ${ref} → ${newStart.replace('T', ' ')}`);
    rescheduleRef.value = null;
    await fetchAppointments();
  } catch (e: any) {
    console.error('[DoctorView] Failed to reschedule:', e);
    showToast(`改约失败: ${e.message}`);
  }
}

onMounted(() => {
  fetchDoctors();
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
.refresh-btn {
  padding: 0.25rem 0.75rem;
  font-size: 0.75rem;
  background: #0f766e;
  color: #fff;
  border: none;
  border-radius: 0.5rem;
  cursor: pointer;
  transition: all 0.2s;
}
.refresh-btn:hover {
  background: #0d5f5a;
}
.doctor-select {
  padding: 0.35rem 0.6rem;
  font-size: 0.8rem;
  border: 1px solid #dce8e5;
  border-radius: 0.5rem;
  background: #fff;
  color: var(--text);
  cursor: pointer;
}
.vd-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.vd-btn.danger {
  color: #c53030;
  border-color: #e8b4b4;
}
.vd-btn.danger:hover:not(:disabled) {
  background: #fdf1f1;
}
.rs-day {
  margin-bottom: 10px;
}
.rs-day-label {
  font-size: 12px;
  color: var(--text-3);
  margin-bottom: 6px;
}
.rs-slots {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.rs-chip {
  padding: 4px 10px;
  font-size: 12px;
  border: 1px solid var(--brand);
  color: var(--brand);
  background: #fff;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
}
.rs-chip:hover {
  background: var(--brand);
  color: #fff;
}
.loading-text {
  color: #78908b;
  font-size: 0.875rem;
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
.time-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 60px;
}
.date-sm {
  font-size: 0.7rem;
  color: var(--text-3);
  margin-bottom: 2px;
}
.time {
  font-weight: 600;
  color: var(--brand);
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