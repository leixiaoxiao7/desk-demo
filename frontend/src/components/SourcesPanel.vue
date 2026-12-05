<template>
  <div class="sources-panel">
    <h3>Sources</h3>

    <!-- Primary: state.sources -->
    <div v-if="state.sources.length > 0">
      <div v-for="source in state.sources" :key="source.label" class="source-item">
        <div class="source-header">
          <span class="source-label">{{ source.label }}</span>
          <span class="source-score">{{ (source.score * 100).toFixed(0) }}%</span>
        </div>
        <div class="source-title">{{ source.title }}</div>
        <div class="source-snippet">{{ source.snippet }}</div>
        <div class="source-doc">{{ source.doc_id }}</div>
      </div>
    </div>

    <!-- Fallback: source labels from conversation -->
    <div v-else-if="conversationLabels.length > 0" class="labels-fallback">
      <div class="fallback-note">Source labels from conversation:</div>
      <div class="label-list">
        <span v-for="label in conversationLabels" :key="label" class="label-badge">{{ label }}</span>
      </div>
    </div>

    <!-- Empty state -->
    <div v-else class="empty-state">
      Knowledge base citations appear after T16 (full pipeline with search_knowledge tool)
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { state } from "../state/session";

const conversationLabels = computed(() => {
  const labels = new Set<string>();
  for (const msg of state.conversation) {
    if (msg.role === "assistant" && msg.sourceLabels) {
      msg.sourceLabels.forEach((label) => labels.add(label));
    }
  }
  return Array.from(labels).sort();
});
</script>

<style scoped>
.sources-panel {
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
  line-height: 1.5;
}

.labels-fallback {
  padding: 1rem;
}

.fallback-note {
  font-size: 0.875rem;
  color: #64748b;
  margin-bottom: 0.5rem;
}

.label-list {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.label-badge {
  font-size: 0.75rem;
  padding: 0.25rem 0.5rem;
  background: #cbd5e1;
  color: #475569;
  border-radius: 4px;
  font-weight: 500;
}

.source-item {
  padding: 0.75rem;
  margin: 0.5rem 0;
  background: #f8fafc;
  border-left: 3px solid #3b82f6;
  border-radius: 4px;
}

.source-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 0.5rem;
}

.source-label {
  font-weight: 600;
  color: #3b82f6;
  font-size: 0.75rem;
}

.source-score {
  font-size: 0.75rem;
  color: #64748b;
}

.source-title {
  font-weight: 500;
  color: #1e293b;
  margin-bottom: 0.25rem;
  font-size: 0.875rem;
}

.source-snippet {
  font-size: 0.875rem;
  color: #475569;
  margin-bottom: 0.5rem;
}

.source-doc {
  font-size: 0.75rem;
  color: #94a3b8;
  font-family: monospace;
}
</style>
