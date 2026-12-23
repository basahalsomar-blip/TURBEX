"""Play diary: after a session you say how it went (😍 🙂 😐 😤) and maybe write a line.
Kept in the settings as JSON (newest last, at most MAX entries). No Qt here."""
from __future__ import annotations

import json
import time as _time

KEY = "play_diary"
MAX = 500
MIN_SESSION_S = 10 * 60          # ask only after sessions of 10 minutes or more
MOODS = ("love", "good", "meh", "rage")
ICONS = {"love": "😍", "good": "🙂", "meh": "😐", "rage": "😤"}
POINTS = {"love": 3, "good": 2, "meh": 1, "rage": 0}


def load(settings) -> list:
    raw = settings.get(KEY) if settings is not None else None
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return []
    out = []
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict) or e.get("mood") not in MOODS:
            continue
        try:
            out.append({"game_id": int(e["game_id"]), "ts": int(e.get("ts") or 0),
                        "duration": int(e.get("duration") or 0), "mood": e["mood"],
                        "note": str(e.get("note") or "")[:280]})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def add(settings, game_id: int, mood: str, note: str = "", duration: int = 0, ts: int | None = None) -> bool:
    if settings is None or mood not in MOODS:
        return False
    data = load(settings)
    data.append({"game_id": int(game_id), "ts": int(ts or _time.time()), "duration": int(duration or 0),
                 "mood": mood, "note": (note or "").strip()[:280]})
    settings.set(KEY, json.dumps(data[-MAX:], ensure_ascii=False))
    return True


def remove(settings, game_id: int, ts: int) -> bool:
    data = load(settings)
    keep = [e for e in data if not (e["game_id"] == int(game_id) and e["ts"] == int(ts))]
    if len(keep) == len(data):
        return False
    settings.set(KEY, json.dumps(keep, ensure_ascii=False))
    return True


def for_game(settings, game_id: int, limit: int = 20) -> list:
    """Newest first."""
    return [e for e in reversed(load(settings)) if e["game_id"] == int(game_id)][:limit]


def should_ask(settings, duration) -> bool:
    if settings is None or not duration or duration < MIN_SESSION_S:
        return False
    return (settings.get("diary_prompt") or "on") != "off"


def game_mood(entries: list):
    """Average mood of a game's entries as an icon, or None."""
    if not entries:
        return None
    avg = sum(POINTS[e["mood"]] for e in entries) / len(entries)
    return ICONS["love"] if avg >= 2.5 else ICONS["good"] if avg >= 1.6 else ICONS["meh"] if avg >= 0.8 else ICONS["rage"]


def summary(settings, games) -> dict:
    """Numbers for the Stats card: counts per mood, the game that makes you happiest, the one that makes you rage,
    and how many good sessions in a row (newest backwards)."""
    titles = {g.id: g.title for g in games}
    data = [e for e in load(settings) if e["game_id"] in titles]
    counts = {m: 0 for m in MOODS}
    per = {}
    for e in data:
        counts[e["mood"]] += 1
        per.setdefault(e["game_id"], []).append(POINTS[e["mood"]])
    happy = [(sum(v) / len(v), len(v), gid) for gid, v in per.items() if len(v) >= 2]
    happiest = max(happy, default=None)
    rage = {}
    for e in data:
        if e["mood"] == "rage":
            rage[e["game_id"]] = rage.get(e["game_id"], 0) + 1
    rage_game = max(rage.items(), key=lambda kv: (kv[1], -kv[0]), default=None)
    good_run = 0
    for e in reversed(data):
        if e["mood"] in ("love", "good"):
            good_run += 1
        else:
            break
    return {"total": len(data), "counts": counts,
            "happiest": (titles[happiest[2]], round(happiest[0] / 3 * 100)) if happiest else None,
            "rage": (titles[rage_game[0]], rage_game[1]) if rage_game else None,
            "good_run": good_run,
            "latest": [(titles[e["game_id"]], e) for e in reversed(data)][:5]}
