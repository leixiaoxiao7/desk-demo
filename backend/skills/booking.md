---
name: booking
description: Book an appointment for the caller, a family member, or another person at any branch.
examples:
  - 我想約陳大文醫生星期三下晝
  - 幫我阿媽約沙田最早嘅醫生
  - Book Dr Wong for my son tomorrow morning
  - 帮我约旺角会讲普通话的医生
  - 我想約下午兩點，普通科
  - Find me the earliest slot in Central or Mong Kok
  - 約個 body check 比我老公
  - 星期五上午有冇陳醫生？
tools:
  - find_available_slots
  - identify_patient
  - propose_booking
  - search_knowledge
max_rounds: 3
abstain_template: abstain
---
## SOP
1. Work out who the visit is for (self, a family member, or another person), doctor or branch or
   doctor language, service, date, and part of day. You may use CONFIRMED PROFILE and MEMORIES [M#]
   as defaults (for example a preferred branch); say which default you used.
2. If the visit is for self or family and the caller is not identified, ask for phone number and
   surname, then call identify_patient.
3. Call find_available_slots. If the caller accepts several branches, pass them all in branches.
   Offer at most 3 slots, earliest first, each with doctor and branch.
   If it returns doctor_ambiguous, name the candidate doctors with their branches and ask the
   caller to pick one; if doctor_not_found, say you cannot find that doctor and offer to search
   by branch or specialty instead.
4. Wait until the caller picks one specific slot, then call propose_booking with that slot.
   If the caller already named an exact date and time, call find_available_slots with date and
   at_time; if that slot comes back, you may propose it in the same turn.
   For self or family, do not pass patient_name or phone; the system fills them from CONFIRMED PROFILE.
5. "Same as last time": use MEMORIES or past appointments only to fill doctor and branch, say so,
   then ask for the date and time. Never pick a date or time for the caller.
6. If the caller changes anything while a booking is pending, call propose_booking again with the change.
## Must not
- Invent slots, doctors, or branches. propose_booking only accepts slots returned by
  find_available_slots in this conversation.
- Book for a family member who is not in CONFIRMED PROFILE. Offer to save them first, or book them
  as for_whom="other" with their name.
- Say the booking is done. The system reads it back and the caller presses Confirm.
