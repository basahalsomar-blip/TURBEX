"""Talks to the TURBEX Supabase project: check-in, People list, ban / timeout / honor, and the lock screen.

Each PC has a device id (setting "chat_id") and its own secret key (setting "device_key", never shared).
The publishable key below is public by design: the database only allows the three functions, and each one
checks the device's secret key.
"""
from __future__ import annotations

import json
import logging
import secrets
import urllib.error
import urllib.request
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal

from app.version import __version__
from core import moderation as mod

log = logging.getLogger(__name__)

SUPABASE_URL = "https://vgjawvphhurcsktjmkjb.supabase.co"
PUBLISHABLE_KEY = "sb_publishable_AWB8K1TLhDRu-GbqTbg8NQ_ZPqBZOET"
CHECKIN_MS = 5 * 60 * 1000


def rpc(fn: str, args: dict, timeout: float = 12.0):
    req = urllib.request.Request(f"{SUPABASE_URL}/rest/v1/rpc/{fn}", data=json.dumps(args).encode("utf-8"),
                                 method="POST",
                                 headers={"apikey": PUBLISHABLE_KEY, "Content-Type": "application/json",
                                          "User-Agent": f"TURBEX/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "null")


def device_key(settings) -> str:
    key = settings.get("device_key") if settings is not None else None
    if not key:
        key = secrets.token_hex(24)
        if settings is not None:
            settings.set("device_key", key)
    return key


class ModerationManager(QObject):
    changed = Signal()                       # role or People list changed
    lock = Signal(str, float)                # "ok" | "banned" | "timeout", until
    failed = Signal(str)                     # i18n key
    done = Signal(str)                       # i18n key of a finished action
    news = Signal(int, str)                  # owner announcement not dismissed yet (id, text)
    inbox = Signal(list)                     # private messages / warnings for this PC

    def __init__(self, ctl, my_id: str, parent=None):
        super().__init__(parent)
        self.ctl, self.my_id = ctl, my_id
        self.settings = getattr(ctl, "settings", None)
        self.key = device_key(self.settings)
        self.status: Optional[dict] = None
        try:
            self.status = mod.parse_checkin(json.loads(self._get("mod_status") or "null"))
        except ValueError:
            pass
        self.rows: list = []
        self.min_version = ""
        self.state = ("ok", 0.0)
        self.timer = QTimer(self)
        self.timer.setInterval(CHECKIN_MS)
        self.timer.timeout.connect(self.checkin)
        self.check = QTimer(self)
        self.check.setInterval(20000)
        self.check.timeout.connect(self._check_lock)
        self._check_lock()

    def _get(self, key):
        return self.settings.get(key) if self.settings is not None else None

    @property
    def role(self) -> str:
        return (self.status or {}).get("role", mod.MEMBER)

    def can_see(self) -> bool:
        return self.role in (mod.OWNER, mod.HONOR)

    def name(self) -> str:
        n = str(self._get("chat_name") or "").strip()
        return n or "TURBEX-" + self.my_id[:6]

    def start(self):
        self.timer.start()
        self.check.start()
        self.checkin()

    def stop(self):
        self.timer.stop()
        self.check.stop()

    # ------------------------------------------------------------------ background work
    def _run(self, fn, on_done, on_fail=None):
        from ui.controller import Worker
        w = Worker(fn)
        w.s.done.connect(on_done)
        w.s.failed.connect(on_fail or (lambda msg: log.info("moderation: %s", msg)))
        pool = getattr(self.ctl, "pool", None)
        if pool is None:
            from PySide6.QtCore import QThreadPool
            pool = QThreadPool.globalInstance()
        pool.start(w)

    def checkin(self):
        args = {"p_id": self.my_id, "p_key": self.key, "p_name": self.name(), "p_version": __version__}
        self._run(lambda: rpc("checkin", args), self._on_checkin)

    def _on_checkin(self, res):
        st = mod.parse_checkin(res)
        if st is None:
            log.warning("moderation check-in refused: %s", res)
            return
        old = self.role
        self.status = st
        if self.settings is not None:
            self.settings.set("mod_status", json.dumps(st))
        self._check_lock()
        if self.role != old:
            self.changed.emit()
        if st.get("inbox"):
            self.inbox.emit(st["inbox"])
        n = st.get("news") or {}
        if n.get("id") and n.get("text") and n["id"] > int(self._get("news_seen") or 0):
            self.news.emit(n["id"], n["text"])
        if self.can_see():
            self.refresh()

    def _check_lock(self):
        st = mod.lock_state(self.status, version=__version__)
        if st != self.state:
            self.state = st
            self.lock.emit(*st)

    def refresh(self):
        """Owner / honor: load everyone."""
        if not self.can_see():
            return
        args = {"p_id": self.my_id, "p_key": self.key}
        self._run(lambda: rpc("mod_list", args), self._on_list, lambda _m: self.failed.emit("pp_err_net"))

    def _on_list(self, res):
        if isinstance(res, dict) and "people" in res:
            mv = res.get("min_version")
            self.min_version = mv if isinstance(mv, str) else ""
            self.rows = mod.clean_rows(res["people"])
            self.changed.emit()
        elif isinstance(res, dict) and res.get("error"):
            self.failed.emit(str(res["error"]))

    # ------------------------------------------------------------------ actions
    @property
    def reason(self) -> str:
        return (self.status or {}).get("reason", "")

    def dismiss_news(self, news_id: int):
        if self.settings is not None:
            self.settings.set("news_seen", int(news_id))

    def _simple(self, fn, args, done_key):
        def ok(res):
            if isinstance(res, dict) and res.get("ok"):
                self.done.emit(done_key)
                self.refresh()
            else:
                err = res.get("error") if isinstance(res, dict) else ""
                self.failed.emit(err if str(err).startswith("pp_err_") else "pp_err_net")
        self._run(lambda: rpc(fn, args), ok, lambda _m: self.failed.emit("pp_err_net"))

    def send_message(self, target: str, text: str, kind: str = "msg"):
        """Owner / honor: a private message or a warning that pops up on that person's TURBEX."""
        if not self.can_see():
            self.failed.emit("pp_err_not_allowed")
            return
        self._simple("send_msg", {"p_id": self.my_id, "p_key": self.key, "p_target": target,
                                  "p_text": text[:500], "p_kind": kind}, "pp_done_" + kind)

    def set_min_version(self, version: str):
        """Owner: versions older than this must update first (empty = no minimum)."""
        if self.role != mod.OWNER:
            self.failed.emit("pp_err_not_allowed")
            return
        self._simple("set_min_version", {"p_id": self.my_id, "p_key": self.key, "p_version": version.strip()},
                     "pp_done_min_version")

    def announce(self, text: str):
        """Owner: show a message at the top of everyone's TURBEX (empty = remove it)."""
        if self.role != mod.OWNER:
            self.failed.emit("pp_err_not_allowed")
            return
        args = {"p_id": self.my_id, "p_key": self.key, "p_text": text}

        def ok(res):
            if isinstance(res, dict) and res.get("ok"):
                self.done.emit("pp_done_announce" if text.strip() else "pp_done_unannounce")
            else:
                self.failed.emit("pp_err_net")

        self._run(lambda: rpc("announce", args), ok, lambda _m: self.failed.emit("pp_err_net"))

    def act(self, action: str, target: str, minutes: Optional[int] = None, name: str = "", reason: str = ""):
        if not mod.allowed(self.role, action):
            self.failed.emit("pp_err_not_allowed")
            return
        args = {"p_id": self.my_id, "p_key": self.key, "p_action": action, "p_target": target,
                "p_minutes": minutes}
        if reason.strip():
            args["p_reason"] = reason.strip()[:200]

        def ok(res):
            if isinstance(res, dict) and res.get("ok"):
                self.done.emit("pp_done_" + action)
                self.refresh()
            else:
                err = res.get("error") if isinstance(res, dict) else ""
                self.failed.emit(err if str(err).startswith("pp_err_") else "pp_err_net")

        self._run(lambda: rpc("mod_act", args), ok, lambda _m: self.failed.emit("pp_err_net"))
