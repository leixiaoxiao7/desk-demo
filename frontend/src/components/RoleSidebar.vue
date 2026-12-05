<template>
  <!-- Shared left sidebar for desktop roles (Admin / Doctor / Receptionist). -->
  <aside class="vd-sidebar">
    <div class="brand">
      VoiceDesk
      <small>{{ subtitle }}</small>
    </div>
    <nav class="vd-nav">
      <button
        v-for="item in items"
        :key="item.key"
        :class="{ active: item.key === active }"
        @click="go(item.hash)"
      >
        <span class="icon">{{ item.icon }}</span>
        <span>{{ item.label }}</span>
      </button>
    </nav>
  </aside>
</template>

<script setup lang="ts">
interface NavItem {
  key: string;
  label: string;
  icon: string;
  hash: string;
}

defineProps<{
  subtitle: string;
  active: string;
  items: NavItem[];
}>();

function go(hash: string) {
  window.location.hash = hash;
}
</script>
