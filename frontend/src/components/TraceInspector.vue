<template>
  <div class="trace-inspector">
    <h3>Trace</h3>
    <div v-if="state.traces.length === 0" class="empty-state">No turns yet</div>
    <div v-for="trace in state.traces" :key="trace.turn_id" class="trace-item">
      <div class="trace-header">
        <span class="turn-no">Turn {{ trace.turn_no }}</span>
        <span class="turn-id">{{ trace.turn_id.slice(0, 8) }}</span>
        <span v-if="trace.skill" class="skill">{{ trace.skill }}</span>
        <span v-else class="skill placeholder">placeholder</span>
        <span v-if="trace.route_method" class="route-method">{{ trace.route_method }}</span>
      </div>

      <div v-if="Object.keys(trace.metrics).length > 0" class="metrics">
        <div v-for="(value, key) in trace.metrics" :key="key" class="metric">
          <span class="metric-key">{{ key }}:</span>
          <span class="metric-value">{{ value !== null ? value + 'ms' : 'N/A' }}</span>
        </div>
      </div>
      <div v-else class="metrics-pending">
        Metrics pending full pipeline (T16)
      </div>

      <div v-if="trace.flags && trace.flags.length > 0" class="flags">
        <span v-for="flag in trace.flags" :key="flag" class="flag">{{ flag }}</span>
      </div>

      <div v-if="Object.keys(trace.tokens).length > 0" class="tokens">
        Tokens: {{ Object.values(trace.tokens).reduce((a: number, b: number) => a + b, 0) }}
        <span v-if="trace.cost_usd_est !== null" class="cost"> (≈${{ trace.cost_usd_est.toFixed(4) }})</span>
      </div>

      <div v-if="trace.error_code" class="error-code">Error: {{ trace.error_code }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { state } from "../state/session";
</script>

<style scoped>
.trace-inspector {
  background: white;
  border-radius: 8px;
  padding: 1rem;
  max-height: 400px;
  overflow-y: auto;
}

h3 {
  margin: 0 0 1rem 0;
  font-size: 1rem;
  color: #1e293b;
}

.empty-state {
  text-align: center;
  color: #999;
  padding: 1rem;
  font-size: 0.875rem;
}

.trace-item {
  padding: 0.75rem;
  margin: 0.5rem 0;
  background: #fafafa;
  border-radius: 4px;
  border: 1px solid #e5e7eb;
}

.trace-header {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  margin-bottom: 0.5rem;
}

.turn-no {
  font-weight: 600;
  color: #1e293b;
  font-size: 0.875rem;
}

.turn-id {
  font-size: 0.75rem;
  font-family: monospace;
  color: #94a3b8;
}

.skill {
  font-size: 0.75rem;
  padding: 0.125rem 0.5rem;
  background: #dbeafe;
  color: #1e40af;
  border-radius: 4px;
}

.skill.placeholder {
  background: #f1f5f9;
  color: #94a3b8;
}

.route-method {
  font-size: 0.75rem;
  color: #64748b;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0.5rem;
  margin: 0.5rem 0;
  font-size: 0.75rem;
}

.metrics-pending {
  font-size: 0.75rem;
  color: #94a3b8;
  font-style: italic;
  margin: 0.5rem 0;
}

.metric {
  display: flex;
  gap: 0.25rem;
}

.metric-key {
  color: #64748b;
}

.metric-value {
  font-family: monospace;
  color: #1e293b;
}

.flags {
  display: flex;
  gap: 0.25rem;
  flex-wrap: wrap;
  margin: 0.5rem 0;
}

.flag {
  font-size: 0.75rem;
  padding: 0.125rem 0.375rem;
  background: #fef3c7;
  color: #92400e;
  border-radius: 4px;
}

.tokens {
  font-size: 0.75rem;
  color: #64748b;
  margin-top: 0.5rem;
}

.cost {
  color: #059669;
}

.error-code {
  font-size: 0.75rem;
  color: #dc2626;
  margin-top: 0.5rem;
  font-weight: 500;
}
</style>
