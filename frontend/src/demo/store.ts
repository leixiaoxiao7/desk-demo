import { computed, reactive, ref } from "vue";
import {
  adminByRange,
  appointmentForPatient,
  doctorDaySummary,
  doctorSlots as initialDoctorSlots,
  initialDeskStats,
  initialQueue,
  patientById,
  patientRecentByPatient,
  rescheduleOption,
} from "./scenario";
import type {
  AdminRange,
  Appointment,
  DoctorSlot,
  QueueItem,
} from "./types";

function cloneQueue(): QueueItem[] {
  return initialQueue.map((q) => ({ ...q }));
}

function cloneDoctorSlots(): DoctorSlot[] {
  return initialDoctorSlots.map((s) => ({ ...s }));
}

export const adminRange = ref<AdminRange>("today");

export const adminSnapshot = computed(() => adminByRange[adminRange.value]);

export const queue = reactive<QueueItem[]>(cloneQueue());

export const deskStats = reactive({ ...initialDeskStats });

export const doctorSummary = reactive({ ...doctorDaySummary });

export const doctorSlots = reactive<DoctorSlot[]>(cloneDoctorSlots());

export const patientDemoId = ref("P-01");

const patientAppointment = ref<Appointment | null>(
  (() => {
    const a = appointmentForPatient("P-01");
    return a ? { ...a } : null;
  })(),
);

export const patientProfile = computed(() => patientById(patientDemoId.value));

export const patientUpcoming = computed(() => patientAppointment.value);

export const patientRecentCalls = computed(
  () => patientRecentByPatient[patientDemoId.value] ?? [],
);

export const summaryModal = ref<{ open: boolean; callId: string | null }>({
  open: false,
  callId: null,
});

export const toastMessage = ref<string | null>(null);
let toastTimer: ReturnType<typeof setTimeout> | null = null;

export function setAdminRange(r: AdminRange) {
  adminRange.value = r;
}

export function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function openCallSummary(callId: string) {
  summaryModal.value = { open: true, callId };
}

export function closeCallSummary() {
  summaryModal.value = { open: false, callId: null };
}

export function callSummaryRecord(callId: string | null) {
  if (!callId) return null;
  return adminSnapshot.value.recentCalls.find((c) => c.id === callId) ?? null;
}

export function showToast(msg: string) {
  toastMessage.value = msg;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastMessage.value = null;
  }, 2200);
}

export function takeOverQueueItem(id: string) {
  const item = queue.find((q) => q.id === id);
  if (item && item.status === "ringing") {
    item.handling = "human";
    showToast("已接手，前台人工处理中（演示）");
  }
}

export function transferToHuman(id: string) {
  const item = queue.find((q) => q.id === id);
  if (item && item.status === "held") {
    item.status = "ringing";
    item.handling = "human";
    item.waitSec = 0;
    showToast("已转人工接听（演示）");
  }
}

export function releaseHold(id: string) {
  const item = queue.find((q) => q.id === id);
  if (item && item.status === "held") {
    item.handling = "ai";
    showToast("已放回 AI 处理（演示）");
  }
}

export function markDoctorDone(slotId: string) {
  const slot = doctorSlots.find((s) => s.id === slotId);
  if (slot) {
    slot.status = "done";
    slot.statusLabel = "已完成";
    showToast("已标记完成（演示）");
  }
}

export function reschedulePatientAppointment() {
  const appt = patientAppointment.value;
  if (!appt || appt.status === "cancelled") return;
  appt.date = rescheduleOption.date;
  appt.weekday = rescheduleOption.weekday;
  appt.time = rescheduleOption.time;
  appt.status = "rescheduled";
  showToast(`已改约至 ${rescheduleOption.date} ${rescheduleOption.time}（演示）`);
}

export function cancelPatientAppointment() {
  const appt = patientAppointment.value;
  if (!appt) return;
  appt.status = "cancelled";
  showToast("预约已取消（演示）");
}

export function openDoctorReschedule(slotId: string) {
  const slot = doctorSlots.find((s) => s.id === slotId);
  if (slot) {
    slot.status = "wait";
    slot.statusLabel = "待就诊";
    showToast("已登记改约意向（演示）");
  }
}

export function resetDemoState() {
  queue.splice(0, queue.length, ...cloneQueue());
  Object.assign(deskStats, initialDeskStats);
  doctorSlots.splice(0, doctorSlots.length, ...cloneDoctorSlots());
  Object.assign(doctorSummary, doctorDaySummary);
  const a = appointmentForPatient("P-01");
  if (a) {
    patientAppointment.value = { ...a };
  }
  adminRange.value = "today";
}