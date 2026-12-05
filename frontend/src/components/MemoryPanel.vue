<template>
  <div class="memory-panel">
    <h3>Memory</h3>

    <div v-if="profileMemories.length === 0 && softMemories.length === 0" class="empty-state">
      No memories yet
    </div>

    <div v-if="profileMemories.length > 0" class="memory-section">
      <h4>Profile & Family</h4>
      <div v-for="mem in profileMemories" :key="mem.item_id" class="memory-item">
        <div class="memory-text">{{ mem.text }}</div>
        <button class="btn-delete" @click="handleDelete(mem.item_id)" title="Delete">×</button>
      </div>
    </div>

    <div v-if="softMemories.length > 0" class="memory-section">
      <h4>Preferences</h4>
      <div v-for="mem in softMemories" :key="mem.item_id" class="memory-item">
        <div class="memory-text">{{ mem.text }}</div>
        <button class="btn-delete" @click="handleDelete(mem.item_id)" title="Delete">×</button>
      </div>
    </div>

    <button v-if="state.memory.length > 0" class="btn-delete-all" @click="handleDeleteAll">
      Delete All
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { state, deleteMemory } from "../state/session";

const profileMemories = computed(() => {
  return state.memory
    .filter((m) => m.kind === "profile" || m.kind === "family")
    .map((m) => ({ item_id: m.kind === "profile" ? `profile:${m.item_id}` : `family:${m.item_id}`, text: m.text }));
});

const softMemories = computed(() => {
  return state.memory
    .filter((m) => m.kind === "soft")
    .map((m) => ({ item_id: `soft:${m.item_id}`, text: m.text }));
});

function handleDelete(itemId: string) {
  if (confirm(`Delete this memory?`)) {
    deleteMemory(itemId);
  }
}

function handleDeleteAll() {
  if (confirm("Delete ALL memories? This cannot be undone.")) {
    deleteMemory("all");
  }
}
</script>

<style scoped>
.memory-panel {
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

h4 {
  margin: 0.5rem 0;
  font-size: 0.875rem;
  color: #64748b;
  font-weight: 600;
}

.empty-state {
  text-align: center;
  color: #999;
  padding: 1rem;
  font-size: 0.875rem;
}

.memory-section {
  margin-bottom: 1rem;
}

.memory-item {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 0.5rem;
  margin: 0.25rem 0;
  background: #f8fafc;
  border-radius: 4px;
  gap: 0.5rem;
}

.memory-text {
  flex: 1;
  font-size: 0.875rem;
  color: #475569;
}

.btn-delete {
  background: none;
  border: none;
  color: #ef4444;
  font-size: 1.25rem;
  cursor: pointer;
  padding: 0 0.25rem;
  line-height: 1;
}

.btn-delete:hover {
  color: #dc2626;
}

.btn-delete-all {
  width: 100%;
  padding: 0.5rem;
  margin-top: 0.5rem;
  background: #fef2f2;
  color: #dc2626;
  border: 1px solid #fecaca;
  border-radius: 4px;
  cursor: pointer;
  font-size: 0.875rem;
}

.btn-delete-all:hover {
  background: #fee2e2;
}
</style>
