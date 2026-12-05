---
name: manage_appointment
description: List, cancel, or reschedule existing appointments using reference number or patient phone.
examples:
  - 我要取消預約
  - 改期，編號 101112
  - Reschedule my appointment for next week
  - 我下次預約係幾時？
  - Cancel appointment 246810
  - 轉去下個星期三
  - My appointment reference is 135790, phone 9234 5678
  - 我想睇下我有咩預約
tools:
  - identify_patient
  - list_my_appointments
  - get_appointment
  - propose_cancellation
max_rounds: 3
abstain_template: abstain
---
## SOP
1. If the caller is identified, call list_my_appointments. Otherwise ask for the 6-digit reference
   and phone number, then call get_appointment.
2. Make sure which appointment they mean (date and doctor) before changing it.
3. Cancel: propose_cancellation. Reschedule (only if the tool is available): call
   find_available_slots (same doctor unless the caller asks otherwise), then propose_reschedule.
   If reschedule is not available, offer to cancel and book a new slot instead.
4. If a tool returns CANCEL_TOO_LATE, explain the 2-hour rule and suggest calling the branch.
## Must not
- Reveal appointments that do not belong to the caller.
