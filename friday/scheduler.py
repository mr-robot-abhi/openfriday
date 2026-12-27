from __future__ import annotations
import datetime
import time
from typing import Optional, Set

# Pure-Python schedule helpers (zero external dependencies).
# trigger:
#   - 'interval' (schedule = seconds, min 10)
#   - 'once'     (schedule = 'YYYY-MM-DD HH:MM' local time)
#   - 'cron'     (schedule = 5-field cron: 'min hour dom mon dow', e.g. '0 9 * * 1-5')

_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_DOW_NAMES = {
    "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6,
}


def _parse_field(field: str, lo: int, hi: int, names: Optional[dict[str, int]] = None, is_dow: bool = False) -> Optional[Set[int]]:
    values: Set[int] = set()
    for part in field.strip().lower().split(","):
        part = part.strip()
        if not part:
            return None
        step = 1
        if "/" in part:
            base, step_s = part.split("/", 1)
            if not step_s.isdigit() or int(step_s) <= 0:
                return None
            step = int(step_s)
        else:
            base = part

        def _val(tok: str) -> Optional[int]:
            if names and tok in names:
                return names[tok]
            if tok.isdigit():
                v = int(tok)
                if is_dow and v == 7:
                    return 0
                return v
            return None

        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            a_s, b_s = base.split("-", 1)
            a, b = _val(a_s), _val(b_s)
            if a is None or b is None or a > b:
                return None
            start, end = a, b
        else:
            v = _val(base)
            if v is None:
                return None
            start, end = v, v

        if start < lo or end > hi:
            return None
        for x in range(start, end + 1, step):
            values.add(0 if (is_dow and x == 7) else x)
    return values if values else None


def _next_cron_run(expr: str, from_time: float) -> Optional[float]:
    fields = expr.strip().split()
    if len(fields) != 5:
        return None
    mins = _parse_field(fields[0], 0, 59)
    hours = _parse_field(fields[1], 0, 23)
    doms = _parse_field(fields[2], 1, 31)
    months = _parse_field(fields[3], 1, 12, names=_MONTH_NAMES)
    dows = _parse_field(fields[4], 0, 6, names=_DOW_NAMES, is_dow=True)
    if None in (mins, hours, doms, months, dows):
        return None

    dom_wild = fields[2].strip() == "*"
    dow_wild = fields[4].strip() == "*"

    # Start checking from the next full minute
    dt = datetime.datetime.fromtimestamp(from_time).replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
    limit = dt + datetime.timedelta(days=366 * 2)

    while dt <= limit:
        if dt.month not in months:  # type: ignore[operator]
            # Jump to 1st of next month
            if dt.month == 12:
                dt = dt.replace(year=dt.year + 1, month=1, day=1, hour=0, minute=0)
            else:
                dt = dt.replace(month=dt.month + 1, day=1, hour=0, minute=0)
            continue

        # Cron weekday: 0=Sun..6=Sat; Python weekday(): 0=Mon..6=Sun
        cron_dow = (dt.weekday() + 1) % 7
        dom_match = dt.day in doms  # type: ignore[operator]
        dow_match = cron_dow in dows  # type: ignore[operator]
        if dom_wild and dow_wild:
            day_ok = True
        elif dom_wild:
            day_ok = dow_match
        elif dow_wild:
            day_ok = dom_match
        else:
            day_ok = dom_match or dow_match

        if not day_ok:
            dt = (dt + datetime.timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if dt.hour not in hours:  # type: ignore[operator]
            dt = (dt + datetime.timedelta(hours=1)).replace(minute=0)
            continue
        if dt.minute not in mins:  # type: ignore[operator]
            dt = dt + datetime.timedelta(minutes=1)
            continue
        return dt.timestamp()

    return None


def compute_next_run(trigger: str, schedule: str, from_time: Optional[float] = None) -> Optional[float]:
    base = from_time or time.time()
    if trigger == "interval":
        try:
            secs = float(schedule)
            if secs < 10:
                secs = 10
            return base + secs
        except Exception:
            return None
    if trigger == "once":
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                t = time.strptime(schedule.strip(), fmt)
                return time.mktime(t)
            except Exception:
                continue
        return None
    if trigger == "cron":
        return _next_cron_run(schedule, base)
    return None


def describe_schedule(trigger: str, schedule: str) -> str:
    if trigger == "interval":
        try:
            secs = int(float(schedule))
            if secs % 3600 == 0:
                return f"every {secs // 3600}h"
            if secs % 60 == 0:
                return f"every {secs // 60}m"
            return f"every {secs}s"
        except Exception:
            return f"every {schedule}s"
    if trigger == "once":
        return f"once at {schedule}"
    if trigger == "cron":
        return f"cron ({schedule})"
    return f"{trigger}:{schedule}"
