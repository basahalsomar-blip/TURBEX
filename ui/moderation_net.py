"""Reads / writes the app-wide moderation list on GitHub, and keeps the app locked when you are banned.

Reading needs nothing (public repo). Writing needs the owner's own GitHub token, typed by the owner on their PC
and kept only there (setting "mod_token"). Everything slow runs on the thread pool.
"""
from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from app.version import __version__
from core import moderation as mod

log = logging.getLogger(__name__)

REPO = "basahalsomar-blip/TURBEX"
BRANCH = "moderation"
URL = f"https://api.github.com/repos/{REPO}/contents/moderation.json"
REFRESH_MS = 10 * 60 * 1000
OWNER_REFRESH_MS = 2 * 60 * 1000


def _headers(token: str = "") -> dict:
    h = {"User-Agent": f"TURBEX/{__version__}", "Accept": "application/vnd.github+json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def fetch(token: str = "", timeout: float = 10.0):
    """-> (data, sha). A missing file gives an empty list."""
    req = urllib.request.Request(f"{URL}?ref={BRANCH}&t={int(time.time())}", headers=_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return mod.empty(), None
        raise
    raw = base64.b64decode(body.get("content", "") or b"")
    return mod.clean(json.loads(raw.decode("utf-8") or "{}")), body.get("sha")


def write(data: dict, sha: Optional[str], token: str, message: str, timeout: float = 15.0) -> str:
    """Save the list. -> new sha. Raises HTTPError 409/422 when someone saved in between."""
    content = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    body = {"message": message, "content": base64.b64encode(content).decode("ascii"), "branch": BRANCH}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(URL, data=json.dumps(body).encode("utf-8"), method="PUT",
                                 headers=dict(_headers(token), **{"Content-Type": "application/json"}))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))["content"]["sha"]


def change(token: str, fn: Callable[[dict], dict], message: str):
    """Read, change and save, retrying once if the file changed meanwhile. -> (data, sha)."""
    for attempt in range(3):
        data, sha = fetch(token)
        new = fn(data)
        try:
            return new, write(new, sha, token, message)
        except urllib.error.HTTPError as e:
            if e.code not in (409, 422) or attempt == 2:
                raise
    raise RuntimeError("unreachable")


def error_key(e: Exception) -> str:
    if isinstance(e, mod.ModError):
        return e.key
    if isinstance(e, urllib.error.HTTPError):
        return "pp_err_token" if e.code in (401, 403, 404) else "pp_err_net"
    return "pp_err_net"


class ModerationManager(QObject):
    changed = Signal()                       # list or my role changed
    lock = Signal(str, float)                # "ok" | "banned" | "timeout", until
    failed = Signal(str)                     # i18n key
    done = Signal(str)                       # i18n key of a finished action

    def __init__(self, ctl, my_id: str, parent=None):
        super().__init__(parent)
        self.ctl, self.my_id = ctl, my_id
        self.settings = getattr(ctl, "settings", None)
        self.data = mod.empty()
        try:
            self.data = mod.clean(json.loads(self._get("mod_cache") or "{}"))
        except ValueError:
            pass
        self.busy = False
        self.honor_send: Optional[Callable[[dict], bool]] = None     # set by the chat page
        self._pending_people: dict = {}
        self.state = ("ok", 0.0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.check = QTimer(self)
        self.check.setInterval(20000)
        self.check.timeout.connect(self._check_lock)
        self.people_timer = QTimer(self, singleShot=True, interval=60000)
        self.people_timer.timeout.connect(self._flush_people)

    def _get(self, key):
        return self.settings.get(key) if self.settings else None

    def _set(self, key, value):
        if self.settings:
            self.settings.set(key, value)

    @property
    def token(self) -> str:
        return self._get("mod_token") or ""

    @property
    def role(self) -> str:
        return mod.role(self.data, self.my_id)

    def can_see(self) -> bool:
        return self.role in (mod.OWNER, mod.HONOR)

    def start(self):
        self.timer.start(OWNER_REFRESH_MS if self.token else REFRESH_MS)
        self.check.start()
        self._check_lock()
        self.refresh()

    def stop(self):
        self.timer.stop()
        self.check.stop()
        self.people_timer.stop()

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

    def _store(self, data):
        old_role = self.role
        self.data = data
        self._set("mod_cache", json.dumps(data, ensure_ascii=False))
        self._check_lock()
        self.changed.emit()
        if self.role != old_role:
            log.info("moderation role: %s", self.role)

    def refresh(self):
        token = self.token
        self._run(lambda: fetch(token)[0], self._store)

    def _check_lock(self):
        st = mod.status(self.data, self.my_id)
        if st != self.state:
            self.state = st
            self.lock.emit(*st)

    # ------------------------------------------------------------------ owner sign-in
    def set_token(self, token: str):
        """Owner types their GitHub token: check it can write the list, then claim the owner seat."""
        token = token.strip()
        me = self.my_id

        def claim():
            def fn(d):
                d = dict(d)
                d["owner"] = me
                return d
            return change(token, fn, "TURBEX: owner signed in")[0]

        def ok(data):
            self._set("mod_token", token)
            self.timer.start(OWNER_REFRESH_MS)
            self._store(data)
            self.done.emit("pp_owner_ok")

        self._run(claim, ok, lambda _m: self.failed.emit("pp_err_token"))

    def forget_token(self):
        self._set("mod_token", "")
        self.timer.start(REFRESH_MS)
        self.changed.emit()

    # ------------------------------------------------------------------ actions
    def act(self, action: str, target: str, minutes: Optional[int] = None, name: str = "", actor: str = ""):
        """Owner: saved straight to GitHub. Honor holder: sent to the owner through the chat."""
        actor = actor or self.my_id
        if actor == self.my_id and self.role == mod.HONOR:
            payload = {"t": "mod", "action": "app_" + action, "target": target, "minutes": minutes, "name": name}
            if self.honor_send and self.honor_send(payload):
                self.done.emit("pp_sent_to_owner")
            else:
                self.failed.emit("pp_err_need_chat")
            return
        token = self.token
        if not token or self.role != mod.OWNER:
            self.failed.emit("pp_err_not_allowed")
            return
        try:
            mod.apply(self.data, actor, action, target, minutes, name)     # quick check before going online
        except mod.ModError as e:
            self.failed.emit(e.key)
            return

        def run():
            return change(token, lambda d: mod.apply(d, actor, action, target, minutes, name),
                          f"TURBEX: {action}")[0]

        def ok(data):
            self._store(data)
            self.done.emit("pp_done_" + action)

        self._run(run, ok, lambda _m: self.failed.emit("pp_err_net"))

    def add_people(self, people: dict):
        """Owner's chat saw these people ({id: name}); added to the list a minute later, in one save."""
        if self.role != mod.OWNER or not self.token:
            return
        test = json.loads(json.dumps(self.data))
        if not mod.add_people(test, people):
            return
        self._pending_people.update(people)
        if not self.people_timer.isActive():
            self.people_timer.start()

    def _flush_people(self):
        people, self._pending_people = self._pending_people, {}
        token = self.token
        if not people or not token:
            return

        def fn(d):
            mod.add_people(d, people)
            return d

        self._run(lambda: change(token, fn, "TURBEX: people")[0], self._store)
