"""Gaming statistics computed only from sessions TURBEX actually recorded,
plus playtime the platforms themselves report (kept separate, never mixed or estimated)."""
from __future__ import annotations

import datetime as dt
import time
from collections import defaultdict
from dataclasses import dataclass, field

from database.db import Database


@dataclass
class GameStat:
    game_id: int
    title: str
    seconds: int
    launches: int
    last_session: int
    avg_seconds: float


@dataclass
class Summary:
    total_seconds: int = 0
    sessions: int = 0
    avg_session: float = 0.0
    last_session: dict = None
    platform_reported_minutes: int = 0
    per_game: list = field(default_factory=list)


def summary(db: Database) -> Summary:
    rows = db.sessions()
    titles = {g.id: g.title for g in db.list_games(include_hidden=True)}
    s = Summary()
    agg = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        s.total_seconds += r["duration_s"]
        s.sessions += 1
        a = agg[r["game_id"]]
        a[0] += r["duration_s"]
        a[1] += 1
        a[2] = max(a[2], r["ended_at"] or r["started_at"])
    if rows:
        s.avg_session = s.total_seconds / len(rows)
        last = rows[0]
        s.last_session = {"title": titles.get(last["game_id"], "?"), **last}
    s.per_game = sorted(
        (GameStat(gid, titles.get(gid, "?"), v[0], v[1], v[2], v[0] / v[1] if v[1] else 0) for gid, v in agg.items()),
        key=lambda x: x.seconds, reverse=True)
    s.platform_reported_minutes = sum((g.platform_playtime_min or 0) for g in db.list_games(include_hidden=True))
    return s


def daily_buckets(db: Database, days: int = 7, now: float = None) -> list:
    """[(date, seconds)] for the last `days` days (local time), oldest first."""
    now = now or time.time()
    today = dt.date.fromtimestamp(now)
    start_day = today - dt.timedelta(days=days - 1)
    since = int(dt.datetime.combine(start_day, dt.time()).timestamp())
    buckets = {start_day + dt.timedelta(days=i): 0 for i in range(days)}
    for r in db.sessions(since=since):
        d = dt.date.fromtimestamp(r["started_at"])
        if d in buckets:
            buckets[d] += r["duration_s"]
    return sorted(buckets.items())


def monthly_buckets(db: Database, months: int = 12, now: float = None) -> list:
    """[(first-day-of-month, seconds)] for the last `months` months."""
    now = now or time.time()
    t = dt.date.fromtimestamp(now).replace(day=1)
    keys = []
    y, m = t.year, t.month
    for _ in range(months):
        keys.append(dt.date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    since = int(dt.datetime.combine(keys[0], dt.time()).timestamp())
    buckets = {k: 0 for k in keys}
    for r in db.sessions(since=since):
        d = dt.date.fromtimestamp(r["started_at"]).replace(day=1)
        if d in buckets:
            buckets[d] += r["duration_s"]
    return sorted(buckets.items())


def fmt_duration(seconds: float, lang: str = "en") -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if lang == "ar":
        if h:
            return f"{h} س {m} د"
        return f"{m} د" if m else f"{seconds} ث"
    if h:
        return f"{h}h {m}m"
    return f"{m}m" if m else f"{seconds}s"
