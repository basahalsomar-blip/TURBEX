"""“What should I play now?” — rank your installed games for the time you have and your mood,
with short reasons you can read. No Qt here."""
from __future__ import annotations

import math
import random
import time as _time

TIMES = {"short": 30, "mid": 60, "long": 150}          # minutes you have
MOODS = ("continue", "new", "comfort", "any")


def avg_sessions(sessions: list) -> dict:
    """{game id: average session seconds} (sessions under a minute are ignored)."""
    tot, cnt = {}, {}
    for s in sessions or []:
        d = s.get("duration_s") or 0
        gid = s.get("game_id")
        if gid is None or d < 60:
            continue
        tot[gid] = tot.get(gid, 0) + d
        cnt[gid] = cnt.get(gid, 0) + 1
    return {g: tot[g] / cnt[g] for g in tot}


def _days_since(ts, now) -> int | None:
    return None if not ts else max(0, int((now - ts) // 86400))


def score_game(g, avg_s, rating: int, status: str, minutes: int, mood: str, now: float) -> tuple:
    """(score, reasons) for one game. reasons: [(i18n key, fmt dict)], best first."""
    sc, why = 0.0, []
    played = (g.tracked_seconds or 0) > 0 or bool(g.last_played)
    days = _days_since(g.last_played, now)
    # time fit
    if avg_s:
        avg_m = avg_s / 60
        fit = 1 - min(1.0, abs(avg_m - minutes) / max(minutes, avg_m))
        sc += 2.2 * fit
        if fit > 0.6:
            why.append(("rs_fits", {"m": round(avg_m)}))
    else:
        sc += 0.8
    # mood
    if mood == "continue":
        if status == "playing":
            sc += 3.5
            why.insert(0, ("rs_playing", {}))
        elif played and days is not None and days <= 30:
            sc += 1.8
        if status in ("finished", "complete"):
            sc -= 2.5
        if status == "dropped":
            sc -= 1.5
        if not played:
            sc -= 1.0
    elif mood == "new":
        if status == "want":
            sc += 3.5
            why.insert(0, ("rs_want", {}))
        if not played:
            sc += 3.0
            why.append(("rs_new", {}))
        elif (g.tracked_seconds or 0) < 3600:
            sc += 1.2
            why.append(("rs_barely", {}))
        if status in ("finished", "complete", "playing"):
            sc -= 2.5
    elif mood == "comfort":
        if rating:
            sc += 0.9 * rating
        hours = (g.tracked_seconds or 0) / 3600
        if hours:
            sc += min(2.5, math.log1p(hours))
            if hours >= 2:
                why.append(("rs_hours", {"h": round(hours)}))
        if status in ("finished", "complete"):
            sc += 0.8
            why.append(("rs_replay", {}))
        if not played:
            sc -= 2.0
    else:  # any
        sc += 0.4 * (rating or 2)
    if rating >= 4:
        why.append(("rs_rated", {"s": "★" * rating}))
    # how long since you played it
    if days is not None:
        if days == 0 and mood != "continue":
            sc -= 1.5
        elif days >= 14 and mood in ("comfort", "any"):
            sc += 1.0
            why.append(("rs_missed", {"d": days}))
        elif mood == "continue" and days <= 7:
            why.append(("rs_recent", {"d": days}))
    if status == "dropped" and mood != "any":
        sc -= 1.0
    return sc, why


def suggest(games, sessions, ratings: dict, journey: dict, time_key: str = "mid", mood: str = "any",
            seed: int = 0, n: int = 3, now: float | None = None) -> list:
    """Best n picks: [{"game": g, "score": float, "reasons": [(key, fmt), ...] (max 3)}].
    `seed` adds a little variety so “another one” gives different picks."""
    now = now or _time.time()
    minutes = TIMES.get(time_key, 60)
    mood = mood if mood in MOODS else "any"
    avg = avg_sessions(sessions)
    rng = random.Random(seed)
    out = []
    for g in games:
        if not getattr(g, "installed", False) or getattr(g, "hidden", False):
            continue
        status = (journey.get(g.id) or {}).get("status", "")
        sc, why = score_game(g, avg.get(g.id), int(ratings.get(g.id, 0) or 0), status, minutes, mood, now)
        sc += rng.uniform(0, 1.6 if mood == "any" else 0.7)
        out.append({"game": g, "score": round(sc, 3), "reasons": why[:3]})
    out.sort(key=lambda r: (-r["score"], r["game"].title.lower()))
    return out[:n]
