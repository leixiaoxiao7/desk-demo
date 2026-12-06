<template>
  <div class="patient-search-panel">
    <div class="panel-header">
      <h2>患者查询</h2>
    </div>

    <div class="search-box">
      <input
        v-model="phoneInput"
        type="text"
        placeholder="输入电话号码（如：13800138000）"
        @keyup.enter="searchPatient"
        class="search-input"
      />
      <button @click="searchPatient" class="search-btn">查询</button>
    </div>

    <div v-if="searching" class="loading">查询中...</div>
    <div v-else-if="searchError" class="error">{{ searchError }}</div>
    <div v-else-if="!patientData && searched" class="empty">未找到患者</div>

    <div v-if="patientData" class="patient-result">
      <!-- Patient Info -->
      <div class="section patient-info">
        <h3>患者信息</h3>
        <div class="info-grid">
          <div class="info-item">
            <span class="label">姓名</span>
            <span class="value">{{ displayName }}</span>
          </div>
          <div class="info-item">
            <span class="label">电话</span>
            <span class="value">****{{ patientData.patient.phone_last4 }}</span>
          </div>
          <div class="info-item">
            <span class="label">语言偏好</span>
            <span class="value">{{ patientData.patient.lang_pref || '未设置' }}</span>
          </div>
          <div class="info-item">
            <span class="label">注册时间</span>
            <span class="value">{{ formatDate(patientData.patient.created_at) }}</span>
          </div>
        </div>
      </div>

      <!-- Family Members -->
      <div v-if="patientData.family.length > 0" class="section">
        <h3>家属成员</h3>
        <div class="family-list">
          <div v-for="member in patientData.family" :key="member.member_id" class="family-item">
            <span class="relation-badge">{{ formatRelation(member.relation) }}</span>
            <span class="name">{{ member.name_zh || member.name_en || '未命名' }}</span>
          </div>
        </div>
      </div>

      <!-- Appointments History -->
      <div class="section">
        <h3>预约历史 (最近20条)</h3>
        <div v-if="patientData.appointments.length === 0" class="empty-list">暂无预约记录</div>
        <div v-else class="appointments-history">
          <div
            v-for="apt in patientData.appointments"
            :key="apt.ref"
            class="history-item"
            :class="apt.status"
          >
            <div class="apt-time">{{ formatDateTime(apt.start) }}</div>
            <div class="apt-details">
              <div class="apt-main">{{ apt.doctor_name }} · {{ apt.service_name }}</div>
              <div class="apt-meta">{{ apt.ref }}</div>
            </div>
            <span class="apt-status" :class="apt.status">
              {{ apt.status === 'booked' ? '已预约' : '已取消' }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue';

interface PatientSearchResult {
  patient: {
    patient_id: string;
    phone_last4: string;
    name_zh: string | null;
    name_en: string | null;
    preferred_call: string | null;
    lang_pref: string | null;
    created_at: string;
  };
  family: Array<{
    member_id: string;
    relation: string;
    name_zh: string | null;
    name_en: string | null;
  }>;
  appointments: Array<{
    ref: string;
    start: string;
    doctor_name: string;
    service_name: string;
    status: 'booked' | 'cancelled';
  }>;
}

const phoneInput = ref('');
const searching = ref(false);
const searched = ref(false);
const searchError = ref<string | null>(null);
const patientData = ref<PatientSearchResult | null>(null);

const displayName = computed(() => {
  if (!patientData.value) return '';
  const p = patientData.value.patient;
  return p.preferred_call || p.name_zh || p.name_en || '未命名';
});

function formatRelation(relation: string): string {
  const map: Record<string, string> = {
    mother: '母亲',
    father: '父亲',
    son: '儿子',
    daughter: '女儿',
    spouse: '配偶',
    sibling: '兄弟姐妹',
    other: '其他',
  };
  return map[relation] || relation;
}

function formatDate(isoString: string): string {
  return new Date(isoString).toLocaleDateString('zh-CN');
}

function formatDateTime(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

async function searchPatient() {
  const phone = phoneInput.value.trim();
  if (!phone) {
    searchError.value = '请输入电话号码';
    return;
  }

  searching.value = true;
  searched.value = true;
  searchError.value = null;
  patientData.value = null;

  try {
    const response = await fetch(
      `http://localhost:8000/api/staff/patients/search?phone=${encodeURIComponent(phone)}`
    );

    if (response.status === 404) {
      searchError.value = '未找到该患者';
      return;
    }

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    patientData.value = await response.json();
  } catch (e) {
    searchError.value = `查询失败: ${e}`;
    console.error('[PatientSearchPanel] Failed to search:', e);
  } finally {
    searching.value = false;
  }
}
</script>

<style scoped>
.patient-search-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.panel-header {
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

.search-box {
  display: flex;
  gap: 0.75rem;
  padding: 1rem 1.25rem;
  background: #f3f7f6;
  border-bottom: 1px solid #dce8e5;
}

.search-input {
  flex: 1;
  padding: 0.625rem 1rem;
  font-size: 0.875rem;
  border: 1px solid #cbd5e1;
  border-radius: 0.5rem;
  outline: none;
  transition: all 0.2s;
}

.search-input:focus {
  border-color: #0f766e;
  box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.1);
}

.search-btn {
  padding: 0.625rem 1.5rem;
  font-size: 0.875rem;
  font-weight: 600;
  background: #0f766e;
  color: #fff;
  border: none;
  border-radius: 0.5rem;
  cursor: pointer;
  transition: all 0.2s;
}

.search-btn:hover {
  background: #0d5f5a;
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

.patient-result {
  flex: 1;
  overflow-y: auto;
  padding: 1rem 1.25rem;
}

.section {
  margin-bottom: 1.5rem;
  padding: 1rem;
  background: #fff;
  border: 1px solid #dce8e5;
  border-radius: 0.75rem;
}

.section h3 {
  font-size: 1rem;
  font-weight: 600;
  color: #102a26;
  margin: 0 0 1rem 0;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 0.75rem;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.info-item .label {
  font-size: 0.75rem;
  color: #78908b;
}

.info-item .value {
  font-size: 0.875rem;
  font-weight: 500;
  color: #102a26;
}

.family-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.family-item {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.5rem;
  background: #f3f7f6;
  border-radius: 0.5rem;
}

.relation-badge {
  padding: 0.25rem 0.625rem;
  font-size: 0.75rem;
  font-weight: 600;
  background: #ccfbf1;
  color: #0f766e;
  border-radius: 0.375rem;
}

.family-item .name {
  font-size: 0.875rem;
  color: #102a26;
}

.empty-list {
  padding: 1rem;
  text-align: center;
  color: #78908b;
  font-size: 0.875rem;
}

.appointments-history {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.history-item {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem;
  background: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 0.5rem;
}

.history-item.cancelled {
  opacity: 0.6;
}

.apt-time {
  font-size: 0.75rem;
  font-weight: 600;
  color: #0f766e;
  min-width: 140px;
}

.apt-details {
  flex: 1;
}

.apt-main {
  font-size: 0.875rem;
  font-weight: 500;
  color: #102a26;
  margin-bottom: 0.125rem;
}

.apt-meta {
  font-size: 0.75rem;
  color: #78908b;
}

.apt-status {
  padding: 0.25rem 0.625rem;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 0.375rem;
}

.apt-status.booked {
  background: #d1fae5;
  color: #065f46;
}

.apt-status.cancelled {
  background: #fee2e2;
  color: #991b1b;
}
</style>
