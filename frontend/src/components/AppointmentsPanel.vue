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
        <div class="time">{{ formatTime(apt.start) }}</div>
        <div class="details">
          <div class="patient-name">{{ apt.patient_name }}</div>
          <div class="meta">
            {{ apt.doctor_name }} · {{ apt.service_name }}
          </div>
          <div class="meta-secondary">
            电话: ****{{ apt.phone_last4 }} · {{ apt.ref }}
          </div>
        </div>
        <span class="status-badge" :class="apt.status">
          {{ apt.status === 'booked' ? '已预约' : '已取消' }}
        </span>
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

const filteredAppointments = computed(() => {
  if (statusFilter.value === null) {
    return appointments.value;
  }
  return appointments.value.filter(apt => apt.status === statusFilter.value);
});

function formatTime(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

async function fetchAppointments() {
  loading.value = true;
  error.value = null;

  try {
    const response = await fetch('http://localhost:8000/api/staff/appointments/today');
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    appointments.value = data.appointments;
  } catch (e) {
    error.value = `加载失败: ${e}`;
    console.error('[AppointmentsPanel] Failed to fetch:', e);
  } finally {
    loading.value = false;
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
  font-size: 1rem;
  font-weight: 700;
  color: #0f766e;
  min-width: 60px;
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
</style>
