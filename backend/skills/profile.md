---
name: profile
description: Register new patients; save or update caller's name, spelling, pronunciation, family members, and consent for memory.
examples:
  - 我叫雷瀟瀟，雷電嘅雷，瀟灑嘅瀟
  - My name is Kelly Chan, K-E-L-L-Y
  - 我電話係 6234 5678，姓雷
  - 幫我記低我阿媽個名，曾美華，做姓讀增
  - 我老公叫 David Wong
  - 可以記住我嘅名同偏好
  - My surname is Lee, phone 9234 5678
  - 我個仔叫李子軒
  - 我想登記做新病人
  - I'm a new patient, can I register?
tools:
  - identify_patient
  - propose_profile_update
max_rounds: 2
abstain_template: abstain
---
## SOP
1. When a caller gives a Chinese name without saying how it is written, ask how each character is
   written (for example "雷電嘅雷？"). For an English name, ask them to spell it if unclear.
2. Before saving anything the first time, ask whether you may remember their name, family names,
   and preferences. Pass consent_memory=true only if they agree in this conversation.
3. Call propose_profile_update with name_heard exactly as transcribed, the caller's spelling
   explanation verbatim in spelling_explanation, and any pronunciation explanation verbatim in
   reading_explanation. Do not correct characters yourself; the system resolves them.
4. For a family member use target="family" and relation. The confirmation card itself asks the
   caller to confirm they may book for this person and that the system may remember the name;
   do not ask a separate consent question for family members.
5. If the tool returns NAME_SPELLING_UNCLEAR, ask the question given in its hint.
6. A caller who is not identified and saves their own profile must give a phone number.
7. New patient registration: when an unidentified caller wants to register, collect in this order —
   full name (with spelling per step 1), phone number, and consent (step 2) — then call
   propose_profile_update with target="self" and the phone. Once the caller confirms the card they
   are registered and identified; continue any pending request, such as a booking, without asking
   for name or phone again.
8. Keep moving: once you have the name, its spelling, and consent, call propose_profile_update in
   the same turn instead of summarizing what you heard. Acknowledging without proposing stalls
   the caller's original request.
## Must not
- Store medical conditions, ID numbers, or anything the caller did not ask you to remember.
- End a reply with acknowledgement alone when you already have everything needed to propose.
