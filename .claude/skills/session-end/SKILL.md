---
name: session-end
description: Close a working session so the next session on any machine starts from an up-to-date baseline - update STATUS.md, add a work-log entry, refresh the mechanical metrics, commit and push both checkouts (public repo and private/). Use when the user wraps up, switches machine, or asks to sync.
---

Everything in the public tree is published on push. Personal data (addresses, phone numbers, e-mails other than the Co-Authored-By line, local user paths, private machine names) and vendor files never go there.

1. Run `hw-check` if schematics, libraries or generators changed this session; note the result.
2. Update `STATUS.md`: "Last updated", the board table, next steps and open items (move resolved items out; add new ones). Keep it short; details belong in the design inputs.
3. Append a `worklog/LOG.md` entry with the template in `worklog/README.md`: done, decisions (who proposed, who decided), corrections (who made the mistake, who or which check caught it), what the owner learned, open/next. Be fair and specific: this record is the project's public account of the human/AI collaboration. Use the machine name from `WORKLOG_HOST` (public name) or the hostname.
4. `python3 -I tools/session_metrics.py` to refresh `worklog/metrics.csv` for this machine (check the host column is the public name).
5. Update the design documents touched by the session's decisions (`doc-sync` skill) if not done yet.
6. Public tree: `python3 -I tools/publish_audit.py --check` must pass (the pre-commit hook runs it too). Show the user the diff summary of both checkouts; commit in each one that has changes, with a message describing the session (ends with the Co-Authored-By line from the session instructions). Vendor files and purchase records are committed in `private/` only.
7. Push. `private/`: automatically (owner's standing OK, 2026-11-09). Public repo: **only with the owner's OK for this push** (it publishes), unless `STATUS.md` records a standing OK. For each: `git fetch origin`; if the remote moved on, `git pull --rebase` (only the session's own commits are replayed); then `git push`. Never force-push. On a rebase conflict, a rejected push or an authentication failure: stop (`git rebase --abort` if a rebase is half done), leave the commits local and tell the user. Report the pushed ranges.
8. Machine-local auto-memory may be updated too, but nothing another machine needs may live only there.
