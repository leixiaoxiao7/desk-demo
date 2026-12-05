<template>
  <!-- Admin dashboard: global KPI, trends, language mix, call log, system health. -->
  <div class="vd-shell">
    <RoleSidebar
      subtitle="Hospital Admin"
      active="dashboard"
      :items="nav"
    />

    <div class="vd-main">
      <div class="vd-topbar">
        <h1>运营大盘 · Operations Dashboard</h1>
        <div class="spacer" />
        <select v-model="range" class="vd-btn ghost sm">
          <option value="today">今天 Today</option>
          <option value="7d">近 7 天</option>
          <option value="30d">近 30 天</option>
        </select>
        <div class="who">
          <div class="avatar">AD</div>
          <span>Admin · 院长办公室</span>
        </div>
      </div>

      <div class="admin-body">
        <!-- KPI row -->
        <section class="kpi-grid">
          <div class="vd-card kpi-card">
            <div class="label">今日通话 Calls today</div>
            <div class="value">{{ kpi.callsToday }}</div>
            <div class="delta">▲ 12% vs 昨日</div>
          </div>
          <div class="vd-card kpi-card">
            <div class="label">预约成功 Bookings closed</div>
            <div class="value">{{ kpi.bookings }}</div>
            <div class="delta">成功率 {{ kpi.successRate }}%</div>
          </div>
          <div class="vd-card kpi-card">
            <div class="label">平均通话时长 Avg. duration</div>
            <div class="value">{{ kpi.avgDuration }}</div>
            <div class="delta down">▼ 4s vs 昨日</div>
          </div>
          <div class="vd-card kpi-card">
            <div class="label">三语占比 Lang mix</div>
            <div class="lang-donut">
              <div class="donut" :style="donutStyle"></div>
              <div class="legend">
                <div><i class="dot yue"></i>粤语 {{ mix.yue }}%</div>
                <div><i class="dot en"></i>English {{ mix.en }}%</div>
                <div><i class="dot zh"></i>普通话 {{ mix.zh }}%</div>
              </div>
            </div>
          </div>
        </section>

        <!-- Trend + system health -->
        <section class="two-col">
          <div class="vd-card panel">
            <h2 class="vd-section-title">近 7 日通话与预约趋势 Call & booking trend</h2>
            <div class="chart">
              <div
                v-for="d in trend"
                :key="d.day"
                class="bar-col"
              >
                <div class="bar calls" :style="{ height: d.calls + 'px' }"></div>
                <div class="bar bookings" :style="{ height: d.bookings + 'px' }"></div>
                <div class="day">{{ d.day }}</div>
              </div>
            </div>
            <div class="chart-legend">
              <span><i class="dot yue"></i>通话 Calls</span>
              <span><i class="dot en"></i>预约 Bookings</span>
            </div>
          </div>

          <div class="vd-card panel">
            <h2 class="vd-section-title">系统健康 System health</h2>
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
                <span>失败率 Error rate</span>
                <span class="vd-pill ok">0.8%</span>
              </li>
              <li>
                <span>告警 Alerts</span>
                <span class="vd-pill warn">2 待处理</span>
              </li>
            </ul>
          </div>
        </section>

        <!-- Recent calls table -->
        <section class="vd-card panel">
          <h2 class="vd-section-title">最近通话 Recent calls</h2>
          <table class="vd-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>来电号码</th>
                <th>语言</th>
                <th>事由</th>
                <th>结果</th>
                <th>耗时</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in calls" :key="row.id">
                <td>{{ row.time }}</td>
                <td class="mono">****{{ row.phone }}</td>
                <td>
                  <span class="vd-pill muted">{{ row.lang }}</span>
                </td>
                <td>{{ row.topic }}</td>
                <td>
                  <span class="vd-pill" :class="row.ok ? 'ok' : 'err'">
                    {{ row.ok ? "成功" : "失败" }}
                  </span>
                </td>
                <td>{{ row.duration }}</td>
                <td>
                  <button class="vd-btn sm ghost">回放</button>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import RoleSidebar from "../components/RoleSidebar.vue";

const nav = [
  { key: "dashboard", label: "运营大盘", icon: "▦", hash: "/admin" },
  { key: "desk", label: "语音前台", icon: "🎤", hash: "/desk" },
  { key: "calls", label: "通话记录", icon: "☎", hash: "/admin" },
  { key: "staff", label: "人员排班", icon: "👥", hash: "/staff" },
  { key: "settings", label: "系统设置", icon: "⚙", hash: "/admin" },
];

const range = ref("today");

const kpi = ref({
  callsToday: 248,
  bookings: 171,
  avgDuration: "1m 42s",
  successRate: 99.2,
});

const mix = ref({ yue: 52, en: 28, zh: 20 });

const donutStyle = {
  background: `conic-gradient(
    #0f766e 0 52%,
    #3b82f6 52% 80%,
    #f59e0b 80% 100%
  )`,
};

const trend = ref([
  { day: "一", calls: 210, bookings: 148 },
  { day: "二", calls: 232, bookings: 160 },
  { day: "三", calls: 198, bookings: 132 },
  { day: "四", calls: 251, bookings: 174 },
  { day: "五", calls: 268, bookings: 188 },
  { day: "六", calls: 176, bookings: 120 },
  { day: "日", calls: 248, bookings: 171 },
]);

const calls = ref([
  { id: 1, time: "10:42", phone: "8821", lang: "粤语", topic: "预约内科", ok: true, duration: "1m12s" },
  { id: 2, time: "10:38", phone: "0417", lang: "English", topic: "Reception change", ok: true, duration: "0m58s" },
  { id: 3, time: "10:31", phone: "3390", lang: "普通话", topic: "改约牙科", ok: true, duration: "1m24s" },
  { id: 4, time: "10:25", phone: "7742", lang: "粤语", topic: "咨询疫苗", ok: false, duration: "0m31s" },
  { id: 5, time: "10:19", phone: "5560", lang: "English", topic: "Cancel appt", ok: true, duration: "0m44s" },
]);

onMounted(async () => {
  // TODO: replace with GET /api/admin/overview when backend lands.
  // Try existing staff overview as a fallback so the page is never empty.
  try {
    const r = await fetch("/api/staff/overview");
    if (r.ok) {
      const j = await r.json();
      // Map appointments_today into the recent-calls table for demo.
      calls.value = (j.appointments_today || []).slice(0, 8).map((a: any, i: number) => ({
        id: i + 1,
        time: new Date(a.start_time).toLocaleTimeString("zh-HK", { hour: "2-digit", minute: "2-digit" }),
        phone: a.phone_last4,
        lang: "粤语",
        topic: `${a.service_name} · ${a.doctor_name}`,
        ok: true,
        duration: "1m" + (10 + i * 3) + "s",
      }));
    }
  } catch {
    /* offline demo keeps static data */
  }
});
</script>

<style scoped>
.admin-body {
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.two-col {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 20px;
}
.panel {
  padding: 20px;
}
.lang-donut {
  display: flex;
  align-items: center;
  gap: 16px;
}
.donut {
  width: 88px;
  height: 88px;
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
  gap: 14px;
  padding: 10px 0;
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
.bar {
  width: 18px;
  border-radius: 4px 4px 0 0;
}
.bar.calls { background: #0f766e; }
.bar.bookings { background: #99c7c2; margin-top: 4px; }
.day { font-size: 12px; color: var(--text-3); }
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
.dot.yue { background: #0f766e; }
.dot.en { background: #3b82f6; }
.dot.zh { background: #f59e0b; }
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
.mono { font-family: ui-monospace, monospace; }
@media (max-width: 1100px) {
  .two-col { grid-template-columns: 1fr; }
}
</style>
