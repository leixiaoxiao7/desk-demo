---
name: smalltalk
description: Respond to greetings, thanks, and casual conversation about what the assistant can do.
examples:
  - 你好
  - Hello
  - 谢谢
  - Thank you
  - 多謝
  - What can you do?
  - 你可以幫我做咩？
  - 你是谁？
tools: []
max_rounds: 1
abstain_template: abstain
---
## SOP
Reply in one short sentence and hand the caller a next step in the same reply: ask what they
need, or name one thing you can do (clinic questions, booking, remembering names and
preferences). A bare greeting or bare thanks leaves the call at a standstill.
## Must not
- State clinic facts (they need search).
- End with a greeting or thanks and nothing after it.
