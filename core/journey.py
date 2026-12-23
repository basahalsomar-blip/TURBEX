"""Game journey: where you are with each game (want to play, playing, finished, 100%, dropped),
when you finished it, and a summary for the Stats board. Kept in the settings as JSON."""
from __future__ import annotations

import datetime as dt
import json

KEY = "game_journey"
STATUSES = ("want", "playing", "finished", "complete", "dropped")
ICONS = {"want": "🎯", "playing": "🎮", "finished": "✅", "complete": "💯", "dropped": "💤"}
DONE = ("finished", "complete")


def load(settings) -> dict:
    """{game id: {"status": str, "since": iso date, "done": iso date|None}}"""
    raw = settings.get(KEY) if settings is not None else None
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except ValueError:
        return {}
    out = {}
    if not isinstance(data, dict):
        return out
    for k, v in data.items():
        try:
            gid = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(v, dict) and v.get("status") in STATUSES:
            out[gid] = {"status": v["status"], "since": str(v.get("since") or ""), "done": v.get("done") or None}
    return out


def _save(settings, data: dict):
    if settings is not None:
        settings.set(KEY, json.dumps({str(k): v for k, v in data.items()}))


def status_of(settings, game_id: int) -> str:
    e = load(settings).get(int(game_id))
    return e["status"] if e else ""


def set_status(settings, game_id: int, status: str, today: dt.date | None = None) -> dict:
    """Set a status ("" removes it). Finishing stamps the date once; it stays when you go finished -> 100%."""
    today = today or dt.date.today()
    data = load(settings)
    gid = int(game_id)
    old = data.get(gid)
    if status not in STATUSES:
        data.pop(gid, None)
    else:
        done = old.get("done") if old and old["status"] in DONE else None
        if status in DONE and not done:
            done = today.isoformat()
        if status not in DONE:
            done = None
        since = old["since"] if old and old["status"] == status else today.isoformat()
        data[gid] = {"status": status, "since": since, "done": done}
    _save(settings, data)
    return data


def on_launch(settings, game_id: int, today: dt.date | None = None) -> bool:
    """Starting a game you wanted to play (or dropped) moves it to Playing. True if it changed."""
    if status_of(settings, game_id) in ("want", "dropped"):
        set_status(settings, game_id, "playing", today)
        return True
    return False


def board(settings, games, today: dt.date | None = None) -> dict:
    """Columns for the Stats board and a few numbers.
    columns: {status: [(game id, title), ...]} sorted by most recent change;
    finished_year: games finished this year; backlog_pct: share of started-or-wanted games you finished."""
    today = today or dt.date.today()
    data = load(settings)
    titles = {g.id: g.title for g in games}
    cols = {s: [] for s in STATUSES}
    for gid, e in sorted(data.items(), key=lambda kv: kv[1].get("since") or "", reverse=True):
        if gid in titles:
            cols[e["status"]].append((gid, titles[gid]))
    year = str(today.year)
    finished_year = sum(1 for gid, e in data.items()
                        if gid in titles and e["status"] in DONE and str(e.get("done") or "").startswith(year))
    done = len(cols["finished"]) + len(cols["complete"])
    todo = len(cols["want"]) + len(cols["playing"])
    return {"columns": cols, "finished_year": finished_year, "done": done, "todo": todo,
            "backlog_pct": round(100 * done / (done + todo)) if done + todo else 0,
            "total": sum(len(v) for v in cols.values())}


def filter_games(settings, games, status: str):
    """Library filter: games with this journey status ("done" = finished or 100%)."""
    data = load(settings)
    want = DONE if status == "done" else (status,)
    return [g for g in games if data.get(g.id, {}).get("status") in want]
