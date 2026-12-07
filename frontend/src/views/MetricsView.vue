<template>
  <div class="metrics-panel">
    <h3>延迟指标</h3>
    <p v-if="error" class="metrics-error">{{ error }}</p>

    <div class="metrics-grid">
      <div class="metric">
        <span class="label">P50 延迟</span>
        <span class="value">{{ stats.total.p50_ms }}ms</span>
      </div>

      <div class="metric">
        <span class="label">P95 延迟</span>
        <span
          class="value"
          :class="{ warning: stats.total.p95_ms > 1200 }"
        >
          {{ stats.total.p95_ms }}ms
        </span>
      </div>

      <div class="metric">
        <span class="label">样本数</span>
        <span class="value">{{ stats.total.sample_count }}</span>
      </div>

      <div class="metric">
        <span class="label">打断响应 P95</span>
        <span
          class="value"
          :class="{ warning: stats.barge_in.p95_ms > 300 }"
        >
          {{ stats.barge_in.p95_ms }}ms
        </span>
      </div>
    </div>

    <div class="breakdown">
      <h4>环节分解（P50）</h4>
      <div class="breakdown-item">
        <span>ASR</span>
        <span>{{ stats.breakdown.asr_p50 }}ms</span>
      </div>
      <div class="breakdown-item">
        <span>LLM</span>
        <span>{{ stats.breakdown.llm_p50 }}ms</span>
      </div>
      <div class="breakdown-item">
        <span>TTS</span>
        <span>{{ stats.breakdown.tts_p50 }}ms</span>
      </div>
      <div class="breakdown-item">
        <span>打断（{{ stats.barge_in.sample_count }} 次）</span>
        <span>{{ stats.barge_in.p50_ms }}ms</span>
      </div>
    </div>

    <button type="button" class="refresh-btn" @click="refreshStats">刷新数据</button>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";

interface LatencyStats {
  total: {
    p50_ms: number;
    p95_ms: number;
    sample_count: number;
  };
  breakdown: {
    asr_p50: number;
    llm_p50: number;
    tts_p50: number;
  };
  barge_in: {
    p50_ms: number;
    p95_ms: number;
    sample_count: number;
  };
}

const emptyStats = (): LatencyStats => ({
  total: { p50_ms: 0, p95_ms: 0, sample_count: 0 },
  breakdown: { asr_p50: 0, llm_p50: 0, tts_p50: 0 },
  barge_in: { p50_ms: 0, p95_ms: 0, sample_count: 0 },
});

const stats = ref<LatencyStats>(emptyStats());
const error = ref("");
let timer: ReturnType<typeof setInterval> | null = null;

async function refreshStats() {
  try {
    const res = await fetch("/api/staff/latency-stats");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    stats.value = await res.json();
    error.value = "";
  } catch (err) {
    error.value = "延迟数据暂时拿不到";
    console.error("[MetricsPanel] Failed to fetch stats:", err);
  }
}

onMounted(() => {
  void refreshStats();
  timer = setInterval(() => {
    void refreshStats();
  }, 10000);
});

onUnmounted(() => {
  if (timer !== null) clearInterval(timer);
});
</script>

<style scoped>
.metrics-panel {
  padding: 20px;
  background: #f9fafb;
  border-radius: 8px;
}

.metrics-error {
  color: #b91c1c;
  margin: 0 0 12px;
}

.metrics-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.metric {
  background: white;
  padding: 16px;
  border-radius: 6px;
  text-align: center;
}

.metric .label {
  display: block;
  font-size: 14px;
  color: #6b7280;
  margin-bottom: 8px;
}

.metric .value {
  display: block;
  font-size: 32px;
  font-weight: bold;
  color: #111827;
}

.metric .value.warning {
  color: #ef4444;
}

.breakdown {
  background: white;
  padding: 16px;
  border-radius: 6px;
  margin-bottom: 16px;
}

.breakdown h4 {
  margin: 0 0 12px 0;
  font-size: 16px;
  color: #111827;
}

.breakdown-item {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid #e5e7eb;
}

.breakdown-item:last-child {
  border-bottom: none;
}

.refresh-btn {
  width: 100%;
  padding: 12px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  font-size: 16px;
}

.refresh-btn:hover {
  background: #2563eb;
}
</style>
