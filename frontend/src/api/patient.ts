/**
 * Patient portal data: profile, family and appointments read from the backend
 * (`/api/patient/...`). Shared module state so every view shows the same data.
 */

import { ref } from "vue";

export interface FamilyMember {
  relation: string;
  name_zh: string | null;
  name_en: string | null;
  proxy_confirmed: boolean;
}

export interface PatientProfile {
  patient_id: string;
  preferred_call: string | null;
  name_zh: string | null;
  name_en: string | null;
  phone_masked: string | null;
  lang_pref: string | null;
  consent_memory: boolean;
  family: FamilyMember[];
  stats: { upcoming: number; past: number; cancelled: number };
}

export interface PatientAppointment {
  ref: string;
  start: string;
  status: "booked" | "cancelled";
  /** "seed" = clinic record, "assistant" = booked by the AI agent. */
  created_by: "seed" | "assistant";
  relation: string | null;
  patient_name: string;
  doctor_name: string;
  branch_name: string;
  service_name: string;
  branch_address: string | null;
  is_upcoming: boolean;
}

export const patientRecord = ref<PatientProfile | null>(null);
export const patientAppointments = ref<PatientAppointment[]>([]);
export const patientDataLoading = ref(false);
export const patientDataError = ref<string | null>(null);

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return (await res.json()) as T;
}

/**
 * Load profile and appointments for a patient. On failure the previously
 * loaded data is kept and the error is exposed through `patientDataError`.
 */
export async function loadPatientData(patientId: string): Promise<void> {
  const base = `/api/patient/${encodeURIComponent(patientId)}`;
  patientDataLoading.value = true;

  try {
    const [profile, appointments] = await Promise.all([
      fetchJson<PatientProfile>(base),
      fetchJson<{ items: PatientAppointment[] }>(`${base}/appointments`),
    ]);
    patientRecord.value = profile;
    patientAppointments.value = appointments.items;
    patientDataError.value = null;
  } catch (err) {
    patientDataError.value = err instanceof Error ? err.message : String(err);
    console.warn("[PatientAPI] Failed to load patient data:", err);
  } finally {
    patientDataLoading.value = false;
  }
}
