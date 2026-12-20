---
name: worklog
description: Record a notable event in worklog/LOG.md during a session - a decision, a mistake and who caught it, a lesson - without waiting for session end. Use when a decision is made, when the user corrects the agent or a check catches an error, or when the user asks to note something for the blog.
---

1. Open `worklog/LOG.md`; if today's entry for this machine does not exist, start one with the template from `worklog/README.md` (`## YYYY-MM-DD — <machine> — <title>`).
2. Add one line under the right heading:
   - Decisions: `<decision> (proposed by: owner|agent; decided by: owner)`
   - Corrections: `<what was wrong> (made by: agent|owner|vendor; caught by: owner|agent|check <name>)`
   - Learned (owner): only what the owner says they learned, in their words where possible.
3. Be factual and fair to both sides; no self-praise, no minimising agent mistakes.
4. Do not commit on your own; it goes in with the next commit or `session-end`.
