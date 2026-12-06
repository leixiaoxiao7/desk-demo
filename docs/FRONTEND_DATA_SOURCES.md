# 下周前端展示的数据来源

**日期**: 2026-12-06  
**结论**: 不能只改 `backend/data/voicedesk.db`。它是后端运行库，但大部分页面不读它。

当前库内实际行数（只读查询，不是种子数据）：

| 表 | 行数 | 说明 |
|---|---:|---|
| patients | 0 | 空。姓名识别、待核对姓名都读这张表 |
| family_members | 0 | 空 |
| appointments | 7 | 全是助手写出的「陳大明」，所以运营大盘和医生页被覆盖后每行都一样 |
| handoffs | 101 | 全是 `open`。员工总览那一长串转人工来自这里 |
| action_log | 6 | 全是 `reschedule`。前端没有页面直接显示 |
| traces | 0 | 表存在，代码从不写入。Trace 在进程内存 |
| soft_memories | 0 | 空。记忆面板来自 WebSocket，不读这张表 |

另外：`python -m scripts.seed_db` 的默认路径是 `data/clinic.db`，不是 `data/voicedesk.db`。运行时配置 `DB_PATH` 默认才是 `data/voicedesk.db`。改错文件，页面不会变。

---

## 1. 五种来源

| 代号 | 来源 | 刷新后 | 改哪里才影响页面 |
|---|---|---|---|
| A | Vue 里写死的数组 | 还在（代码里） | 改对应 `.vue`，或以后改成读演示 store |
| B | `GET /api/staff/overview`、`PATCH /api/staff/handoffs/{id}` | 还在 | 改 `voicedesk.db` 的 `handoffs`、`appointments`、`patients` |
| C | WebSocket `/ws` 的会话内存 | 对话会丢；后端重启全丢 | 现在改不了库。落库方案做完后才是改库 |
| D | `backend/evalset/results/*.json` | 还在 | 改这些 JSON。当前仓库里没有结果文件，评测页是空的 |
| E | 进程内存 `_traces` | 后端重启就没 | 现在没有持久位置 |

医生名、科室名在 B 里不是库字段。接口用 `appointments.doctor_id` / `service_id` 去 `backend/data/clinic.json` 查显示名。

---

## 2. 逐页对照

### 运营大盘 `#/admin` — `AdminView.vue`

| 界面块 | 现在显示的内容 | 来源 | 改库有没有用 |
|---|---|---|---|
| 今日通话 248、预约成功 171、平均时长、成功率 | 写死 | A | 没有 |
| 三语占比 52/28/20 | 写死，圆环颜色也写死 | A | 没有 |
| 近 7 日柱状图 | 写死，而且柱高用数值当像素，会被容器截断 | A | 没有 |
| 系统健康（ASR 182ms 等） | 写死，不探测真实服务 | A | 没有 |
| 最近通话表 | 先显示写死的 5 行；`/api/staff/overview` 成功后，用今天的 `appointments` 覆盖 | A，然后 B | 有。这就是截图里每行都变成同一条预约的原因 |
| 左侧「通话记录 / 系统设置」 | 点了还是回到本页，没有数据 | — | 没有 |

### 医生 `#/doctor` — `DoctorView.vue`

| 界面块 | 来源 | 改库有没有用 |
|---|---|---|
| 左侧 5 个时段（王女士、林先生…）及 AI 摘要、建议、风险 | A。接口成功且今天有预约时，整表被 `appointments_today` 换掉，摘要变成「待生成」 | 有，而且会把写死的演示内容冲掉 |
| 确认诊断 / 修改处方 / 改约 | 按钮没有请求 | 没有 |
| 病历、候诊、排班导航 | 都指向本页 | 没有 |

### 病人 `#/patient` — `PatientView.vue`

| 界面块 | 来源 | 改库有没有用 |
|---|---|---|
| 「王女士，早上好」 | A `displayData.greetingName` | 没有 |
| 最近预约（12 月 09 日、陈医生、尖沙咀） | A。和库里的陈大明、和 `clinic.json` 的分店都对不上 | 没有 |
| 改约 / 取消 | 只 `console.log` | 没有 |
| 最近通话两条 | A | 没有 |
| 底部四个 Tab | 只有首页有样式，不切换 | 没有 |
| 连接状态、语言、对话、麦克风、待确认卡片 | C `state.*` | 现在没有。库里没有消息表 |

### 前台 `#/reception` — `ReceptionistView.vue`

| 界面块 | 来源 | 改库有没有用 |
|---|---|---|
| 响铃 / 保持 / 排队、进行中 1、已完成 42 | A | 没有 |
| 接听、转医生、结束通话 | 本地或未接后端 | 没有 |
| 实时转写、阶段、待确认、接管输入 | C | 现在没有 |
| Trace / Memory / Sources | C。右侧 Trace 读的是 `state.currentTurn` 和 `state.traces`，不是 `/api/traces` | 现在没有 |
| 队列「当前通话」高亮 | 用写死的 `call-001` 对比真实 session id，对不上，所以不会亮 | 没有 |

### 语音通话 `#/desk` — `DeskView.vue` 及 `components/*`

整页都是 C：对话、麦克风、文字、待确认卡片、记忆、来源、Trace、转人工条、连接状态。  
`/api/traces` 存在，但这个页面不用它。

### 员工总览 `#/staff` — `StaffView.vue`

整页是 B，这是唯一「改 `voicedesk.db` 就会变」的完整页面。

| 界面块 | 库表 | 现在的数据 |
|---|---|---|
| Handoff Requests | `handoffs` | 101 条 open。Resolve 会 `PATCH` 改 `status` |
| Today's Assistant Bookings | `appointments`，且 `created_by='assistant'`、日期是今天；医生/科室名来自 `clinic.json` | 7 条陳大明。若今天对不上 `start` 的日期，表是空的 |
| Names to Review | `patients`、`family_members` 里 `needs_name_review = 1` | 两张表都是 0 行，所以这块是空的 |

### 评测 `#/eval` — `EvalView.vue`

来源 D：`GET /api/eval/results` 读 `backend/evalset/results/*.json`。  
不读数据库。当前没有结果文件，页面是空状态。要有内容，得先跑评测生成 JSON，不是改 `voicedesk.db`。

---

## 3. 库里有、但下周这些页面看不到的

- `patients` / `family_members`：给语音识别和预约工具用。前端除了「待核对姓名」不显示档案。
- `soft_memories`：记忆后端是 `local` 时才会写入。当前 0 行；前端记忆面板只显示本通会话的 WebSocket 数据。
- `action_log`：确认写库的审计，没有对应页面。
- `traces` 表：空，而且没有写入代码。
- `clinic.json`、`data/kb/*.md`：助手回答诊所地址、时间和费用时用。不驱动大盘、医生页、病人外壳。
- `seed_patients.json`、`seed_appointments.json`：种子文件。默认灌进 `clinic.db`。不自动出现在运行库，也不出现在写死的页面上。
- `clinic.db`：当前有 2 个病人、1 个家人、12 条约好的预约。运行中的后端不读它。

---

## 4. 下周如果要改「看到的内容」，改哪里

| 想改的画面 | 现在改这里 | 落库方案做完之后 |
|---|---|---|
| 大盘 KPI、语言占比、趋势、系统健康 | `AdminView.vue` 里的 `kpi` / `mix` / `trend` | 仍建议用前端演示数据，不要塞进通话库 |
| 大盘「最近通话」、医生时间表 | 先去掉对 `/api/staff/overview` 的覆盖，否则改 Vue 会被库盖掉 | 演示数据和真实预约分开 |
| 病人问候、预约卡、最近通话 | `PatientView.vue` 的 `displayData` | 可改为读预约接口；对话仍走会话表 |
| 前台队列和今日统计 | `ReceptionistView.vue` 的三个队列和 `stats` | 队列仍是演示数据，除非单独做队列表 |
| 病人 / Desk / 前台的对话、待确认、记忆、Trace | 改不了库。只能当场打电话生成，刷新会丢 | 新的会话表、消息表；`traces` 改为真写入 |
| 员工转人工、今日预约、待核对姓名 | `voicedesk.db` 对应表。医生名还要在 `clinic.json` 里有这个 id | 同左，并加上会话列表接口 |
| 评测卡片 | 生成 `backend/evalset/results/*.json` | 不变，仍然不是数据库 |

---

## 5. 不要做的事

- 不要把 KPI、假队列、系统健康写进 `voicedesk.db` 来「统一数据源」。那些不是通话记录。
- 不要手改 `voicedesk.db` 来修病人页和前台页的对话。现在没有消息表，页面也不读。
- 不要只跑 `seed_db` 就期望大盘变化：默认写的是 `clinic.db`，而且大盘主体仍是写死的。
