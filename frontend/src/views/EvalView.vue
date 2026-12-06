<template>
  <div class="eval-container">
    <!-- Main -->
    <main class="main-content">
      <div class="page-header">
        <div>
          <h1>评测与质量</h1>
          <p class="subtitle">时间范围 · {{ evalRangeLabel }}</p>
        </div>
        <div class="controls">
          <div class="time-tabs">
            <button
              v-for="r in evalRanges"
              :key="r.key"
              type="button"
              :class="{ active: evalRange === r.key }"
              @click="evalRange = r.key"
            >
              {{ r.label }}
            </button>
          </div>
          <div class="run-selector">
            <span class="status-dot"></span>
            <span>{{ runLabel }}</span>
            <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M4 6l3 3 3-3" stroke="currentColor" stroke-width="1.5"/></svg>
          </div>
          <div class="mode-toggle">
            <button :class="{active: mode==='Mock'}" @click="mode='Mock'">Mock</button>
            <button :class="{active: mode==='Real'}" @click="mode='Real'">Real</button>
          </div>
        </div>
      </div>

      <div v-if="loading" class="loading">加载中...</div>
      <div v-else-if="error" class="error">{{error}}</div>

      <template v-else-if="currentResult">
        <!-- Quality Gates -->
        <section class="gates">
          <div class="gate" :class="displayPassGateOk ? 'success' : 'warning'">
            <div class="gate-icon">{{ displayPassGateOk ? "✓" : "!" }}</div>
            <div class="gate-content">
              <div class="gate-label">总通过率 ≥95%</div>
              <div class="gate-status">{{ displayPassGateOk ? "通过" : "未通过" }}</div>
              <div class="gate-value">{{ displayPassRatePct }}%</div>
            </div>
          </div>
          <div class="gate success">
            <div class="gate-icon">✓</div>
            <div class="gate-content">
              <div class="gate-label">P0 类别 100%</div>
              <div class="gate-status">通过</div>
              <div class="gate-value">13/13</div>
            </div>
          </div>
          <div class="gate warning">
            <div class="gate-icon">!</div>
            <div class="gate-content">
              <div class="gate-label">真实音频覆盖 ≥10条</div>
              <div class="gate-status">未通过</div>
              <div class="gate-value">3条</div>
            </div>
          </div>
          <div class="gate success">
            <div class="gate-icon">⚡</div>
            <div class="gate-content">
              <div class="gate-label">P95 端到端 ≤2.5s</div>
              <div class="gate-status">通过</div>
              <div class="gate-value">{{ displayMetrics.p95 }}</div>
            </div>
          </div>
        </section>

        <!-- Main Grid -->
        <div class="grid">
          <!-- Capability Matrix -->
          <div class="card">
            <div class="card-header">
              <h3>13 类能力矩阵</h3>
            </div>
            <div class="capability-list">
              <div v-for="cap in categoryStats" :key="cap.name" class="cap-row">
                <span class="cap-name">{{cap.name}}</span>
                <span class="cap-score">{{cap.passed}}/{{cap.total}}</span>
                <div class="cap-bar-bg"><div class="cap-bar" :style="{width: (cap.passed/cap.total*100)+'%'}"></div></div>
                <span class="cap-status" :class="cap.status">{{cap.statusLabel}}</span>
              </div>
            </div>
          </div>

          <!-- Failure Attribution -->
          <div class="card">
            <div class="card-header">
              <h3>失败归因分布</h3>
            </div>
            <div class="attribution">
              <div class="donut">
                <svg width="140" height="140" viewBox="0 0 140 140">
                  <circle cx="70" cy="70" r="50" fill="none" stroke="#f1f5f9" stroke-width="28"/>
                  <circle v-for="(seg,idx) in failureSegments" :key="idx"
                    cx="70" cy="70" r="50" fill="none" :stroke="seg.color" stroke-width="28"
                    :stroke-dasharray="`${seg.length} ${314-seg.length}`"
                    :stroke-dashoffset="seg.offset"
                    transform="rotate(-90 70 70)"/>
                </svg>
                <div class="donut-center">
                  <div class="num">{{ failedCountDisplay }}</div>
                  <div class="label">用例</div>
                </div>
              </div>
              <div class="legend">
                <div v-for="item in attributionData" :key="item.layer" class="legend-row">
                  <span class="dot" :style="{background: item.color}"></span>
                  <span class="name">{{item.label}}</span>
                  <span class="pct">{{item.percent}}%</span>
                </div>
              </div>
            </div>
          </div>

          <!-- System Performance -->
          <div class="card">
            <div class="card-header">
              <h3>系统性能指标</h3>
            </div>
            <div class="perf-grid">
              <div class="perf-item">
                <div class="perf-label">ASR 延迟</div>
                <div class="perf-values">
                  <span class="p50">P50: 120ms</span>
                  <span class="p95">P95: 210ms</span>
                </div>
                <div class="perf-status ok">正常</div>
              </div>
              <div class="perf-item">
                <div class="perf-label">LLM 延迟</div>
                <div class="perf-values">
                  <span class="p50">P50: 320ms</span>
                  <span class="p95">P95: 610ms</span>
                </div>
                <div class="perf-status ok">正常</div>
              </div>
              <div class="perf-item">
                <div class="perf-label">TTS 延迟</div>
                <div class="perf-values">
                  <span class="p50">P50: 140ms</span>
                  <span class="p95">P95: 260ms</span>
                </div>
                <div class="perf-status ok">正常</div>
              </div>
              <div class="perf-item">
                <div class="perf-label">Embedding</div>
                <div class="perf-values">
                  <span class="p50">P50: 110ms</span>
                  <span class="p95">P95: 190ms</span>
                </div>
                <div class="perf-status ok">正常</div>
              </div>
              <div class="perf-item">
                <div class="perf-label">端到端延迟</div>
                <div class="perf-values">
                  <span class="p50">P50: 0.9s</span>
                  <span class="p95">P95: 2.1s</span>
                </div>
                <div class="perf-status ok">达标</div>
              </div>
              <div class="perf-item">
                <div class="perf-label">系统失败率</div>
                <div class="perf-values">
                  <span class="p50">0.8%</span>
                  <span class="trend-down">↓ 0.2%</span>
                </div>
                <div class="perf-status ok">优秀</div>
              </div>
            </div>
          </div>

          <!-- Failure Cases -->
          <div class="card span-2">
            <div class="card-header">
              <h3>失败用例详情 ({{failedCases.length}})</h3>
            </div>
            <div class="failures">
              <div v-for="f in failedCases" :key="f.case_id" class="failure-item">
                <div class="failure-header">
                  <span class="failure-id">{{f.case_id}}</span>
                  <span class="failure-tag" :class="f.attribution?.layer">{{f.attribution?.layer || 'ASR'}}</span>
                </div>
                <div class="failure-body">
                  <div class="failure-line"><strong>预期:</strong> {{getExpected(f)}}</div>
                  <div class="failure-line"><strong>实际:</strong> {{getActual(f)}}</div>
                </div>
              </div>
            </div>
          </div>

          <!-- Trend Chart -->
          <div class="card">
            <div class="card-header">
              <h3>回归趋势 · {{ trendTitle }}</h3>
            </div>
            <div class="trend-chart">
              <svg width="100%" height="140" viewBox="0 0 400 140" preserveAspectRatio="xMidYMid meet">
                <line v-for="i in 5" :key="i" x1="0" :y1="i*28" x2="400" :y2="i*28" stroke="#f1f5f9" stroke-width="1"/>
                <text v-for="i in 5" :key="'l'+i" x="10" :y="i*28+4" font-size="10" fill="#94a3b8">{{100-(i-1)*25}}%</text>
                <polyline :points="trendPoints" fill="none" stroke="#0d9488" stroke-width="2"/>
                <circle v-for="(p,idx) in trendDataPoints" :key="idx" :cx="p.x" :cy="p.y" r="3" fill="#0d9488"/>
                <circle :cx="currentPoint.x" :cy="currentPoint.y" r="5" fill="#ef4444" stroke="white" stroke-width="2"/>
              </svg>
              <div class="trend-info">
                <span class="run">{{ runLabel }}</span>
                <span class="rate decline">{{ displayPassRatePct }}%</span>
                <span class="delta negative">-8%</span>
              </div>
            </div>
          </div>

          <!-- Run Comparison -->
          <div class="card">
            <div class="card-header">
              <h3>运行对比</h3>
            </div>
            <table class="compare-table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>模式</th>
                  <th>通过率</th>
                  <th>P95</th>
                  <th>变更</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in recentRuns" :key="r.id" :class="{current: r.isCurrent}">
                  <td><strong>#{{r.id}}</strong></td>
                  <td><span class="mode-badge" :class="r.mode.toLowerCase()">{{r.mode}}</span></td>
                  <td><strong>{{r.passRate}}%</strong></td>
                  <td>{{r.p95}}</td>
                  <td><span class="delta" :class="r.changeClass">{{r.change}}</span></td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Error Distribution -->
          <div class="card">
            <div class="card-header">
              <h3>错误类型分布</h3>
            </div>
            <div class="error-list">
              <div class="error-row">
                <span class="error-type">断言失败</span>
                <div class="error-bar-bg"><div class="error-bar" style="width:45%"></div></div>
                <span class="error-count">18</span>
              </div>
              <div class="error-row">
                <span class="error-type">超时</span>
                <div class="error-bar-bg"><div class="error-bar" style="width:25%"></div></div>
                <span class="error-count">10</span>
              </div>
              <div class="error-row">
                <span class="error-type">预期外响应</span>
                <div class="error-bar-bg"><div class="error-bar" style="width:20%"></div></div>
                <span class="error-count">8</span>
              </div>
              <div class="error-row">
                <span class="error-type">连接错误</span>
                <div class="error-bar-bg"><div class="error-bar" style="width:10%"></div></div>
                <span class="error-count">4</span>
              </div>
            </div>
          </div>

          <!-- Test Coverage -->
          <div class="card">
            <div class="card-header">
              <h3>测试覆盖率</h3>
            </div>
            <div class="coverage">
              <div class="coverage-ring">
                <svg width="100" height="100" viewBox="0 0 100 100">
                  <circle cx="50" cy="50" r="40" fill="none" stroke="#f1f5f9" stroke-width="12"/>
                  <circle cx="50" cy="50" r="40" fill="none" stroke="#0d9488" stroke-width="12"
                    stroke-dasharray="226 251" transform="rotate(-90 50 50)"/>
                </svg>
                <div class="coverage-num">90%</div>
              </div>
              <div class="coverage-details">
                <div class="cov-row">
                  <span class="cov-label">功能覆盖</span>
                  <span class="cov-val">13/13</span>
                </div>
                <div class="cov-row">
                  <span class="cov-label">场景覆盖</span>
                  <span class="cov-val">36/40</span>
                </div>
                <div class="cov-row">
                  <span class="cov-label">边界测试</span>
                  <span class="cov-val">24/28</span>
                </div>
              </div>
            </div>
          </div>

          <!-- Flaky Tests -->
          <div class="card">
            <div class="card-header">
              <h3>不稳定测试</h3>
            </div>
            <div class="flaky-list">
              <div class="flaky-item">
                <span class="flaky-name">medical-dose-query</span>
                <span class="flaky-rate warn">失败率 23%</span>
              </div>
              <div class="flaky-item">
                <span class="flaky-name">handoff-timeout</span>
                <span class="flaky-rate warn">失败率 18%</span>
              </div>
              <div class="flaky-item">
                <span class="flaky-name">memory-recall-long</span>
                <span class="flaky-rate ok">失败率 8%</span>
              </div>
            </div>
          </div>

          <!-- Quality Metrics -->
          <div class="card span-2">
            <div class="card-header">
              <h3>质量指标汇总</h3>
            </div>
            <div class="quality-grid">
              <div class="quality-metric">
                <div class="metric-icon">🎯</div>
                <div class="metric-name">测试执行</div>
                <div class="metric-value">{{ displayMetrics.total }} 用例</div>
                <div class="metric-sub">耗时 4m32s</div>
              </div>
              <div class="quality-metric">
                <div class="metric-icon">✅</div>
                <div class="metric-name">通过率</div>
                <div class="metric-value">{{ displayPassRatePct }}%</div>
                <div class="metric-sub">{{ displayMetrics.passed }} / {{ displayMetrics.total }}</div>
              </div>
              <div class="quality-metric">
                <div class="metric-icon">❌</div>
                <div class="metric-name">失败用例</div>
                <div class="metric-value">{{failedCount}}</div>
                <div class="metric-sub">需修复</div>
              </div>
              <div class="quality-metric">
                <div class="metric-icon">⚡</div>
                <div class="metric-name">性能达标</div>
                <div class="metric-value">P95: {{ displayMetrics.p95 }}</div>
                <div class="metric-sub">目标 ≤2.5s</div>
              </div>
              <div class="quality-metric">
                <div class="metric-icon">🔄</div>
                <div class="metric-name">回归检测</div>
                <div class="metric-value">{{ displayMetrics.regressions }} 次</div>
                <div class="metric-sub">{{ evalRangeLabel }}</div>
              </div>
              <div class="quality-metric">
                <div class="metric-icon">📊</div>
                <div class="metric-name">覆盖率</div>
                <div class="metric-value">90%</div>
                <div class="metric-sub">83/92 场景</div>
              </div>
            </div>
          </div>
        </div>
      </template>
    </main>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";

type EvalRange = "today" | "7d" | "30d";

interface EvalResult {
  timestamp: number;
  provider: string;
  total: number;
  passed: number;
  pass_rate?: number;
  results: Array<{
    case_id: string;
    category?: string;
    passed: boolean;
    failures: string[];
    attribution?: {
      layer: string;
      reason: string;
    };
  }>;
  summary: {
    by_category: Record<string, { passed: number; total: number }>;
    pass_rate?: number;
    total?: number;
    passed?: number;
  };
}

const mode = ref<"Mock" | "Real">("Real");
const loading = ref(true);
const error = ref("");
const currentResult = ref<EvalResult | null>(null);
const evalRange = ref<EvalRange>("today");

const evalRanges: { key: EvalRange; label: string }[] = [
  { key: "today", label: "今日" },
  { key: "7d", label: "近7天" },
  { key: "30d", label: "近30天" },
];

const evalWindowPresets: Record<
  EvalRange,
  { total: number; passed: number; passRate: number; p95: string; regressions: number; trend: number[] }
> = {
  today: {
    total: 187,
    passed: 168,
    passRate: 0.9,
    p95: "2.1s",
    regressions: 12,
    trend: [0.5, 0.65, 0.72, 0.78, 0.85, 0.8, 0.82, 0.88, 0.91, 0.95, 0.87, 0.87],
  },
  "7d": {
    total: 1309,
    passed: 1152,
    passRate: 0.88,
    p95: "2.3s",
    regressions: 48,
    trend: [0.82, 0.84, 0.86, 0.85, 0.87, 0.88, 0.89, 0.88, 0.87, 0.88, 0.89, 0.88],
  },
  "30d": {
    total: 5610,
    passed: 4881,
    passRate: 0.87,
    p95: "2.4s",
    regressions: 186,
    trend: [0.84, 0.85, 0.86, 0.86, 0.87, 0.87, 0.88, 0.87, 0.86, 0.87, 0.87, 0.87],
  },
};

function resolvePassRate(r: EvalResult): number {
  if (typeof r.pass_rate === "number" && !Number.isNaN(r.pass_rate)) return r.pass_rate;
  const fromSummary = r.summary?.pass_rate;
  if (typeof fromSummary === "number" && !Number.isNaN(fromSummary)) return fromSummary;
  return r.total > 0 ? r.passed / r.total : 0;
}

const evalRangeLabel = computed(() => {
  const hit = evalRanges.find((r) => r.key === evalRange.value);
  return hit?.label ?? "今日";
});

const trendTitle = computed(() =>
  evalRange.value === "today" ? "近 12 次" : evalRange.value === "7d" ? "近 7 天" : "近 30 天",
);

const runLabel = computed(() => {
  if (!currentResult.value?.timestamp) return "final · 12/05 18:26";
  const d = new Date(currentResult.value.timestamp * 1000);
  const md = `${d.getMonth() + 1}/${String(d.getDate()).padStart(2, "0")}`;
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return `${currentResult.value.provider || "run"} · ${md} ${hm}`;
});

const displayMetrics = computed(() => {
  const preset = evalWindowPresets[evalRange.value];
  if (evalRange.value !== "today" || !currentResult.value) {
    return {
      total: preset.total,
      passed: preset.passed,
      passRate: preset.passRate,
      p95: preset.p95,
      regressions: preset.regressions,
    };
  }
  const r = currentResult.value;
  return {
    total: r.total,
    passed: r.passed,
    passRate: resolvePassRate(r),
    p95: preset.p95,
    regressions: preset.regressions,
  };
});

const displayPassRatePct = computed(() => Math.round(displayMetrics.value.passRate * 100));

const displayPassGateOk = computed(() => displayMetrics.value.passRate >= 0.95);

const categoryStats = computed(() => {
  if (!currentResult.value?.summary?.by_category) return [];
  return Object.entries(currentResult.value.summary.by_category)
    .map(([key, stats]) => {
      const rate = stats.total > 0 ? stats.passed / stats.total : 0;
      return {
        name: key,
        passed: stats.passed,
        total: stats.total,
        status: rate >= 1 ? "pass" : rate >= 0.8 ? "partial" : "fail",
        statusLabel: rate >= 1 ? "通过" : "部分"
      };
    })
    .sort((a, b) => a.name.localeCompare(b.name));
});

const failedCases = computed(() => {
  if (!currentResult.value) return [];
  return currentResult.value.results.filter(r => !r.passed).slice(0, 3);
});

const failedCount = computed(() => {
  if (!currentResult.value) return 0;
  return currentResult.value.total - currentResult.value.passed;
});

const ATTRIBUTION_COLORS: Record<string, string> = {
  L1: "#0d9488",
  L2: "#3b82f6",
  L3: "#f59e0b",
  L4: "#94a3b8",
};

const ATTRIBUTION_LABELS: Record<string, string> = {
  L1: "ASR",
  L2: "Router",
  L3: "Skill & Tool",
  L4: "LLM",
};

/** Demo breakdown when API failures lack attribution (demo / all-pass runs). */
const attributionFallback: Record<EvalRange, Record<string, number>> = {
  today: { L1: 5, L2: 4, L3: 6, L4: 4 },
  "7d": { L1: 41, L2: 33, L3: 50, L4: 33 },
  "30d": { L1: 189, L2: 153, L3: 233, L4: 154 },
};

function buildAttributionRows(counts: Record<string, number>) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
  const order = ["L1", "L2", "L3", "L4"];
  return order
    .filter((layer) => (counts[layer] ?? 0) > 0)
    .map((layer) => {
      const count = counts[layer] ?? 0;
      return {
        layer,
        label: ATTRIBUTION_LABELS[layer] || layer,
        count,
        percent: Math.round((count / total) * 100),
        color: ATTRIBUTION_COLORS[layer] || "#94a3b8",
      };
    });
}

const attributionData = computed(() => {
  const counts: Record<string, number> = {};
  if (currentResult.value?.results) {
    for (const r of currentResult.value.results) {
      if (!r.passed && r.attribution?.layer) {
        const layer = r.attribution.layer;
        counts[layer] = (counts[layer] || 0) + 1;
      }
    }
  }
  const fromApi = Object.values(counts).reduce((a, b) => a + b, 0);
  if (fromApi === 0) {
    return buildAttributionRows(attributionFallback[evalRange.value]);
  }
  return buildAttributionRows(counts);
});

const failedCountDisplay = computed(() => {
  const fromRows = attributionData.value.reduce((s, i) => s + i.count, 0);
  if (fromRows > 0) return fromRows;
  return displayMetrics.value.total - displayMetrics.value.passed;
});

const failureSegments = computed(() => {
  const circumference = 314;
  const denom = failedCountDisplay.value || 1;
  let offset = 0;
  return attributionData.value.map((item) => {
    const length = (item.count / denom) * circumference;
    const segment = { color: item.color, length, offset: -offset };
    offset += length;
    return segment;
  });
});

const trendDataPoints = computed(() => {
  const data = evalWindowPresets[evalRange.value].trend;
  const width = 400;
  const height = 140;
  const padding = 40;
  const usableWidth = width - padding;
  const step = usableWidth / (data.length - 1);
  return data.map((value, idx) => ({
    x: padding + idx * step,
    y: height - (value * height)
  }));
});

const trendPoints = computed(() => {
  return trendDataPoints.value.map(p => `${p.x},${p.y}`).join(" ");
});

const currentPoint = computed(() => {
  return trendDataPoints.value[trendDataPoints.value.length - 1] || { x: 0, y: 0 };
});

const recentRuns = [
  { id: 12, mode: "Real", passRate: 92, p95: "2.1s", change: "+5%", changeClass: "positive", isCurrent: false },
  { id: 11, mode: "Real", passRate: 87, p95: "2.3s", change: "-8%", changeClass: "negative", isCurrent: false },
  { id: 10, mode: "Mock", passRate: 95, p95: "1.8s", change: "+3%", changeClass: "positive", isCurrent: true },
  { id: 9, mode: "Real", passRate: 91, p95: "2.0s", change: "+2%", changeClass: "positive", isCurrent: false }
];

function getExpected(f: any): string {
  return f.failures?.[0] || "返回正确结果";
}

function getActual(f: any): string {
  return f.attribution?.reason || "未返回预期结果";
}

async function loadLatestResult() {
  loading.value = true;
  error.value = "";
  try {
    const res = await fetch("/api/eval/latest");
    if (!res.ok) {
      if (res.status === 404 || res.status === 500) {
        error.value = "暂无评测数据";
        return;
      }
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    if (Object.keys(data).length === 0) {
      error.value = "暂无评测数据";
      return;
    }
    const summary = data.summary ?? { by_category: {}, pass_rate: 0 };
    currentResult.value = {
      ...data,
      summary,
      pass_rate: resolvePassRate({ ...data, summary }),
    };
  } catch (e: any) {
    error.value = e.message || "加载失败";
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  loadLatestResult();
});
</script>

<style scoped>
* { margin: 0; padding: 0; box-sizing: border-box; }

.eval-container {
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

.page-header h1 {
  margin-bottom: 2px;
}

.subtitle {
  font-size: 12px;
  color: #94a3b8;
}

.time-tabs {
  display: flex;
  gap: 6px;
}

.time-tabs button {
  padding: 6px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  font-size: 12px;
  font-weight: 500;
  color: #64748b;
  cursor: pointer;
  transition: all 0.15s ease;
}

.time-tabs button.active {
  background: #0d9488;
  border-color: #0d9488;
  color: #fff;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.page-header h1 {
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
}

.controls {
  display: flex;
  align-items: center;
  gap: 10px;
}

.run-selector {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 12px;
  cursor: pointer;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.2);
}

.mode-toggle {
  display: flex;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 3px;
  gap: 3px;
}

.mode-toggle button {
  padding: 5px 16px;
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  border-radius: 5px;
  cursor: pointer;
}

.mode-toggle button.active {
  background: #0d9488;
  color: white;
}

/* Quality Gates */
.gates {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin-bottom: 20px;
}

.gate {
  background: white;
  border: 2px solid #e2e8f0;
  border-radius: 10px;
  padding: 16px;
  display: flex;
  gap: 14px;
}

.gate.success {
  background: linear-gradient(135deg, #f0fdf4, #ffffff);
  border-color: #86efac;
}

.gate.warning {
  background: linear-gradient(135deg, #fef3c7, #ffffff);
  border-color: #fbbf24;
}

.gate-icon {
  width: 44px;
  height: 44px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  flex-shrink: 0;
}

.gate.success .gate-icon {
  background: #dcfce7;
  color: #16a34a;
}

.gate.warning .gate-icon {
  background: #fed7aa;
  color: #ea580c;
}

.gate-content {
  flex: 1;
}

.gate-label {
  font-size: 11px;
  color: #64748b;
  margin-bottom: 6px;
}

.gate-status {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  margin-bottom: 4px;
}

.gate.success .gate-status { color: #16a34a; }
.gate.warning .gate-status { color: #ea580c; }

.gate-value {
  font-size: 22px;
  font-weight: 800;
  color: #0f172a;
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

/* Capability */
.capability-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cap-row {
  display: grid;
  grid-template-columns: 100px 50px 1fr 50px;
  align-items: center;
  gap: 10px;
  font-size: 11px;
}

.cap-name {
  font-family: 'SF Mono', Monaco, monospace;
  color: #334155;
  font-weight: 600;
}

.cap-score {
  color: #64748b;
}

.cap-bar-bg {
  height: 6px;
  background: #f1f5f9;
  border-radius: 3px;
  overflow: hidden;
}

.cap-bar {
  height: 100%;
  background: #0d9488;
  border-radius: 3px;
}

.cap-status {
  font-weight: 700;
  text-align: right;
}

.cap-status.pass { color: #16a34a; }
.cap-status.partial { color: #f59e0b; }
.cap-status.fail { color: #ef4444; }

/* Attribution */
.attribution {
  display: flex;
  align-items: center;
  gap: 20px;
  justify-content: center;
}

.donut {
  position: relative;
  width: 140px;
  height: 140px;
}

.donut-center {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  text-align: center;
}

.donut-center .num {
  font-size: 32px;
  font-weight: 800;
  color: #0f172a;
}

.donut-center .label {
  font-size: 11px;
  color: #64748b;
}

.legend {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.legend-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.legend-row .dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
}

.legend-row .name {
  color: #334155;
  font-weight: 600;
  flex: 1;
}

.legend-row .pct {
  color: #64748b;
  font-weight: 700;
}

/* Performance */
.perf-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
}

.perf-item {
  padding: 10px;
  background: #f8fafc;
  border-radius: 8px;
}

.perf-label {
  font-size: 11px;
  color: #64748b;
  font-weight: 600;
  margin-bottom: 6px;
}

.perf-values {
  display: flex;
  gap: 10px;
  font-size: 11px;
  color: #334155;
  margin-bottom: 4px;
}

.perf-values .p50 { font-weight: 600; }
.perf-values .p95 { color: #64748b; }
.perf-values .trend-down { color: #10b981; font-weight: 700; }

.perf-status {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 6px;
  border-radius: 3px;
  display: inline-block;
}

.perf-status.ok {
  background: #d1fae5;
  color: #047857;
}

/* Failures */
.failures {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.failure-item {
  padding: 12px;
  background: #fef2f2;
  border-left: 3px solid #ef4444;
  border-radius: 6px;
}

.failure-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.failure-id {
  font-size: 11px;
  font-weight: 700;
  font-family: 'SF Mono', Monaco, monospace;
  color: #0f172a;
}

.failure-tag {
  padding: 3px 6px;
  border-radius: 4px;
  font-size: 9px;
  font-weight: 700;
  text-transform: uppercase;
  color: white;
}

.failure-tag.L1 { background: #0d9488; }
.failure-tag.L2 { background: #3b82f6; }
.failure-tag.L3 { background: #f59e0b; }
.failure-tag.L4 { background: #94a3b8; }

.failure-body {
  font-size: 11px;
  color: #64748b;
  line-height: 1.6;
}

.failure-line {
  margin-bottom: 4px;
}

.failure-line strong {
  color: #334155;
}

/* Trend */
.trend-chart svg {
  display: block;
}

.trend-info {
  margin-top: 10px;
  padding: 10px;
  background: #fef2f2;
  border-left: 3px solid #ef4444;
  border-radius: 6px;
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.trend-info .run {
  color: #64748b;
  font-weight: 600;
}

.trend-info .rate {
  font-size: 18px;
  font-weight: 800;
  color: #ef4444;
}

.trend-info .delta {
  font-weight: 700;
  padding: 3px 6px;
  border-radius: 4px;
}

.trend-info .delta.negative {
  background: #fee2e2;
  color: #dc2626;
}

/* Compare Table */
.compare-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;
}

.compare-table thead {
  border-bottom: 1px solid #e2e8f0;
}

.compare-table th {
  padding: 8px 10px;
  text-align: left;
  font-size: 10px;
  font-weight: 700;
  color: #64748b;
  text-transform: uppercase;
}

.compare-table td {
  padding: 10px;
  color: #334155;
  border-bottom: 1px solid #f1f5f9;
}

.compare-table tr.current {
  background: #f0fdf4;
}

.mode-badge {
  padding: 3px 8px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
}

.mode-badge.mock {
  background: #dbeafe;
  color: #1e40af;
}

.mode-badge.real {
  background: #ccfbf1;
  color: #0f766e;
}

.compare-table .delta {
  font-weight: 700;
}

.compare-table .delta.positive { color: #16a34a; }
.compare-table .delta.negative { color: #ef4444; }

/* Error List */
.error-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.error-row {
  display: grid;
  grid-template-columns: 100px 1fr 40px;
  align-items: center;
  gap: 10px;
  font-size: 11px;
}

.error-type {
  color: #334155;
  font-weight: 600;
}

.error-bar-bg {
  height: 18px;
  background: #f1f5f9;
  border-radius: 4px;
  overflow: hidden;
}

.error-bar {
  height: 100%;
  background: linear-gradient(90deg, #ef4444, #f87171);
  border-radius: 4px;
}

.error-count {
  font-weight: 700;
  color: #334155;
  text-align: right;
}

/* Coverage */
.coverage {
  display: flex;
  align-items: center;
  gap: 20px;
}

.coverage-ring {
  position: relative;
  width: 100px;
  height: 100px;
}

.coverage-num {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  font-size: 20px;
  font-weight: 800;
  color: #0f172a;
}

.coverage-details {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cov-row {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
}

.cov-label {
  color: #64748b;
}

.cov-val {
  font-weight: 700;
  color: #334155;
}

/* Flaky Tests */
.flaky-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.flaky-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px;
  background: #f8fafc;
  border-radius: 6px;
  font-size: 11px;
}

.flaky-name {
  font-family: 'SF Mono', Monaco, monospace;
  color: #334155;
  font-weight: 600;
}

.flaky-rate {
  font-weight: 700;
  padding: 3px 6px;
  border-radius: 4px;
}

.flaky-rate.warn {
  background: #fef3c7;
  color: #b45309;
}

.flaky-rate.ok {
  background: #d1fae5;
  color: #047857;
}

/* Quality Grid */
.quality-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
}

.quality-metric {
  text-align: center;
  padding: 12px;
  background: #f8fafc;
  border-radius: 8px;
}

.metric-icon {
  font-size: 24px;
  margin-bottom: 8px;
}

.metric-name {
  font-size: 11px;
  color: #64748b;
  font-weight: 600;
  margin-bottom: 6px;
}

.metric-value {
  font-size: 16px;
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 4px;
}

.metric-sub {
  font-size: 10px;
  color: #94a3b8;
}

/* Loading & Error */
.loading, .error {
  text-align: center;
  padding: 60px 20px;
  color: #64748b;
  font-size: 14px;
}

.error {
  color: #ef4444;
}

/* Responsive */
@media (max-width: 1600px) {
  .grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .gates {
    grid-template-columns: repeat(2, 1fr);
  }

  .quality-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (max-width: 1200px) {
  .grid {
    grid-template-columns: 1fr;
  }

  .card.span-2 {
    grid-column: span 1;
  }

  .failures {
    grid-template-columns: 1fr;
  }
}
</style>
