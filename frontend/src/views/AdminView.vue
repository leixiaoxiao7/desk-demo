<template>
  <div class="vd-shell">
    <RoleSidebar subtitle="院长办公室" active="dashboard" :items="nav" />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>运营大盘</h1>
        <div class="spacer" />
        <select v-model="range" class="vd-btn ghost sm">
          <option value="today">今天</option>
          <option value="7d">近 7 天</option>
          <option value="30d">近 30 天</option>
        </select>
        <div class="who">
          <div class="avatar">AD</div>
          <span>院长办公室</span>
        </div>
      </div>

      <div class="admin-body">
        <section class="kpi-grid">
          <div class="vd-card kpi-card">
            <div class="label">今日通话</div>
            <div class="value">{{ kpi.callsToday }}</div>
            <div class="delta">接通率 {{ kpi.answeredRate }}%</div>
          </div>
          <div class="vd-card kpi-card">
            <div class="label">AI 自动完成率</div>
            <div class="value">{{ kpi.autoCompleteRate }}%</div>
            <div class="delta">首句响应 {{ kpi.firstReplySec }}s</div>
          </div>
          <div class="vd-card kpi-card">
            <div class="label">转人工</div>
            <div class="value">{{ kpi.handedOff }}</div>
            <div class="delta">占 {{ kpi.handedOffPct }}%</div>
          </div>
          <div class="vd-card kpi-card kpi-lang">
            <div class="label">语言分布</div>
            <div class="lang-donut">
              <div class="donut" :style="donutStyle"></div>
              <div class="legend">
                <div><i class="dot yue"></i>粤语 {{ mix.yue }}%</div>
                <div><i class="dot zh"></i>普通话 {{ mix.zh }}%</div>
                <div><i class="dot en"></i>English {{ mix.en }}%</div>
              </div>
            </div>
          </div>
        </section>

        <section class="two-col">
          <div class="vd-card panel panel-badge-wrap">
            <DemoBadge />
            <h2 class="vd-section-title">近 7 日 AI 自动完成 vs 转人工</h2>
            <div class="chart">
              <div v-for="d in trend" :key="d.day" class="bar-col">
                <div class="bar-stack">
                  <div class="bar-labels">
                    <span>{{ d.auto }}</span>
                    <span>{{ d.handedOff }}</span>
                  </div>
                  <div class="bar-pair">
                    <div
                      class="bar auto"
                      :style="{ height: barHeight(d.auto) + 'px' }"
                      :title="`AI ${d.auto}`"
                    ></div>
                    <div
                      class="bar handed"
                      :style="{ height: barHeight(d.handedOff) + 'px' }"
                      :title="`转人工 ${d.handedOff}`"
                    ></div>
                  </div>
                </div>
                <div class="day">{{ d.day }}</div>
              </div>
            </div>
            <div class="chart-legend">
              <span><i class="dot yue"></i>AI 自动完成</span>
              <span><i class="dot en"></i>转人工</span>
            </div>
          </div>

          <div class="vd-card panel panel-badge-wrap">
            <DemoBadge />
            <h2 class="vd-section-title">AI 服务健康</h2>
            <ul class="health-list">
              <li>
                <span>ASR (Azure)</span>
                <span class="vd-pill ok">182ms · 正常</span>
              </li>
              <li>
                <span>LLM (DeepSeek)</span>
                <span class="vd-pill ok">612ms · 正常</span>
              </li>
              <li>
                <span>TTS (Azure)</span>
                <span class="vd-pill ok">96ms · 正常</span>
              </li>
              <li>
                <span>Embedding (bge-m3)</span>
                <span class="vd-pill ok">42ms · 正常</span>
              </li>
              <li>
                <span>失败率</span>
                <span class="vd-pill ok">0.8%</span>
              </li>
              <li>
                <span>告警</span>
                <span class="vd-pill warn">2 待处理</span>
              </li>
            </ul>
          </div>
        </section>

        <section class="vd-card panel panel-badge-wrap">
          <DemoBadge />
          <h2 class="vd-section-title">最近通话</h2>
          <table class="vd-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>来电号码</th>
                <th>语言</th>
                <th>事由</th>
                <th>处理方</th>
                <th>结果</th>
                <th>耗时</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in calls" :key="row.id">
                <td>{{ row.timeAgo }}</td>
                <td class="mono">****{{ phoneLast4(row.patientId) }}</td>
                <td>
                  <span class="vd-pill muted">{{ row.lang }}</span>
                </td>
                <td>{{ row.topic }}</td>
                <td>
                  <span class="vd-pill" :class="row.handler === 'ai' ? 'ok' : 'warn'">
                    {{ row.handler === "ai" ? "AI 自动" : "转人工" }}
                  </span>
                </td>
                <td>
                  <span class="vd-pill" :class="row.result === 'success' ? 'ok' : 'err'">
                    {{ row.result === "success" ? "成功" : "失败" }}
                  </span>
                </td>
                <td>{{ formatDuration(row.durationSec) }}</td>
                <td>
                  <button class="vd-btn sm ghost" @click="openCallSummary(row.id)">查看摘要</button>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </div>

    <div v-if="summaryModal.open" class="modal-backdrop" @click.self="closeCallSummary">
      <div class="vd-card modal">
        <h2 class="vd-section-title">AI 通话摘要</h2>
        <template v-if="activeSummary">
          <p class="summary-meta">
            {{ activeSummary.timeAgo }} · {{ activeSummary.lang }} ·
            {{ activeSummary.handler === "ai" ? "AI 自动" : "转人工" }}
          </p>
          <p class="summary-body">{{ activeSummary.summary }}</p>
          <ul v-if="activeSummary.dialogueSnippet?.length" class="snippet">
            <li v-for="(line, i) in activeSummary.dialogueSnippet" :key="i">{{ line }}</li>
          </ul>
        </template>
        <button class="vd-btn primary sm" @click="closeCallSummary">关闭</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";
import DemoBadge from "../components/DemoBadge.vue";
import { patientById } from "../demo/scenario";
import {
  adminRange,
  adminSnapshot,
  callSummaryRecord,
  closeCallSummary,
  formatDuration,
  openCallSummary,
  setAdminRange,
  summaryModal,
} from "../demo/store";

const nav = [
  { key: "dashboard", label: "运营大盘", icon: "▦", hash: "/admin" },
  { key: "desk", label: "语音前台", icon: "🎤", hash: "/desk" },
  { key: "calls", label: "通话记录", icon: "☎", hash: "/admin" },
  { key: "staff", label: "人员排班", icon: "👥", hash: "/staff" },
  { key: "settings", label: "系统设置", icon: "⚙", hash: "/admin" },
];

const CHART_MAX_H = 160;

const range = computed({
  get: () => adminRange.value,
  set: (v: "today" | "7d" | "30d") => setAdminRange(v),
});

const kpi = computed(() => adminSnapshot.value.kpi);
const mix = computed(() => adminSnapshot.value.mix);
const trend = computed(() => adminSnapshot.value.trend);
const calls = computed(() => adminSnapshot.value.recentCalls);

const trendMax = computed(() => {
  let m = 1;
  for (const d of trend.value) {
    m = Math.max(m, d.auto, d.handedOff);
  }
  return m;
});

function barHeight(value: number): number {
  return Math.max(4, Math.round((value / trendMax.value) * CHART_MAX_H));
}

const donutStyle = computed(() => {
  const { yue, zh } = mix.value;
  const a = yue;
  const b = a + zh;
  return {
    background: `conic-gradient(#0f766e 0 ${a}%, #f59e0b ${a}% ${b}%, #3b82f6 ${b}% 100%)`,
  };
});

const activeSummary = computed(() => callSummaryRecord(summaryModal.value.callId));

function phoneLast4(patientId: string): string {
  return patientById(patientId)?.phoneLast4 ?? "----";
}
</script>

<style scoped>
.admin-body {
  padding: 20px 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.two-col {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 16px;
}
.panel {
  padding: 18px 20px;
  position: relative;
}
.panel-badge-wrap {
  padding-top: 28px;
}
.kpi-lang .value {
  display: none;
}
.lang-donut {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 8px;
}
.donut {
  width: 72px;
  height: 72px;
  border-radius: 50%;
  flex-shrink: 0;
}
.legend {
  font-size: 12px;
  color: var(--text-2);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.chart {
  height: 220px;
  display: flex;
  align-items: flex-end;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
}
.bar-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  height: 100%;
  justify-content: flex-end;
}
.bar-stack {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  width: 100%;
}
.bar-labels {
  display: flex;
  gap: 6px;
  font-size: 10px;
  color: var(--text-3);
  min-height: 14px;
}
.bar-pair {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  min-height: 160px;
}
.bar {
  width: 14px;
  border-radius: 4px 4px 0 0;
}
.bar.auto {
  background: #0f766e;
}
.bar.handed {
  background: #94a3b8;
}
.day {
  font-size: 12px;
  color: var(--text-3);
}
.chart-legend {
  display: flex;
  gap: 18px;
  margin-top: 10px;
  font-size: 13px;
  color: var(--text-2);
}
.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 6px;
}
.dot.yue {
  background: #0f766e;
}
.dot.en {
  background: #3b82f6;
}
.dot.zh {
  background: #f59e0b;
}
.health-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.health-list li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 14px;
  color: var(--text-2);
}
.mono {
  font-family: ui-monospace, monospace;
}
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 20;
}
.modal {
  padding: 24px;
  max-width: 480px;
  width: 90%;
}
.summary-meta {
  font-size: 13px;
  color: var(--text-3);
  margin: 0 0 12px;
}
.summary-body {
  color: var(--text-2);
  line-height: 1.7;
  margin: 0 0 12px;
}
.snippet {
  margin: 0 0 16px;
  padding-left: 18px;
  color: var(--text-2);
  font-size: 13px;
  line-height: 1.6;
}
@media (max-width: 1100px) {
  .two-col {
    grid-template-columns: 1fr;
  }
}
</style>