from __future__ import annotations
import time
from typing import Optional
from . import db

# Simple schedule helpers. No external deps.
# trigger: 'interval' (schedule = seconds) | 'once' (schedule = 'YYYY-MM-DD HH:MM' local)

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
        # parse local time
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                t = time.strptime(schedule.strip(), fmt)
                return time.mktime(t)
            except Exception:
                continue
        return None
    # cron-like not implemented in this minimal version; treat as unsupported
    return None


def describe_schedule(trigger: str, schedule: str) -> str:
    if trigger == "interval":
        try:
            secs = int(float(schedule))
            if secs % 3600 == 0:
                return f"every {secs//3600}h"
            if secs % 60 == 0:
                return f"every {secs//60}m"
            return f"every {secs}s"
        except Exception:
            return f"every {schedule}s"
    if trigger == "once":
        return f"once at {schedule}"
    return f"{trigger}:{schedule}"
