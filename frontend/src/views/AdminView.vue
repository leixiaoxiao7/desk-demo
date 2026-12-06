<template>
  <div class="admin-container">
    <!-- Main Content -->
    <main class="main-content">
      <div class="page-header">
        <div>
          <h1>运营大盘</h1>
          <p class="subtitle">更新于 14:32 · 演示数据</p>
        </div>
      </div>

      <!-- KPI Overview -->
      <section class="kpi-grid">
        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">今日来电</span>
            <span class="trend up">+12%</span>
          </div>
          <div class="kpi-value">248</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,20 14,18 28,15 42,16 56,13 70,11 84,8 100,6" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">接通率</span>
            <span class="trend up">+0.6%</span>
          </div>
          <div class="kpi-value">98.4%</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,16 14,15 28,14 42,15 56,13 70,12 84,11 100,10" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">预约完成</span>
            <span class="trend up">+5.3%</span>
          </div>
          <div class="kpi-value">169</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,22 14,20 28,18 42,17 56,14 70,12 84,9 100,7" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">预约转化率</span>
            <span class="trend up">+3.2%</span>
          </div>
          <div class="kpi-value">68%</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,18 14,17 28,16 42,14 56,13 70,11 84,10 100,9" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">AI 自动完成率</span>
            <span class="trend up">+4.1%</span>
          </div>
          <div class="kpi-value">86%</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,20 14,18 28,16 42,15 56,13 70,10 84,8 100,6" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">转人工</span>
            <span class="trend down">-2</span>
          </div>
          <div class="kpi-value">35</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,10 14,11 28,13 42,12 56,14 70,16 84,17 100,18" fill="none" stroke="#ef4444" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">平均通话时长</span>
            <span class="trend down">-8s</span>
          </div>
          <div class="kpi-value">1m42s</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,8 14,9 28,11 42,10 56,13 70,14 84,15 100,16" fill="none" stroke="#f59e0b" stroke-width="2"/>
          </svg>
        </div>

        <div class="kpi">
          <div class="kpi-top">
            <span class="kpi-label">节省人力成本</span>
            <span class="trend up">+9%</span>
          </div>
          <div class="kpi-value">¥18,420</div>
          <svg class="sparkline" width="100%" height="24" viewBox="0 0 100 24" preserveAspectRatio="none">
            <polyline points="0,20 14,18 28,16 42,14 56,11 70,8 84,6 100,4" fill="none" stroke="#10b981" stroke-width="2"/>
          </svg>
        </div>
      </section>

      <!-- Main Grid -->
      <div class="grid">
        <!-- 24H Distribution -->
        <div class="card span-2">
          <div class="card-header">
            <h3>24 小时来电分布</h3>
            <div class="legend">
              <span class="legend-item"><i class="dot ai"></i>AI自动</span>
              <span class="legend-item"><i class="dot human"></i>转人工</span>
            </div>
          </div>
          <div class="chart-container">
            <div class="y-labels">
              <span>80</span><span>60</span><span>40</span><span>20</span><span>0</span>
            </div>
            <div class="bars">
              <div v-for="h in 24" :key="h" class="bar-col">
                <div class="bar-stack">
                  <div class="bar ai" :style="{height: getHourlyAI(h) + 'px'}"></div>
                  <div class="bar human" :style="{height: getHourlyHuman(h) + 'px'}"></div>
                </div>
                <span class="x-label">{{h-1}}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Language & Completion -->
        <div class="card">
          <div class="card-header">
            <h3>语言分布与自动完成率</h3>
          </div>
          <div class="lang-content">
            <div class="donut">
              <svg width="140" height="140" viewBox="0 0 140 140">
                <circle cx="70" cy="70" r="50" fill="none" stroke="#f1f5f9" stroke-width="28"/>
                <circle cx="70" cy="70" r="50" fill="none" stroke="#0d9488" stroke-width="28" stroke-dasharray="163 314" transform="rotate(-90 70 70)"/>
                <circle cx="70" cy="70" r="50" fill="none" stroke="#3b82f6" stroke-width="28" stroke-dasharray="88 314" stroke-dashoffset="-163" transform="rotate(-90 70 70)"/>
                <circle cx="70" cy="70" r="50" fill="none" stroke="#f59e0b" stroke-width="28" stroke-dasharray="63 314" stroke-dashoffset="-251" transform="rotate(-90 70 70)"/>
              </svg>
              <div class="donut-center">
                <div class="num">248</div>
                <div class="label">来电</div>
              </div>
            </div>
            <div class="lang-stats">
              <div class="lang-row">
                <span class="dot yue"></span>
                <span class="name">粤语</span>
                <span class="pct">52%</span>
                <div class="bar-bg"><div class="bar-fill" style="width:82%"></div></div>
                <span class="rate">82%</span>
              </div>
              <div class="lang-row">
                <span class="dot en"></span>
                <span class="name">English</span>
                <span class="pct">28%</span>
                <div class="bar-bg"><div class="bar-fill" style="width:91%"></div></div>
                <span class="rate">91%</span>
              </div>
              <div class="lang-row">
                <span class="dot zh"></span>
                <span class="name">普通话</span>
                <span class="pct">20%</span>
                <div class="bar-bg"><div class="bar-fill" style="width:88%"></div></div>
                <span class="rate">88%</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Service Reasons -->
        <div class="card">
          <div class="card-header">
            <h3>来电事由分布</h3>
          </div>
          <div class="reason-list">
            <div class="reason-row" v-for="r in reasons" :key="r.name">
              <span class="reason-name">{{r.name}}</span>
              <div class="reason-bar-bg"><div class="reason-bar" :style="{width: r.pct}"></div></div>
              <span class="reason-pct">{{r.pct}}</span>
            </div>
          </div>
        </div>

        <!-- Conversion Funnel -->
        <div class="card">
          <div class="card-header">
            <h3>预约转化漏斗</h3>
          </div>
          <div class="funnel">
            <div class="funnel-step">
              <div class="step-bar" style="width:100%; background:#0ea5e9">
                <span class="step-label">来电咨询</span>
                <span class="step-value">248</span>
              </div>
              <span class="step-rate">100%</span>
            </div>
            <div class="funnel-step">
              <div class="step-bar" style="width:92%; background:#06b6d4">
                <span class="step-label">接通成功</span>
                <span class="step-value">228</span>
              </div>
              <span class="step-rate">92%</span>
              <span class="step-drop">-20</span>
            </div>
            <div class="funnel-step">
              <div class="step-bar" style="width:85%; background:#14b8a6">
                <span class="step-label">意向明确</span>
                <span class="step-value">211</span>
              </div>
              <span class="step-rate">85%</span>
              <span class="step-drop">-17</span>
            </div>
            <div class="funnel-step">
              <div class="step-bar" style="width:68%; background:#10b981">
                <span class="step-label">完成预约</span>
                <span class="step-value">169</span>
              </div>
              <span class="step-rate">68%</span>
              <span class="step-drop">-42</span>
            </div>
          </div>
        </div>

        <!-- Doctor Performance -->
        <div class="card">
          <div class="card-header">
            <h3>医生工作量排行</h3>
          </div>
          <table class="data-table compact">
            <thead>
              <tr>
                <th>医生</th>
                <th>预约数</th>
                <th>完成率</th>
                <th>转人工率</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in doctors" :key="d.name">
                <td class="bold">{{d.name}}</td>
                <td>{{d.appt}}</td>
                <td><span class="badge ok">{{d.complete}}</span></td>
                <td><span class="badge" :class="d.handoff > 10 ? 'warn' : 'ok'">{{d.handoff}}%</span></td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Patient Satisfaction -->
        <div class="card">
          <div class="card-header">
            <h3>患者满意度</h3>
          </div>
          <div class="satisfaction">
            <div class="score-big">
              <div class="score-num">4.6</div>
              <div class="score-stars">★★★★★</div>
              <div class="score-label">基于 156 条评价</div>
            </div>
            <div class="score-dist">
              <div class="score-row">
                <span class="stars">5★</span>
                <div class="score-bar-bg"><div class="score-bar" style="width:68%"></div></div>
                <span class="score-count">106</span>
              </div>
              <div class="score-row">
                <span class="stars">4★</span>
                <div class="score-bar-bg"><div class="score-bar" style="width:22%"></div></div>
                <span class="score-count">34</span>
              </div>
              <div class="score-row">
                <span class="stars">3★</span>
                <div class="score-bar-bg"><div class="score-bar" style="width:8%"></div></div>
                <span class="score-count">12</span>
              </div>
              <div class="score-row">
                <span class="stars">2★</span>
                <div class="score-bar-bg"><div class="score-bar" style="width:1%"></div></div>
                <span class="score-count">2</span>
              </div>
              <div class="score-row">
                <span class="stars">1★</span>
                <div class="score-bar-bg"><div class="score-bar" style="width:1%"></div></div>
                <span class="score-count">2</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Service Quality Metrics -->
        <div class="card">
          <div class="card-header">
            <h3>服务质量指标</h3>
          </div>
          <div class="metrics-grid">
            <div class="metric">
              <div class="metric-value">1.1s</div>
              <div class="metric-label">首句响应</div>
              <div class="metric-trend up">↑ 0.1s</div>
            </div>
            <div class="metric">
              <div class="metric-value">1m42s</div>
              <div class="metric-label">平均通话</div>
              <div class="metric-trend down">↓ 8s</div>
            </div>
            <div class="metric">
              <div class="metric-value">98.4%</div>
              <div class="metric-label">接通率</div>
              <div class="metric-trend up">↑ 0.6%</div>
            </div>
            <div class="metric">
              <div class="metric-value">0.8%</div>
              <div class="metric-label">掉线率</div>
              <div class="metric-trend up">↓ 0.2%</div>
            </div>
          </div>
        </div>

        <!-- Peak Hours -->
        <div class="card">
          <div class="card-header">
            <h3>高峰时段分析</h3>
          </div>
          <div class="peak-analysis">
            <div class="peak-item">
              <div class="peak-time">15:00-17:00</div>
              <div class="peak-bar">
                <div class="peak-fill" style="width:95%"></div>
              </div>
              <div class="peak-stats">
                <span>125 通</span>
                <span class="warn">饱和</span>
              </div>
            </div>
            <div class="peak-item">
              <div class="peak-time">09:00-11:00</div>
              <div class="peak-bar">
                <div class="peak-fill" style="width:75%"></div>
              </div>
              <div class="peak-stats">
                <span>93 通</span>
                <span class="ok">正常</span>
              </div>
            </div>
            <div class="peak-item">
              <div class="peak-time">13:00-15:00</div>
              <div class="peak-bar">
                <div class="peak-fill" style="width:68%"></div>
              </div>
              <div class="peak-stats">
                <span>85 通</span>
                <span class="ok">正常</span>
              </div>
            </div>
            <div class="peak-item">
              <div class="peak-time">19:00-21:00</div>
              <div class="peak-bar">
                <div class="peak-fill" style="width:62%"></div>
              </div>
              <div class="peak-stats">
                <span>77 通</span>
                <span class="ok">正常</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Recent Calls -->
        <div class="card span-2">
          <div class="card-header">
            <h3>最近通话记录</h3>
            <button class="btn-sm">查看全部</button>
          </div>
          <table class="data-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>来电</th>
                <th>语言</th>
                <th>事由</th>
                <th>处理方</th>
                <th>结果</th>
                <th>时长</th>
                <th>满意度</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in recentCalls" :key="c.id">
                <td>{{c.time}}</td>
                <td class="mono">{{c.phone}}</td>
                <td><span class="badge" :class="c.lang">{{c.langText}}</span></td>
                <td>{{c.reason}}</td>
                <td><span class="badge" :class="c.handler">{{c.handlerText}}</span></td>
                <td><span class="badge" :class="c.result">{{c.resultText}}</span></td>
                <td>{{c.duration}}</td>
                <td><span class="rating">{{c.rating}}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
const reasons = [
  { name: '预约', pct: '41%' },
  { name: '改约', pct: '22%' },
  { name: '查询', pct: '18%' },
  { name: '取消', pct: '12%' },
  { name: '其他', pct: '7%' }
];

const doctors = [
  { name: '张医生', appt: 32, complete: '94%', handoff: 9.4 },
  { name: '李医生', appt: 28, complete: '96%', handoff: 7.1 },
  { name: '王医生', appt: 26, complete: '89%', handoff: 11.5 },
  { name: '陈医生', appt: 24, complete: '95%', handoff: 8.3 }
];

const recentCalls = [
  { id: 1, time: '14:28', phone: '138****8821', lang: 'yue', langText: '粤语', reason: '预约', handler: 'ai', handlerText: 'AI', result: 'success', resultText: '成功', duration: '1m23s', rating: '5★' },
  { id: 2, time: '14:17', phone: '139****5678', lang: 'en', langText: 'EN', reason: '查询', handler: 'ai', handlerText: 'AI', result: 'success', resultText: '成功', duration: '0m58s', rating: '5★' },
  { id: 3, time: '13:56', phone: '136****9012', lang: 'zh', langText: '普', reason: '改约', handler: 'human', handlerText: '人工', result: 'success', resultText: '成功', duration: '2m17s', rating: '4★' },
  { id: 4, time: '13:32', phone: '158****3456', lang: 'yue', langText: '粤语', reason: '取消', handler: 'ai', handlerText: 'AI', result: 'success', resultText: '成功', duration: '1m05s', rating: '5★' },
  { id: 5, time: '12:45', phone: '137****7890', lang: 'en', langText: 'EN', reason: '其他', handler: 'human', handlerText: '人工', result: 'failed', resultText: '失败', duration: '0m36s', rating: '2★' }
];

function getHourlyAI(hour: number): number {
  const data = [5,3,8,12,15,20,25,35,30,25,32,28,30,35,40,60,65,55,60,45,42,38,20,12];
  return Math.round((data[hour-1] || 0) / 80 * 120);
}

function getHourlyHuman(hour: number): number {
  const data = [3,2,5,8,10,15,20,25,25,20,28,25,22,28,30,45,50,48,55,40,38,35,15,8];
  return Math.round((data[hour-1] || 0) / 80 * 120);
}
</script>

<style scoped>
* { margin: 0; padding: 0; box-sizing: border-box; }

.admin-container {
  min-height: 100vh;
  background: #f8fafc;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}

/* Main */
.main-content {
  padding: 20px 24px;
  max-width: 1800px;
  margin: 0 auto;
}

.page-header {
  margin-bottom: 20px;
}

.page-header h1 {
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
  margin-bottom: 2px;
}

.subtitle {
  font-size: 12px;
  color: #94a3b8;
}

/* KPI Grid */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  gap: 14px;
  margin-bottom: 20px;
}

.kpi {
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
}

.kpi-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.kpi-label {
  font-size: 11px;
  color: #64748b;
  font-weight: 500;
}

.trend {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 6px;
  border-radius: 4px;
}

.trend.up {
  color: #10b981;
  background: #d1fae5;
}

.trend.down {
  color: #ef4444;
  background: #fee2e2;
}

.kpi-value {
  font-size: 24px;
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 8px;
}

.sparkline {
  opacity: 0.8;
}

/* Grid */
.grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
}

.card {
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 16px;
}

.card.span-2 {
  grid-column: span 2;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}

.card-header h3 {
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
}

.legend {
  display: flex;
  gap: 14px;
  font-size: 11px;
  color: #64748b;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.dot.ai { background: #0d9488; }
.dot.human { background: #cbd5e1; }
.dot.yue { background: #0d9488; }
.dot.en { background: #3b82f6; }
.dot.zh { background: #f59e0b; }

/* 24H Chart */
.chart-container {
  display: flex;
  gap: 10px;
}

.y-labels {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  font-size: 10px;
  color: #94a3b8;
  padding: 8px 0;
  min-width: 24px;
  text-align: right;
}

.bars {
  flex: 1;
  display: flex;
  align-items: flex-end;
  gap: 4px;
  border-bottom: 1px solid #e2e8f0;
  padding-bottom: 6px;
  min-height: 140px;
}

.bar-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.bar-stack {
  display: flex;
  align-items: flex-end;
  gap: 1px;
  width: 100%;
  justify-content: center;
}

.bar {
  width: 10px;
  border-radius: 3px 3px 0 0;
}

.bar.ai { background: #0d9488; }
.bar.human { background: #cbd5e1; }

.x-label {
  font-size: 9px;
  color: #94a3b8;
}

/* Language */
.lang-content {
  display: flex;
  align-items: center;
  gap: 20px;
}

.donut {
  position: relative;
  width: 140px;
  height: 140px;
  flex-shrink: 0;
}

.donut-center {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  text-align: center;
}

.donut-center .num {
  font-size: 28px;
  font-weight: 800;
  color: #0f172a;
}

.donut-center .label {
  font-size: 11px;
  color: #64748b;
}

.lang-stats {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.lang-row {
  display: grid;
  grid-template-columns: 8px 50px 32px 1fr 36px;
  align-items: center;
  gap: 8px;
  font-size: 11px;
}

.lang-row .name {
  color: #334155;
  font-weight: 500;
}

.lang-row .pct {
  color: #64748b;
}

.bar-bg {
  height: 6px;
  background: #f1f5f9;
  border-radius: 3px;
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  background: #0d9488;
  border-radius: 3px;
}

.lang-row .rate {
  font-weight: 700;
  color: #334155;
  text-align: right;
}

/* Reason */
.reason-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.reason-row {
  display: grid;
  grid-template-columns: 50px 1fr 40px;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.reason-name {
  color: #334155;
  font-weight: 500;
}

.reason-bar-bg {
  height: 20px;
  background: #f1f5f9;
  border-radius: 4px;
  overflow: hidden;
}

.reason-bar {
  height: 100%;
  background: linear-gradient(90deg, #0d9488, #14b8a6);
  border-radius: 4px;
}

.reason-pct {
  font-weight: 700;
  color: #334155;
  text-align: right;
}

/* Funnel */
.funnel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.funnel-step {
  display: flex;
  align-items: center;
  gap: 8px;
}

.step-bar {
  height: 36px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  color: white;
  font-size: 12px;
  font-weight: 600;
}

.step-rate {
  font-size: 11px;
  font-weight: 700;
  color: #334155;
  min-width: 40px;
}

.step-drop {
  font-size: 11px;
  color: #ef4444;
  font-weight: 600;
  min-width: 32px;
}

/* Table */
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.data-table.compact {
  font-size: 11px;
}

.data-table thead {
  border-bottom: 1px solid #e2e8f0;
}

.data-table th {
  padding: 8px 10px;
  text-align: left;
  font-size: 10px;
  font-weight: 700;
  color: #64748b;
  text-transform: uppercase;
}

.data-table td {
  padding: 10px;
  color: #334155;
  border-bottom: 1px solid #f1f5f9;
}

.data-table .bold {
  font-weight: 600;
  color: #0f172a;
}

.data-table .mono {
  font-family: 'SF Mono', Monaco, monospace;
  color: #64748b;
  font-size: 11px;
}

.badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
}

.badge.ok { background: #d1fae5; color: #047857; }
.badge.warn { background: #fef3c7; color: #b45309; }
.badge.yue { background: #ccfbf1; color: #0f766e; }
.badge.en { background: #dbeafe; color: #1e40af; }
.badge.zh { background: #fef3c7; color: #b45309; }
.badge.ai { background: #d1fae5; color: #047857; }
.badge.human { background: #fef3c7; color: #b45309; }
.badge.success { background: #d1fae5; color: #047857; }
.badge.failed { background: #fee2e2; color: #dc2626; }

.rating {
  color: #f59e0b;
  font-size: 11px;
}

/* Satisfaction */
.satisfaction {
  display: flex;
  gap: 24px;
}

.score-big {
  text-align: center;
  padding: 12px;
}

.score-num {
  font-size: 48px;
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 4px;
}

.score-stars {
  font-size: 16px;
  color: #f59e0b;
  margin-bottom: 4px;
}

.score-label {
  font-size: 11px;
  color: #64748b;
}

.score-dist {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.score-row {
  display: grid;
  grid-template-columns: 32px 1fr 32px;
  align-items: center;
  gap: 8px;
  font-size: 11px;
}

.stars {
  color: #64748b;
  font-weight: 600;
}

.score-bar-bg {
  height: 6px;
  background: #f1f5f9;
  border-radius: 3px;
  overflow: hidden;
}

.score-bar {
  height: 100%;
  background: #f59e0b;
  border-radius: 3px;
}

.score-count {
  text-align: right;
  color: #64748b;
  font-weight: 600;
}

/* Metrics Grid */
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

.metric {
  text-align: center;
  padding: 12px;
  background: #f8fafc;
  border-radius: 8px;
}

.metric-value {
  font-size: 20px;
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 4px;
}

.metric-label {
  font-size: 11px;
  color: #64748b;
  margin-bottom: 4px;
}

.metric-trend {
  font-size: 11px;
  font-weight: 700;
}

.metric-trend.up {
  color: #10b981;
}

.metric-trend.down {
  color: #64748b;
}

/* Peak Analysis */
.peak-analysis {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.peak-item {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.peak-time {
  font-weight: 600;
  color: #334155;
  min-width: 90px;
}

.peak-bar {
  flex: 1;
  height: 24px;
  background: #f1f5f9;
  border-radius: 4px;
  overflow: hidden;
}

.peak-fill {
  height: 100%;
  background: linear-gradient(90deg, #0d9488, #14b8a6);
  border-radius: 4px;
}

.peak-stats {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 80px;
}

.peak-stats .warn {
  color: #ef4444;
  font-weight: 700;
  font-size: 11px;
}

.peak-stats .ok {
  color: #10b981;
  font-weight: 700;
  font-size: 11px;
}

.btn-sm {
  padding: 5px 12px;
  border: 1px solid #e2e8f0;
  background: white;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
  color: #0d9488;
  cursor: pointer;
}

.btn-sm:hover {
  border-color: #0d9488;
  background: #f0fdfa;
}

/* Responsive */
@media (max-width: 1600px) {
  .kpi-grid {
    grid-template-columns: repeat(4, 1fr);
  }

  .grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (max-width: 1200px) {
  .grid {
    grid-template-columns: 1fr;
  }

  .card.span-2 {
    grid-column: span 1;
  }
}
</style>
