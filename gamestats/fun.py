"""Fun extras from your own play data: daily streak, today's time, achievements, and a random game pick.

Only TURBEX-tracked sessions count (nothing is guessed).
"""
from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from typing import Optional


def _day(ts: int) -> dt.date:
    return dt.datetime.fromtimestamp(ts).date()


def played_days(sessions: list) -> set:
    return {_day(s["started_at"]) for s in sessions if (s.get("duration_s") or 0) > 0}


def streak(sessions: list, today: Optional[dt.date] = None) -> int:
    """Days in a row with play, ending today (or yesterday, so the streak isn't lost before you play today)."""
    today = today or dt.date.today()
    days = played_days(sessions)
    d = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= dt.timedelta(days=1)
    return n


def best_streak(sessions: list) -> int:
    days = sorted(played_days(sessions))
    best = run = 0
    prev = None
    for d in days:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best


def today_seconds(sessions: list, today: Optional[dt.date] = None) -> int:
    today = today or dt.date.today()
    return sum(s.get("duration_s") or 0 for s in sessions if _day(s["started_at"]) == today)


@dataclass
class Badge:
    key: str          # i18n: ach_<key> (title) and ach_<key>_d (how to get it)
    icon: str
    done: bool
    progress: str = ""


def achievements(games: list, sessions: list, today: Optional[dt.date] = None) -> list:
    played = [s for s in sessions if (s.get("duration_s") or 0) > 0]
    hours = [dt.datetime.fromtimestamp(s["started_at"]).hour for s in played]
    longest = max((s.get("duration_s") or 0 for s in played), default=0)
    distinct = len({s["game_id"] for s in played})
    total_h = sum(s.get("duration_s") or 0 for s in played) / 3600
    top_game_h = max((g.tracked_seconds for g in games), default=0) / 3600
    platforms = {p for g in games for p in g.platforms}
    best = best_streak(played)

    def prog(cur, goal, fmt="{:.0f}"):
        return f"{fmt.format(min(cur, goal))} / {fmt.format(goal)}"

    return [
        Badge("first", "🎮", bool(played)),
        Badge("collector", "📚", len(games) >= 25, prog(len(games), 25)),
        Badge("hoarder", "🏛", len(games) >= 100, prog(len(games), 100)),
        Badge("explorer", "🧭", len(platforms) >= 3, prog(len(platforms), 3)),
        Badge("variety", "🎲", distinct >= 10, prog(distinct, 10)),
        Badge("marathon", "⏱", longest >= 3 * 3600, prog(longest / 3600, 3, "{:.1f}") + " h"),
        Badge("loyal", "❤", top_game_h >= 10, prog(top_game_h, 10, "{:.1f}") + " h"),
        Badge("veteran", "🏆", total_h >= 100, prog(total_h, 100) + " h"),
        Badge("night_owl", "🦉", any(0 <= h < 5 for h in hours)),
        Badge("early_bird", "🐦", any(5 <= h < 8 for h in hours)),
        Badge("streak3", "🔥", best >= 3, prog(best, 3)),
        Badge("streak7", "☄", best >= 7, prog(best, 7)),
    ]


def pick_random(games: list, rng: Optional[random.Random] = None, exclude: Optional[int] = None):
    """A random installed, visible game; ones you haven't played lately are more likely."""
    rng = rng or random.Random()
    pool = [g for g in games if g.installed and not g.hidden and g.id != exclude]
    if not pool:
        pool = [g for g in games if g.installed and not g.hidden]
    if not pool:
        return None
    newest = max((g.last_played or 0) for g in pool) or 1
    weights = [1.0 + 2.0 * (1 - (g.last_played or 0) / newest) for g in pool]
    return rng.choices(pool, weights=weights, k=1)[0]


# ---------------------------------------------------------------------------------------- your ratings
RATINGS_KEY = "game_ratings"


def ratings(settings) -> dict:
    """{game id: 1..5} kept in the app settings."""
    import json
    raw = settings.get(RATINGS_KEY) if settings is not None else None
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except ValueError:
        return {}
    out = {}
    for k, v in (data.items() if isinstance(data, dict) else []):
        try:
            gid, n = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= 5:
            out[gid] = n
    return out


def set_rating(settings, game_id: int, stars: int) -> dict:
    """Save 1..5 stars for a game (0 removes the rating). Returns all ratings."""
    import json
    r = ratings(settings)
    if 1 <= int(stars) <= 5:
        r[int(game_id)] = int(stars)
    else:
        r.pop(int(game_id), None)
    if settings is not None:
        settings.set(RATINGS_KEY, json.dumps({str(k): v for k, v in r.items()}))
    return r


def game_days(sessions: list, days: int = 14, today: Optional[dt.date] = None) -> list:
    """[(date, seconds)] of one game's play for the last `days` days, oldest first."""
    today = today or dt.date.today()
    start = today - dt.timedelta(days=days - 1)
    buckets = {start + dt.timedelta(days=i): 0 for i in range(days)}
    for s in sessions:
        d = _day(s["started_at"])
        if d in buckets:
            buckets[d] += s.get("duration_s") or 0
    return sorted(buckets.items())
