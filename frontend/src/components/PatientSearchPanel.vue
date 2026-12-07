<template>
  <div class="patient-list-panel">
  <!-- 顶栏：按电话 / 姓名筛选列表 -->
    <p class="scope-hint">档案与家属关系来自 SQLite；列表展示所有登记患者。</p>
    <div class="search-box">
      <span class="search-icon" aria-hidden="true">Tel</span>
      <input
        v-model="query"
        type="text"
        placeholder="按电话、姓名或档案号搜索…"
        class="search-input"
        @keyup.enter="runSearch"
      />
      <button type="button" class="search-btn" @click="runSearch">查询</button>
      <button
        v-if="query"
        type="button"
        class="clear-btn"
        title="清除筛选"
        @click="clearSearch"
      >
        清除
      </button>
    </div>

    <div class="split">
      <!-- 左侧：患者列表 -->
      <aside class="list-pane">
        <p class="list-caption">
          {{ listLoading ? '加载中…' : `共 ${patients.length} 位患者` }}
        </p>
        <div v-if="listError" class="inline-error">{{ listError }}</div>
        <ul
          v-else-if="patients.length"
          class="patient-list"
          role="list"
        >
          <li
            v-for="p in patients"
            :key="p.patient_id"
            role="listitem"
          >
            <button
              type="button"
              class="patient-row"
              :class="{ active: selectedId === p.patient_id }"
              @click="selectPatient(p.patient_id)"
            >
              <span class="avatar">{{ initials(p) }}</span>
              <span class="row-main">
                <span class="row-name">{{ displayListName(p) }}</span>
                <span v-if="p.preferred_call" class="row-call">称呼：{{ p.preferred_call }}</span>
                <span class="row-sub">
                  电话 {{ p.phone || '—' }} · 档案号 {{ p.patient_id }}
                </span>
                <span v-if="p.household_summary" class="row-household">
                  与 {{ p.household_summary }}
                </span>
              </span>
              <span class="row-badges">
                <span v-if="p.family_count" class="mini-pill">家属 {{ p.family_count }}</span>
                <span v-if="p.upcoming_count" class="mini-pill accent">预约 {{ p.upcoming_count }}</span>
              </span>
            </button>
            <ul v-if="p.proxy_contacts?.length" class="proxy-list">
              <li v-for="c in p.proxy_contacts" :key="c.source + ':' + c.name">
                <button
                  type="button"
                  class="proxy-row"
                  :title="`查看账户 ${p.patient_id} 档案`"
                  @click="selectPatient(p.patient_id)"
                >
                  <span class="proxy-branch" aria-hidden="true">↳</span>
                  <span class="proxy-name">{{ c.name }}</span>
                  <span class="proxy-tag">
                    {{ c.source === 'family' ? '家属' : '代约' }}<template v-if="c.relation_label"> · {{ c.relation_label }}</template>
                  </span>
                </button>
              </li>
            </ul>
          </li>
        </ul>
        <p v-else class="list-empty">暂无患者档案</p>
      </aside>

      <!-- 右侧：详情 + 关系 -->
      <section class="detail-pane">
        <div v-if="detailLoading" class="detail-placeholder">加载档案…</div>
        <h3 v-else-if="detailError" class="inline-error detail-msg">{{ detailError }}</h3>
        <p v-else-if="!detail" class="detail-placeholder">请选择左侧患者查看档案与关系</p>

        <template v-else>
          <header class="profile-head">
            <span class="avatar lg">{{ initialsFromDetail }}</span>
            <div class="profile-titles">
              <h2>
                {{ detail.patient.name_zh || detail.patient.name_en || '未命名' }}
                <span v-if="detail.patient.name_en && detail.patient.name_zh" class="name-en">
                  {{ detail.patient.name_en }}
                </span>
              </h2>
              <p class="profile-id">
                <span v-if="detail.patient.preferred_call">称呼 {{ detail.patient.preferred_call }} · </span>
                档案号 {{ detail.patient.patient_id }}
                <span v-if="detail.patient.lang_pref" class="lang-tag">
                  {{ formatLang(detail.patient.lang_pref) }}
                </span>
              </p>
            </div>
          </header>

          <div v-if="detail.household" class="household-banner">
            家庭关系：登记账户
            <strong>{{ detail.household.account_name }}</strong>
            （{{ detail.household.account_patient_id }}），本人为
            <strong>{{ detail.household.relation_label }}</strong>
          </div>

          <div class="section">
            <h3>基本信息</h3>
            <div class="info-grid">
              <div class="info-item">
                <span class="label">姓名</span>
                <span class="value">{{ detail.patient.name_zh || '—' }}</span>
              </div>
              <div class="info-item">
                <span class="label">英文名</span>
                <span class="value">{{ detail.patient.name_en || '—' }}</span>
              </div>
              <div class="info-item">
                <span class="label">常用称呼</span>
                <span class="value">{{ detail.patient.preferred_call || '—' }}</span>
              </div>
              <div class="info-item">
                <span class="label">联系电话</span>
                <span class="value phone">{{ detail.patient.phone || '—' }}</span>
              </div>
              <div class="info-item">
                <span class="label">语言偏好</span>
                <span class="value">{{ detail.patient.lang_pref ? formatLang(detail.patient.lang_pref) : '—' }}</span>
              </div>
              <div class="info-item">
                <span class="label">登记时间</span>
                <span class="value">{{ formatDate(detail.patient.created_at) }}</span>
              </div>
            </div>
          </div>

          <div class="section">
            <h3>就诊偏好与备注</h3>
            <ul v-if="detail.preferences?.length" class="pref-list">
              <li v-for="(text, i) in detail.preferences" :key="i">{{ text }}</li>
            </ul>
            <p v-else class="list-empty">暂无偏好记录</p>
          </div>

          <div class="section relations">
            <h3>患者关系</h3>
            <p class="rel-hint">以登记电话为账户中心，连接档案中的家属与代约记录。</p>

            <div class="relation-graph">
              <div class="node center">
                <span class="node-tag">本人</span>
                <span class="node-name">{{ detail.relationships.center.name }}</span>
                <span class="node-id">{{ detail.relationships.center.patient_id }}</span>
              </div>

              <template v-if="detail.relationships.links.length">
                <div class="spokes">
                  <div
                    v-for="link in detail.relationships.links"
                    :key="link.link_id"
                    class="spoke"
                  >
                    <span class="connector" />
                    <div class="node related" :class="link.kind">
                      <span class="node-tag">{{ formatRelation(link.relation) }}</span>
                      <span class="node-name">{{ link.name }}</span>
                      <span class="node-meta">
                        <template v-if="link.kind === 'household_account'">登记账户</template>
                        <template v-else-if="link.kind === 'family_profile'">
                          档案家属
                          <button
                            v-if="link.linked_patient_id"
                            type="button"
                            class="link-btn"
                            @click.stop="selectPatient(link.linked_patient_id)"
                          >
                            打开档案 {{ link.linked_patient_id }}
                          </button>
                        </template>
                        <template v-else>代约 · {{ link.appointment_ref }}</template>
                      </span>
                    </div>
                  </div>
                </div>
              </template>
              <p v-else class="rel-empty">暂无关联家属 · 仅本人预约</p>
            </div>

            <ul v-if="detail.family.length" class="family-table">
              <li v-for="fm in detail.family" :key="fm.member_id">
                <span class="relation-badge">{{ formatRelation(fm.relation) }}</span>
                <span>{{ fm.name_zh || fm.name_en || '未命名' }}</span>
                <span class="fm-id">{{ fm.member_id }}</span>
              </li>
            </ul>
          </div>

          <div class="section">
            <h3>预约记录</h3>
            <div v-if="!detail.appointments.length" class="list-empty">暂无预约</div>
            <ul v-else class="apt-list">
              <li
                v-for="apt in detail.appointments"
                :key="apt.ref"
                :class="['apt-row', apt.status]"
              >
                <span class="apt-time">{{ formatDateTime(apt.start) }}</span>
                <span class="apt-main">
                  {{ apt.patient_name }}
                  <template v-if="apt.relation && apt.relation !== 'self'">
                    （{{ formatRelation(apt.relation) }}）
                  </template>
                  · {{ apt.doctor_name }} · {{ apt.service_name }}
                </span>
                <span class="apt-status" :class="apt.status">
                  {{ apt.status === 'booked' ? '已预约' : '已取消' }}
                </span>
              </li>
            </ul>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';

const BASE_URL = 'http://localhost:8000';

interface PatientListItem {
  patient_id: string;
  phone: string;
  phone_last4: string;
  name_zh: string | null;
  name_en: string | null;
  preferred_call: string | null;
  lang_pref: string | null;
  family_count: number;
  upcoming_count: number;
  created_at: string;
  household_summary?: string;
  proxy_contacts?: Array<{
    name: string;
    relation_label: string | null;
    source: "family" | "appointment";
  }>;
}

interface PatientDetail {
  patient: Record<string, unknown> & {
    patient_id: string;
    phone: string;
    phone_last4: string;
    name_zh: string | null;
    name_en: string | null;
    preferred_call: string | null;
    lang_pref: string | null;
    consent_memory?: number;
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
    patient_name: string;
    relation: string | null;
    doctor_name: string;
    service_name: string;
    status: string;
  }>;
  household?: {
    account_patient_id: string;
    account_name: string;
    relation_to_account: string;
    relation_label: string;
    summary: string;
  };
  preferences?: string[];
  relationships: {
    center: { patient_id: string; name: string; relation: string };
    links: Array<{
      link_id: string;
      kind: string;
      relation: string;
      name: string;
      member_id?: string;
      linked_patient_id?: string;
      patient_id?: string;
      appointment_ref?: string;
    }>;
  };
}

const query = ref('');
const patients = ref<PatientListItem[]>([]);
const selectedId = ref<string | null>(null);
const detail = ref<PatientDetail | null>(null);

const listLoading = ref(false);
const listError = ref<string | null>(null);
const detailLoading = ref(false);
const detailError = ref<string | null>(null);

const initialsFromDetail = computed(() => {
  if (!detail.value) return '患';
  const p = detail.value.patient;
  const n = p.name_zh || p.name_en || p.preferred_call || '';
  return n ? n[0] : '患';
});

function displayListName(p: PatientListItem): string {
  return p.name_zh || p.name_en || p.preferred_call || '未命名';
}

function initials(p: PatientListItem): string {
  const n = displayListName(p);
  return n[0] ?? '患';
}

function formatRelation(relation: string): string {
  const map: Record<string, string> = {
    self: '本人',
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

function formatLang(lang: string): string {
  const map: Record<string, string> = { yue: '粤语', en: '英语', zh: '普通话' };
  return map[lang] || lang;
}

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString('zh-CN');
  } catch {
    return iso;
  }
}

function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

async function fetchList(q?: string) {
  listLoading.value = true;
  listError.value = null;
  try {
    const params = q?.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
    const res = await fetch(`${BASE_URL}/api/staff/patients${params}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    patients.value = data.patients || [];
  } catch (e: unknown) {
    listError.value = `列表加载失败: ${e}`;
    patients.value = [];
  } finally {
    listLoading.value = false;
  }
}

async function loadDetail(patientId: string) {
  detailLoading.value = true;
  detailError.value = null;
  detail.value = null;
  try {
    const res = await fetch(`${BASE_URL}/api/staff/patients/${patientId}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    detail.value = await res.json();
  } catch (e: unknown) {
    detailError.value = `档案加载失败: ${e}`;
  } finally {
    detailLoading.value = false;
  }
}

async function selectPatient(patientId: string) {
  selectedId.value = patientId;
  await loadDetail(patientId);
}

async function runSearch() {
  const phone = query.value.trim();
  if (/^\d{6,}$/.test(phone)) {
    try {
      const res = await fetch(
        `${BASE_URL}/api/staff/patients/search?phone=${encodeURIComponent(phone)}`
      );
      if (res.status === 404) {
        listError.value = '未找到该电话对应的患者';
        await fetchList(phone);
        detail.value = null;
        selectedId.value = null;
        return;
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload: PatientDetail = await res.json();
      detail.value = payload;
      selectedId.value = payload.patient.patient_id;
      listError.value = null;
      await fetchList();
      return;
    } catch (e: unknown) {
      listError.value = `查询失败: ${e}`;
      return;
    }
  }
  listError.value = null;
  await fetchList(query.value);
  if (patients.value.length === 1) {
    await selectPatient(patients.value[0].patient_id);
  } else {
    detail.value = null;
    selectedId.value = null;
  }
}

function clearSearch() {
  query.value = '';
  listError.value = null;
  void fetchList();
}

onMounted(async () => {
  await fetchList();
  if (patients.value.length > 0) {
    await selectPatient(patients.value[0].patient_id);
  }
});
</script>

<style scoped>
.patient-list-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  background: #f6faf9;
}

.scope-hint {
  margin: 0;
  padding: 0.5rem 1rem 0;
  font-size: 0.72rem;
  color: #78908b;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  background: #fff;
  border-bottom: 1px solid #dce8e5;
}

.search-icon {
  font-size: 0.9rem;
  opacity: 0.7;
}

.search-input {
  flex: 1;
  padding: 0.55rem 0.75rem;
  font-size: 0.875rem;
  border: 1px solid #cbd5e1;
  border-radius: 0.5rem;
  outline: none;
}

.search-input:focus {
  border-color: #0f766e;
  box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.12);
}

.search-btn {
  padding: 0.55rem 1.1rem;
  font-size: 0.8rem;
  font-weight: 600;
  background: #0f766e;
  color: #fff;
  border: none;
  border-radius: 0.5rem;
  cursor: pointer;
}

.clear-btn {
  padding: 0.55rem 0.75rem;
  font-size: 0.75rem;
  background: transparent;
  border: 1px solid #cbd5e1;
  border-radius: 0.5rem;
  color: #546e68;
  cursor: pointer;
}

.split {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(240px, 300px) 1fr;
}

.list-pane {
  border-right: 1px solid #dce8e5;
  background: #fff;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.list-caption {
  margin: 0;
  padding: 0.65rem 1rem;
  font-size: 0.72rem;
  color: #78908b;
  border-bottom: 1px solid #eef4f2;
}

.patient-list {
  list-style: none;
  margin: 0;
  padding: 0.5rem;
  overflow-y: auto;
  flex: 1;
}

.patient-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 0.65rem;
  padding: 0.65rem 0.75rem;
  margin-bottom: 0.35rem;
  border: 1px solid transparent;
  border-radius: 0.65rem;
  background: #f9fcfb;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s, background 0.15s;
}

.patient-row:hover {
  border-color: #99f6e4;
}

.patient-row.active {
  border-color: #0f766e;
  background: #ecf7f4;
}

.avatar {
  width: 2.25rem;
  height: 2.25rem;
  border-radius: 50%;
  background: #dff6f1;
  color: #0f766e;
  font-weight: 700;
  font-size: 0.95rem;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.avatar.lg {
  width: 3rem;
  height: 3rem;
  font-size: 1.25rem;
}

.row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.row-name {
  font-size: 0.875rem;
  font-weight: 600;
  color: #102a26;
}

.row-sub {
  font-size: 0.7rem;
  color: #78908b;
}

.row-badges {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  align-items: flex-end;
}

.mini-pill {
  font-size: 0.62rem;
  padding: 0.1rem 0.4rem;
  border-radius: 999px;
  background: #eef2f6;
  color: #546e68;
}

.mini-pill.accent {
  background: #d1fae5;
  color: #065f46;
}

.detail-pane {
  overflow-y: auto;
  padding: 1rem 1.25rem;
}

.detail-placeholder {
  padding: 3rem 1rem;
  text-align: center;
  color: #78908b;
  font-size: 0.875rem;
}

.inline-error {
  padding: 0.75rem 1rem;
  color: #c53030;
  font-size: 0.8rem;
}

.detail-msg {
  text-align: center;
  padding: 2rem;
}

.profile-head {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-bottom: 1.25rem;
}

.profile-titles h2 {
  margin: 0 0 0.25rem;
  font-size: 1.25rem;
  color: #102a26;
}

.profile-id {
  margin: 0;
  font-size: 0.78rem;
  color: #78908b;
}

.lang-tag {
  margin-left: 0.5rem;
  padding: 0.1rem 0.45rem;
  background: #e0eee9;
  color: #0f766e;
  border-radius: 999px;
  font-size: 0.68rem;
}

.section {
  margin-bottom: 1.25rem;
  padding: 1rem;
  background: #fff;
  border: 1px solid #dce8e5;
  border-radius: 0.75rem;
}

.section h3 {
  margin: 0 0 0.75rem;
  font-size: 0.95rem;
  font-weight: 700;
  color: #173d37;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 0.65rem;
}

.info-item .label {
  display: block;
  font-size: 0.7rem;
  color: #78908b;
}

.info-item .value {
  font-size: 0.85rem;
  color: #102a26;
}

.rel-hint {
  font-size: 0.72rem;
  color: #78908b;
  margin: -0.35rem 0 1rem;
}

.relation-graph {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 1rem 0.5rem;
}

.node {
  padding: 0.65rem 1rem;
  border-radius: 0.75rem;
  text-align: center;
  min-width: 9rem;
}

.node.center {
  background: linear-gradient(135deg, #0f766e 0%, #0d9488 100%);
  color: #fff;
  box-shadow: 0 4px 12px rgba(15, 118, 110, 0.25);
}

.node.related {
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  color: #134e4a;
}

.node.related.appointment_proxy {
  border-style: dashed;
  background: #fffbeb;
  border-color: #fcd34d;
}

.node.related.household_account {
  background: #eff6ff;
  border-color: #3b82f6;
}

.household-banner {
  margin-bottom: 1rem;
  padding: 0.75rem 1rem;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 0.65rem;
  font-size: 0.82rem;
  color: #1e3a5f;
}

.row-household {
  display: block;
  font-size: 0.68rem;
  color: #2563eb;
  margin-top: 0.15rem;
}

.proxy-list {
  list-style: none;
  margin: -0.15rem 0 0.35rem;
  padding: 0 0 0 1.9rem;
}

.proxy-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.28rem 0.55rem;
  border: none;
  border-radius: 0.45rem;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font-size: 0.72rem;
  color: #546e68;
  transition: background 0.15s;
}

.proxy-row:hover {
  background: #eef6f2;
}

.proxy-branch {
  color: #94a3b8;
}

.proxy-name {
  font-weight: 600;
  color: #334155;
}

.proxy-tag {
  font-size: 0.64rem;
  color: #7c8f89;
}

.pref-list {
  list-style: disc;
  margin: 0;
  padding-left: 1.15rem;
}

.pref-list li {
  padding: 0.25rem 0;
  font-size: 0.85rem;
  color: #334f4a;
  line-height: 1.5;
}

.name-en {
  font-size: 0.9rem;
  font-weight: 500;
  color: #78908b;
  margin-left: 0.4rem;
}

.row-call {
  font-size: 0.72rem;
  color: #546e68;
  margin-top: 0.1rem;
}

.value.phone {
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.02em;
}

.link-btn {
  margin-left: 0.35rem;
  padding: 0;
  border: none;
  background: none;
  color: #0f766e;
  font-size: 0.68rem;
  cursor: pointer;
  text-decoration: underline;
}

.node-tag {
  display: block;
  font-size: 0.65rem;
  font-weight: 700;
  opacity: 0.9;
  margin-bottom: 0.2rem;
}

.node-name {
  display: block;
  font-size: 0.9rem;
  font-weight: 700;
}

.node-id,
.node-meta {
  display: block;
  font-size: 0.65rem;
  opacity: 0.85;
  margin-top: 0.15rem;
}

.spokes {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 1.25rem;
  margin-top: 1rem;
  padding-top: 1rem;
  width: 100%;
  border-top: 1px dashed #cbd5e1;
}

.spoke {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.connector {
  width: 2px;
  height: 1.25rem;
  background: #94a3b8;
  margin-bottom: 0.25rem;
}

.rel-empty,
.list-empty {
  font-size: 0.8rem;
  color: #78908b;
  text-align: center;
}

.family-table {
  list-style: none;
  margin: 1rem 0 0;
  padding: 0;
  border-top: 1px solid #eef4f2;
  padding-top: 0.75rem;
}

.family-table li {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.4rem 0;
  font-size: 0.82rem;
}

.relation-badge {
  padding: 0.15rem 0.5rem;
  font-size: 0.68rem;
  font-weight: 600;
  background: #ccfbf1;
  color: #0f766e;
  border-radius: 0.35rem;
}

.fm-id {
  margin-left: auto;
  font-size: 0.68rem;
  color: #94a3b8;
}

.apt-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.apt-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.55rem 0;
  border-bottom: 1px solid #eef4f2;
  font-size: 0.8rem;
}

.apt-row.cancelled {
  opacity: 0.55;
}

.apt-time {
  font-weight: 600;
  color: #0f766e;
  min-width: 7rem;
}

.apt-main {
  flex: 1;
  color: #334f4a;
}

.apt-status {
  font-size: 0.68rem;
  padding: 0.15rem 0.45rem;
  border-radius: 0.35rem;
}

.apt-status.booked {
  background: #d1fae5;
  color: #065f46;
}

.apt-status.cancelled {
  background: #fee2e2;
  color: #991b1b;
}

@media (max-width: 900px) {
  .split {
    grid-template-columns: 1fr;
  }
  .list-pane {
    max-height: 40%;
    border-right: none;
    border-bottom: 1px solid #dce8e5;
  }
}
</style>