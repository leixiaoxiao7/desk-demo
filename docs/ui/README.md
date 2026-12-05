# VoiceDesk UI — 4 角色设计

> 桌面端 1440×900，病人端 390×844 手机 Web。主色 teal `#0f766e`，浅色系，左栏深青侧栏，圆角 12px，Inter / SF Pro 字体。

## 设计稿（高保真）

| 文件 | 角色 | 关键信息 |
|---|---|---|
| `roles/admin.jpg` | 医院后台 Admin | 4 KPI（今日通话 / 预约成功 / 平均时长 / 成功率）、7 日通话与预约趋势、三语占比 donut、系统健康（ASR/LLM/TTS/Embedding 延迟 + 失败率 + 告警）、最近通话明细表 |
| `roles/doctor.jpg` | 医生 Doctor | 左侧今日时段列表（姓名 + 主诉 + 状态 pill），右侧选中患者详情、AI 通话摘要、AI 建议处置、风险标记、确认诊断 / 修改处方 / 改约 |
| `roles/receptionist.jpg` | 前台 Receptionist | 左：来电队列（响铃 / 保持 / 排队三态）；中：当前通话波形 + 实时转写 + 快捷操作；右：待确认写库列表；底部：已接 / 待处理 / 转医生 / 失败 |
| `roles/patient.jpg` | 病人 Patient | 我的预约卡（时间 / 医生 / 诊室）、大圆语音按钮、快捷 chips（预约 / 改约 / 取消 / 查报告 / 地址 / 营业时间）、最近通话、底部 tab |

## 前端路由（hash，无需 vue-router）

| Hash | 页面组件 | 说明 |
|---|---|---|
| `#/admin` | `views/AdminView.vue` | 默认落地页 |
| `#/doctor` | `views/DoctorView.vue` | 医生门诊 |
| `#/reception` | `views/ReceptionistView.vue` | 前台工作台（新） |
| `#/patient` | `views/PatientView.vue` | 病人手机端 |
| `#/desk` | `views/DeskView.vue` | 原有真实通话界面 + 音频管线，原样保留 |
| `#/staff` | `views/StaffView.vue` | 保留 |
| `#/eval` | `views/EvalView.vue` | 保留 |

启动：`cd frontend && npm run dev`，然后开 `http://localhost:5173/#/admin`。

## 设计系统

样式变量集中在 `frontend/src/style.css`：

- 品牌色 `--brand: #0f766e`，深一档 `--brand-600` / `--brand-700`，浅底 `--brand-soft`
- 语义色 `--ok #10b981` / `--warn #f59e0b` / `--err #ef4444` / `--info #3b82f6`
- 中性色 `--bg #f4f7f7` / `--surface #fff` / `--border #e2e8ec` / `--text #0f172a`
- 通用类：`.vd-card` `.vd-btn`（primary / ghost / danger / sm） `.vd-pill`（ok / warn / err / info / muted） `.vd-shell` `.vd-sidebar` `.vd-main` `.vd-topbar` `.kpi-grid` `.vd-table` `.phone-shell` `.phone-tabbar`
- 通话中脉冲动画 `.calling`

## 数据接入现状

- Admin / Doctor / Receptionist 三个视图在 `onMounted` 里 fallback 调 `GET /api/staff/overview`，把 `appointments_today` 映射成列表；接口不通时用内置 demo 数据，不会白屏。
- 待补的后端端点（后续再做）：`GET /api/admin/overview`（KPI + 趋势 + 语言分布 + 系统健康）、`GET /api/doctor/today`、`GET /api/reception/queue`。
- ReceptionistView 目前是「工作台外壳」+ 静态演示数据；真实来电队列需把 `state/session.ts` 的 WS 状态接进来。

## 备份

改动前的原文件在 `backup-20261205/`：`App.vue.bak`、`style.css.bak`。