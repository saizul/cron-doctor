# cron-doctor

[![CI](https://github.com/saizul/cron-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/saizul/cron-doctor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/saizul/cron-doctor)](https://github.com/saizul/cron-doctor/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**"My cron job is not running."** The command works in the terminal, the schedule looks right, and still
nothing happens. Most of the time it is one of a handful of traps that cron does not warn you about.
`cron-doctor` reads your crontab files, explains each schedule in plain English with the next run times, and
flags those traps:

| Check | Why the job silently fails |
|---|---|
| Unescaped `%` | cron turns `%` into a newline: `date +%F` cuts the command in half |
| Command called by name (`node`, `wp`, `composer`, ...) | cron's PATH is only `/usr/bin:/bin`, so tools in `/usr/local/bin` or nvm are "not found" |
| Relative paths (`./script.sh`) | jobs start in the home directory, not the script's folder |
| Missing user in `/etc/crontab` or `/etc/cron.d` | system crontabs need a user field before the command |
| File names with dots in `/etc/cron.d` | on Debian and Ubuntu cron skips `backup.sh` or `jobs.conf` entirely |
| Windows line endings (CRLF) | the `\r` becomes part of the command |
| No newline after the last line | many cron versions ignore that line |
| Invalid fields | `25` as an hour, `*/0`, ranges that go backwards, unknown `@macros` |
| Day-of-month **and** day-of-week set | cron runs when *either* matches, not both |
| Day 29, 30 or 31 | skipped in months without that day |
| `sudo` in a job | there is no terminal to type a password |
| Frequent jobs without `flock` | a slow run overlaps the next one |
| Output to `/dev/null`, empty `MAILTO` | failures leave no trace |
| `@reboot` | runs before the network or database may be ready |

With `--check-files` it also checks that absolute script paths exist and are executable. Standard library
only; it never edits anything.

## Install

```bash
pip install git+https://github.com/saizul/cron-doctor.git
```

## Usage

```bash
crontab -l | cron-doctor -                      # your user crontab
cron-doctor /etc/crontab /etc/cron.d/*          # system crontabs (user field expected)
sudo crontab -u www-data -l | cron-doctor - --check-files
```

| Option | Meaning |
|---|---|
| `FILE ...` | crontab files, or `-` for stdin |
| `--system` / `--user` | force the format; by default `/etc/crontab` and files in a `cron.d` folder are system format |
| `--next N` | show the next N run times per job (default 3) |
| `--now YYYY-MM-DDTHH:MM` | start time for `--next` (default: now, local time) |
| `--check-files` | absolute script paths must exist and be executable |
| `--json` | JSON output |

Exit codes: `0` no errors (warnings allowed), `1` at least one error, `2` usage or read error.

## Examples

Real output from the sample files in `tests/fixtures/` (invented server).

**A crontab with problems**

```text
$ cron-doctor tests/fixtures/crontab.txt --now 2026-12-14T10:00 --next 2
tests/fixtures/crontab.txt (user crontab, 5 jobs)
  line 4: */5 * * * *  ->  every 5 minutes
    php /var/www/example.com/htdocs/wp-cron.php > /dev/null 2>&1
    next: Mon 2026-12-14 10:05, Mon 2026-12-14 10:10
  line 5: 0 2 * * *  ->  at 02:00
    /usr/local/bin/backup.sh --date $(date +%F)
    next: Tue 2026-12-15 02:00, Wed 2026-12-16 02:00
  line 6: 30 3 * * 1  ->  at 03:30 on Monday
    cd /var/www/example.com && ./scripts/cleanup.sh >> /var/log/cleanup.log 2>&1
    next: Mon 2026-12-21 03:30, Mon 2026-12-28 03:30
  line 7: 0 9 1 * 1  ->  at 09:00 on day 1 of the month or on Monday
    /usr/local/bin/monthly-report.sh >> /var/log/report.log 2>&1
    next: Mon 2026-12-21 09:00, Mon 2026-12-28 09:00
  line 8: 0 0 31 * *  ->  at 00:00 on day 31 of the month
    /usr/local/bin/archive.sh >> /var/log/archive.log 2>&1
    next: Thu 2026-12-31 00:00, Sun 2027-01-31 00:00
 [i] MAILTO is empty, so the output and errors of jobs without a redirect (line 5) are thrown away.
     fix: Append >> /var/log/job.log 2>&1 to those jobs so failures leave a trace.
 [!] line 4: Runs every 5 minutes: if one run takes longer than the interval, runs pile up.
     fix: Wrap it in flock: flock -n /tmp/job.lock /path/to/job
 [i] line 4: 'php' resolves to /usr/bin/php under cron. If you meant a virtualenv or another version, use its full path.
 [i] line 4: All output, including errors, goes to /dev/null: if this job fails you will never know.
     fix: Append to a log file instead: >> /var/log/job.log 2>&1
 [x] line 5: Unescaped % in the command: cron turns % into a newline, so everything after the first % becomes input to the command (date +%F breaks).
     fix: Escape each % as \% or move the command into a script file.
 [!] line 7: Both day-of-month and day-of-week are set: cron runs the job when EITHER matches, not when both do (at 09:00 on day 1 of the month or on Monday).
     fix: For "the first Monday", use 0 9 1-7 * * [ "$(date +\%u)" = 1 ] && /path/to/job
 [!] line 8: Day 31 does not exist in every month: the job is skipped in months without it.
     fix: For 'last day of the month' run daily and test: [ "$(date -d tomorrow +\%d)" = 01 ] && ...
 [x] line 9: Invalid schedule: hour value 25 is outside 0-23.
```

**The same jobs after the fixes**

```text
$ cron-doctor tests/fixtures/crontab-good.txt --now 2026-12-14T10:00 --next 2
tests/fixtures/crontab-good.txt (user crontab, 4 jobs)
  line 5: */5 * * * *  ->  every 5 minutes
    flock -n /tmp/wp-cron.lock php /var/www/example.com/htdocs/wp-cron.php >> /var/log/wp-cron.log 2>&1
    next: Mon 2026-12-14 10:05, Mon 2026-12-14 10:10
  line 6: 0 2 * * *  ->  at 02:00
    /usr/local/bin/backup.sh --date $(date +\%F) >> /var/log/backup.log 2>&1
    next: Tue 2026-12-15 02:00, Wed 2026-12-16 02:00
  line 7: 30 3 * * mon  ->  at 03:30 on Monday
    /var/www/example.com/scripts/cleanup.sh >> /var/log/cleanup.log 2>&1
    next: Mon 2026-12-21 03:30, Mon 2026-12-28 03:30
  line 8: @daily  ->  at 00:00
    /usr/local/bin/rotate-reports.sh
    next: Tue 2026-12-15 00:00, Wed 2026-12-16 00:00
  [ok] no problems found
```

**System crontab files in /etc/cron.d**

```text
$ cron-doctor tests/fixtures/cron.d/backup-db tests/fixtures/cron.d/windows-edited tests/fixtures/cron.d/cleanup.sh --now 2026-12-14T10:00 --next 1
tests/fixtures/cron.d/backup-db (system crontab, 1 job)
  line 3: 0 4 * * * as root  ->  at 04:00
    /usr/local/bin/db-backup.sh >> /var/log/db-backup.log 2>&1
    next: Tue 2026-12-15 04:00
 [x] line 4: System crontabs need a user before the command; '/usr/local/bin/forgot-user.sh' is not a user name.
     fix: Example: 0 3 * * * root /usr/local/bin/backup.sh

tests/fixtures/cron.d/windows-edited (system crontab, 2 jobs)
  line 1: 0 6 * * * as root  ->  at 06:00
    /usr/local/bin/report.sh
    next: Tue 2026-12-15 06:00
  line 2: 0 7 * * * as root  ->  at 07:00
    /usr/local/bin/no-newline.sh
    next: Tue 2026-12-15 07:00
 [x] The file has Windows line endings (CRLF); cron sees the \r as part of each command.
     fix: Convert it: sed -i 's/\r$//' FILE (or dos2unix).
 [i] MAILTO is not set and some jobs do not redirect output: their output goes to local mail of the crontab owner (or is lost if no mail system is installed).
     fix: Log to a file (>> /var/log/myjob.log 2>&1) or set MAILTO=you@example.com.
 [x] line 2: The last line has no newline at the end: many cron versions ignore that line.
     fix: Add an empty line at the end of the file.

tests/fixtures/cron.d/cleanup.sh (system crontab, 1 job)
  line 1: 0 1 * * * as root  ->  at 01:00
    /usr/local/bin/cleanup.sh
    next: Tue 2026-12-15 01:00
 [x] On Debian and Ubuntu, cron ignores 'cleanup.sh': names in /etc/cron.d may only use letters, digits, - and _ (no dots, so no .sh or .conf).
     fix: Rename the file, e.g. backup-db instead of backup-db.conf.
 [i] MAILTO is not set and some jobs do not redirect output: their output goes to local mail of the crontab owner (or is lost if no mail system is installed).
     fix: Log to a file (>> /var/log/myjob.log 2>&1) or set MAILTO=you@example.com.
```

## Still not running?

When the crontab is clean, check the daemon and the logs:

```bash
systemctl status cron                         # Debian/Ubuntu (crond on RHEL)
grep CRON /var/log/syslog | tail -20          # or: journalctl -u cron --since today
```

Then run the command the way cron does, with cron's small environment:

```bash
env -i HOME="$HOME" SHELL=/bin/sh PATH=/usr/bin:/bin /bin/sh -c 'your command here'
```

## Python API

```python
from cron_doctor import lint_text, parse_schedule, describe

print(describe(parse_schedule("30 3 * * 1")))        # at 03:30 on Monday
result = lint_text(open("/etc/crontab").read(), "/etc/crontab")
for f in result.findings:
    print(f.level, f.line, f.message)
```

## License

MIT. Made by [Saizul Amin](https://saizul.com/).
