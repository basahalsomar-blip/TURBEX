"""App-wide moderation (no networking): roles, ban / timeout states, and the People list.

The list lives in the owner's Supabase project. Every TURBEX checks in (device id + its own secret key, name,
version) and gets back its state; owner and honor holders can list everyone and act. All rules are enforced
by the database functions (see supabase/turbex.sql); this module only reads their answers.
"""
from __future__ import annotations

import time
from typing import Optional, Tuple

FOREVER = -1
TIMEOUTS = (10, 60, 360, 1440, 10080)       # minutes: 10 min, 1 h, 6 h, 1 day, 1 week
OWNER, HONOR, MEMBER = "owner", "honor", "member"
OWNER_ACTIONS = ("ban", "unban", "timeout", "untimeout", "honor", "unhonor")
HONOR_ACTIONS = ("timeout", "untimeout")
STATES = ("ok", "banned", "timeout")


def parse_checkin(res) -> Optional[dict]:
    """Server answer -> {"state", "until", "role"}, or None when the answer is unusable."""
    if not isinstance(res, dict) or "error" in res:
        return None
    state = res.get("state")
    role = res.get("role", MEMBER)
    try:
        until = float(res.get("until", 0))
    except (TypeError, ValueError):
        return None
    if state not in STATES:
        return None
    news = res.get("news") if isinstance(res.get("news"), dict) else {}
    try:
        news_id = int(news.get("id", 0))
    except (TypeError, ValueError):
        news_id = 0
    return {"state": state, "until": until, "role": role if role in (OWNER, HONOR, MEMBER) else MEMBER,
            "reason": str(res.get("reason") or "")[:200],
            "news": {"id": news_id, "text": str(news.get("text") or "")[:300]}}


def lock_state(status: Optional[dict], now: Optional[float] = None) -> Tuple[str, float]:
    """("ok", 0) | ("banned", -1) | ("timeout", until). A timeout that ran out is ok again."""
    now = time.time() if now is None else now
    if not status or status.get("role") == OWNER:
        return "ok", 0
    if status["state"] == "banned":
        return "banned", FOREVER
    if status["state"] == "timeout" and status["until"] > now:
        return "timeout", status["until"]
    return "ok", 0


def allowed(role: str, action: str) -> bool:
    return action in (OWNER_ACTIONS if role == OWNER else HONOR_ACTIONS if role == HONOR else ())


def clean_rows(people) -> list:
    """People list from the server -> safe rows sorted: banned, timed out, honor, then most recently seen."""
    rows = []
    for p in people if isinstance(people, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            continue
        try:
            until, seen = float(p.get("until", 0)), float(p.get("seen", 0))
        except (TypeError, ValueError):
            continue
        rows.append({"id": p["id"], "name": str(p.get("name") or "")[:40] or "TURBEX-" + p["id"][:6],
                     "version": str(p.get("version") or "")[:20],
                     "role": p.get("role") if p.get("role") in (OWNER, HONOR) else MEMBER,
                     "state": p.get("state") if p.get("state") in STATES else "ok", "until": until, "seen": seen,
                     "reason": str(p.get("reason") or "")[:200]})
    order = {"banned": 0, "timeout": 1, "ok": 2}
    rows.sort(key=lambda r: (r["role"] != OWNER, order[r["state"]], r["role"] != HONOR, -r["seen"]))
    return rows


def ago(seen: float, now: Optional[float] = None) -> Tuple[str, int]:
    """("now"|"min"|"hour"|"day", n) for 'last seen'."""
    now = time.time() if now is None else now
    s = max(0, int(now - seen))
    if s < 120:
        return "now", 0
    if s < 3600:
        return "min", s // 60
    if s < 86400:
        return "hour", s // 3600
    return "day", s // 86400


ONLINE_SECONDS = 11 * 60              # TURBEX checks in every 5 minutes
FILTERS = ("all", "online", "blocked", "old")


def is_online(row: dict, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    return now - row["seen"] <= ONLINE_SECONDS


def version_tuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return ()


def filter_rows(rows: list, kind: str, latest: str, now: Optional[float] = None) -> list:
    """all | online (seen in the last few minutes) | blocked (banned or timed out) | old (older version)."""
    if kind == "online":
        return [r for r in rows if is_online(r, now)]
    if kind == "blocked":
        return [r for r in rows if r["state"] != "ok"]
    if kind == "old":
        top = version_tuple(latest)
        return [r for r in rows if version_tuple(r["version"]) < top]
    return list(rows)
