export type Lang = "粤语" | "普通话" | "English";
export type CallResult = "success" | "failed";
export type Handler = "ai" | "human";

export interface PatientProfile {
  id: string;
  name: string;
  phoneLast4: string;
  preferredLang: Lang;
}

export interface Appointment {
  id: string;
  patientId: string;
  date: string;
  weekday: string;
  time: string;
  doctor: string;
  dept: string;
  clinic: string;
  room: string;
  status: "confirmed" | "rescheduled" | "cancelled";
}

export interface CallRecord {
  id: string;
  patientId: string;
  timeAgo: string;
  lang: Lang;
  topic: string;
  handler: Handler;
  result: CallResult;
  durationSec: number;
  summary: string;
  dialogueSnippet?: string[];
}

export interface QueueItem {
  id: string;
  patientId?: string;
  phoneLast4: string;
  lang: Lang;
  intent: string;
  status: "ringing" | "held" | "queued";
  waitSec: number;
  position?: number;
  handling: "ai" | "suggest_human" | "human";
}

export interface DeskStats {
  inProgress: number;
  completed: number;
  autoCompleted: number;
  handedOff: number;
}

export interface Kpi {
  callsToday: number;
  answeredRate: number;
  autoCompleteRate: number;
  handedOff: number;
  handedOffPct: number;
  firstReplySec: number;
}

export interface TrendPoint {
  day: string;
  auto: number;
  handedOff: number;
}

export interface LangMix {
  yue: number;
  zh: number;
  en: number;
}

export interface DoctorSlot {
  id: string;
  time: string;
  patientId: string;
  complaint: string;
  status: "done" | "now" | "wait" | "late";
  statusLabel: string;
  previsitDone: boolean;
  aiBrief: string;
  aiBriefSource: { timeAgo: string; lang: Lang };
  suggestions: string[];
  risks: string[];
}

export type AdminRange = "today" | "7d" | "30d";

export interface AdminSnapshot {
  kpi: Kpi;
  mix: LangMix;
  trend: TrendPoint[];
  recentCalls: CallRecord[];
}

export interface DoctorDaySummary {
  appointmentsTotal: number;
  previsitDone: number;
  riskFlags: number;
  minutesSaved: number;
}