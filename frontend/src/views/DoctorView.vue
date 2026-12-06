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
          <span>AI 预问诊完成 <strong>{{ doctorSummary.previsitDone }}</strong></span>
          <span class="sep">·</span>
          <span>风险标记 <strong>{{ doctorSummary.riskFlags }}</strong></span>
          <span class="sep">·</span>
          <span>预计节省 <strong>{{ doctorSummary.minutesSaved }}</strong> 分钟</span>
        </div>

        <div class="doc-columns">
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
                <div class="name-row">
                  <span class="name">{{ patientName(s.patientId) }}</span>
                  <span v-if="s.previsitDone" class="vd-pill ok sm-pill">AI 已预问诊</span>
                </div>
                <div class="cc">{{ s.complaint }}</div>
              </div>
              <span class="vd-pill" :class="pillClass(s.status)">{{ s.statusLabel }}</span>
            </div>
          </div>

          <div class="detail">
            <template v-if="current">
              <div class="vd-card patient-head">
                <div class="who">
                  <div class="avatar lg">{{ patientName(current.patientId)[0] }}</div>
                  <div>
                    <div class="name">{{ patientName(current.patientId) }}</div>
                    <div class="sub">
                      ****{{ patientPhone(current.patientId) }} · 复诊
                      {{ isRevisit(current.patientId) ? "是" : "否" }}
                    </div>
                  </div>
                </div>
                <div class="actions">
                  <button class="vd-btn primary" @click="markDoctorDone(current.id)">确认诊断</button>
                  <button class="vd-btn ghost">修改处方</button>
                  <button class="vd-btn ghost" @click="openDoctorReschedule(current.id)">改约</button>
                </div>
              </div>

              <div class="vd-card panel panel-badge-wrap">
                <DemoBadge />
                <h2 class="vd-section-title">AI 来电预问诊摘要</h2>
                <p class="brief-source">
                  来源：AI 语音助手 · {{ current.aiBriefSource.timeAgo }} ·
                  {{ current.aiBriefSource.lang }}
                </p>
                <p class="brief">{{ current.aiBrief }}</p>
              </div>

              <div class="vd-card panel">
                <h2 class="vd-section-title">AI 建议处置</h2>
                <ul class="suggest">
                  <li v-for="(sug, i) in current.suggestions" :key="i">{{ sug }}</li>
                </ul>
              </div>

              <div class="vd-card panel" v-if="current.risks?.length">
                <h2 class="vd-section-title">风险标记</h2>
                <div class="risk-row">
                  <span v-for="r in current.risks" :key="r" class="vd-pill err">⚠ {{ r }}</span>
                </div>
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
import { ref, computed } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";
import DemoBadge from "../components/DemoBadge.vue";
import { patientById } from "../demo/scenario";
import {
  doctorSlots as slots,
  doctorSummary,
  markDoctorDone,
  openDoctorReschedule,
  toastMessage,
} from "../demo/store";
import type { DoctorSlot } from "../demo/types";

const nav = [
  { key: "today", label: "今日门诊", icon: "📅", hash: "/doctor" },
  { key: "history", label: "病历", icon: "📁", hash: "/doctor" },
  { key: "queue", label: "候诊队列", icon: "👥", hash: "/doctor" },
  { key: "settings", label: "排班", icon: "⚙", hash: "/doctor" },
];

const selectedId = ref("S-02");

const current = computed(() => slots.find((s) => s.id === selectedId.value));

function patientName(patientId: string): string {
  return patientById(patientId)?.name ?? "患者";
}

function patientPhone(patientId: string): string {
  return patientById(patientId)?.phoneLast4 ?? "----";
}

function isRevisit(patientId: string): boolean {
  return patientId === "P-02" || patientId === "P-06";
}

function pillClass(status: DoctorSlot["status"]) {
  switch (status) {
    case "done":
      return "ok";
    case "now":
      return "info";
    case "late":
      return "warn";
    default:
      return "muted";
  }
}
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