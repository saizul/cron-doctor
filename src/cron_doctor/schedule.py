"""Parse cron schedules (5 fields or @macros), describe them in English and compute the next run times."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip
FIELDS = [("minute", 0, 59, None), ("hour", 0, 23, None), ("day of month", 1, 31, None),
          ("month", 1, 12, MONTHS), ("day of week", 0, 7, DAYS)]  # fmt: skip


class ScheduleError(ValueError):
    pass


@dataclass
class Schedule:
    text: str
    minutes: frozenset[int]
    hours: frozenset[int]
    doms: frozenset[int]
    months: frozenset[int]
    dows: frozenset[int]
    dom_star: bool
    dow_star: bool
    reboot: bool = False

    def matches(self, t: datetime) -> bool:
        if self.reboot:
            return False
        return t.minute in self.minutes and t.hour in self.hours and t.month in self.months and self._day_ok(t)

    def _day_ok(self, t: datetime) -> bool:
        dom_ok = t.day in self.doms
        dow_ok = (t.isoweekday() % 7) in self.dows
        if self.dom_star or self.dow_star:
            return dom_ok and dow_ok  # the starred one matches everything
        return dom_ok or dow_ok  # both restricted: cron runs when EITHER matches

    def next_runs(self, start: datetime, count: int = 5, horizon_days: int = 366 * 5) -> list[datetime]:
        """The next ``count`` run times after ``start`` (minute precision, naive local time)."""
        out: list[datetime] = []
        if self.reboot or count <= 0:
            return out
        t0 = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
        day = t0.replace(hour=0, minute=0)
        hours = sorted(self.hours)
        minutes = sorted(self.minutes)
        for _ in range(horizon_days):
            if day.month in self.months and self._day_ok(day):
                for h in hours:
                    for m in minutes:
                        t = day.replace(hour=h, minute=m)
                        if t >= t0:
                            out.append(t)
                            if len(out) == count:
                                return out
            day += timedelta(days=1)
        return out


def _parse_field(token: str, name: str, lo: int, hi: int, names: list[str] | None) -> frozenset[int]:
    values: set[int] = set()
    for part in token.split(","):
        if not part:
            raise ScheduleError(f"empty list item in {name} field {token!r}")
        step = 1
        if "/" in part:
            base, _, st = part.partition("/")
            if not st.isdigit() or int(st) == 0:
                raise ScheduleError(f"invalid step {st!r} in {name} field")
            step = int(st)
        else:
            base = part
        if base == "*":
            a, b = lo, hi
        else:
            if "-" in base:
                x, _, y = base.partition("-")
                a, b = _value(x, name, lo, hi, names), _value(y, name, lo, hi, names)
                if a > b:
                    raise ScheduleError(f"range {base!r} in {name} field goes backwards")
            else:
                a = _value(base, name, lo, hi, names)
                b = hi if "/" in part else a
        values.update(range(a, b + 1, step))
    if name == "day of week" and 7 in values:
        values.discard(7)
        values.add(0)
    return frozenset(values)


def _value(tok: str, name: str, lo: int, hi: int, names: list[str] | None) -> int:
    t = tok.lower()
    if names and t in names:
        return names.index(t) + (1 if name == "month" else 0)
    if not t.isdigit():
        raise ScheduleError(f"invalid value {tok!r} in {name} field")
    v = int(t)
    if not lo <= v <= hi:
        raise ScheduleError(f"{name} value {v} is outside {lo}-{hi}")
    return v


def parse_schedule(text: str) -> Schedule:
    raw = text.strip()
    if raw.lower() == "@reboot":
        empty: frozenset[int] = frozenset()
        return Schedule(raw, empty, empty, empty, empty, empty, True, True, reboot=True)
    expr = MACROS.get(raw.lower(), raw)
    if expr.startswith("@"):
        raise ScheduleError(f"unknown macro {raw!r}")
    parts = expr.split()
    if len(parts) != 5:
        raise ScheduleError(f"a schedule needs 5 fields, found {len(parts)}: {raw!r}")
    sets = [_parse_field(p, n, lo, hi, nm) for p, (n, lo, hi, nm) in zip(parts, FIELDS, strict=True)]
    mi, ho, dm, mo, dw = sets
    return Schedule(raw, mi, ho, dm, mo, dw, dom_star=parts[2].startswith("*"), dow_star=parts[4].startswith("*"))


def _list(values: frozenset[int], labels: list[str] | None = None) -> str:
    v = sorted(values)
    words = [labels[i] if labels else str(i) for i in v]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def describe(s: Schedule) -> str:
    """Plain-English summary, e.g. 'at 02:30 on Monday'."""
    if s.reboot:
        return "once, when the cron daemon starts (after a reboot)"
    every_min = len(s.minutes) == 60
    every_hour = len(s.hours) == 24
    if every_min and every_hour:
        when = "every minute"
    elif every_min:
        when = f"every minute during hour {_list(s.hours)}"
    elif every_hour:
        step = _step(s.minutes, 60)
        when = f"every {step} minutes" if step else f"at minute {_list(s.minutes)} of every hour"
    elif len(s.hours) * len(s.minutes) <= 4:
        times = [f"{h:02d}:{m:02d}" for h in sorted(s.hours) for m in sorted(s.minutes)]
        when = "at " + (times[0] if len(times) == 1 else ", ".join(times[:-1]) + " and " + times[-1])
    else:
        hstep = _step(s.hours, 24)
        hours = f"every {hstep} hours" if hstep else f"hours {_list(s.hours)}"
        when = f"at minute {_list(s.minutes)} past {hours}"
    days = ""
    if not s.dom_star and not s.dow_star:
        days = f" on day {_list(s.doms)} of the month or on {_list(s.dows, DAY_NAMES)}"
    elif not s.dom_star:
        days = f" on day {_list(s.doms)} of the month"
    elif not s.dow_star:
        days = f" on {_list(s.dows, DAY_NAMES)}"
    months = "" if len(s.months) == 12 else f" in {_list(frozenset(m - 1 for m in s.months), MONTH_NAMES)}"
    return when + days + months


def _step(values: frozenset[int], size: int) -> int | None:
    v = sorted(values)
    if len(v) < 2 or v[0] != 0:
        return None
    step = v[1] - v[0]
    if size % step == 0 and v == list(range(0, size, step)):
        return step
    return None
