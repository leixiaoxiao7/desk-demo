<template>
  <div class="patient-tag" :class="size">
    <template v-if="identified">
      <strong class="name">{{ displayName }}</strong>
      <span v-if="preferredCall" class="call-name">（{{ preferredCall }}）</span>
      <span v-if="patientId" class="sep">·</span>
      <span v-if="patientId" class="meta">档案号 {{ patientId }}</span>
      <span v-if="phoneLast4" class="sep">·</span>
      <span v-if="phoneLast4" class="meta">尾号 {{ phoneLast4 }}</span>
    </template>
    <template v-else>
      <strong class="name unknown">未识别来电</strong>
      <span class="verify-pill">待核验身份</span>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { LiveSessionSummary, ProfileView } from "../protocol";

const props = withDefaults(
  defineProps<{
    profile: ProfileView | null;
    summary?: LiveSessionSummary | null;
    size?: "sm" | "md";
  }>(),
  { summary: null, size: "md" },
);

const displayName = computed(
  () =>
    props.profile?.name ||
    props.profile?.name_en ||
    props.summary?.patient_name ||
    "",
);

const patientId = computed(
  () => props.profile?.patient_id ?? props.summary?.patient_id ?? null,
);

const phoneLast4 = computed(() => props.summary?.phone_last4 ?? null);

const preferredCall = computed(
  () => props.profile?.preferred_call ?? props.summary?.preferred_call ?? null,
);

const identified = computed(
  () => !!(patientId.value || displayName.value),
);
</script>

<style scoped>
.patient-tag {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.15rem 0.35rem;
  line-height: 1.35;
  color: #1e293b;
}

.patient-tag.sm {
  font-size: 0.75rem;
}

.patient-tag.md {
  font-size: 0.875rem;
}

.name {
  font-weight: 600;
}

.name.unknown {
  color: #b45309;
}

.call-name {
  color: #64748b;
  font-weight: 500;
}

.sep {
  color: #94a3b8;
}

.meta {
  color: #475569;
  font-weight: 500;
}

.verify-pill {
  font-size: 0.7em;
  padding: 0.1rem 0.45rem;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-weight: 600;
}
</style>