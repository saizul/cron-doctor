from __future__ import annotations

import os
from pathlib import Path

from cron_doctor.lint import lint_text, looks_system

FIX = Path(__file__).parent / "fixtures"


def codes(res: object, levels: tuple[str, ...] = ("error", "warn")) -> set[str]:
    return {f.code for f in res.findings if f.level in levels}  # type: ignore[attr-defined]


def lint(name: str, **kw: object) -> object:
    p = FIX / name
    with open(p, encoding="utf-8", newline="") as fh:
        return lint_text(fh.read(), str(p), **kw)  # type: ignore[arg-type]


def test_bad_crontab() -> None:
    r = lint("crontab.txt")
    assert {"percent", "overlap", "dom-or-dow", "short-months", "schedule"} <= codes(r)
    assert {"silenced", "mailto-empty", "path"} <= codes(r, ("info",))
    assert len(r.jobs) == 5  # type: ignore[attr-defined]
    assert r.worst() == "error"  # type: ignore[attr-defined]


def test_good_crontab() -> None:
    r = lint("crontab-good.txt")
    assert r.findings == []  # type: ignore[attr-defined]
    assert r.env["PATH"].startswith("/usr/local/bin")  # type: ignore[attr-defined]


def test_cron_d_files() -> None:
    assert looks_system(str(FIX / "cron.d" / "backup-db"))
    assert looks_system("/etc/crontab")
    assert not looks_system(str(FIX / "crontab.txt"))
    r = lint("cron.d/backup-db")
    assert "no-user" in codes(r)
    assert r.jobs[0].user == "root"  # type: ignore[attr-defined]
    win = lint("cron.d/windows-edited")
    assert {"crlf", "no-final-newline"} <= codes(win)
    name = lint("cron.d/cleanup.sh")
    assert "cron-d-name" in codes(name)


def test_user_format_override() -> None:
    r = lint_text("0 1 * * * root /bin/true\n", "/etc/cron.d/x", system=False)
    assert r.jobs[0].command == "root /bin/true"
    assert r.jobs[0].user is None


def test_misc_checks() -> None:
    text = (
        "0 1 * * * sudo /usr/local/bin/x.sh >> /tmp/l 2>&1\n"
        "0 1 * * * ./run.sh >> /tmp/l 2>&1\n"
        "0 1 * * * node /srv/app/job.js >> /tmp/l 2>&1\n"
        "0 1 * * * echo 50\\% done >> /tmp/l 2>&1\n"
        "@reboot /usr/local/bin/start.sh >> /tmp/l 2>&1\n"
        "0 1 * * *\n"
    )
    r = lint_text(text, "-")
    assert {"sudo", "relative", "path", "no-command"} <= codes(r)
    assert "percent" not in codes(r)
    assert "reboot" in codes(r, ("info",))
    assert "mailto" not in codes(r, ("info",))


def test_mailto_hint() -> None:
    r = lint_text("0 1 * * * /usr/local/bin/x.sh\n", "-")
    assert "mailto" in codes(r, ("info",))


def test_check_files(tmp_path: Path) -> None:
    script = tmp_path / "job.sh"
    script.write_text("#!/bin/sh\n")
    text = f"0 1 * * * {script} >> /tmp/l 2>&1\n0 2 * * * {tmp_path}/missing.sh >> /tmp/l 2>&1\n"
    r = lint_text(text, "-", check_files=True)
    assert {"not-executable", "missing"} <= codes(r)
    os.chmod(script, 0o700)
    r2 = lint_text(text.splitlines()[0] + "\n", "-", check_files=True)
    assert codes(r2) == set()
