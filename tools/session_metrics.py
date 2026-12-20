#!/usr/bin/env python3
"""Mechanical work-log metrics from the local Claude Code transcripts of this project.

Reads ~/.claude/projects/<project-slug>/*.jsonl (local to each machine; the raw transcripts are never committed)
and upserts one row per (machine, session, day) into worklog/metrics.csv: wall-clock span, active time (gaps
over --idle minutes are not counted), user prompts, assistant turns, tool calls, sub-agent turns, token usage
and models. Re-running is idempotent. Run from anywhere:  python3 -I tools/session_metrics.py [--idle 15]
Set WORKLOG_HOST to name the machine (default: hostname)."""
import csv, glob, json, os, socket, sys, argparse
from collections import defaultdict, Counter
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "worklog", "metrics.csv")
FIELDS = ["host", "session", "date", "start_utc", "end_utc", "span_min", "active_min", "user_prompts", "assistant_turns",
          "tool_calls", "subagent_turns", "input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens",
          "thinking_tokens", "models", "top_tools"]

def slug(path): return path.replace("/", "-").replace(".", "-")
def ts(s): return datetime.fromisoformat(s.replace("Z", "+00:00"))

def is_prompt(d):
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"): return False
    c = d.get("message", {}).get("content")
    if isinstance(c, str): text = c
    elif isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return False
        text = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    else: return False
    t = text.strip()
    return bool(t) and not t.startswith(("<system-reminder>", "<local-command", "<command-name>", "Caveat:"))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--idle", type=float, default=15.0); a = ap.parse_args()
    host = os.environ.get("WORKLOG_HOST") or socket.gethostname()
    tdir = os.path.expanduser(f"~/.claude/projects/{slug(ROOT)}")
    rows = {}
    seen_rec, seen_msg = set(), set()       # a resumed session copies earlier records into its new file: count each record once
    for f in sorted(glob.glob(os.path.join(tdir, "*.jsonl")), key=os.path.getmtime):
        per = defaultdict(lambda: dict(times=[], prompts=0, turns=0, side=0, tools=Counter(), tok=Counter(), models=Counter()))
        sess = os.path.basename(f)[:-6]
        for line in open(f, encoding="utf8"):
            try: d = json.loads(line)
            except ValueError: continue
            if "timestamp" not in d: continue
            rid = d.get("uuid")
            if rid:
                if rid in seen_rec: continue
                seen_rec.add(rid)
            t = ts(d["timestamp"]); day = t.date().isoformat(); p = per[day]
            if d.get("type") in ("user", "assistant"): p["times"].append(t)
            if is_prompt(d): p["prompts"] += 1
            if d.get("type") == "assistant":
                m = d.get("message", {})
                mid = m.get("id") or d.get("uuid")
                for b in m.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use": p["tools"][b.get("name", "?")] += 1
                if mid in seen_msg: continue             # streamed messages repeat the same id and usage
                seen_msg.add(mid)
                if d.get("isSidechain"): p["side"] += 1
                else: p["turns"] += 1
                u = m.get("usage") or {}
                p["tok"]["in"] += u.get("input_tokens", 0) or 0
                p["tok"]["cw"] += u.get("cache_creation_input_tokens", 0) or 0
                p["tok"]["cr"] += u.get("cache_read_input_tokens", 0) or 0
                p["tok"]["out"] += u.get("output_tokens", 0) or 0
                p["tok"]["think"] += (u.get("output_tokens_details") or {}).get("thinking_tokens", 0) or 0
                if m.get("model"): p["models"][m["model"]] += 1
        for day, p in per.items():
            if not p["times"]: continue
            tt = sorted(p["times"])
            gaps = [(y - x).total_seconds() for x, y in zip(tt, tt[1:])]
            active = sum(g for g in gaps if g <= a.idle * 60)         # longer pauses count as idle
            rows[(host, sess, day)] = dict(
                host=host, session=sess[:8], date=day, start_utc=tt[0].strftime("%H:%M"), end_utc=tt[-1].strftime("%H:%M"),
                span_min=round((tt[-1] - tt[0]).total_seconds() / 60), active_min=round(active / 60),
                user_prompts=p["prompts"], assistant_turns=p["turns"], tool_calls=sum(p["tools"].values()), subagent_turns=p["side"],
                input_tokens=p["tok"]["in"], cache_write_tokens=p["tok"]["cw"], cache_read_tokens=p["tok"]["cr"],
                output_tokens=p["tok"]["out"], thinking_tokens=p["tok"]["think"],
                models=" ".join(f"{k}:{v}" for k, v in p["models"].most_common()),
                top_tools=" ".join(f"{k}:{v}" for k, v in p["tools"].most_common(5)))
    old = {}
    if os.path.exists(OUT):
        for r in csv.DictReader(open(OUT, encoding="utf8")):
            old[(r["host"], r["session"], r["date"])] = r
    for (h, s, d), r in rows.items(): old[(h, s[:8], d)] = r
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS); w.writeheader()
        for k in sorted(old, key=lambda k: (k[2], k[0], k[1])): w.writerow(old[k])
    tot = Counter()
    for r in old.values():
        for k in ("active_min", "user_prompts", "assistant_turns", "tool_calls", "output_tokens"): tot[k] += int(r[k])
    print(f"{len(rows)} session-days from {host} merged into {os.path.relpath(OUT, ROOT)} ({len(old)} rows in total)")
    print("totals:", dict(tot))

if __name__ == "__main__":
    main()
