# Work log

Two parts:

- **`LOG.md`**: hand-written (agent-assisted) log of sessions: what was done, decisions and who made them, mistakes and who caught them. Feeds the "Collaboration notes" in the blog posts. One entry per session (or per day), newest at the bottom. Entries before 2026-10-17 were reconstructed afterwards from conversation summaries and may be incomplete.
- **`metrics.csv`**: mechanical metrics per (machine, session, day), generated from the local Claude Code transcripts by `python3 -I tools/session_metrics.py` (idempotent upsert; set `WORKLOG_HOST` to name the machine). Columns: wall-clock span, active minutes (gaps over 15 min count as idle), user prompts, assistant turns, tool calls, sub-agent turns, token counts (input, cache write, cache read, output, thinking), models, top tools.

Raw transcripts (`~/.claude/projects/...`) stay on each machine and are never committed: they contain everything, including file contents and vendor material.

Entry template for `LOG.md`:

```
## YYYY-MM-DD — <machine> — <short title>
- Done: ...
- Decisions: <decision> (proposed by: owner | agent; decided by: owner)
- Corrections: <what was wrong> (made by: agent | owner; caught by: owner | agent | check <name>)
- Learned (owner): ...
- Open / next: ...
```
