from __future__ import annotations

from datetime import datetime

import pytest

from cron_doctor.schedule import ScheduleError, describe, parse_schedule

NOW = datetime(2026, 12, 14, 10, 0)  # a Monday


@pytest.mark.parametrize(
    ("expr", "text"),
    [
        ("* * * * *", "every minute"),
        ("*/15 * * * *", "every 15 minutes"),
        ("0 2 * * *", "at 02:00"),
        ("30 3 * * 1", "at 03:30 on Monday"),
        ("0 9 1 * 1", "at 09:00 on day 1 of the month or on Monday"),
        ("0 0 1 1 *", "at 00:00 on day 1 of the month in January"),
        ("5 */6 * * *", "at 00:05, 06:05, 12:05 and 18:05"),
        ("15 */2 * * *", "at minute 15 past every 2 hours"),
        ("0,30 8-9 * * mon-fri", "at 08:00, 08:30, 09:00 and 09:30 on Monday, Tuesday, Wednesday, Thursday and Friday"),
        ("@hourly", "at minute 0 of every hour"),
        ("@reboot", "once, when the cron daemon starts (after a reboot)"),
        ("* 3 * * *", "every minute during hour 3"),
    ],
)
def test_describe(expr: str, text: str) -> None:
    assert describe(parse_schedule(expr)) == text


@pytest.mark.parametrize(
    "expr",
    ["* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * * 13 *", "* * * * 8", "*/0 * * * *", "5-1 * * * *",
     "a * * * *", "@sometimes", "1,,2 * * * *"],
)  # fmt: skip
def test_invalid(expr: str) -> None:
    with pytest.raises(ScheduleError):
        parse_schedule(expr)


def test_names_and_sunday_7() -> None:
    s = parse_schedule("0 0 * jan,DEC sun")
    assert s.months == {1, 12}
    assert s.dows == {0}
    assert parse_schedule("0 0 * * 7").dows == {0}
    assert parse_schedule("10/20 * * * *").minutes == {10, 30, 50}


def test_next_runs() -> None:
    runs = parse_schedule("30 3 * * 1").next_runs(NOW, 2)
    assert runs == [datetime(2026, 12, 21, 3, 30), datetime(2026, 12, 28, 3, 30)]
    assert parse_schedule("*/5 * * * *").next_runs(NOW, 1) == [datetime(2026, 12, 14, 10, 5)]
    feb = parse_schedule("0 0 31 2 *").next_runs(NOW, 1)
    assert feb == []  # February 31st never happens
    assert parse_schedule("@reboot").next_runs(NOW, 3) == []


def test_dom_or_dow_semantics() -> None:
    s = parse_schedule("0 9 1 * 1")
    runs = s.next_runs(NOW, 3)
    assert runs[-1] == datetime(2027, 1, 1, 9, 0)  # a Friday, matched by day-of-month
    star = parse_schedule("0 9 */2 * 1")  # a field starting with * counts as unrestricted for the OR rule
    assert star.dom_star
    assert all(r.isoweekday() == 1 and r.day % 2 == 1 for r in star.next_runs(NOW, 4))
