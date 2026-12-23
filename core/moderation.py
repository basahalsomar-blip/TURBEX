"""App-wide moderation (no networking): who is banned or timed out from TURBEX, and who holds honor.

The list lives in one JSON file on GitHub (repo branch "moderation"). Every TURBEX reads it; only the owner's
PC can write it (with the owner's own GitHub token). Honor holders send their timeouts through the owner's chat.

{"version": 1, "owner": "<device id>", "honor": ["<id>"],
 "bans": {"<id>": {"name": "...", "until": -1 | <unix time>, "by": "<id>"}},
 "people": {"<id>": {"name": "...", "seen": <unix time>}}}
"""
from __future__ import annotations

import copy
import re
import time
from typing import Optional, Tuple

FOREVER = -1
TIMEOUTS = (10, 60, 360, 1440, 10080)       # minutes: 10 min, 1 h, 6 h, 1 day, 1 week
OWNER, HONOR, MEMBER = "owner", "honor", "member"
OWNER_ACTIONS = ("ban", "unban", "timeout", "untimeout", "honor", "unhonor")
HONOR_ACTIONS = ("timeout", "untimeout")
MAX_PEOPLE = 5000
_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


class ModError(Exception):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def empty() -> dict:
    return {"version": 1, "owner": "", "honor": [], "bans": {}, "people": {}}


def clean(data) -> dict:
    """Accept only well-formed data from the file (it is read from the internet)."""
    out = empty()
    if not isinstance(data, dict):
        return out
    owner = data.get("owner")
    out["owner"] = owner if isinstance(owner, str) and _ID.fullmatch(owner) else ""
    out["honor"] = [i for i in data.get("honor") or [] if isinstance(i, str) and _ID.fullmatch(i)][:200]
    for k, v in (data.get("bans") or {}).items() if isinstance(data.get("bans"), dict) else []:
        if isinstance(k, str) and _ID.fullmatch(k) and isinstance(v, dict):
            try:
                until = float(v.get("until", FOREVER))
            except (TypeError, ValueError):
                continue
            out["bans"][k] = {"name": str(v.get("name", "?"))[:40], "until": until, "by": str(v.get("by", ""))[:64]}
    for k, v in (data.get("people") or {}).items() if isinstance(data.get("people"), dict) else []:
        if isinstance(k, str) and _ID.fullmatch(k) and isinstance(v, dict) and len(out["people"]) < MAX_PEOPLE:
            try:
                seen = float(v.get("seen", 0))
            except (TypeError, ValueError):
                seen = 0.0
            out["people"][k] = {"name": str(v.get("name", "?"))[:40], "seen": seen}
    return out


def role(data: dict, my_id: str) -> str:
    if my_id and data.get("owner") == my_id:
        return OWNER
    if my_id in data.get("honor", []):
        return HONOR
    return MEMBER


def status(data: dict, my_id: str, now: Optional[float] = None) -> Tuple[str, float]:
    """("ok", 0) | ("banned", -1) | ("timeout", until). The owner is never locked out."""
    now = time.time() if now is None else now
    if not my_id or data.get("owner") == my_id:
        return "ok", 0
    b = data.get("bans", {}).get(my_id)
    if not b:
        return "ok", 0
    if b["until"] == FOREVER:
        return "banned", FOREVER
    if b["until"] > now:
        return "timeout", b["until"]
    return "ok", 0


def prune(data: dict, now: Optional[float] = None) -> dict:
    """Drop finished timeouts."""
    now = time.time() if now is None else now
    data["bans"] = {k: v for k, v in data["bans"].items() if v["until"] == FOREVER or v["until"] > now}
    return data


def add_people(data: dict, people: dict, now: Optional[float] = None) -> bool:
    """Merge {id: name} into the people list. Returns True if anything changed."""
    now = time.time() if now is None else now
    changed = False
    for pid, name in people.items():
        if not (isinstance(pid, str) and _ID.fullmatch(pid)):
            continue
        name = str(name or "?")[:40]
        cur = data["people"].get(pid)
        if cur is None and len(data["people"]) >= MAX_PEOPLE:
            continue
        if cur is None or cur["name"] != name or now - cur["seen"] > 3600:
            data["people"][pid] = {"name": name, "seen": now}
            changed = True
    return changed


def apply(data: dict, actor: str, action: str, target: str, minutes: Optional[int] = None,
          name: str = "", now: Optional[float] = None) -> dict:
    """Return a new list with the action applied, or raise ModError. actor = device id doing it."""
    now = time.time() if now is None else now
    data = copy.deepcopy(data)
    who = role(data, actor)
    allowed = OWNER_ACTIONS if who == OWNER else HONOR_ACTIONS if who == HONOR else ()
    if action not in allowed:
        raise ModError("pp_err_not_allowed")
    if not (isinstance(target, str) and _ID.fullmatch(target)):
        raise ModError("pp_err_no_person")
    if target == data["owner"] or target == actor:
        raise ModError("pp_err_not_owner_target")
    if who == HONOR and target in data["honor"]:
        raise ModError("pp_err_not_allowed")                  # honor can't time out other honor holders
    name = (name or data["people"].get(target, {}).get("name") or
            data["bans"].get(target, {}).get("name") or "?")[:40]
    if action == "ban":
        data["bans"][target] = {"name": name, "until": FOREVER, "by": actor}
        data["honor"] = [i for i in data["honor"] if i != target]
    elif action == "timeout":
        if minutes not in TIMEOUTS:
            raise ModError("pp_err_minutes")
        if data["bans"].get(target, {}).get("until") == FOREVER:
            raise ModError("pp_err_already_banned")
        data["bans"][target] = {"name": name, "until": now + minutes * 60, "by": actor}
    elif action in ("unban", "untimeout"):
        b = data["bans"].get(target)
        if not b:
            raise ModError("pp_err_not_banned")
        if who == HONOR and b["until"] == FOREVER:
            raise ModError("pp_err_not_allowed")              # honor can lift timeouts, not bans
        data["bans"].pop(target)
    elif action == "honor":
        if target not in data["honor"]:
            data["honor"].append(target)
    elif action == "unhonor":
        data["honor"] = [i for i in data["honor"] if i != target]
    return prune(data, now)


def people_rows(data: dict, extra: Optional[dict] = None, now: Optional[float] = None) -> list:
    """Everyone known, for the People page: dicts with id, name, role, state (ok/banned/timeout), until, seen."""
    now = time.time() if now is None else now
    names = {k: v["name"] for k, v in data["people"].items()}
    names.update({k: v for k, v in (extra or {}).items() if k not in names})
    for k, v in data["bans"].items():
        names.setdefault(k, v["name"])
    rows = []
    for pid, name in names.items():
        if pid == data["owner"]:
            continue
        st, until = status(data, pid, now)
        rows.append({"id": pid, "name": name, "role": HONOR if pid in data["honor"] else MEMBER,
                     "state": st, "until": until, "seen": data["people"].get(pid, {}).get("seen", 0)})
    order = {"banned": 0, "timeout": 1, "ok": 2}
    rows.sort(key=lambda r: (order[r["state"]], r["role"] != HONOR, r["name"].lower()))
    return rows
