<template>
  <div class="language-select">
    <label for="lang-mode">Language:</label>
    <select id="lang-mode" :value="state.langMode" @change="handleChange">
      <option value="auto">Auto</option>
      <option value="yue">粵語</option>
      <option value="en">English</option>
      <option value="zh">普通话</option>
    </select>
  </div>
</template>

<script setup lang="ts">
import { state, setLangMode } from "../state/session";
import type { LangMode } from "../protocol";

function handleChange(event: Event) {
  const target = event.target as HTMLSelectElement;
  setLangMode(target.value as LangMode);
}
</script>

<style scoped>
.language-select {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

label {
  font-size: 0.875rem;
  color: #666;
}

select {
  padding: 0.25rem 0.5rem;
  border: 1px solid #ddd;
  border-radius: 4px;
  font-size: 0.875rem;
}
</style>
