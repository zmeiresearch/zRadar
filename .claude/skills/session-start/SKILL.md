---
name: session-start
description: Bring a new session (on any machine) up to the shared project baseline - sync both checkouts (public repo and the private side in private/), read STATUS.md and the latest work-log entry, check the local toolchain and report where things stand. Use at the start of every working session or when the user says they continue from another location.
---

The repositories are the shared baseline; agent auto-memory is local to one machine and may be missing or stale here. Two checkouts: the public repo `zmeiresearch/zRadar` (working directory) and the private side `zmeiresearch/zRadar-private` in the git-ignored `private/` (vendor datasheets, vendor CAD libraries and STEP models, the owner's purchase records).

1. Check `private/` exists and is the private repo (`git -C private remote get-url origin`). If it is missing, tell the user: `git clone git@github.com:zmeiresearch/zRadar-private.git private` (do not clone without their OK). KiCad 3D models and Datasheet links resolve through `../../private/…`.
2. Sync both checkouts automatically (owner's standing OK, 2026-11-09), first the public tree, then `private/` (`git -C private …`):
   - `git status --short`, `git fetch origin`, then compare with the upstream (`git status -sb`).
   - Clean tree and behind: `git pull --ff-only` without asking; report what came in (`git log --oneline HEAD@{1}..HEAD`).
   - Do not pull, and report instead, when the tree has uncommitted changes (list them, never discard or stash them) or the branch has diverged (`--ff-only` refuses; never merge, rebase or reset on your own). Ahead only: report the unpushed commits; `session-end` pushes them.
   - Then `git log --oneline -5` for each.
3. Read `STATUS.md` (stage, next steps, open items, working agreement) and the last entry of `worklog/LOG.md`. Read `CLAUDE.md` if not already loaded.
4. Toolchain check on this machine: `python3 -I hw/tools/kicad_open.py`; `python3 -I hw/tools/kicad_env.py cli` must print a KiCad CLI; if it fails, tell the user which env vars to set (`KICAD_CLI`, `KICAD_SHARE`, `KICAD_PYTHON`) rather than editing scripts. `WORKLOG_HOST` should be set to the machine's public name (e.g. `mbp14`, `brakma`): the metrics and the log are public. Check the publish guard is active: `git config core.hooksPath` prints `.githooks` (else run `git config core.hooksPath .githooks`). Optionally run the `hw-check` skill when the user plans schematic work.
5. Report in a few lines: where the project stands, what changed since the last entry, what the next steps are, any blocker on this machine. Then ask what to work on (unless the user already said).
6. If local auto-memory disagrees with `STATUS.md`, trust `STATUS.md` and the git history, and mention the difference.
