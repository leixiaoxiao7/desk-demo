<template>
  <div class="eval-view">
    <div class="header">
      <h1>Evaluation Results</h1>
      <div class="nav">
        <a href="#/">&larr; Back to Desk</a>
        <button @click="refresh" :disabled="loading">Refresh</button>
      </div>
    </div>

    <div class="content">
      <!-- Results List -->
      <div v-if="!selectedResult" class="results-list">
        <div v-if="loading" class="loading">Loading results...</div>

        <div v-else-if="error" class="error">
          <strong>Error:</strong> {{ error }}
        </div>

        <div v-else-if="results.length === 0" class="empty">
          No evaluation results found. Run <code>python -m app.eval.run</code> first.
        </div>

        <div v-else class="result-cards">
          <div
            v-for="result in results"
            :key="result.filename"
            class="result-card"
            @click="loadResult(result.filename)"
          >
            <div class="result-header">
              <span class="provider-badge" :class="result.provider">{{ result.provider }}</span>
              <span class="timestamp">{{ formatTimestamp(result.timestamp) }}</span>
            </div>
            <div class="result-stats">
              <div class="stat">
                <span class="label">Pass Rate:</span>
                <span class="value" :class="getPassClass(result.pass_rate)">
                  {{ (result.pass_rate * 100).toFixed(1) }}%
                </span>
              </div>
              <div class="stat">
                <span class="label">Cases:</span>
                <span class="value">{{ result.passed }} / {{ result.total }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Result Details -->
      <div v-else class="result-detail">
        <div class="detail-header">
          <button @click="selectedResult = null" class="back-btn">&larr; Back to list</button>
          <h2>
            {{ selectedResult.provider }} - {{ selectedResult.set }} set
            <span class="timestamp-small">{{ formatTimestamp(selectedResult.timestamp) }}</span>
          </h2>
        </div>

        <!-- Summary Stats -->
        <div class="summary-section">
          <div class="summary-card">
            <div class="summary-title">Overall</div>
            <div class="summary-stat">
              <span class="big-number" :class="getPassClass(selectedResult.passed / selectedResult.total)">
                {{ (selectedResult.passed / selectedResult.total * 100).toFixed(1) }}%
              </span>
              <span class="stat-label">{{ selectedResult.passed }} / {{ selectedResult.total }} passed</span>
            </div>
          </div>

          <div class="summary-card">
            <div class="summary-title">By Category</div>
            <div class="category-list">
              <div v-for="(stats, cat) in selectedResult.summary.by_category" :key="cat" class="category-row">
                <span class="cat-name">{{ cat }}</span>
                <span class="cat-stats">{{ stats.passed }} / {{ stats.total }}</span>
                <span class="cat-rate" :class="getPassClass(stats.passed / stats.total)">
                  {{ (stats.passed / stats.total * 100).toFixed(0) }}%
                </span>
              </div>
            </div>
          </div>

          <!-- Attribution Pie Chart (if failures exist) -->
          <div v-if="attributionData.length > 0" class="summary-card">
            <div class="summary-title">Failure Attribution</div>
            <div class="attribution-chart">
              <div v-for="item in attributionData" :key="item.layer" class="attribution-row">
                <span class="layer-badge" :class="item.layer">{{ item.layer }}</span>
                <span class="layer-label">{{ item.label }}</span>
                <span class="layer-count">{{ item.count }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Case Details -->
        <div class="cases-section">
          <h3>Test Cases</h3>
          <div class="filter-bar">
            <label>
              <input type="radio" v-model="filter" value="all" /> All ({{ selectedResult.total }})
            </label>
            <label>
              <input type="radio" v-model="filter" value="failed" /> Failed only ({{ failedCount }})
            </label>
            <label>
              <input type="radio" v-model="filter" value="passed" /> Passed only ({{ selectedResult.passed }})
            </label>
          </div>

          <div class="case-list">
            <div
              v-for="caseResult in filteredCases"
              :key="caseResult.case_id"
              class="case-row"
              :class="{ failed: !caseResult.passed }"
            >
              <div class="case-id">
                <span :class="caseResult.passed ? 'pass-icon' : 'fail-icon'">
                  {{ caseResult.passed ? '✓' : '✗' }}
                </span>
                {{ caseResult.case_id }}
              </div>
              <div v-if="!caseResult.passed" class="case-failures">
                <div v-for="(failure, idx) in caseResult.failures" :key="idx" class="failure-msg">
                  {{ failure }}
                </div>
                <div v-if="caseResult.attribution" class="attribution-tag">
                  {{ caseResult.attribution.layer }}: {{ caseResult.attribution.reason }}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";

interface ResultSummary {
  filename: string;
  timestamp: number;
  provider: string;
  set: string;
  total: number;
  passed: number;
  pass_rate: number;
}

interface DetailedResult {
  timestamp: number;
  set: string;
  provider: string;
  llm_model: string;
  total: number;
  passed: number;
  results: Array<{
    case_id: string;
    passed: boolean;
    failures: string[];
    attribution?: {
      layer: string;
      reason: string;
    };
  }>;
  summary: {
    total: number;
    passed: number;
    pass_rate: number;
    by_category: Record<string, { passed: number; total: number }>;
  };
}

const results = ref<ResultSummary[]>([]);
const selectedResult = ref<DetailedResult | null>(null);
const loading = ref(false);
const error = ref("");
const filter = ref<"all" | "failed" | "passed">("all");

const attributionData = computed(() => {
  if (!selectedResult.value) return [];

  const counts: Record<string, number> = { L1: 0, L2: 0, L3: 0, L4: 0 };
  for (const r of selectedResult.value.results) {
    if (!r.passed && r.attribution) {
      counts[r.attribution.layer] = (counts[r.attribution.layer] || 0) + 1;
    }
  }

  const labels: Record<string, string> = {
    L1: "Data/ASR",
    L2: "Routing",
    L3: "Tools/Contract",
    L4: "LLM",
  };

  return Object.entries(counts)
    .filter(([_, count]) => count > 0)
    .map(([layer, count]) => ({
      layer,
      label: labels[layer] || layer,
      count,
    }));
});

const failedCount = computed(() => {
  if (!selectedResult.value) return 0;
  return selectedResult.value.total - selectedResult.value.passed;
});

const filteredCases = computed(() => {
  if (!selectedResult.value) return [];

  const cases = selectedResult.value.results;
  if (filter.value === "failed") {
    return cases.filter((c) => !c.passed);
  } else if (filter.value === "passed") {
    return cases.filter((c) => c.passed);
  }
  return cases;
});

function formatTimestamp(ts: number): string {
  return new Date(ts).toLocaleString();
}

function getPassClass(rate: number): string {
  if (rate >= 0.9) return "good";
  if (rate >= 0.7) return "ok";
  return "poor";
}

async function refresh() {
  loading.value = true;
  error.value = "";

  try {
    const res = await fetch("/api/eval/results");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const data = await res.json();
    results.value = data.results || [];
  } catch (e: any) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function loadResult(filename: string) {
  loading.value = true;
  error.value = "";

  try {
    const res = await fetch(`/api/eval/results/${filename}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const data = await res.json();
    selectedResult.value = data;
  } catch (e: any) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  refresh();
});
</script>

<style scoped>
.eval-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f5f5f5;
}

.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem 2rem;
  background: white;
  border-bottom: 1px solid #ddd;
}

.header h1 {
  margin: 0;
  font-size: 1.5rem;
}

.nav {
  display: flex;
  gap: 1rem;
  align-items: center;
}

.nav a {
  color: #0066cc;
  text-decoration: none;
}

.nav a:hover {
  text-decoration: underline;
}

button {
  padding: 0.5rem 1rem;
  background: #0066cc;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
}

button:hover:not(:disabled) {
  background: #0052a3;
}

button:disabled {
  background: #ccc;
  cursor: not-allowed;
}

.content {
  flex: 1;
  overflow: auto;
  padding: 2rem;
}

.loading,
.error,
.empty {
  text-align: center;
  padding: 2rem;
  background: white;
  border-radius: 8px;
}

.error {
  color: #c00;
}

.result-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 1rem;
}

.result-card {
  background: white;
  border-radius: 8px;
  padding: 1rem;
  cursor: pointer;
  transition: box-shadow 0.2s;
}

.result-card:hover {
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.result-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.provider-badge {
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
}

.provider-badge.mock {
  background: #e3f2fd;
  color: #1976d2;
}

.provider-badge.real {
  background: #f3e5f5;
  color: #7b1fa2;
}

.timestamp,
.timestamp-small {
  font-size: 0.75rem;
  color: #666;
}

.result-stats {
  display: flex;
  gap: 1rem;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.stat .label {
  font-size: 0.75rem;
  color: #666;
}

.stat .value {
  font-size: 1.25rem;
  font-weight: 600;
}

.value.good {
  color: #2e7d32;
}

.value.ok {
  color: #f57c00;
}

.value.poor {
  color: #c62828;
}

.detail-header {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-bottom: 1.5rem;
}

.back-btn {
  background: #666;
}

.back-btn:hover {
  background: #444;
}

.summary-section {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 1rem;
  margin-bottom: 2rem;
}

.summary-card {
  background: white;
  border-radius: 8px;
  padding: 1.5rem;
}

.summary-title {
  font-size: 0.875rem;
  font-weight: 600;
  color: #666;
  margin-bottom: 1rem;
  text-transform: uppercase;
}

.summary-stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
}

.big-number {
  font-size: 3rem;
  font-weight: 700;
}

.stat-label {
  color: #666;
}

.category-list,
.attribution-chart {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.category-row,
.attribution-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.5rem;
  background: #f9f9f9;
  border-radius: 4px;
}

.cat-name {
  font-weight: 500;
  flex: 1;
}

.cat-stats {
  color: #666;
  margin-right: 0.5rem;
}

.cat-rate {
  font-weight: 600;
  min-width: 3rem;
  text-align: right;
}

.layer-badge {
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  min-width: 2rem;
  text-align: center;
}

.layer-badge.L1 {
  background: #ffebee;
  color: #c62828;
}

.layer-badge.L2 {
  background: #fff3e0;
  color: #ef6c00;
}

.layer-badge.L3 {
  background: #fff9c4;
  color: #f57f17;
}

.layer-badge.L4 {
  background: #e3f2fd;
  color: #1565c0;
}

.layer-label {
  flex: 1;
  margin-left: 0.5rem;
}

.layer-count {
  font-weight: 600;
}

.cases-section {
  background: white;
  border-radius: 8px;
  padding: 1.5rem;
}

.cases-section h3 {
  margin-top: 0;
}

.filter-bar {
  display: flex;
  gap: 1.5rem;
  margin-bottom: 1rem;
  padding: 0.75rem;
  background: #f9f9f9;
  border-radius: 4px;
}

.filter-bar label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  cursor: pointer;
}

.case-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.case-row {
  padding: 0.75rem;
  background: #f9f9f9;
  border-radius: 4px;
  border-left: 4px solid #4caf50;
}

.case-row.failed {
  border-left-color: #f44336;
  background: #ffebee;
}

.case-id {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-weight: 500;
  margin-bottom: 0.5rem;
}

.pass-icon {
  color: #4caf50;
  font-weight: bold;
}

.fail-icon {
  color: #f44336;
  font-weight: bold;
}

.case-failures {
  margin-left: 2rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.failure-msg {
  color: #d32f2f;
  font-size: 0.875rem;
}

.attribution-tag {
  margin-top: 0.5rem;
  padding: 0.25rem 0.5rem;
  background: #fff;
  border-radius: 4px;
  font-size: 0.75rem;
  color: #666;
  display: inline-block;
}
</style>
