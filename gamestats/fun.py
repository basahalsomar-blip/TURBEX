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


# ---------------------------------------------------------------------------------------- when you play
def calendar(sessions: list, weeks: int = 16, today: Optional[dt.date] = None) -> list:
    """Activity grid: list of weeks (oldest first), each a list of 7 (date, seconds) Sunday..Saturday.
    Days after today are (date, -1)."""
    today = today or dt.date.today()
    per_day = {}
    for s in sessions:
        d = _day(s["started_at"])
        per_day[d] = per_day.get(d, 0) + (s.get("duration_s") or 0)
    this_sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    start = this_sunday - dt.timedelta(weeks=weeks - 1)
    out = []
    for w in range(weeks):
        col = []
        for i in range(7):
            d = start + dt.timedelta(days=w * 7 + i)
            col.append((d, -1 if d > today else per_day.get(d, 0)))
        out.append(col)
    return out


def level(seconds: int) -> int:
    """0 none, 1 < 30 min, 2 < 1 h, 3 < 3 h, 4 = 3 h or more."""
    if seconds <= 0:
        return 0
    for i, limit in enumerate((1800, 3600, 10800), 1):
        if seconds < limit:
            return i
    return 4


def hour_buckets(sessions: list) -> list:
    """Seconds played by the hour of day you started (24 values)."""
    hours = [0] * 24
    for s in sessions:
        dur = s.get("duration_s") or 0
        if dur > 0:
            hours[dt.datetime.fromtimestamp(s["started_at"]).hour] += dur
    return hours


def favorite_time(hours: list) -> str:
    """morning (5-12) | afternoon (12-17) | evening (17-22) | night (22-5) | "" when no data."""
    parts = {"morning": range(5, 12), "afternoon": range(12, 17), "evening": range(17, 22),
             "night": list(range(22, 24)) + list(range(0, 5))}
    totals = {k: sum(hours[h] for h in hs) for k, hs in parts.items()}
    best = max(totals, key=totals.get)
    return best if totals[best] > 0 else ""


def week_compare(sessions: list, today: Optional[dt.date] = None):
    """(seconds in the last 7 days, seconds in the 7 days before that)."""
    today = today or dt.date.today()
    this = last = 0
    for s in sessions:
        age = (today - _day(s["started_at"])).days
        if 0 <= age < 7:
            this += s.get("duration_s") or 0
        elif 7 <= age < 14:
            last += s.get("duration_s") or 0
    return this, last


# ---------------------------------------------------------------------------------------- player level
def player_level(seconds: float) -> tuple:
    """(level, progress 0..1 to the next level). Level L starts at 2*(L-1)^2 hours played:
    Lv 2 = 2 h, Lv 3 = 8 h, Lv 5 = 32 h, Lv 10 = 162 h."""
    hours = max(0.0, (seconds or 0) / 3600)
    lvl = int((hours / 2) ** 0.5) + 1
    start, nxt = 2 * (lvl - 1) ** 2, 2 * lvl ** 2
    return lvl, min(1.0, max(0.0, (hours - start) / (nxt - start)))


# ---------------------------------------------------------------------------------------- weekly challenges
CHALLENGES = (("days", 4), ("variety", 3), ("hours", 5 * 3600), ("marathon", 1), ("comeback", 1), ("weekend", 2))


def week_start(today: Optional[dt.date] = None) -> dt.date:
    """Weeks start on Sunday."""
    today = today or dt.date.today()
    return today - dt.timedelta(days=(today.weekday() + 1) % 7)


def challenges(sessions: list, today: Optional[dt.date] = None) -> list:
    """[(key, value, target)] for this week (Sunday..today). Value is capped at target."""
    start = week_start(today)
    today = today or dt.date.today()
    week = [s for s in sessions if start <= _day(s["started_at"]) <= today and (s.get("duration_s") or 0) > 0]
    before = [s for s in sessions if _day(s["started_at"]) < start and (s.get("duration_s") or 0) > 0]
    last_before = {}
    for s in before:
        g = s.get("game_id")
        last_before[g] = max(last_before.get(g, dt.date.min), _day(s["started_at"]))
    comeback = any(g in last_before and (start - last_before[g]).days >= 30
                   for g in {s.get("game_id") for s in week})
    value = {
        "days": len({_day(s["started_at"]) for s in week}),
        "variety": len({s.get("game_id") for s in week}),
        "hours": sum(s["duration_s"] for s in week),
        "marathon": 1 if any(s["duration_s"] >= 3600 for s in week) else 0,
        "comeback": 1 if comeback else 0,
        "weekend": len({_day(s["started_at"]).weekday() for s in week} & {4, 5}),   # Friday, Saturday
    }
    return [(k, min(value[k], t), t) for k, t in CHALLENGES]


# ---------------------------------------------------------------------------------------- per-game numbers
def game_facts(sessions: list, game_id: int) -> dict:
    """Numbers for one game from TURBEX sessions: count, total, average, longest, first and last day,
    and its rank among all your games by tracked time (0 when never played)."""
    totals = {}
    for s in sessions:
        d = s.get("duration_s") or 0
        if d > 0:
            totals[s.get("game_id")] = totals.get(s.get("game_id"), 0) + d
    mine = [s for s in sessions if s.get("game_id") == game_id and (s.get("duration_s") or 0) > 0]
    if not mine:
        return {"count": 0, "total": 0, "avg": 0, "longest": 0, "first": None, "last": None, "rank": 0,
                "of": len(totals)}
    order = sorted(totals, key=lambda g: totals[g], reverse=True)
    total = sum(s["duration_s"] for s in mine)
    return {"count": len(mine), "total": total, "avg": total // len(mine),
            "longest": max(s["duration_s"] for s in mine),
            "first": _day(min(s["started_at"] for s in mine)), "last": _day(max(s["started_at"] for s in mine)),
            "rank": order.index(game_id) + 1, "of": len(totals)}


def podium(sessions: list, n: int = 3) -> list:
    """[(game_id, seconds)] most played first."""
    totals = {}
    for s in sessions:
        d = s.get("duration_s") or 0
        if d > 0:
            totals[s.get("game_id")] = totals.get(s.get("game_id"), 0) + d
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:n]


def past_weeks(sessions: list, weeks: int = 6, today: Optional[dt.date] = None) -> list:
    """[(sunday, challenges done, total)] for the weeks before this one, most recent first."""
    start = week_start(today)
    out = []
    for k in range(1, weeks + 1):
        sunday = start - dt.timedelta(weeks=k)
        res = challenges(sessions, sunday + dt.timedelta(days=6))
        out.append((sunday, sum(1 for _, v, t in res if v >= t), len(res)))
    return out


# ---------------------------------------------------------------------------------------- year in review
def year_summary(sessions: list, year: int) -> dict:
    """Your year: total time, sessions, days played, top game, busiest month, longest session, best streak."""
    ys = [s for s in sessions if (s.get("duration_s") or 0) > 0 and _day(s["started_at"]).year == year]
    if not ys:
        return {"total": 0}
    per_game, per_month = {}, {}
    for s in ys:
        per_game[s.get("game_id")] = per_game.get(s.get("game_id"), 0) + s["duration_s"]
        m = _day(s["started_at"]).month
        per_month[m] = per_month.get(m, 0) + s["duration_s"]
    top = max(per_game, key=per_game.get)
    return {"total": sum(s["duration_s"] for s in ys), "sessions": len(ys), "days": len(played_days(ys)),
            "games": len(per_game), "top_game": top, "top_secs": per_game[top],
            "month": max(per_month, key=per_month.get), "longest": max(s["duration_s"] for s in ys),
            "streak": best_streak(ys)}


# ---------------------------------------------------------------------------------------- on this day
def on_this_day(sessions: list, today: Optional[dt.date] = None) -> Optional[tuple]:
    """("year"|"month"|"week", game_id) for the game you played most exactly a year, a month or a week ago."""
    today = today or dt.date.today()

    def back_months(n):
        y, m = today.year, today.month - n
        while m <= 0:
            m += 12
            y -= 1
        try:
            return dt.date(y, m, today.day)
        except ValueError:          # e.g. 31st in a 30-day month
            return None

    for key, day in (("year", back_months(12)), ("month", back_months(1)), ("week", today - dt.timedelta(days=7))):
        if day is None:
            continue
        per = {}
        for s in sessions:
            if (s.get("duration_s") or 0) > 0 and _day(s["started_at"]) == day:
                per[s.get("game_id")] = per.get(s.get("game_id"), 0) + s["duration_s"]
        if per:
            return key, max(per, key=per.get)
    return None


# ---------------------------------------------------------------------------------------- forgotten games
def forgotten(games: list) -> list:
    """Installed games, the ones you haven't touched the longest first (never played = oldest)."""
    return sorted([g for g in games if getattr(g, "installed", False) and not getattr(g, "hidden", False)],
                  key=lambda g: (g.last_played or 0, g.title.lower()))


# ---------------------------------------------------------------------------------------- daily mission
MISSION_MIN = 20


def daily_mission(games: list, sessions: list, today: Optional[dt.date] = None) -> Optional[dict]:
    """Today's mission: play one of your forgotten installed games for 20 minutes.
    The same game all day (picked from the 5 most forgotten by the date). {"game_id", "done_s", "goal_s"}"""
    today = today or dt.date.today()
    pool = forgotten(games)[:5]
    if not pool:
        return None
    g = pool[today.toordinal() % len(pool)]
    done = sum(s.get("duration_s") or 0 for s in sessions
               if s.get("game_id") == g.id and _day(s["started_at"]) == today)
    return {"game_id": g.id, "done_s": min(done, MISSION_MIN * 60), "goal_s": MISSION_MIN * 60}


# ---------------------------------------------------------------------------------------- per-game medals
MEDALS = ((3600, "🥉"), (10 * 3600, "🥈"), (50 * 3600, "🥇"), (100 * 3600, "💎"))


def game_medals(seconds: int) -> dict:
    """{"have": [emoji...], "next": (emoji, hours) or None, "progress": 0..1 to the next one}."""
    have = [e for limit, e in MEDALS if seconds >= limit]
    nxt = next(((limit, e) for limit, e in MEDALS if seconds < limit), None)
    if nxt is None:
        return {"have": have, "next": None, "progress": 1.0}
    prev = max([limit for limit, _ in MEDALS if limit <= seconds] + [0])
    return {"have": have, "next": (nxt[1], nxt[0] // 3600),
            "progress": (seconds - prev) / (nxt[0] - prev), "left": nxt[0] - seconds}


# ---------------------------------------------------------------------------------------- months
def last_months(sessions: list, n: int = 12, today: Optional[dt.date] = None) -> list:
    """[(month 1..12, year, seconds)] oldest first, ending with this month."""
    today = today or dt.date.today()
    keys = []
    y, m = today.year, today.month
    for _ in range(n):
        keys.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    totals = {k: 0 for k in keys}
    for s in sessions:
        d = _day(s["started_at"])
        if (d.year, d.month) in totals:
            totals[(d.year, d.month)] += s.get("duration_s") or 0
    return [(m, y, totals[(y, m)]) for y, m in keys]


# ---------------------------------------------------------------------------------------- gamer card
def card_data(games: list, sessions: list, name: str, today: Optional[dt.date] = None) -> dict:
    """Everything the shareable gamer card shows, from TURBEX sessions only."""
    today = today or dt.date.today()
    played = [s for s in sessions if (s.get("duration_s") or 0) > 0]
    total = sum(s["duration_s"] for s in played)
    lvl, prog = player_level(total)
    by_id = {g.id: g for g in games}
    top = []
    for gid, secs in podium(played, 3):
        g = by_id.get(gid)
        if g is not None:
            top.append({"title": g.title, "seconds": secs, "cover": getattr(g, "cover_path", None) or ""})
    badges = achievements(games, played, today)
    return {"name": (name or "").strip()[:24], "level": lvl, "progress": prog, "total": total,
            "games": len({s.get("game_id") for s in played}), "library": len(games),
            "streak": streak(played, today), "best_streak": best_streak(played),
            "badges": sum(1 for b in badges if b.done), "badges_of": len(badges),
            "badge_icons": [b.icon for b in badges if b.done][:8], "top": top,
            "year": today.year, "year_total": year_summary(played, today.year).get("total", 0)}
