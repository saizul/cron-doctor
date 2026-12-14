from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from cron_doctor.cli import main

FIX = Path(__file__).parent / "fixtures"


def test_text(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([str(FIX / "crontab.txt"), "--now", "2026-12-14T10:00"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Unescaped %" in out
    assert "next: Mon 2026-12-14 10:05" in out


def test_good_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([str(FIX / "crontab-good.txt"), "--now", "2026-12-14T10:00", "--next", "1", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert data["result"] == "ok"
    assert data["jobs"][0]["next"] == ["2026-12-14T10:05"]


def test_stdin_and_multiple(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("0 3 * * * /usr/local/bin/x.sh >> /tmp/x 2>&1\n"))
    assert main(["-", "--now", "2026-12-14T10:00"]) == 0
    capsys.readouterr()
    rc = main([str(FIX / "crontab-good.txt"), str(FIX / "cron.d" / "backup-db"), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert [d["result"] for d in data] == ["ok", "error"]
    assert data[1]["system"] is True


def test_errors() -> None:
    assert main(["/nonexistent/crontab"]) == 2
    assert main([str(FIX / "crontab.txt"), "--now", "yesterday"]) == 2
