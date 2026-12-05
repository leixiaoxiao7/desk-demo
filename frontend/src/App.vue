<template>
  <div class="app-frame">
    <nav class="screen-nav">
      <span class="brand">VoiceDesk</span>
      <a
        v-for="item in screens"
        :key="item.hash"
        :href="'#' + item.hash"
        :class="{ active: currentHash === item.hash }"
      >{{ item.label }}</a>
    </nav>

    <p v-if="loadError" class="screen-error">这个页面渲染失败：{{ loadError }}</p>

    <div class="screen-body">
      <component :is="currentView" :key="currentHash" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onErrorCaptured, onMounted, onUnmounted, ref, shallowRef, type Component } from "vue";
import AdminView from "./views/AdminView.vue";
import DoctorView from "./views/DoctorView.vue";
import ReceptionistView from "./views/ReceptionistView.vue";
import PatientView from "./views/PatientView.vue";
import DeskView from "./views/DeskView.vue";
import StaffView from "./views/StaffView.vue";
import EvalView from "./views/EvalView.vue";

const screens = [
  { hash: "/admin", label: "运营大盘" },
  { hash: "/doctor", label: "医生" },
  { hash: "/reception", label: "前台" },
  { hash: "/patient", label: "病人" },
  { hash: "/desk", label: "语音通话" },
  { hash: "/staff", label: "员工总览" },
  { hash: "/eval", label: "评测" },
] as const;

const views: Record<string, Component> = {
  "/admin": AdminView,
  "/doctor": DoctorView,
  "/reception": ReceptionistView,
  "/patient": PatientView,
  "/desk": DeskView,
  "/staff": StaffView,
  "/eval": EvalView,
};

const currentHash = ref("/admin");
const currentView = shallowRef<Component>(AdminView);
const loadError = ref("");

function updateView() {
  const hash = window.location.hash.slice(1);
  const next = views[hash] ? hash : "/admin";
  currentHash.value = next;
  currentView.value = views[next];
  loadError.value = "";
  if (window.location.hash !== `#${next}`) {
    history.replaceState(null, "", `#${next}`);
  }
}

updateView();

onErrorCaptured((err) => {
  loadError.value = err instanceof Error ? err.message : String(err);
  return false;
});

onMounted(() => {
  window.addEventListener("hashchange", updateView);
});
onUnmounted(() => {
  window.removeEventListener("hashchange", updateView);
});
</script>

<style>
.app-frame {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--bg);
  color: var(--text);
}

.screen-nav {
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 12px;
  height: 44px;
  background: #0b3f3b;
  color: #d7e8e6;
  overflow-x: auto;
}

.screen-nav .brand {
  font-weight: 700;
  margin-right: 12px;
  white-space: nowrap;
}

.screen-nav a {
  color: #d7e8e6;
  text-decoration: none;
  font-size: 13px;
  padding: 6px 10px;
  border-radius: 8px;
  white-space: nowrap;
}

.screen-nav a.active,
.screen-nav a:hover {
  background: rgba(255, 255, 255, 0.14);
  color: #fff;
}

.screen-body {
  flex: 1;
  min-height: 0;
  position: relative;
}

.screen-body > * {
  position: absolute;
  inset: 0;
  overflow: auto;
}

.screen-error {
  flex: none;
  margin: 0;
  padding: 10px 14px;
  background: var(--err-soft);
  color: #991b1b;
}
</style>
