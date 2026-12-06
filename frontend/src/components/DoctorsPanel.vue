<template>
  <div class="doctors-panel">
    <!-- Left: doctor list -->
    <div class="doctors-list">
      <div class="panel-header">
        <h2>医生信息</h2>
        <button class="refresh-btn" @click="fetchDoctors">刷新</button>
      </div>

      <div v-if="loadingDoctors" class="loading">加载中...</div>
      <div v-else-if="error" class="error">{{ error }}</div>

      <div v-else class="doctor-cards">
        <div
          v-for="doc in doctors"
          :key="doc.id"
          class="doctor-card"
          :class="{ active: doc.id === selectedDoctorId }"
          @click="selectDoctor(doc.id)"
        >
          <div class="doctor-name">{{ doc.name }}</div>
          <div class="doctor-meta">{{ doc.branch_name }} · {{ formatSpecialty(doc.specialty) }}</div>
          <div class="pills">
            <span v-for="lang in doc.languages" :key="lang" class="pill lang">
              {{ formatLang(lang) }}
            </span>
            <span v-for="svc in doc.service_names" :key="svc" class="pill svc">
              {{ svc }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- Right: week schedule -->
    <div class="schedule-view">
      <div class="panel-header">
        <h2>{{ selectedDoctor ? selectedDoctor.name + ' · 本周排班' : '本周排班' }}</h2>
        <div class="legend">
          <span class="legend-item"><span class="chip demo-free"></span>空闲</span>
          <span class="legend-item"><span class="chip demo-booked"></span>已约</span>
        </div>
      </div>

      <div v-if="!selectedDoctorId" class="empty">请选择医生</div>
      <div v-else-if="loadingWeek" class="loading">加载中...</div>

      <div v-else-if="weekData" class="week-grid">
        <div
          v-for="day in weekData.days"
          :key="day.date"
          class="day-row"
          :class="{ off: day.slots.length === 0 }"
        >
          <div class="day-head">
            <div class="weekday">{{ formatWeekday(day.weekday) }}</div>
            <div class="date">{{ formatDate(day.date) }}</div>
          </div>
          <div v-if="day.closed" class="day-off">休息（休诊日）</div>
          <div v-else-if="day.slots.length === 0" class="day-off">休息</div>
          <div v-else class="slots">
            <span
              v-for="slot in day.slots"
              :key="slot.start"
              class="chip"
              :class="slot.booked ? 'booked' : 'free'"
              :title="slot.patient_name ?? '空闲'"
            >
              {{ slot.time }}<template v-if="slot.booked"> {{ slot.patient_name }}</template>
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';

interface Doctor {
  id: string;
  name: string;
  name_yue: string;
  name_en: string;
  branch_id: string;
  branch_name: string;
  specialty: string;
  languages: string[];
  service_ids: string[];
  service_names: string[];
  schedule: Record<string, string[]>;
}

interface Slot {
  start: string;
  time: string;
  booked: boolean;
  patient_name: string | null;
}

interface WeekDay {
  date: string;
  weekday: string;
  closed: boolean;
  parts: string[];
  slots: Slot[];
}

interface WeekData {
  doctor_id: string;
  week_start: string;
  days: WeekDay[];
}

const BASE_URL = 'http://localhost:8000';

const doctors = ref<Doctor[]>([]);
const selectedDoctorId = ref<string | null>(null);
const weekData = ref<WeekData | null>(null);
const loadingDoctors = ref(false);
const loadingWeek = ref(false);
const error = ref<string | null>(null);

const selectedDoctor = computed(() =>
  doctors.value.find((d) => d.id === selectedDoctorId.value) || null
);

function formatSpecialty(specialty: string): string {
  const map: Record<string, string> = {
    'family medicine': '家庭医学',
    'paediatrics': '儿科',
    'health check and vaccination': '体检及疫苗',
  };
  return map[specialty] || specialty;
}

function formatLang(lang: string): string {
  const map: Record<string, string> = { yue: '粤语', en: '英语', zh: '普通话' };
  return map[lang] || lang;
}

function formatWeekday(weekday: string): string {
  const map: Record<string, string> = {
    mon: '周一', tue: '周二', wed: '周三', thu: '周四',
    fri: '周五', sat: '周六', sun: '周日',
  };
  return map[weekday] || weekday;
}

function formatDate(isoDate: string): string {
  try {
    const date = new Date(isoDate + 'T00:00:00');
    if (isNaN(date.getTime())) return isoDate;
    return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
  } catch (e) {
    return isoDate;
  }
}

async function fetchDoctors() {
  loadingDoctors.value = true;
  error.value = null;
  try {
    const response = await fetch(`${BASE_URL}/api/staff/doctors`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    const data = await response.json();
    doctors.value = data.doctors || [];
    if (doctors.value.length > 0 && !selectedDoctorId.value) {
      selectDoctor(doctors.value[0].id);
    }
  } catch (e: any) {
    error.value = `加载失败: ${e.message}`;
    console.error('[DoctorsPanel] Failed to fetch doctors:', e);
  } finally {
    loadingDoctors.value = false;
  }
}

async function selectDoctor(doctorId: string) {
  selectedDoctorId.value = doctorId;
  loadingWeek.value = true;
  weekData.value = null;
  try {
    const response = await fetch(`${BASE_URL}/api/staff/doctors/${doctorId}/week`);
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    weekData.value = await response.json();
  } catch (e: any) {
    error.value = `加载排班失败: ${e.message}`;
    console.error('[DoctorsPanel] Failed to fetch week:', e);
  } finally {
    loadingWeek.value = false;
  }
}

onMounted(() => {
  fetchDoctors();
});
</script>

<style scoped>
.doctors-panel {
  display: grid;
  grid-template-columns: 300px 1fr;
  height: 100%;
  overflow: hidden;
}

.panel-header {
  padding: 1rem 1.25rem;
  border-bottom: 1px solid #dce8e5;
  background: #fff;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.panel-header h2 {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
  color: #173d37;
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

.doctors-list {
  display: flex;
  flex-direction: column;
  border-right: 1px solid #dce8e5;
  overflow: hidden;
  background: #f6faf9;
}

.doctor-cards {
  flex: 1;
  overflow-y: auto;
  padding: 0.75rem;
}

.doctor-card {
  background: #fff;
  border: 1px solid #dce8e5;
  border-radius: 0.75rem;
  padding: 0.75rem 1rem;
  margin-bottom: 0.75rem;
  cursor: pointer;
  transition: all 0.15s;
}

.doctor-card:hover {
  border-color: #0f766e;
}

.doctor-card.active {
  border-color: #0f766e;
  background: #ecf7f4;
}

.doctor-name {
  font-weight: 600;
  color: #173d37;
  margin-bottom: 0.2rem;
}

.doctor-meta {
  font-size: 0.78rem;
  color: #78908b;
  margin-bottom: 0.45rem;
}

.pills {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
}

.pill {
  font-size: 0.68rem;
  padding: 0.1rem 0.45rem;
  border-radius: 999px;
}

.pill.lang {
  background: #e0eee9;
  color: #0f766e;
}

.pill.svc {
  background: #eef2f6;
  color: #55606a;
}

.schedule-view {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fff;
}

.legend {
  display: flex;
  gap: 0.75rem;
  font-size: 0.75rem;
  color: #78908b;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 0.3rem;
}

.week-grid {
  flex: 1;
  overflow-y: auto;
  padding: 0.75rem 1.25rem;
}

.day-row {
  display: flex;
  gap: 1rem;
  padding: 0.65rem 0;
  border-bottom: 1px solid #eef4f2;
}

.day-row.off {
  opacity: 0.55;
}

.day-head {
  min-width: 64px;
  text-align: center;
}

.weekday {
  font-weight: 600;
  font-size: 0.85rem;
  color: #173d37;
}

.date {
  font-size: 0.72rem;
  color: #78908b;
}

.day-off {
  font-size: 0.8rem;
  color: #78908b;
  align-self: center;
}

.slots {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  flex: 1;
  align-content: flex-start;
}

.chip {
  font-size: 0.72rem;
  padding: 0.2rem 0.55rem;
  border-radius: 0.45rem;
  white-space: nowrap;
}

.chip.free {
  border: 1px dashed #9fc4bd;
  color: #4a6b65;
  background: #f6faf9;
}

.chip.booked {
  border: 1px solid #0f766e;
  background: #0f766e;
  color: #fff;
  font-weight: 500;
}

.chip.demo-free {
  border: 1px dashed #9fc4bd;
  background: #f6faf9;
  padding: 0.1rem 0.6rem;
}

.chip.demo-booked {
  border: 1px solid #0f766e;
  background: #0f766e;
  padding: 0.1rem 0.6rem;
}

.loading,
.error,
.empty {
  padding: 2rem;
  text-align: center;
  color: #78908b;
  font-size: 0.875rem;
}

.error {
  color: #c53030;
}

@media (max-width: 1100px) {
  .doctors-panel {
    grid-template-columns: 1fr;
    overflow: auto;
  }
}
</style>
