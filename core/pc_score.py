"""A rough gaming score for this PC (0-100) from graphics memory, RAM and CPU threads, plus daily safety tips
and a programs summary. Rough on purpose: it is a guide, not a benchmark."""
from __future__ import annotations

import datetime as dt
from typing import Optional

GB = 1024 ** 3
TIERS = ((35, "light", "🟢"), (60, "medium", "🟡"), (85, "strong", "🟠"), (101, "beast", "🔥"))


def gaming_score(vram_bytes: int, ram_bytes: int, threads: int) -> int:
    vram = min(40.0, (vram_bytes or 0) / GB * 4.0)         # 10 GB+ of graphics memory = full 40
    ram = min(30.0, (ram_bytes or 0) / GB * 0.94)          # 32 GB = full 30
    cpu = min(30.0, (threads or 0) * 1.9)                  # 16 threads = full 30
    return int(round(vram + ram + cpu))


def tier(score: int) -> tuple:
    """(key, emoji): light | medium | strong | beast."""
    for limit, key, emoji in TIERS:
        if score < limit:
            return key, emoji
    return TIERS[-1][1], TIERS[-1][2]


def weakest(vram_bytes: int, ram_bytes: int, threads: int) -> str:
    """The part holding the score back most: gpu | ram | cpu ("" when everything is maxed)."""
    parts = {"gpu": min(1.0, (vram_bytes or 0) / GB / 10), "ram": min(1.0, (ram_bytes or 0) / GB / 32),
             "cpu": min(1.0, (threads or 0) / 16)}
    key = min(parts, key=parts.get)
    return key if parts[key] < 1.0 else ""


TIPS = 14          # sec_tip_1 .. sec_tip_14 in app/i18n.py


def tip_of_day(day: Optional[dt.date] = None) -> int:
    day = day or dt.date.today()
    return day.toordinal() % TIPS + 1


def programs_summary(items: list, top: int = 3) -> dict:
    """{"count", "size_kb", "biggest": [(name, size_kb)]} for the Programs page header."""
    sized = sorted((p for p in items if getattr(p, "size_kb", 0)), key=lambda p: p.size_kb, reverse=True)
    return {"count": len(items), "size_kb": sum(getattr(p, "size_kb", 0) or 0 for p in items),
            "biggest": [(p.name, p.size_kb) for p in sized[:top]]}
