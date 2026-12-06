<template>
  <div id="app">
    <DeskView v-if="currentView === 'desk'" />
    <StaffView v-else-if="currentView === 'staff'" />
    <EvalView v-else-if="currentView === 'eval'" />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from "vue";
import DeskView from "./views/DeskView.vue";
import StaffView from "./views/StaffView.vue";
import EvalView from "./views/EvalView.vue";

const currentView = ref("desk");

function updateView() {
  const hash = window.location.hash.slice(1); // Remove #
  if (hash === "/staff") {
    currentView.value = "staff";
  } else if (hash === "/eval") {
    currentView.value = "eval";
  } else {
    currentView.value = "desk";
  }
}

onMounted(() => {
  updateView();
  window.addEventListener("hashchange", updateView);
});

onUnmounted(() => {
  window.removeEventListener("hashchange", updateView);
});
</script>

<style>
* {
  box-sizing: border-box;
}

body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}

#app {
  width: 100%;
  height: 100vh;
  overflow: hidden;
}
</style>
