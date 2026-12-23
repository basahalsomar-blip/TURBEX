"""Wishlist: games you want to get later, kept in the settings as JSON, plus store search links."""
from __future__ import annotations

import json
import time
from urllib.parse import quote

KEY = "wishlist"
STORES = {
    "steam": "https://store.steampowered.com/search/?term={q}",
    "epic": "https://store.epicgames.com/browse?q={q}",
    "xbox": "https://www.xbox.com/search?q={q}",
}
PRIORITIES = ("high", "normal", "low")


def load(settings) -> list:
    raw = settings.get(KEY) if settings is not None else None
    try:
        items = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("name") or "").strip():
            out.append({"name": str(it["name"]).strip()[:120],
                        "priority": it.get("priority") if it.get("priority") in PRIORITIES else "normal",
                        "note": str(it.get("note") or "")[:300],
                        "added": int(it.get("added") or 0),
                        "done": bool(it.get("done"))})
    return out


def save(settings, items: list):
    settings.set(KEY, json.dumps(items, ensure_ascii=False))


def add(items: list, name: str, priority: str = "normal", note: str = "", now: int = 0) -> list:
    name = (name or "").strip()[:120]
    if not name or any(i["name"].lower() == name.lower() for i in items):
        return items
    return items + [{"name": name, "priority": priority if priority in PRIORITIES else "normal",
                     "note": (note or "")[:300], "added": now or int(time.time()), "done": False}]


def remove(items: list, name: str) -> list:
    return [i for i in items if i["name"].lower() != (name or "").lower()]


def toggle_done(items: list, name: str) -> list:
    return [dict(i, done=not i["done"]) if i["name"].lower() == (name or "").lower() else i for i in items]


def sorted_items(items: list) -> list:
    """Not-yet-got first, then by priority, then newest first."""
    rank = {p: n for n, p in enumerate(PRIORITIES)}
    return sorted(items, key=lambda i: (i["done"], rank.get(i["priority"], 1), -i["added"]))


def store_url(store: str, name: str) -> str:
    return STORES[store].format(q=quote(name))


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def free_matches(items: list, free_titles: list) -> set:
    """Names on the wishlist (not yet got) that are free right now: same title, ignoring case,
    spaces and punctuation, or one contains the other (e.g. "Hades" / "Hades II Deluxe")."""
    free = [_norm(t) for t in free_titles if _norm(t)]
    out = set()
    for it in items:
        n = _norm(it["name"])
        if not it["done"] and len(n) >= 3 and any(n == f or n in f or f in n for f in free):
            out.add(it["name"])
    return out


def share_text(items: list, title: str = "My TURBEX wishlist") -> str:
    """Plain text to paste in a chat: games not got yet, most wanted first."""
    icon = {"high": "🔥", "normal": "⭐", "low": "💤"}
    lines = [f"🎮 {title}"]
    for it in sorted_items(items):
        if not it["done"]:
            lines.append(f"{icon.get(it['priority'], '⭐')} {it['name']}" + (f" — {it['note']}" if it["note"] else ""))
    return "\n".join(lines)
