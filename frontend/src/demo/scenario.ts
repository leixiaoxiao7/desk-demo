import type {
  AdminSnapshot,
  Appointment,
  CallRecord,
  DeskStats,
  DoctorDaySummary,
  DoctorSlot,
  PatientProfile,
  QueueItem,
} from "./types";

export const patients: PatientProfile[] = [
  { id: "P-01", name: "王女士", phoneLast4: "8821", preferredLang: "粤语" },
  { id: "P-02", name: "林先生", phoneLast4: "0417", preferredLang: "粤语" },
  { id: "P-03", name: "周女士", phoneLast4: "3390", preferredLang: "粤语" },
  { id: "P-04", name: "黄伯伯", phoneLast4: "7742", preferredLang: "普通话" },
  { id: "P-05", name: "高先生", phoneLast4: "5560", preferredLang: "English" },
  { id: "P-06", name: "郑先生", phoneLast4: "6603", preferredLang: "普通话" },
];

export const appointments: Appointment[] = [
  {
    id: "A-1209",
    patientId: "P-01",
    date: "12/09",
    weekday: "周二",
    time: "14:30",
    doctor: "陈医生",
    dept: "内科复诊",
    clinic: "尖沙咀诊所",
    room: "3 号诊室",
    status: "confirmed",
  },
];

const callRecords: CallRecord[] = [
  {
    id: "C-1042",
    patientId: "P-01",
    timeAgo: "12 分钟前",
    lang: "粤语",
    topic: "预约内科复诊",
    handler: "ai",
    result: "success",
    durationSec: 72,
    summary: "王女士来电预约陈医生内科复诊，AI 已确认 12/09 14:30 时段。",
    dialogueSnippet: [
      "用户：我想预约陈医生复诊。",
      "AI：可以为您安排 12 月 9 日周二 14:30，尖沙咀诊所 3 号诊室。",
      "用户：好，确认。",
    ],
  },
  {
    id: "C-1038",
    patientId: "P-02",
    timeAgo: "16 分钟前",
    lang: "粤语",
    topic: "高血压复诊咨询",
    handler: "ai",
    result: "success",
    durationSec: 58,
    summary: "林先生咨询血压用药，AI 记录主诉并写入预问诊摘要供医生查看。",
    dialogueSnippet: [
      "用户：我血压上次量偏高。",
      "AI：已记录，明天门诊时陈医生会结合记录为您调整。",
    ],
  },
  {
    id: "C-1031",
    patientId: "P-03",
    timeAgo: "23 分钟前",
    lang: "粤语",
    topic: "改约牙科",
    handler: "ai",
    result: "success",
    durationSec: 84,
    summary: "周女士想把周四牙科改到下周二，AI 已完成改约建议并待前台确认写入。",
  },
  {
    id: "C-1025",
    patientId: "P-04",
    timeAgo: "29 分钟前",
    lang: "普通话",
    topic: "咨询疫苗",
    handler: "human",
    result: "failed",
    durationSec: 31,
    summary: "黄伯伯咨询儿童疫苗，AI 识别需转人工，通话未在端内完成预约。",
  },
  {
    id: "C-1019",
    patientId: "P-05",
    timeAgo: "35 分钟前",
    lang: "English",
    topic: "Reschedule follow-up",
    handler: "ai",
    result: "success",
    durationSec: 44,
    summary: "Patient requested to move follow-up; AI offered next available slot.",
  },
];

export const adminByRange: Record<"today" | "7d" | "30d", AdminSnapshot> = {
  today: {
    kpi: {
      callsToday: 248,
      answeredRate: 98.4,
      autoCompleteRate: 86,
      handedOff: 35,
      handedOffPct: 14,
      firstReplySec: 0.9,
    },
    mix: { yue: 52, zh: 20, en: 28 },
    trend: [
      { day: "一", auto: 178, handedOff: 32 },
      { day: "二", auto: 192, handedOff: 34 },
      { day: "三", auto: 165, handedOff: 28 },
      { day: "四", auto: 201, handedOff: 38 },
      { day: "五", auto: 214, handedOff: 41 },
      { day: "六", auto: 138, handedOff: 26 },
      { day: "日", auto: 213, handedOff: 35 },
    ],
    recentCalls: callRecords,
  },
  "7d": {
    kpi: {
      callsToday: 1680,
      answeredRate: 97.8,
      autoCompleteRate: 85,
      handedOff: 252,
      handedOffPct: 15,
      firstReplySec: 1.0,
    },
    mix: { yue: 51, zh: 21, en: 28 },
    trend: [
      { day: "一", auto: 178, handedOff: 32 },
      { day: "二", auto: 192, handedOff: 34 },
      { day: "三", auto: 165, handedOff: 28 },
      { day: "四", auto: 201, handedOff: 38 },
      { day: "五", auto: 214, handedOff: 41 },
      { day: "六", auto: 138, handedOff: 26 },
      { day: "日", auto: 213, handedOff: 35 },
    ],
    recentCalls: callRecords,
  },
  "30d": {
    kpi: {
      callsToday: 7120,
      answeredRate: 97.2,
      autoCompleteRate: 84,
      handedOff: 1140,
      handedOffPct: 16,
      firstReplySec: 1.1,
    },
    mix: { yue: 50, zh: 22, en: 28 },
    trend: [
      { day: "一", auto: 178, handedOff: 32 },
      { day: "二", auto: 192, handedOff: 34 },
      { day: "三", auto: 165, handedOff: 28 },
      { day: "四", auto: 201, handedOff: 38 },
      { day: "五", auto: 214, handedOff: 41 },
      { day: "六", auto: 138, handedOff: 26 },
      { day: "日", auto: 213, handedOff: 35 },
    ],
    recentCalls: callRecords,
  },
};

export const initialQueue: QueueItem[] = [
  {
    id: "Q-001",
    patientId: "P-01",
    phoneLast4: "8821",
    lang: "粤语",
    intent: "预约内科复诊",
    status: "ringing",
    waitSec: 3,
    handling: "ai",
  },
  {
    id: "Q-002",
    patientId: "P-02",
    phoneLast4: "0417",
    lang: "粤语",
    intent: "改约",
    status: "held",
    waitSec: 42,
    handling: "suggest_human",
  },
  {
    id: "Q-003",
    patientId: "P-03",
    phoneLast4: "3390",
    lang: "粤语",
    intent: "改约牙科",
    status: "queued",
    waitSec: 0,
    position: 1,
    handling: "ai",
  },
  {
    id: "Q-004",
    patientId: "P-06",
    phoneLast4: "6603",
    lang: "普通话",
    intent: "咨询疫苗",
    status: "queued",
    waitSec: 0,
    position: 2,
    handling: "ai",
  },
];

export const initialDeskStats: DeskStats = {
  inProgress: 1,
  completed: 42,
  autoCompleted: 36,
  handedOff: 6,
};

export const doctorDaySummary: DoctorDaySummary = {
  appointmentsTotal: 12,
  previsitDone: 10,
  riskFlags: 2,
  minutesSaved: 60,
};

export const doctorSlots: DoctorSlot[] = [
  {
    id: "S-01",
    time: "09:00",
    patientId: "P-06",
    complaint: "咳嗽 3 天，有痰",
    status: "done",
    statusLabel: "已完成",
    previsitDone: true,
    aiBrief: "患者主诉咳嗽 3 天、黄痰，无发热；既往哮喘史。AI 已确认其上周来过门诊。",
    aiBriefSource: { timeAgo: "前天 16:20", lang: "粤语" },
    suggestions: ["开具止咳化痰 7 天量", "建议多喝水，7 天后复诊", "如发热 >38.5℃ 急诊"],
    risks: ["哮喘史"],
  },
  {
    id: "S-02",
    time: "09:30",
    patientId: "P-02",
    complaint: "血压复查",
    status: "now",
    statusLabel: "就诊中",
    previsitDone: true,
    aiBrief: "高血压复诊，上周自测 152/95，要求调整用药。",
    aiBriefSource: { timeAgo: "昨天 17:42", lang: "粤语" },
    suggestions: ["复测血压", "如仍偏高加用氨氯地平", "2 周后复测"],
    risks: [],
  },
  {
    id: "S-03",
    time: "10:00",
    patientId: "P-03",
    complaint: "头晕 1 周",
    status: "wait",
    statusLabel: "待就诊",
    previsitDone: true,
    aiBrief: "本次来电主要为改约牙科，未提新症状；头晕为档案备注。",
    aiBriefSource: { timeAgo: "23 分钟前", lang: "粤语" },
    suggestions: ["确认新时段 12/09 14:30", "必要时测量血压"],
    risks: [],
  },
  {
    id: "S-04",
    time: "10:30",
    patientId: "P-04",
    complaint: "失眠 2 周",
    status: "wait",
    statusLabel: "待就诊",
    previsitDone: true,
    aiBrief: "72 岁，近 2 周入睡困难，担心用药依赖；无抑郁自伤表述。",
    aiBriefSource: { timeAgo: "29 分钟前", lang: "普通话" },
    suggestions: ["先建议睡眠卫生", "必要时短期非苯二氮䓬类", "复诊 4 周"],
    risks: ["老年", "失眠评估"],
  },
  {
    id: "S-05",
    time: "11:00",
    patientId: "P-05",
    complaint: "胃痛",
    status: "late",
    statusLabel: "迟到",
    previsitDone: false,
    aiBrief: "Patient called to postpone; mild epigastric pain, no red flags reported.",
    aiBriefSource: { timeAgo: "35 分钟前", lang: "English" },
    suggestions: ["改约下周", "保留既往处方"],
    risks: [],
  },
];

export function patientCalls(patientId: string): CallRecord[] {
  return callRecords.filter((c) => c.patientId === patientId);
}

export function patientById(id: string): PatientProfile | undefined {
  return patients.find((p) => p.id === id);
}

export function appointmentForPatient(patientId: string): Appointment | undefined {
  return appointments.find((a) => a.patientId === patientId && a.status !== "cancelled");
}

/** Patient home「最近通话」—与大盘记录叙事一致，条目不必全部出现在大盘表 */
export const patientRecentByPatient: Record<
  string,
  { id: string; topic: string; timeAgo: string; lang: import("./types").Lang; result: import("./types").CallResult }[]
> = {
  "P-01": [
    { id: "H-01", topic: "预约陈医生复诊", timeAgo: "昨天 18:02", lang: "粤语", result: "success" },
    { id: "H-02", topic: "查询体检报告", timeAgo: "11/28", lang: "粤语", result: "success" },
  ],
};

/** Alternate slot for local reschedule demo */
export const rescheduleOption = {
  date: "12/12",
  weekday: "周五",
  time: "10:00",
};