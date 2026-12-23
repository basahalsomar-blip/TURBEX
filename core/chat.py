"""Chat server logic (no networking): members, channels, history and the leader's moderation tools.

The leader's PC runs the server. Messages are JSON objects, one per line, over TCP (see ui/chat_net.py).

client -> server
  {"t": "hello", "id", "name", "pw"?, "token"?}       token is only known to the host process: it makes you leader
  {"t": "msg", "ch", "text"}
  {"t": "mod", "action", "target", "minutes"?}         leader only: honor / unhonor / mute / unmute / timeout /
                                                        kick / ban / unban
  {"t": "chan_add", "name", "voice"?} / {"t": "chan_del", "name", "voice"?}   leader only
  {"t": "vjoin", "room"} / {"t": "vleave"}            voice rooms
  {"t": "a", "d"}                                      one voice frame (base64 PCM), relayed to the same room

server -> client
  welcome, msg, members, channels, voice, a, bans (leader only), notice, error, bye
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Callable, Dict, List, Optional

DEFAULT_PORT = 47800
LEADER, HONOR, MEMBER = "leader", "honor", "member"
MAX_TEXT = 1000
MAX_NAME = 24
HISTORY = 200
MAX_CHANNELS = 20
RATE_N, RATE_SEC = 5, 3.0
TIMEOUTS = (1, 5, 10, 60, 1440)          # minutes
DEFAULT_CHANNELS = ["general", "games", "clips"]
DEFAULT_VOICE = ["lounge", "gaming"]
MAX_AUDIO = 4096                         # base64 chars in one voice frame
AUDIO_PER_SEC = 120                      # frames a connection may send each second
ACTIONS = ("honor", "unhonor", "mute", "unmute", "timeout", "kick", "ban", "unban", "vkick")
FOREVER = -1.0
APP_ACTIONS = ("app_timeout", "app_untimeout")   # honor holders -> owner's app (app-wide, see core/moderation.py)

_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_CHAN = re.compile(r"[\w-]{1,20}")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass
class Member:
    id: str
    name: str
    role: str = MEMBER
    muted_until: float = 0.0             # 0 = can talk, FOREVER = muted until unmuted, else unix time
    ip: str = ""


@dataclass
class Out:
    to: object                           # a connection, or "*" for everyone signed in
    payload: Optional[dict] = None
    close: bool = False                  # drop that connection after sending


def clean_name(name) -> str:
    return _CTRL.sub("", str(name or "")).strip()[:MAX_NAME]


class ChatCore:
    def __init__(self, owner_id: str, token: str, password: str = "", state: Optional[dict] = None,
                 now: Callable[[], float] = time.time):
        self.owner_id, self.token, self.password, self.now = owner_id, token, password, now
        self.members: Dict[str, Member] = {}
        self.bans: Dict[str, dict] = {}                 # member id -> {"name", "ip"}
        self.channels: List[str] = list(DEFAULT_CHANNELS)
        self.history: Dict[str, List[dict]] = {c: [] for c in self.channels}
        self.seq = 0
        self.conns: Dict[object, Optional[str]] = {}    # connection -> member id (None until hello)
        self.ips: Dict[object, str] = {}
        self.rate: Dict[object, deque] = {}
        self.closing: set = set()                      # connections being dropped: ignore what they send
        self.voice_rooms: List[str] = list(DEFAULT_VOICE)
        self.voice: Dict[str, str] = {}                 # member id -> voice room they are in
        self.arate: Dict[object, list] = {}             # connection -> [window start, frames]
        self.dirty = False
        if state:
            self.load(state)

    # ------------------------------------------------------------------ persistence
    def save(self) -> dict:
        return {"members": [asdict(m) for m in self.members.values()], "bans": self.bans,
                "channels": self.channels, "history": self.history, "seq": self.seq,
                "voice_rooms": self.voice_rooms}

    def load(self, st: dict):
        for m in st.get("members", []):
            try:
                mem = Member(**m)
            except TypeError:
                continue
            self.members[mem.id] = mem
        self.bans = {k: v for k, v in (st.get("bans") or {}).items() if isinstance(v, dict)}
        chans = [c for c in st.get("channels") or [] if isinstance(c, str) and _CHAN.fullmatch(c)]
        self.channels = chans[:MAX_CHANNELS] or list(DEFAULT_CHANNELS)
        hist = st.get("history") or {}
        self.history = {c: list(hist.get(c, []))[-HISTORY:] for c in self.channels}
        self.seq = int(st.get("seq", 0))
        rooms = [c for c in st.get("voice_rooms") or [] if isinstance(c, str) and _CHAN.fullmatch(c)]
        self.voice_rooms = rooms[:MAX_CHANNELS] if "voice_rooms" in st else list(DEFAULT_VOICE)

    # ------------------------------------------------------------------ helpers
    def online_ids(self):
        return {i for i in self.conns.values() if i}

    def conns_of(self, member_id):
        return [c for c, i in self.conns.items() if i == member_id]

    def is_leader(self, conn) -> bool:
        return self.conns.get(conn) == self.owner_id

    def muted(self, m: Member) -> float:
        """0 if the member may talk, FOREVER, or the time the timeout ends."""
        if m.muted_until == FOREVER:
            return FOREVER
        return m.muted_until if m.muted_until > self.now() else 0.0

    def members_payload(self) -> dict:
        online = self.online_ids()
        lst = [{"id": m.id, "name": m.name, "role": m.role, "online": m.id in online, "muted": self.muted(m)}
               for m in self.members.values() if m.id not in self.bans]
        return {"t": "members", "members": lst}

    def voice_payload(self) -> dict:
        rooms = {r: [] for r in self.voice_rooms}
        for mid, r in self.voice.items():
            if r in rooms:
                rooms[r].append(mid)
        return {"t": "voice", "rooms": rooms, "order": self.voice_rooms}

    def _leave_voice(self, mid) -> List[Out]:
        if self.voice.pop(mid, None) is None:
            return []
        return [Out("*", self.voice_payload())]

    def bans_payload(self) -> dict:
        return {"t": "bans", "bans": [{"id": k, "name": v.get("name", "?")} for k, v in self.bans.items()]}

    def _to_leader(self, payload) -> List[Out]:
        return [Out(c, payload) for c in self.conns_of(self.owner_id)]

    def _err(self, conn, code, **kw) -> List[Out]:
        return [Out(conn, dict({"t": "error", "code": code}, **kw))]

    def _banned_ip(self, ip: str) -> bool:
        return ip not in ("127.0.0.1", "::1", "") and any(b.get("ip") == ip for b in self.bans.values())

    # ------------------------------------------------------------------ connections
    def connect(self, conn, ip: str):
        self.conns[conn] = None
        self.ips[conn] = ip
        self.rate[conn] = deque()

    def disconnect(self, conn) -> List[Out]:
        mid = self.conns.pop(conn, None)
        self.ips.pop(conn, None)
        self.rate.pop(conn, None)
        self.arate.pop(conn, None)
        self.closing.discard(conn)
        if mid and mid not in self.online_ids():
            return [Out("*", self.members_payload())] + self._leave_voice(mid)
        return []

    def handle(self, conn, data) -> List[Out]:
        if conn not in self.conns or conn in self.closing or not isinstance(data, dict):
            return []
        t = data.get("t")
        if t == "hello":
            return self._hello(conn, data)
        if self.conns.get(conn) is None:
            return self._err(conn, "not_signed_in")
        if t == "a":
            return self._audio(conn, data)
        if t == "msg":
            return self._msg(conn, data)
        if t == "vjoin":
            room, mid = data.get("room"), self.conns[conn]
            if room not in self.voice_rooms:
                return self._err(conn, "no_channel")
            if self.voice.get(mid) == room:
                return []
            self.voice[mid] = room
            return [Out("*", self.voice_payload())]
        if t == "vleave":
            return self._leave_voice(self.conns[conn])
        if t == "mod":
            return self._mod(conn, data)
        if t in ("chan_add", "chan_del"):
            return self._chan(conn, t, data)
        return []

    def _hello(self, conn, d) -> List[Out]:
        if self.conns.get(conn):
            return []
        mid, name, ip = str(d.get("id") or ""), clean_name(d.get("name")), self.ips.get(conn, "")
        if not _ID.fullmatch(mid) or not name:
            return [Out(conn, {"t": "error", "code": "bad_hello"}, close=True)]
        leader = mid == self.owner_id
        if leader and d.get("token") != self.token:
            return [Out(conn, {"t": "error", "code": "bad_identity"}, close=True)]
        if not leader and (mid in self.bans or self._banned_ip(ip)):
            return [Out(conn, {"t": "bye", "code": "banned"}, close=True)]
        if not leader and self.password and d.get("pw") != self.password:
            return [Out(conn, {"t": "error", "code": "bad_password"}, close=True)]
        out: List[Out] = []
        for old in self.conns_of(mid):                     # same person signed in again: drop the old session
            out.append(Out(old, {"t": "bye", "code": "replaced"}, close=True))
            self._closing(old)
        taken = {m.name.lower() for m in self.members.values() if m.id != mid and m.id in self.online_ids()}
        if name.lower() in taken:
            name = f"{name[:MAX_NAME - 5]}#{mid[:4]}"
        m = self.members.get(mid) or Member(mid, name)
        m.name, m.ip = name, ip
        if leader:
            m.role = LEADER
        elif m.role == LEADER:
            m.role = MEMBER
        self.members[mid] = m
        self.conns[conn] = mid
        self.dirty = True
        welcome = {"t": "welcome", "you": mid, "name": name, "role": m.role, "channels": self.channels,
                   "history": self.history}
        out.append(Out(conn, welcome))
        out.append(Out(conn, self.voice_payload()))
        out.append(Out("*", self.members_payload()))
        if leader:
            out.append(Out(conn, self.bans_payload()))
        return out

    def _msg(self, conn, d) -> List[Out]:
        mid = self.conns[conn]
        m = self.members[mid]
        ch, text = d.get("ch"), _CTRL.sub(" ", str(d.get("text") or "")).strip()
        if ch not in self.channels:
            return self._err(conn, "no_channel")
        if not text:
            return []
        if len(text) > MAX_TEXT:
            return self._err(conn, "too_long", n=MAX_TEXT)
        mu = self.muted(m)
        if mu == FOREVER:
            return self._err(conn, "muted")
        if mu:
            return self._err(conn, "timeout", until=mu)
        q, now = self.rate[conn], self.now()
        while q and now - q[0] > RATE_SEC:
            q.popleft()
        if len(q) >= RATE_N:
            return self._err(conn, "slow")
        q.append(now)
        self.seq += 1
        msg = {"id": self.seq, "ch": ch, "from": mid, "name": m.name, "role": m.role, "text": text, "ts": now}
        hist = self.history.setdefault(ch, [])
        hist.append(msg)
        del hist[:-HISTORY]
        self.dirty = True
        return [Out("*", {"t": "msg", "msg": msg})]

    def _app_mod(self, conn, d) -> List[Out]:
        """An app-wide timeout from an honor holder: handed to the owner's app, which checks it and saves it."""
        mid = self.conns[conn]
        target = str(d.get("target") or "")
        if not _ID.fullmatch(target):
            return self._err(conn, "no_member")
        owner = self.conns_of(self.owner_id)
        if not owner:
            return self._err(conn, "owner_offline")
        minutes = d.get("minutes")
        req = {"t": "app_mod", "action": d["action"][4:], "target": target, "by": mid,
               "minutes": minutes if isinstance(minutes, int) else None, "name": str(d.get("name") or "")[:40]}
        return [Out(c, req) for c in owner] + [Out(conn, {"t": "notice", "code": "app_mod_sent"})]

    def _audio(self, conn, d) -> List[Out]:
        """Relay one voice frame to everyone else in the sender's room. Muted / timed-out people are silent."""
        mid = self.conns[conn]
        room = self.voice.get(mid)
        data = d.get("d")
        if not room or not isinstance(data, str) or not data or len(data) > MAX_AUDIO:
            return []
        if self.muted(self.members[mid]):
            return []
        now = self.now()
        win = self.arate.setdefault(conn, [now, 0])
        if now - win[0] >= 1.0:
            win[0], win[1] = now, 0
        win[1] += 1
        if win[1] > AUDIO_PER_SEC:
            return []
        payload = {"t": "a", "f": mid, "d": data}
        return [Out(c, payload) for other, r in self.voice.items() if r == room and other != mid
                for c in self.conns_of(other)]

    def _mod(self, conn, d) -> List[Out]:
        if d.get("action") in APP_ACTIONS:
            return self._app_mod(conn, d)
        if not self.is_leader(conn):
            return self._err(conn, "not_leader")
        action, target = d.get("action"), str(d.get("target") or "")
        if action not in ACTIONS:
            return self._err(conn, "bad_action")
        if target == self.owner_id:
            return self._err(conn, "not_yourself")
        if action == "unban":
            if self.bans.pop(target, None) is None:
                return self._err(conn, "no_member")
            self.dirty = True
            return [Out("*", self.members_payload())] + self._to_leader(self.bans_payload())
        m = self.members.get(target)
        if m is None:
            return self._err(conn, "no_member")
        out: List[Out] = []
        notice = None
        if action == "honor":
            m.role, notice = HONOR, {"code": "honored"}
        elif action == "unhonor":
            m.role, notice = MEMBER, {"code": "unhonored"}
        elif action == "mute":
            m.muted_until, notice = FOREVER, {"code": "muted"}
        elif action == "unmute":
            m.muted_until, notice = 0.0, {"code": "unmuted"}
        elif action == "timeout":
            try:
                minutes = int(d.get("minutes"))
            except (TypeError, ValueError):
                minutes = 0
            if minutes not in TIMEOUTS:
                return self._err(conn, "bad_minutes")
            m.muted_until = self.now() + minutes * 60
            notice = {"code": "timeout", "minutes": minutes, "until": m.muted_until}
        elif action == "vkick":
            if target not in self.voice:
                return self._err(conn, "not_in_voice")
            notice = {"code": "vkicked"}
            out += self._leave_voice(target)
        elif action in ("kick", "ban"):
            if action == "ban":
                self.bans[target] = {"name": m.name, "ip": m.ip}
            for c in self.conns_of(target):
                out.append(Out(c, {"t": "bye", "code": "banned" if action == "ban" else "kicked"}, close=True))
                self._closing(c)
            out += self._leave_voice(target)
        if notice:
            for c in self.conns_of(target):
                out.append(Out(c, dict({"t": "notice"}, **notice)))
        self.dirty = True
        out.append(Out("*", self.members_payload()))
        if action == "ban":
            out += self._to_leader(self.bans_payload())
        return out

    def _chan(self, conn, t, d) -> List[Out]:
        if not self.is_leader(conn):
            return self._err(conn, "not_leader")
        name = str(d.get("name") or "").strip().lower().replace(" ", "-")
        if not _CHAN.fullmatch(name):
            return self._err(conn, "bad_channel")
        if d.get("voice"):
            if t == "chan_add":
                if name in self.voice_rooms:
                    return []
                if len(self.voice_rooms) >= MAX_CHANNELS:
                    return self._err(conn, "too_many_channels")
                self.voice_rooms.append(name)
            else:
                if name not in self.voice_rooms:
                    return []
                self.voice_rooms.remove(name)
                self.voice = {k: r for k, r in self.voice.items() if r != name}
            self.dirty = True
            return [Out("*", self.voice_payload())]
        if t == "chan_add":
            if name in self.channels:
                return []
            if len(self.channels) >= MAX_CHANNELS:
                return self._err(conn, "too_many_channels")
            self.channels.append(name)
            self.history[name] = []
        else:
            if name not in self.channels:
                return []
            if len(self.channels) <= 1:
                return self._err(conn, "last_channel")
            self.channels.remove(name)
            self.history.pop(name, None)
        self.dirty = True
        return [Out("*", {"t": "channels", "channels": self.channels})]

    def _closing(self, conn):
        self.conns[conn] = None
        self.closing.add(conn)
