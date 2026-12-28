"""What counts as old, broken or unusual. No drawing and no network here."""

from __future__ import annotations

from statistics import median
from typing import Any, TypeGuard

from .draw import AMBER, GREEN, RED, RGB

Disk = dict[str, Any]

DOWN, UP, PENDING, MAINTENANCE = 0, 1, 2, 3
STALE_AFTER = 120.0  # seconds without fresh data before a screen says so
SPEED_STALE = 26 * 3600.0  # an older speed test is not worth showing
HOUR = 3600.0
DAY = 24 * HOUR
TURN = 20.0  # seconds each screen gets when more than one has an alert
SUSTAIN = 180.0  # seconds a value must stay high before it counts as an anomaly
BASELINE = 3600.0  # "normal" is the median of this many seconds
BASELINE_MIN = 1200.0  # do not judge "unusual" with less history than this
# Hard drives do not report their health. Hard Disk Sentinel's published default table: every defect takes
# weight % each, up to limit %, and what is left of each one multiplies. https://www.hdsentinel.com/help/en/52_cond.html
# Its seek error rate is left out: Seagate packs other numbers into it.
DISK_WEIGHTS = {"bad": (1, 70), "spin": (3, 60), "events": (0.6, 30), "pending": (0.6, 48), "offline": (1, 70)}
UNUSUAL = {"cpu": 40, "ram": 25, "temp": 15}  # this far above normal is unusual, even below the limits


def limits(s: Any, key: str) -> tuple[int, int]:
    """Where one number of a server turns amber and red."""
    return (s.temp_warn, s.temp_crit) if key == "temp" else (s.warn, s.crit)


def host_anomalies(past: list[dict[str, Any]], now: float, s: Any) -> list[dict[str, Any]]:
    """What is off in one server's history: [{key, value, normal, red}].

    CPU, RAM and temperature must stay high for SUSTAIN seconds; the value shown is the lowest of that time.
    "High" is over the limit in the settings, or UNUSUAL points over the median of the last BASELINE seconds.
    """
    if not past or now - past[-1]["_at"] > STALE_AFTER:
        return []
    out = []
    start = past[-1]["_at"] - SUSTAIN
    for key in ("temp", "disk", "cpu", "ram"):
        series = [(d["_at"], d[key]) for d in past if isinstance(d.get(key), (int, float))]
        if not series or series[-1][0] != past[-1]["_at"]:
            continue
        warn, crit = limits(s, key)
        older = [(at, v) for at, v in series if start - BASELINE <= at < start]
        normal = median(v for _, v in older) if older and start - older[0][0] >= BASELINE_MIN else None
        if key == "disk":  # moves slowly: no need to wait
            low = series[-1][1]
        elif series[0][0] > start:  # not enough history yet
            continue
        else:
            low = min(v for at, v in series if at >= start)
        unusual = key in UNUSUAL and normal is not None and low >= normal + UNUSUAL[key]
        if low >= warn or unusual:
            out.append({"key": key, "value": low, "normal": normal, "red": key in ("temp", "disk") and low >= crit})
    return out


def ping_anomaly(history: list[float]) -> dict[str, Any] | None:
    """The last 3 checks against the ones before: at least 3x and 50 ms slower than normal."""
    if len(history) < 15:
        return None
    normal, recent = median(history[:-3]), min(history[-3:])
    if recent < max(3 * normal, normal + 50):
        return None
    return {"key": "ping", "value": recent, "normal": normal, "red": False}


def is_number(v: Any) -> TypeGuard[float]:
    return isinstance(v, (int, float)) and abs(v) < 1e15  # false for NaN and infinity too


def real_disks(found: Any) -> list[Disk]:
    """The disks in a JSON that anyone can write, without what the screens cannot draw."""
    keys = (*DISK_WEIGHTS, "new", "life")
    return [
        d
        for d in (found if isinstance(found, list) else ())
        if isinstance(d, dict)
        and isinstance(d.get("type"), str)
        and d.get("ok") in (True, False, None)
        and all(d.get(k) is None or is_number(d[k]) for k in keys)
    ]


def disk_health(d: Disk) -> int | None:
    """0-100: the life an SSD reports, else worked out from the defects. None when the disk does not answer."""
    if d.get("gone") or d.get("ok") is None:
        return None
    if d.get("life") is not None:
        return int(d["life"])
    health = 100.0
    for key, (weight, limit) in DISK_WEIGHTS.items():
        health *= 1 - min((int(d.get(key) or 0) & 0xFFFF) * weight, limit) / 100
    return int(health + 1e-6)


def disk_color(d: Disk) -> RGB:
    """Red = act now, amber = keep an eye on it. On a hard drive, any new defect is red."""
    health, worse = disk_health(d), bool(d.get("new") or d.get("pending"))
    if d.get("ok") is False:
        return RED
    if health is None:
        return AMBER
    if d.get("life") is not None:  # wear is slow and expected
        return RED if health <= 10 else AMBER if health <= 20 or worse else GREEN
    return RED if health < 50 or worse else AMBER if health < 80 else GREEN
