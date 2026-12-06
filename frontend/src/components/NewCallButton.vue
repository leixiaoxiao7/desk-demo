<template>
  <button class="new-call-button" @click="onNewCall">New Call</button>
</template>

<script setup lang="ts">
import { endSession } from "../state/session";

function onNewCall() {
  endSession("staff");
}
</script>

<style scoped>
.new-call-button {
  padding: 0.5rem 1rem;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 0.875rem;
  cursor: pointer;
}

.new-call-button:hover {
  background: #2563eb;
}
</style>
