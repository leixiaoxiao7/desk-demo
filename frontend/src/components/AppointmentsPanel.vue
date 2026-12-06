<template>
  <div class="appointments-panel">
    <div class="panel-header">
      <h2>今日预约</h2>
      <div class="filters">
        <button
          :class="['filter-btn', { active: statusFilter === null }]"
          @click="statusFilter = null"
        >
          全部
        </button>
        <button
          :class="['filter-btn', { active: statusFilter === 'booked' }]"
          @click="statusFilter = 'booked'"
        >
          已预约
        </button>
        <button
          :class="['filter-btn', { active: statusFilter === 'cancelled' }]"
          @click="statusFilter = 'cancelled'"
        >
          已取消
        </button>
      </div>
      <button class="refresh-btn" @click="fetchAppointments">刷新</button>
    </div>

    <div v-if="loading" class="loading">加载中...</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else-if="filteredAppointments.length === 0" class="empty">暂无预约</div>

    <div v-else class="appointments-list">
      <div
        v-for="apt in filteredAppointments"
        :key="apt.ref"
        class="appointment-item"
        :class="apt.status"
      >
        <div class="time">
          <div class="date">{{ formatDate(apt.start) }}</div>
          <div class="hour">{{ formatTime(apt.start) }}</div>
        </div>
        <div class="details">
          <div class="patient-name">{{ apt.patient_name }}</div>
          <div class="meta">
            {{ apt.doctor_name }} · {{ apt.service_name }}
          </div>
          <div class="meta-secondary">
            电话: ****{{ apt.phone_last4 }} · {{ apt.ref }}
          </div>
          <div v-if="rescheduleRef === apt.ref" class="reschedule-box">
            <div v-if="rescheduleLoading" class="rs-hint">加载空闲时段...</div>
            <template v-else>
              <div v-for="day in freeDays" :key="day.date" class="rs-day">
                <span class="rs-date">{{ day.date.slice(5).replace('-', '/') }}</span>
                <button
                  v-for="s in day.freeSlots"
                  :key="s.start"
                  class="rs-chip"
                  @click="confirmReschedule(apt.ref, s.start)"
                >
                  {{ s.time }}
                </button>
              </div>
              <div v-if="freeDays.length === 0" class="rs-hint">本周该医生暂无空闲时段</div>
            </template>
          </div>
        </div>
        <span class="status-badge" :class="apt.status">
          {{ apt.status === 'booked' ? '已预约' : '已取消' }}
        </span>
        <div v-if="apt.status === 'booked'" class="row-actions">
          <button class="act-btn" @click="toggleReschedule(apt)">
            {{ rescheduleRef === apt.ref ? '收起' : '改约' }}
          </button>
          <button class="act-btn danger" @click="cancelAppointment(apt.ref)">取消</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';

interface Appointment {
  ref: string;
  doctor_id: string;
  doctor_name: string;
  branch_id: string;
  service_id: string;
  service_name: string;
  start: string;
  patient_name: string;
  phone_last4: string;
  patient_id: string | null;
  relation: string | null;
  status: 'booked' | 'cancelled';
  created_by: string;
  created_at: string;
}

const appointments = ref<Appointment[]>([]);
const loading = ref(false);
const error = ref<string | null>(null);
const statusFilter = ref<'booked' | 'cancelled' | null>(null);

const BASE_URL = 'http://localhost:8000';

const filteredAppointments = computed(() => {
  if (statusFilter.value === null) {
    return appointments.value;
  }
  return appointments.value.filter(apt => apt.status === statusFilter.value);
});

function formatDate(isoString: string): string {
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return '';
    return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
  } catch (e) {
    return '';
  }
}

function formatTime(isoString: string): string {
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return isoString;
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false });
  } catch (e) {
    return isoString;
  }
}

async function fetchAppointments() {
  loading.value = true;
  error.value = null;

  try {
    const response = await fetch(`${BASE_URL}/api/staff/appointments/today`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();
    appointments.value = data.appointments || [];
    console.log('[AppointmentsPanel] Loaded appointments:', appointments.value.length);
  } catch (e: any) {
    error.value = `加载失败: ${e.message}`;
    console.error('[AppointmentsPanel] Failed to fetch:', e);
  } finally {
    loading.value = false;
  }
}

interface FreeDay {
  date: string;
  freeSlots: { start: string; time: string }[];
}

const rescheduleRef = ref<string | null>(null);
const rescheduleLoading = ref(false);
const freeDays = ref<FreeDay[]>([]);

async function patchAppointment(ref: string, body: Record<string, string>) {
  const response = await fetch(`${BASE_URL}/api/staff/appointments/${ref}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`);
  }
}

async function cancelAppointment(ref: string) {
  if (!window.confirm(`确定取消预约 ${ref}？`)) return;
  try {
    await patchAppointment(ref, { status: 'cancelled' });
    rescheduleRef.value = null;
    await fetchAppointments();
  } catch (e: any) {
    error.value = `取消失败: ${e.message}`;
  }
}

async function toggleReschedule(apt: Appointment) {
  if (rescheduleRef.value === apt.ref) {
    rescheduleRef.value = null;
    return;
  }
  rescheduleRef.value = apt.ref;
  rescheduleLoading.value = true;
  freeDays.value = [];
  try {
    const response = await fetch(`${BASE_URL}/api/staff/doctors/${apt.doctor_id}/week`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    const nowKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
    freeDays.value = (data.days || [])
      .map((d: any) => ({
        date: d.date,
        freeSlots: (d.slots || []).filter((s: any) => !s.booked && s.start > nowKey),
      }))
      .filter((d: FreeDay) => d.freeSlots.length > 0);
  } catch (e: any) {
    error.value = `加载空闲时段失败: ${e.message}`;
  } finally {
    rescheduleLoading.value = false;
  }
}

async function confirmReschedule(ref: string, newStart: string) {
  try {
    await patchAppointment(ref, { start: newStart });
    rescheduleRef.value = null;
    await fetchAppointments();
  } catch (e: any) {
    error.value = `改约失败: ${e.message}`;
  }
}

onMounted(() => {
  fetchAppointments();
});
</script>

<style scoped>
.appointments-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.panel-header {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 1rem 1.25rem;
  border-bottom: 1px solid #dce8e5;
  background: #fff;
}

.panel-header h2 {
  font-size: 1.125rem;
  font-weight: 700;
  color: #102a26;
  margin: 0;
}

.filters {
  display: flex;
  gap: 0.5rem;
  margin-left: auto;
}

.filter-btn {
  padding: 0.375rem 0.75rem;
  font-size: 0.875rem;
  border: 1px solid #dbe8e5;
  border-radius: 0.5rem;
  background: #fff;
  color: #546e68;
  cursor: pointer;
  transition: all 0.2s;
}

.filter-btn:hover {
  background: #f3f7f6;
}

.filter-btn.active {
  background: #0f766e;
  color: #fff;
  border-color: #0f766e;
}

.refresh-btn {
  padding: 0.375rem 0.875rem;
  font-size: 0.875rem;
  border: 1px solid #0f766e;
  border-radius: 0.5rem;
  background: #fff;
  color: #0f766e;
  cursor: pointer;
  transition: all 0.2s;
}

.refresh-btn:hover {
  background: #f0fdfa;
}

.loading,
.error,
.empty {
  padding: 2rem;
  text-align: center;
  color: #78908b;
}

.error {
  color: #dc2626;
}

.appointments-list {
  flex: 1;
  overflow-y: auto;
  padding: 1rem;
}

.appointment-item {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 1rem;
  margin-bottom: 0.75rem;
  background: #fff;
  border: 1px solid #dce8e5;
  border-radius: 0.75rem;
  transition: all 0.2s;
}

.appointment-item:hover {
  box-shadow: 0 2px 8px rgba(15, 118, 110, 0.1);
  border-color: #99f6e4;
}

.appointment-item.cancelled {
  opacity: 0.6;
}

.time {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 70px;
}

.time .date {
  font-size: 0.75rem;
  color: #78908b;
  margin-bottom: 0.125rem;
}

.time .hour {
  font-size: 1rem;
  font-weight: 700;
  color: #0f766e;
}

.details {
  flex: 1;
}

.patient-name {
  font-size: 1rem;
  font-weight: 600;
  color: #102a26;
  margin-bottom: 0.25rem;
}

.meta {
  font-size: 0.875rem;
  color: #546e68;
  margin-bottom: 0.125rem;
}

.meta-secondary {
  font-size: 0.75rem;
  color: #78908b;
}

.status-badge {
  padding: 0.375rem 0.75rem;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 0.5rem;
}

.status-badge.booked {
  background: #d1fae5;
  color: #065f46;
}

.status-badge.cancelled {
  background: #fee2e2;
  color: #991b1b;
}

.row-actions {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.act-btn {
  padding: 0.3rem 0.75rem;
  font-size: 0.75rem;
  border: 1px solid #0f766e;
  border-radius: 0.5rem;
  background: #fff;
  color: #0f766e;
  cursor: pointer;
}

.act-btn:hover {
  background: #f0fdfa;
}

.act-btn.danger {
  border-color: #e8b4b4;
  color: #c53030;
}

.act-btn.danger:hover {
  background: #fdf1f1;
}

.reschedule-box {
  margin-top: 0.625rem;
  padding: 0.625rem;
  background: #f6faf9;
  border: 1px dashed #9fc4bd;
  border-radius: 0.5rem;
}

.rs-day {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-bottom: 0.4rem;
}

.rs-date {
  font-size: 0.72rem;
  color: #78908b;
  min-width: 2.75rem;
}

.rs-chip {
  padding: 0.2rem 0.55rem;
  font-size: 0.72rem;
  border: 1px solid #0f766e;
  border-radius: 0.4rem;
  background: #fff;
  color: #0f766e;
  cursor: pointer;
}

.rs-chip:hover {
  background: #0f766e;
  color: #fff;
}

.rs-hint {
  font-size: 0.75rem;
  color: #78908b;
}
</style>
