"""Command-line interface for cron-doctor."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime

from cron_doctor import __version__
from cron_doctor.lint import Result, lint_text

MARK = {"error": "[x]", "warn": "[!]", "info": "[i]"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cron-doctor",
        description="Lint crontab files and explain why a cron job does not run: syntax, %% escaping, PATH, "
        "missing user, output handling, overlapping runs, file-name and line-ending traps. Shows when each job "
        "runs next.",
    )
    p.add_argument(
        "files", nargs="+", metavar="FILE", help="crontab file(s), or - for stdin (crontab -l | cron-doctor -)"
    )
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument(
        "--system", action="store_true", help="system format with a user field (/etc/crontab, /etc/cron.d)"
    )
    fmt.add_argument("--user", action="store_true", help="user crontab format (crontab -e), even under /etc")
    p.add_argument("--next", type=int, default=3, metavar="N", help="show the next N run times per job (default 3)")
    p.add_argument("--now", metavar="YYYY-MM-DDTHH:MM", help="start time for --next (default: now, local time)")
    p.add_argument(
        "--check-files", action="store_true", help="check that absolute script paths exist and are executable"
    )
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        now = datetime.fromisoformat(a.now) if a.now else datetime.now()
    except ValueError:
        print(f"cron-doctor: invalid --now {a.now!r}", file=sys.stderr)
        return 2
    system = True if a.system else False if a.user else None
    results: list[Result] = []
    for path in a.files:
        try:
            if path == "-":
                text = sys.stdin.read()
            else:
                with open(path, encoding="utf-8", errors="replace", newline="") as fh:
                    text = fh.read()
        except OSError as e:
            print(f"cron-doctor: {e}", file=sys.stderr)
            return 2
        results.append(lint_text(text, path, system, a.check_files))

    worst = "ok"
    order = {"ok": 0, "info": 1, "warn": 2, "error": 3}
    for r in results:
        if order[r.worst()] > order[worst]:
            worst = r.worst()

    if a.json:
        out = []
        for r in results:
            d = {
                "path": r.path,
                "system": r.system,
                "env": r.env,
                "result": r.worst(),
                "findings": [asdict(x) for x in r.findings],
            }
            d["jobs"] = [
                {
                    "line": j.line,
                    "schedule": j.schedule.text,
                    "user": j.user,
                    "command": j.command,
                    "description": j.description,
                    "next": [t.isoformat(timespec="minutes") for t in j.schedule.next_runs(now, a.next)],
                }
                for j in r.jobs
            ]
            out.append(d)
        print(json.dumps(out if len(out) > 1 else out[0], indent=2))
        return 1 if worst == "error" else 0

    for r in results:
        kind = "system crontab" if r.system else "user crontab"
        print(f"{r.path} ({kind}, {len(r.jobs)} job{'s' if len(r.jobs) != 1 else ''})")
        for j in r.jobs:
            who = f" as {j.user}" if j.user else ""
            print(f"  line {j.line}: {j.schedule.text}{who}  ->  {j.description}")
            print(f"    {j.command}")
            runs = j.schedule.next_runs(now, a.next)
            if runs:
                print("    next: " + ", ".join(t.strftime("%a %Y-%m-%d %H:%M") for t in runs))
        for f in sorted(r.findings, key=lambda x: (x.line, -order[x.level])):
            where = f"line {f.line}: " if f.line else ""
            print(f"{MARK[f.level]:>4} {where}{f.message}")
            if f.fix:
                print(f"     fix: {f.fix}")
        if not r.findings:
            print("  [ok] no problems found")
        print()
    return 1 if worst == "error" else 0
