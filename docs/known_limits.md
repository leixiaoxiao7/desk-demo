# Known Limits

## Booking for family not in CONFIRMED PROFILE (2026-12-07)

`skills/booking.md` 的 "Must not" 写着：不要为不在档案的家人预约，应先提议
保存（propose_profile_update）或以 `for_whom="other"` 预约。而
`resolve_booking_party`（tools.py）实际允许 `for_whom="family"` + 显式
`patient_name` 直接预约不在档案的家人（联系电话回填为来电者，relation
缺省时降级为 `"other"`）。两者存在张力：代码行为是有意的（语音流程中
"帮我老公李大约体检"必须能一次走完，见 2026-12-07 生产事故），SOP 文案
未同步。如诊所要求第三方预约必须留本人电话，需要改 SOP 并让 LLM 收集
联系电话，再移除 other/family 路径的来电者电话回填。

## 第三方预约的联系电话 (2026-12-07)

`for_whom="other"` 未提供电话时回填来电者电话（来电者即联系人）。这是
业务取舍：语音场景无法让来电者报出第三方手机号。已识别来电者
（patient is None）时不回填，仍要求电话。

## trace.tool_calls (2026-12-07)

工具调用参数/结果（phone 脱敏）从本修复起才写入 traces 表；历史 trace
的 `tool_calls` 为空数组，排查旧会话只能看 spans 的 error_code。

## Router flow fallback (2026-12-07)

路由最终 fallback 会延续 ≤5 回合内的服务流程技能
（booking/manage_appointment/profile），而非一律 clinic_faq
（§7.5 级联末端的有意调整）。`last_service_skill` 为内存态，服务重启后
丢失；超过 5 回合或终端路由后不再延续。
