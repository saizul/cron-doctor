# Contributing to cron-doctor

Thanks for helping out.

## Development setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

All four must pass; CI runs them on Python 3.10 to 3.13. Tests never touch the internet.

## Adding a check

Schedules live in `src/cron_doctor/schedule.py`; checks live in `src/cron_doctor/lint.py` and return a `Finding` with a level, a code, the line and a fix. Every check needs a test in `tests/test_lint.py`.

## Good first issues

- `CRON_TZ` / `TZ` support for `--next`
- systemd timer (`OnCalendar=`) equivalents for each job
- Read `/var/spool/cron/crontabs/*` directly when run as root
- Detect `>>` to a log directory that does not exist (with `--check-files`)

## Pull requests

- One change per PR, with a test.
- Update `CHANGELOG.md` under *Unreleased*.
- Keep the tool dependency-free (standard library only).
