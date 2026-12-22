"""SQLite storage for TURBEX.

Stores games, their platform sources, categories/collections, per-game settings, play sessions
and app settings. No passwords, tokens or other credentials are ever stored here.
"""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Iterable, Optional

from core.models import DiscoveredGame, Game, GameSettings, SourceRecord
from core.textnorm import normalize_title

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    norm_key TEXT NOT NULL,
    title_user INTEGER NOT NULL DEFAULT 0,
    cover_path TEXT,
    hero_path TEXT,
    cover_user INTEGER NOT NULL DEFAULT 0,
    favorite INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    added_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_games_norm ON games(norm_key);

CREATE TABLE IF NOT EXISTS game_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    install_path TEXT,
    executable TEXT,
    path_user INTEGER NOT NULL DEFAULT 0,
    installed INTEGER NOT NULL DEFAULT 1,
    platform_playtime_min INTEGER,
    platform_last_played INTEGER,
    uninstall_cmd TEXT,
    cover_local TEXT,
    hero_local TEXT,
    extra_json TEXT NOT NULL DEFAULT '{}',
    last_seen INTEGER,
    UNIQUE(source, source_id)
);
CREATE INDEX IF NOT EXISTS ix_sources_game ON game_sources(game_id);

-- Games the user removed from the TURBEX library; rescans must not bring them back.
CREATE TABLE IF NOT EXISTS excluded_sources (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT,
    PRIMARY KEY(source, source_id)
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    kind TEXT NOT NULL DEFAULT 'category'   -- 'category' | 'collection'
);
CREATE TABLE IF NOT EXISTS game_categories (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    PRIMARY KEY(game_id, category_id)
);

CREATE TABLE IF NOT EXISTS game_settings (
    game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    source TEXT,
    started_at INTEGER NOT NULL,
    ended_at INTEGER,
    duration_s INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_sessions_game ON sessions(game_id);
CREATE INDEX IF NOT EXISTS ix_sessions_start ON sessions(started_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_CATEGORIES = ["Multiplayer", "Story Games", "Racing", "FPS", "Survival", "Completed"]


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._listeners = []
        with self.tx() as c:
            c.executescript(SCHEMA)
            if c.execute("PRAGMA user_version").fetchone()[0] == 0:
                for name in DEFAULT_CATEGORIES:
                    c.execute("INSERT OR IGNORE INTO categories(name, kind) VALUES (?, 'category')", (name,))
                c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    # ---------------------------------------------------------------- plumbing
    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=15)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA journal_mode=WAL")
            self._local.conn = c
        return c

    class _Tx:
        def __init__(self, db):
            self.db = db

        def __enter__(self):
            self.db._write_lock.acquire()
            return self.db.conn

        def __exit__(self, et, ev, tb):
            try:
                if et is None:
                    self.db.conn.commit()
                else:
                    self.db.conn.rollback()
            finally:
                self.db._write_lock.release()
            return False

    def tx(self):
        return Database._Tx(self)

    def close(self):
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    def on_change(self, cb):
        """Register a callback(kind: str) fired after writes ('games', 'sessions', 'settings')."""
        self._listeners.append(cb)

    def _changed(self, kind):
        for cb in list(self._listeners):
            try:
                cb(kind)
            except Exception:  # listeners must never break storage
                log.exception("change listener failed")

    # ---------------------------------------------------------------- settings
    def get_setting(self, key: str, default=None):
        r = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if r is None:
            return default
        try:
            return json.loads(r["value"])
        except ValueError:
            return default

    def set_setting(self, key: str, value) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, json.dumps(value, ensure_ascii=False)))
        self._changed("settings")

    def all_settings(self) -> dict:
        return {r["key"]: json.loads(r["value"]) for r in self.conn.execute("SELECT key, value FROM settings")}

    def clear_settings(self) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM settings")
        self._changed("settings")

    # ---------------------------------------------------------------- sync from scans
    def sync_source(self, source: str, found: Iterable[DiscoveredGame], complete: bool = True) -> dict:
        """Insert/update games found by one integration.

        If `complete`, sources of this platform that were not found are marked Not Installed
        (they stay in the library). Returns counters for the scan report.
        """
        now = int(time.time())
        stats = {"added": 0, "updated": 0, "missing": 0, "excluded": 0}
        seen_ids = set()
        with self.tx() as c:
            excluded = {r[0] for r in c.execute("SELECT source_id FROM excluded_sources WHERE source=?", (source,))}
            for g in found:
                if g.source_id in excluded:
                    stats["excluded"] += 1
                    continue
                seen_ids.add(g.source_id)
                row = c.execute("SELECT id, game_id, path_user FROM game_sources WHERE source=? AND source_id=?",
                                (source, g.source_id)).fetchone()
                extra = json.dumps(g.extra, ensure_ascii=False)
                if row:
                    if row["path_user"]:
                        c.execute("""UPDATE game_sources SET installed=?, platform_playtime_min=?, platform_last_played=?,
                                     uninstall_cmd=?, cover_local=?, hero_local=?, extra_json=?, last_seen=? WHERE id=?""",
                                  (int(g.installed), g.platform_playtime_min, g.platform_last_played, g.uninstall_cmd,
                                   g.cover_local, g.hero_local, extra, now, row["id"]))
                    else:
                        c.execute("""UPDATE game_sources SET install_path=?, executable=?, installed=?, platform_playtime_min=?,
                                     platform_last_played=?, uninstall_cmd=?, cover_local=?, hero_local=?, extra_json=?, last_seen=?
                                     WHERE id=?""",
                                  (g.install_path, g.executable, int(g.installed), g.platform_playtime_min,
                                   g.platform_last_played, g.uninstall_cmd, g.cover_local, g.hero_local, extra, now, row["id"]))
                    c.execute("UPDATE games SET title=?, norm_key=? WHERE id=? AND title_user=0",
                              (g.title, normalize_title(g.title), row["game_id"]))
                    stats["updated"] += 1
                    continue
                key = normalize_title(g.title)
                # same game from another platform? attach instead of duplicating
                match = c.execute(
                    """SELECT g.id FROM games g WHERE g.norm_key=? AND NOT EXISTS
                       (SELECT 1 FROM game_sources s WHERE s.game_id=g.id AND s.source=?) LIMIT 1""",
                    (key, source)).fetchone()
                if match:
                    game_id = match["id"]
                else:
                    game_id = c.execute("INSERT INTO games(title, norm_key, added_at) VALUES (?,?,?)",
                                        (g.title, key, now)).lastrowid
                    stats["added"] += 1
                c.execute("""INSERT INTO game_sources(game_id, source, source_id, install_path, executable, installed,
                             platform_playtime_min, platform_last_played, uninstall_cmd, cover_local, hero_local, extra_json, last_seen)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (game_id, source, g.source_id, g.install_path, g.executable, int(g.installed),
                           g.platform_playtime_min, g.platform_last_played, g.uninstall_cmd, g.cover_local,
                           g.hero_local, extra, now))
            if complete:
                rows = c.execute("SELECT id, source_id FROM game_sources WHERE source=? AND installed=1", (source,)).fetchall()
                for r in rows:
                    if r["source_id"] not in seen_ids:
                        c.execute("UPDATE game_sources SET installed=0 WHERE id=?", (r["id"],))
                        stats["missing"] += 1
        self._changed("games")
        return stats

    # ---------------------------------------------------------------- manual games
    def add_manual_game(self, title: str, executable: str, args: str = "", cover_path: Optional[str] = None,
                        source: str = "manual") -> int:
        import uuid
        now = int(time.time())
        exe = Path(executable)
        with self.tx() as c:
            gid = c.execute("INSERT INTO games(title, norm_key, title_user, cover_path, cover_user, added_at) VALUES (?,?,?,?,?,?)",
                            (title, normalize_title(title), 1, cover_path, int(bool(cover_path)), now)).lastrowid
            c.execute("""INSERT INTO game_sources(game_id, source, source_id, install_path, executable, path_user, installed, last_seen)
                         VALUES (?,?,?,?,?,1,?,?)""",
                      (gid, source, uuid.uuid4().hex, str(exe.parent), str(exe), int(exe.exists()), now))
            if args:
                gs = GameSettings(game_id=gid, launch_args=args)
                c.execute("INSERT OR REPLACE INTO game_settings(game_id, data) VALUES (?,?)", (gid, _settings_json(gs)))
        self._changed("games")
        return gid

    def refresh_manual_status(self) -> int:
        """Re-check that manually added executables still exist. Returns number changed."""
        changed = 0
        with self.tx() as c:
            for r in c.execute("SELECT id, executable, installed FROM game_sources WHERE path_user=1 OR source IN ('manual','emulator','windows')").fetchall():
                ok = int(bool(r["executable"]) and Path(r["executable"]).exists())
                if ok != r["installed"]:
                    c.execute("UPDATE game_sources SET installed=? WHERE id=?", (ok, r["id"]))
                    changed += 1
        if changed:
            self._changed("games")
        return changed

    # ---------------------------------------------------------------- read
    def list_games(self, include_hidden: bool = False) -> list:
        c = self.conn
        sql = "SELECT * FROM games" + ("" if include_hidden else " WHERE hidden=0")
        games = {}
        for r in c.execute(sql):
            games[r["id"]] = Game(id=r["id"], title=r["title"], norm_key=r["norm_key"], cover_path=r["cover_path"],
                                  hero_path=r["hero_path"], cover_user=bool(r["cover_user"]), favorite=bool(r["favorite"]),
                                  hidden=bool(r["hidden"]), notes=r["notes"], added_at=r["added_at"], last_played=None)
        if not games:
            return []
        from integrations.catalog import source_priority
        for r in c.execute("SELECT * FROM game_sources"):
            g = games.get(r["game_id"])
            if g:
                g.sources.append(SourceRecord.from_row(r))
        for r in c.execute("""SELECT game_id, SUM(duration_s) total, COUNT(*) n, MAX(COALESCE(ended_at, started_at)) last
                              FROM sessions GROUP BY game_id"""):
            g = games.get(r["game_id"])
            if g:
                g.tracked_seconds = r["total"] or 0
                g.launch_count = r["n"]
                g.last_played = r["last"]
        for r in c.execute("""SELECT gc.game_id, c.name FROM game_categories gc JOIN categories c ON c.id=gc.category_id"""):
            g = games.get(r["game_id"])
            if g:
                g.categories.append(r["name"])
        for g in games.values():
            g.sources.sort(key=lambda s: (not s.installed, source_priority(s.source)))
            plat = [s.platform_last_played for s in g.sources if s.platform_last_played]
            if plat:
                g.last_played = max([g.last_played or 0] + plat)
        return list(games.values())

    def get_game(self, game_id: int) -> Optional[Game]:
        for g in self.list_games(include_hidden=True):
            if g.id == game_id:
                return g
        return None

    # ---------------------------------------------------------------- edits
    def update_game(self, game_id: int, **fields) -> None:
        allowed = {"title", "cover_path", "hero_path", "favorite", "hidden", "notes", "cover_user"}
        sets, vals = [], []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(k)
            sets.append(f"{k}=?")
            vals.append(int(v) if isinstance(v, bool) else v)
            if k == "title":
                sets += ["norm_key=?", "title_user=1"]
                vals.append(normalize_title(v))
        if not sets:
            return
        with self.tx() as c:
            c.execute(f"UPDATE games SET {', '.join(sets)} WHERE id=?", (*vals, game_id))
        self._changed("games")

    def set_cover_auto(self, game_id: int, cover_path: Optional[str], hero_path: Optional[str] = None) -> None:
        """Store an automatically found cover, never overriding one the user picked."""
        with self.tx() as c:
            if cover_path:
                c.execute("UPDATE games SET cover_path=? WHERE id=? AND cover_user=0", (cover_path, game_id))
            if hero_path:
                c.execute("UPDATE games SET hero_path=? WHERE id=?", (hero_path, game_id))
        self._changed("covers")

    def set_source_path(self, source_row_id: int, install_path: Optional[str], executable: Optional[str]) -> None:
        installed = int(bool((executable and Path(executable).exists()) or (install_path and Path(install_path).exists())))
        with self.tx() as c:
            c.execute("UPDATE game_sources SET install_path=?, executable=?, path_user=1, installed=? WHERE id=?",
                      (install_path, executable, installed, source_row_id))
        self._changed("games")

    def remove_game(self, game_id: int) -> None:
        """Remove from the TURBEX library only. Game files on disk are never touched."""
        with self.tx() as c:
            title = c.execute("SELECT title FROM games WHERE id=?", (game_id,)).fetchone()
            for r in c.execute("SELECT source, source_id FROM game_sources WHERE game_id=?", (game_id,)).fetchall():
                if r["source"] not in ("manual", "emulator", "windows"):
                    c.execute("INSERT OR IGNORE INTO excluded_sources(source, source_id, title) VALUES (?,?,?)",
                              (r["source"], r["source_id"], title["title"] if title else None))
            c.execute("DELETE FROM games WHERE id=?", (game_id,))
        self._changed("games")

    def list_excluded(self) -> list:
        return [dict(r) for r in self.conn.execute("SELECT * FROM excluded_sources ORDER BY title")]

    def clear_excluded(self) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM excluded_sources")

    # ---------------------------------------------------------------- categories & collections
    def list_categories(self, kind: Optional[str] = None) -> list:
        if kind:
            rows = self.conn.execute("SELECT * FROM categories WHERE kind=? ORDER BY name", (kind,))
        else:
            rows = self.conn.execute("SELECT * FROM categories ORDER BY kind, name")
        return [dict(r) for r in rows]

    def create_category(self, name: str, kind: str = "category") -> int:
        name = name.strip()
        if not name:
            raise ValueError("empty name")
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO categories(name, kind) VALUES (?,?)", (name, kind))
            cid = c.execute("SELECT id FROM categories WHERE name=?", (name,)).fetchone()["id"]
        self._changed("games")
        return cid

    def delete_category(self, cat_id: int) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM categories WHERE id=?", (cat_id,))
        self._changed("games")

    def rename_category(self, cat_id: int, name: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE categories SET name=? WHERE id=?", (name.strip(), cat_id))
        self._changed("games")

    def set_game_categories(self, game_id: int, names: Iterable[str]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM game_categories WHERE game_id=?", (game_id,))
            for n in names:
                r = c.execute("SELECT id FROM categories WHERE name=?", (n,)).fetchone()
                if r:
                    c.execute("INSERT OR IGNORE INTO game_categories VALUES (?,?)", (game_id, r["id"]))
        self._changed("games")

    def toggle_category(self, game_id: int, name: str, on: bool) -> None:
        with self.tx() as c:
            r = c.execute("SELECT id FROM categories WHERE name=?", (name,)).fetchone()
            if not r:
                return
            if on:
                c.execute("INSERT OR IGNORE INTO game_categories VALUES (?,?)", (game_id, r["id"]))
            else:
                c.execute("DELETE FROM game_categories WHERE game_id=? AND category_id=?", (game_id, r["id"]))
        self._changed("games")

    # ---------------------------------------------------------------- per-game settings
    def get_game_settings(self, game_id: int) -> GameSettings:
        r = self.conn.execute("SELECT data FROM game_settings WHERE game_id=?", (game_id,)).fetchone()
        gs = GameSettings(game_id=game_id)
        if r:
            data = json.loads(r["data"])
            for k, v in data.items():
                if hasattr(gs, k) and k != "game_id":
                    setattr(gs, k, v)
        return gs

    def save_game_settings(self, gs: GameSettings) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO game_settings(game_id, data) VALUES (?,?)", (gs.game_id, _settings_json(gs)))

    # ---------------------------------------------------------------- sessions
    def start_session(self, game_id: int, source: str, started_at: Optional[int] = None) -> int:
        with self.tx() as c:
            sid = c.execute("INSERT INTO sessions(game_id, source, started_at) VALUES (?,?,?)",
                            (game_id, source, started_at or int(time.time()))).lastrowid
        self._changed("sessions")
        return sid

    def end_session(self, session_id: int, ended_at: Optional[int] = None) -> int:
        ended_at = ended_at or int(time.time())
        with self.tx() as c:
            r = c.execute("SELECT started_at FROM sessions WHERE id=?", (session_id,)).fetchone()
            if not r:
                return 0
            dur = max(0, ended_at - r["started_at"])
            c.execute("UPDATE sessions SET ended_at=?, duration_s=? WHERE id=?", (ended_at, dur, session_id))
        self._changed("sessions")
        return dur

    def delete_session(self, session_id: int) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        self._changed("sessions")

    def sessions(self, game_id: Optional[int] = None, since: Optional[int] = None) -> list:
        q, a = "SELECT * FROM sessions WHERE 1=1", []
        if game_id is not None:
            q += " AND game_id=?"
            a.append(game_id)
        if since is not None:
            q += " AND started_at>=?"
            a.append(since)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY started_at DESC", a)]

    def clear_sessions(self) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM sessions")
        self._changed("sessions")

    def close_dangling_sessions(self) -> None:
        """Sessions left open by a crash are closed with zero duration (time is unknown - never guessed)."""
        with self.tx() as c:
            c.execute("UPDATE sessions SET ended_at=started_at, duration_s=0 WHERE ended_at IS NULL")

    # ---------------------------------------------------------------- backup
    def backup_to(self, dest: Path | str) -> None:
        dst = sqlite3.connect(str(dest))
        try:
            with self._write_lock:
                self.conn.backup(dst)
        finally:
            dst.close()

    def restore_from(self, src: Path | str) -> None:
        src = str(src)
        test = sqlite3.connect(src)
        try:
            names = {r[0] for r in test.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            test.close()
        if not {"games", "game_sources", "sessions"} <= names:
            raise ValueError("Not a TURBEX library backup")
        with self._write_lock:
            s = sqlite3.connect(src)
            try:
                s.backup(self.conn)
            finally:
                s.close()
        self._changed("games")
        self._changed("settings")


def _settings_json(gs: GameSettings) -> str:
    d = dict(gs.__dict__)
    d.pop("game_id", None)
    return json.dumps(d, ensure_ascii=False)


def copy_file(src, dst):
    shutil.copy2(src, dst)
