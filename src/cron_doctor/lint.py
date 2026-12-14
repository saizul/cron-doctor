"""Lint crontab text: syntax, environment, % escaping, output handling, overlap, file-level traps."""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field

from cron_doctor.schedule import MACROS, Schedule, ScheduleError, describe, parse_schedule

CRON_PATH = "/usr/bin:/bin"  # the PATH cron gives jobs unless the crontab sets one
ENV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]*\$?$")
CRON_D_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
LOCAL_TOOLS = {
    "node", "npm", "npx", "yarn", "pnpm", "pm2", "bun", "deno", "wp", "composer", "aws", "gcloud",
    "poetry", "uv", "pipx", "docker-compose",
}  # fmt: skip
SYSTEM_TOOLS = {"python", "python3", "php", "pip", "pip3", "ruby", "perl"}


@dataclass
class Finding:
    level: str  # error | warn | info
    code: str
    line: int
    message: str
    fix: str = ""


@dataclass
class Job:
    line: int
    schedule: Schedule
    command: str
    user: str | None = None
    description: str = ""


@dataclass
class Result:
    path: str
    system: bool
    env: dict[str, str] = field(default_factory=dict)
    jobs: list[Job] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def worst(self) -> str:
        order = {"error": 3, "warn": 2, "info": 1}
        return max((f.level for f in self.findings), key=lambda lv: order[lv], default="ok")


def looks_system(path: str) -> bool:
    p = os.path.abspath(path)
    return p == "/etc/crontab" or os.path.basename(os.path.dirname(p)) == "cron.d"


def _split_entry(line: str, system: bool) -> tuple[str, str | None, str]:
    """Return (schedule, user, command)."""
    if line.startswith("@"):
        parts = line.split(None, 2 if system else 1)
        sched = parts[0]
        rest = parts[1:]
    else:
        parts = line.split(None, 6 if system else 5)
        sched = " ".join(parts[:5])
        rest = parts[5:]
    if system:
        user = rest[0] if rest else None
        cmd = rest[1] if len(rest) > 1 else ""
        return sched, user, cmd
    return sched, None, rest[0] if rest else ""


def _unescaped_percent(cmd: str) -> bool:
    i = 0
    while i < len(cmd):
        if cmd[i] == "\\":
            i += 2
            continue
        if cmd[i] == "%":
            return True
        i += 1
    return False


def _first_word(cmd: str) -> str:
    try:
        words = shlex.split(cmd, posix=True)
    except ValueError:
        words = cmd.split()
    for w in words:
        if ENV_RE.match(w):  # VAR=value prefix
            continue
        return w
    return ""


def lint_text(text: str, path: str = "-", system: bool | None = None, check_files: bool = False) -> Result:
    sysfmt = looks_system(path) if system is None else system
    res = Result(path=path, system=sysfmt)
    f = res.findings

    in_cron_d = path != "-" and os.path.basename(os.path.dirname(os.path.abspath(path))) == "cron.d"
    if in_cron_d and not CRON_D_NAME.match(os.path.basename(path)):
        f.append(
            Finding(
                "error",
                "cron-d-name",
                0,
                f"On Debian and Ubuntu, cron ignores {os.path.basename(path)!r}: names in /etc/cron.d may only "
                "use letters, digits, - and _ (no dots, so no .sh or .conf).",
                "Rename the file, e.g. backup-db instead of backup-db.conf.",
            )
        )
    if "\r" in text:
        f.append(
            Finding(
                "error",
                "crlf",
                0,
                "The file has Windows line endings (CRLF); cron sees the \\r as part of each command.",
                "Convert it: sed -i 's/\\r$//' FILE (or dos2unix).",
            )
        )
        text = text.replace("\r", "")
    if text and not text.endswith("\n"):
        f.append(
            Finding(
                "error",
                "no-final-newline",
                text.count("\n") + 1,
                "The last line has no newline at the end: many cron versions ignore that line.",
                "Add an empty line at the end of the file.",
            )
        )

    for n, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = ENV_RE.match(line)
        if m and not line[0].isdigit() and not line.startswith(("*", "@")):
            res.env[m.group(1)] = m.group(2).strip().strip("\"'")
            continue
        sched_text, user, cmd = _split_entry(line, sysfmt)
        try:
            sched = parse_schedule(sched_text)
        except ScheduleError as e:
            fix = ""
            if not line.startswith("@") and len(line.split()) < 6:
                fix = "A job line needs 5 time fields and a command."
            f.append(Finding("error", "schedule", n, f"Invalid schedule: {e}.", fix))
            continue
        if sysfmt and (not user or not USER_RE.match(user) or user.startswith("/")):
            f.append(
                Finding(
                    "error",
                    "no-user",
                    n,
                    f"System crontabs need a user before the command; {user!r} is not a user name.",
                    "Example: 0 3 * * * root /usr/local/bin/backup.sh",
                )
            )
            continue
        if not cmd:
            f.append(Finding("error", "no-command", n, "The job has a schedule but no command."))
            continue
        job = Job(n, sched, cmd, user, describe(sched))
        res.jobs.append(job)
        _check_job(job, res, check_files)

    loud = [j.line for j in res.jobs if ">" not in j.command]
    if loud and res.env.get("MAILTO", None) == "":
        f.append(
            Finding(
                "info",
                "mailto-empty",
                0,
                f"MAILTO is empty, so the output and errors of jobs without a redirect "
                f"({'line' if len(loud) == 1 else 'lines'} {', '.join(map(str, loud))}) are thrown away.",
                "Append >> /var/log/job.log 2>&1 to those jobs so failures leave a trace.",
            )
        )
    if res.jobs and "MAILTO" not in res.env:
        quiet = all(">" in j.command for j in res.jobs)
        if not quiet:
            f.append(
                Finding(
                    "info",
                    "mailto",
                    0,
                    "MAILTO is not set and some jobs do not redirect output: their output goes to local mail of the "
                    "crontab owner (or is lost if no mail system is installed).",
                    "Log to a file (>> /var/log/myjob.log 2>&1) or set MAILTO=you@example.com.",
                )
            )
    return res


def _check_job(job: Job, res: Result, check_files: bool) -> None:
    f = res.findings
    n, cmd, s = job.line, job.command, job.schedule
    if _unescaped_percent(cmd):
        f.append(
            Finding(
                "error",
                "percent",
                n,
                "Unescaped % in the command: cron turns % into a newline, so everything after the first % becomes "
                "input to the command (date +%F breaks).",
                "Escape each % as \\% or move the command into a script file.",
            )
        )
    word = _first_word(cmd)
    bare = word and not word.startswith(("/", "~", "$", "./")) and "PATH" not in res.env
    if bare and word in LOCAL_TOOLS:
        f.append(
            Finding(
                "warn",
                "path",
                n,
                f"'{word}' is called by name, but cron's PATH is only {CRON_PATH}; {word} is usually installed in "
                "/usr/local/bin or a user folder (nvm, ~/.local/bin), so the job fails with 'command not found'.",
                f"Use the full path (`command -v {word}` shows it) or set PATH= at the top of the crontab.",
            )
        )
    elif bare and word in SYSTEM_TOOLS:
        f.append(
            Finding(
                "info",
                "path",
                n,
                f"'{word}' resolves to /usr/bin/{word} under cron. If you meant a virtualenv or another version, "
                "use its full path.",
            )
        )
    if word.startswith("./"):
        f.append(
            Finding(
                "warn",
                "relative",
                n,
                f"'{word}' is relative: cron starts jobs in the user's home directory, not in the script's folder.",
                "Use an absolute path, or `cd /path/to/app && ./script`.",
            )
        )
    if re.search(r"(^|[;&|]\s*)sudo\s", cmd):
        f.append(
            Finding(
                "warn",
                "sudo",
                n,
                "sudo in a cron job usually fails (no terminal for a password).",
                "Put the job in root's crontab (sudo crontab -e) or /etc/cron.d with the root user.",
            )
        )
    if re.search(r">\s*/dev/null\s+2>&1|&>\s*/dev/null", cmd):
        f.append(
            Finding(
                "info",
                "silenced",
                n,
                "All output, including errors, goes to /dev/null: if this job fails you will never know.",
                "Append to a log file instead: >> /var/log/job.log 2>&1",
            )
        )
    every = len(s.minutes) * len(s.hours) >= 24 * 12 and not s.reboot  # 5 minutes or more often
    if every and "flock" not in cmd and "run-one" not in cmd:
        f.append(
            Finding(
                "warn",
                "overlap",
                n,
                f"Runs {job.description}: if one run takes longer than the interval, runs pile up.",
                "Wrap it in flock: flock -n /tmp/job.lock /path/to/job",
            )
        )
    if not s.dom_star and not s.dow_star and not s.reboot:
        f.append(
            Finding(
                "warn",
                "dom-or-dow",
                n,
                "Both day-of-month and day-of-week are set: cron runs the job when EITHER matches, not when both do "
                f"({job.description}).",
                'For "the first Monday", use 0 9 1-7 * * [ "$(date +\\%u)" = 1 ] && /path/to/job',
            )
        )
    if s.doms and min(s.doms) >= 29 and s.dom_star is False and len(s.doms) == 1:
        d = min(s.doms)
        f.append(
            Finding(
                "warn",
                "short-months",
                n,
                f"Day {d} does not exist in every month: the job is skipped in months without it.",
                "For 'last day of the month' run daily and test: [ \"$(date -d tomorrow +\\%d)\" = 01 ] && ...",
            )
        )
    if check_files and word.startswith("/"):
        if not os.path.exists(word):
            f.append(Finding("error", "missing", n, f"{word} does not exist on this machine."))
        elif not os.access(word, os.X_OK):
            f.append(Finding("error", "not-executable", n, f"{word} is not executable.", f"chmod +x {word}"))
    if s.reboot:
        f.append(
            Finding(
                "info",
                "reboot",
                n,
                "@reboot runs when cron starts, which can be before the network, database or mounts are ready.",
                "Add a short sleep or use a systemd service with After=network-online.target.",
            )
        )


__all__ = ["MACROS", "Finding", "Job", "Result", "lint_text", "looks_system"]
