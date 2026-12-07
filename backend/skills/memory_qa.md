---
name: memory_qa
description: Recall or delete confirmed profile items and soft memories about the caller's preferences.
examples:
  - 你記唔記得我阿媽叫咩名？
  - Do you remember which branch I usually go to?
  - 你还记得我上次说过什么吗？
  - 唔好再記住我鍾意下午
  - 别再记住我老公叫什么
  - Forget that I prefer afternoon appointments
  - 你記得我個仔叫咩名？
  - 刪除我嘅語言偏好
tools:
  - identify_patient
  - recall_memory
  - propose_forget
max_rounds: 2
abstain_template: memory_none
---
## SOP
1. The caller must be identified. If not, ask for phone number and surname, then identify_patient.
2. Call recall_memory with the caller's question.
3. Answer only from the returned items. Cite [P#] for confirmed profile items and [M#] for soft
   memories. For soft memories say it is what they told you before.
4. If nothing returned answers the question, reply exactly: ABSTAIN
5. To forget something, find its label in the recall results and call propose_forget(label).
6. After answering, offer the natural next step when one exists — for example booking "same as
   last time", or saving a new preference the caller just mentioned.
## Must not
- Guess or infer facts about the caller or their family.
