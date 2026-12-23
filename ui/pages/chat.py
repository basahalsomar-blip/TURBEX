"""Chat page ("الاتصال"): Discord-style text and voice chat. The leader's PC hosts the server; friends join by IP.

Layout: channels sidebar (text + voice rooms with who is talking, your user panel with mic / deafen) ·
messages with avatars · people list grouped by role.
Leader tools (right-click a person): honor, mute in chat, timeout, disconnect from voice, kick, ban, unban.
"""
from __future__ import annotations

import hashlib
import html
import time

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QSpinBox, QStackedWidget, QTextBrowser, QVBoxLayout,
                               QWidget)

from app.i18n import S, tr
from core.chat import DEFAULT_PORT, FOREVER, HONOR, LEADER, MAX_NAME, MAX_TEXT, TIMEOUTS
from ui.chat_net import ChatClient, ChatServer, local_ips, my_identity, parse_address
from ui.voice import VoiceEngine

ROLE_COLOR = {LEADER: "#f0b232", HONOR: "#c084fc"}
ROLE_BADGE = {LEADER: "👑 ", HONOR: "⭐ "}
AVATAR_COLORS = ("#5865f2", "#3ba55c", "#faa61a", "#ed4245", "#eb459e", "#00a8fc", "#9b59b6", "#1abc9c")
GROUP_SECONDS = 7 * 60


def chan_title(name: str) -> str:
    key = "ch_chan_" + name
    return tr(key) if key in S else name


def fmt_time(ts) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(float(ts)))
    except (TypeError, ValueError, OverflowError):
        return ""


def avatar_color(mid: str) -> str:
    h = int(hashlib.md5(str(mid).encode("utf-8")).hexdigest()[:6], 16)
    return AVATAR_COLORS[h % len(AVATAR_COLORS)]


def avatar_image(name: str, color: str, size: int = 80, ring: str = "") -> QImage:
    """Round avatar with the first letter of the name (optional green 'speaking' ring)."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pad = 0
    if ring:
        p.setBrush(QColor(ring))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(0, 0, size, size)
        pad = max(3, size // 14)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(pad, pad, size - 2 * pad, size - 2 * pad))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.42))
    p.setFont(f)
    p.setPen(QColor("white"))
    letter = (str(name).strip()[:1] or "?").upper()
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    return img


def avatar_icon(name: str, mid: str, size: int = 32, speaking: bool = False) -> QIcon:
    return QIcon(QPixmap.fromImage(avatar_image(name, avatar_color(mid), size * 2, "#23a55a" if speaking else "")))


def message_html(m: dict, grouped: bool = False) -> str:
    """One message, Discord style: avatar + coloured name + time, then the text. grouped = same sender as above."""
    text = html.escape(str(m.get("text", ""))).replace("\n", "<br>")
    if grouped:
        return (f"<table width='100%' cellspacing='0' cellpadding='0'><tr><td width='52'></td>"
                f"<td style='padding:1px 0'>{text}</td></tr></table>")
    role = m.get("role", "")
    color = ROLE_COLOR.get(role, "#e3e5e8")
    name = html.escape(ROLE_BADGE.get(role, "") + str(m.get("name", "?")))
    src = "avatar:" + QUrl.toPercentEncoding(f"{m.get('from', '')}|{m.get('name', '?')}").data().decode()
    return (f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:12px'><tr>"
            f"<td width='52' valign='top'><img src='{src}' width='40' height='40'></td>"
            f"<td valign='top'><b style='color:{color}'>{name}</b>&nbsp;&nbsp;"
            f"<span style='color:#949ba4;font-size:8pt'>{fmt_time(m.get('ts'))}</span><br>{text}</td>"
            f"</tr></table>")


def messages_html(msgs: list) -> str:
    out, prev = [], None
    for m in msgs:
        grouped = bool(prev and prev.get("from") == m.get("from") and prev.get("from")
                       and float(m.get("ts") or 0) - float(prev.get("ts") or 0) < GROUP_SECONDS)
        out.append(message_html(m, grouped))
        prev = m
    return "".join(out)


def system_html(text: str) -> str:
    return f"<div style='margin:8px 0;color:#949ba4'><i>• {html.escape(text)}</i></div>"


class ChatView(QTextBrowser):
    """Message area that draws avatars for avatar:<id>|<name> image links."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setObjectName("ChatView")

    def loadResource(self, rtype, url):
        s = url.toString()
        if s.startswith("avatar:"):
            raw = QUrl.fromPercentEncoding(s[7:].encode())
            mid, _, name = raw.partition("|")
            return avatar_image(name, avatar_color(mid), 80)
        return super().loadResource(rtype, url)


class ChatPage(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.settings = getattr(ctl, "settings", None)
        self.my_id = my_identity(self.settings)
        self.server = None
        self.client = ChatClient(self)
        self.client.event.connect(self.on_event)
        self.client.closed.connect(self.on_closed)
        self.voice = VoiceEngine(self)
        self.voice.frame.connect(lambda b64: self.client.send({"t": "a", "d": b64}))
        self.voice.speaking.connect(self._on_speaking)
        self.voice.failed.connect(lambda code: self._system(tr("ch_voice_" + code)))
        self.moderation = getattr(ctl, "moderation", None)
        if self.moderation is not None:
            self.moderation.honor_send = self._send_to_owner
        self.me = {"id": self.my_id, "role": ""}
        self.channels, self.history, self.members, self.bans = [], {}, [], []
        self.voice_rooms, self.voice_order = {}, []
        self.my_room = ""
        self.talking = set()
        self.cur = ""
        self.unread = {}
        self.address = ""

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 8, 24, 20)
        v.setSpacing(12)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._connect_view())
        self.stack.addWidget(self._chat_view())
        v.addWidget(self.stack, 1)
        self.tick = QTimer(self)
        self.tick.setInterval(15000)
        self.tick.timeout.connect(self._update_input)

    def _get(self, key, default=None):
        val = self.settings.get(key) if self.settings else None
        return default if val in (None, "") else val

    def _set(self, key, value):
        if self.settings:
            self.settings.set(key, value)

    # ------------------------------------------------------------------ connect screen
    def _connect_view(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 0, 8, 0)
        v.setSpacing(14)
        t = QLabel("💬  " + tr("ch_title"))
        t.setObjectName("H1")
        sub = QLabel(tr("ch_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(sub)

        nr = QHBoxLayout()
        nr.addWidget(QLabel(tr("ch_your_name")))
        self.name = QLineEdit(self._get("chat_name", ""))
        self.name.setMaxLength(MAX_NAME)
        self.name.setPlaceholderText(tr("ch_name_ph"))
        nr.addWidget(self.name, 1)
        v.addLayout(nr)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        host = QFrame()
        host.setObjectName("SecHero")
        hv = QVBoxLayout(host)
        hv.setContentsMargins(20, 18, 20, 18)
        ht = QLabel("👑  " + tr("ch_host_title"))
        ht.setObjectName("H2")
        hd = QLabel(tr("ch_host_desc"))
        hd.setObjectName("Muted")
        hd.setWordWrap(True)
        hv.addWidget(ht)
        hv.addWidget(hd)
        pr = QHBoxLayout()
        pr.addWidget(QLabel(tr("ch_port")))
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(self._get("chat_port", DEFAULT_PORT)))
        pr.addWidget(self.port)
        pr.addStretch(1)
        hv.addLayout(pr)
        self.host_pw = QLineEdit()
        self.host_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.host_pw.setPlaceholderText(tr("ch_pw_optional"))
        hv.addWidget(self.host_pw)
        hb = QPushButton("👑  " + tr("ch_host_btn"))
        hb.setObjectName("Primary")
        hb.setCursor(Qt.CursorShape.PointingHandCursor)
        hb.clicked.connect(self.host)
        hv.addWidget(hb)
        hv.addStretch(1)
        cards.addWidget(host, 1)
        join = QFrame()
        join.setObjectName("Card")
        jv = QVBoxLayout(join)
        jv.setContentsMargins(20, 18, 20, 18)
        jt = QLabel("🔗  " + tr("ch_join_title"))
        jt.setObjectName("H2")
        jd = QLabel(tr("ch_join_desc"))
        jd.setObjectName("Muted")
        jd.setWordWrap(True)
        jv.addWidget(jt)
        jv.addWidget(jd)
        self.addr = QLineEdit(self._get("chat_last_address", ""))
        self.addr.setPlaceholderText(f"192.168.1.5:{DEFAULT_PORT}")
        jv.addWidget(self.addr)
        self.join_pw = QLineEdit()
        self.join_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.join_pw.setPlaceholderText(tr("ch_pw_if_any"))
        jv.addWidget(self.join_pw)
        jb = QPushButton("🔗  " + tr("ch_join_btn"))
        jb.setCursor(Qt.CursorShape.PointingHandCursor)
        jb.clicked.connect(self.join)
        jv.addWidget(jb)
        jv.addStretch(1)
        cards.addWidget(join, 1)
        v.addLayout(cards)

        self.status = QLabel()
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        v.addStretch(1)
        return w

    def _need_name(self):
        name = self.name.text().strip()
        if not name:
            self.status.setText("⚠  " + tr("ch_err_name"))
            self.name.setFocus()
            return None
        self._set("chat_name", name)
        return name

    def host(self):
        name = self._need_name()
        if not name:
            return
        port = self.port.value()
        self._set("chat_port", port)
        state_file = None
        try:
            from app import paths
            state_file = paths.data_dir() / "chat_server.json"
        except Exception:
            pass
        self.stop_server()
        self.server = ChatServer(self.my_id, port, self.host_pw.text(), state_file, self)
        if not self.server.start():
            self.status.setText("⚠  " + tr("ch_err_port", port=port, e=self.server.error()))
            self.server = None
            return
        self.address = "127.0.0.1"
        self.status.setText(tr("ch_connecting"))
        self.client.open("127.0.0.1", port, {"id": self.my_id, "name": name, "token": self.server.token})

    def join(self):
        name = self._need_name()
        if not name:
            return
        parsed = parse_address(self.addr.text(), DEFAULT_PORT)
        if not parsed:
            self.status.setText("⚠  " + tr("ch_err_address"))
            return
        self._set("chat_last_address", self.addr.text().strip())
        self.stop_server()
        self.address = f"{parsed[0]}:{parsed[1]}"
        self.status.setText(tr("ch_connecting"))
        self.client.open(parsed[0], parsed[1], {"id": self.my_id, "name": name, "pw": self.join_pw.text()})

    def stop_server(self):
        if self.server is not None:
            self.server.stop()
            self.server.deleteLater()
            self.server = None

    def leave(self):
        self.voice.stop()
        self.my_room = ""
        self.client.leave()
        self.stop_server()
        self.stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ chat screen (Discord layout)
    def _chat_view(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # --- channels sidebar
        side = QFrame()
        side.setObjectName("ChatSide")
        side.setFixedWidth(240)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        head = QFrame()
        head.setObjectName("ChatHead")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(14, 12, 10, 12)
        self.title = QLabel()
        self.title.setObjectName("ChatServerName")
        hh.addWidget(self.title, 1)
        self.add_chan = QPushButton("+")
        self.add_chan.setObjectName("ChatIconBtn")
        self.add_chan.setFixedSize(28, 28)
        self.add_chan.setToolTip(tr("ch_add_channel"))
        self.add_chan.clicked.connect(self._add_menu)
        hh.addWidget(self.add_chan)
        sv.addWidget(head)
        self.chan_list = QListWidget()
        self.chan_list.setObjectName("ChatList")
        self.chan_list.setIconSize(QSize(20, 20))
        self.chan_list.itemClicked.connect(self._chan_clicked)
        self.chan_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chan_list.customContextMenuRequested.connect(self._channel_menu)
        sv.addWidget(self.chan_list, 1)
        # voice status + user panel
        self.vbar = QFrame()
        self.vbar.setObjectName("ChatVoiceBar")
        vb = QHBoxLayout(self.vbar)
        vb.setContentsMargins(12, 8, 8, 8)
        vt = QVBoxLayout()
        vt.setSpacing(0)
        self.vstate = QLabel("📶  " + tr("ch_voice_connected"))
        self.vstate.setObjectName("ChatVoiceOn")
        self.vroom = QLabel()
        self.vroom.setObjectName("Small")
        vt.addWidget(self.vstate)
        vt.addWidget(self.vroom)
        vb.addLayout(vt, 1)
        hang = QPushButton("📞")
        hang.setObjectName("ChatHangup")
        hang.setFixedSize(34, 30)
        hang.setToolTip(tr("ch_voice_leave"))
        hang.clicked.connect(self.leave_voice)
        vb.addWidget(hang)
        sv.addWidget(self.vbar)
        self.vbar.hide()
        user = QFrame()
        user.setObjectName("ChatUser")
        uh = QHBoxLayout(user)
        uh.setContentsMargins(10, 8, 8, 8)
        uh.setSpacing(8)
        self.me_avatar = QLabel()
        self.me_avatar.setFixedSize(34, 34)
        uh.addWidget(self.me_avatar)
        ut = QVBoxLayout()
        ut.setSpacing(0)
        self.me_name = QLabel()
        self.me_name.setObjectName("ChatMeName")
        self.me_role = QLabel()
        self.me_role.setObjectName("Small")
        ut.addWidget(self.me_name)
        ut.addWidget(self.me_role)
        uh.addLayout(ut, 1)
        self.mic_btn = QPushButton("🎙")
        self.deaf_btn = QPushButton("🎧")
        for b, tip, fn in ((self.mic_btn, "ch_mic", self._toggle_mic), (self.deaf_btn, "ch_deafen", self._toggle_deaf)):
            b.setObjectName("ChatIconBtn")
            b.setCheckable(True)
            b.setFixedSize(32, 30)
            b.setToolTip(tr(tip))
            b.clicked.connect(fn)
            uh.addWidget(b)
        out = QPushButton("⎋")
        out.setObjectName("ChatIconBtn")
        out.setFixedSize(32, 30)
        out.setToolTip(tr("ch_leave"))
        out.clicked.connect(self.leave)
        uh.addWidget(out)
        sv.addWidget(user)
        h.addWidget(side)

        # --- messages
        main = QFrame()
        main.setObjectName("ChatMain")
        mv = QVBoxLayout(main)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        top = QFrame()
        top.setObjectName("ChatHead")
        th = QHBoxLayout(top)
        th.setContentsMargins(16, 10, 12, 10)
        self.chan_head = QLabel()
        self.chan_head.setObjectName("ChatChannelName")
        th.addWidget(self.chan_head)
        th.addStretch(1)
        self.share = QLabel()
        self.share.setObjectName("Small")
        self.share.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        th.addWidget(self.share)
        self.copy_btn = QPushButton("⧉  " + tr("ch_copy"))
        self.copy_btn.setObjectName("ChatIconBtn")
        self.copy_btn.clicked.connect(self._copy_share)
        th.addWidget(self.copy_btn)
        mv.addWidget(top)
        self.view = ChatView()
        mv.addWidget(self.view, 1)
        box = QFrame()
        box.setObjectName("ChatInputBox")
        bh = QHBoxLayout(box)
        bh.setContentsMargins(14, 6, 8, 6)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setMaxLength(MAX_TEXT)
        self.input.returnPressed.connect(self.send)
        bh.addWidget(self.input, 1)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("ChatSend")
        self.send_btn.setFixedSize(38, 34)
        self.send_btn.clicked.connect(self.send)
        bh.addWidget(self.send_btn)
        wrap = QVBoxLayout()
        wrap.setContentsMargins(14, 6, 14, 14)
        wrap.addWidget(box)
        mv.addLayout(wrap)
        h.addWidget(main, 1)

        # --- people
        people = QFrame()
        people.setObjectName("ChatSide")
        people.setFixedWidth(230)
        pv = QVBoxLayout(people)
        pv.setContentsMargins(0, 8, 0, 8)
        self.mem_list = QListWidget()
        self.mem_list.setObjectName("ChatList")
        self.mem_list.setIconSize(QSize(30, 30))
        self.mem_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mem_list.customContextMenuRequested.connect(self._member_menu)
        self.mem_list.itemDoubleClicked.connect(lambda it: self._member_menu(None, it))
        pv.addWidget(self.mem_list, 1)
        self.mod_hint = QLabel(tr("ch_mod_hint"))
        self.mod_hint.setObjectName("Small")
        self.mod_hint.setWordWrap(True)
        self.mod_hint.setContentsMargins(12, 4, 12, 0)
        pv.addWidget(self.mod_hint)
        h.addWidget(people)
        return w

    def is_leader(self) -> bool:
        return self.me.get("role") == LEADER

    def _copy_share(self):
        QGuiApplication.clipboard().setText(self.share.property("addr") or "")

    def _name_of(self, mid):
        for m in self.members:
            if m.get("id") == mid:
                return m.get("name", "?")
        return "?"

    def _system(self, text):
        if self.stack.currentIndex() == 1:
            self.view.append(system_html(text))
            self._scroll_end()

    # ------------------------------------------------------------------ events from the server
    def on_event(self, d: dict):
        t = d.get("t")
        if t == "a":
            self.voice.push(str(d.get("f", "")), d.get("d", ""))
        elif t == "app_mod":
            if self.moderation is not None and self.server is not None:
                self.moderation.act(str(d.get("action", "")), str(d.get("target", "")), d.get("minutes"),
                                    str(d.get("name", "")), actor=str(d.get("by", "")))
        elif t == "welcome":
            self.me = {"id": d.get("you"), "role": d.get("role"), "name": d.get("name")}
            self.channels = list(d.get("channels") or [])
            self.history = {c: list(v) for c, v in (d.get("history") or {}).items()}
            self.unread = {}
            self.cur = self.channels[0] if self.channels else ""
            self._enter_chat()
        elif t == "msg":
            m = d.get("msg") or {}
            ch = m.get("ch")
            hist = self.history.setdefault(ch, [])
            prev = hist[-1] if hist else None
            hist.append(m)
            if ch == self.cur:
                grouped = bool(prev and prev.get("from") == m.get("from")
                               and float(m.get("ts") or 0) - float(prev.get("ts") or 0) < GROUP_SECONDS)
                self.view.append(message_html(m, grouped))
                self._scroll_end()
            else:
                self.unread[ch] = self.unread.get(ch, 0) + 1
                self._render_channels()
        elif t == "members":
            self.members = list(d.get("members") or [])
            for m in self.members:
                if m.get("id") == self.me.get("id"):
                    self.me["role"] = m.get("role")
                    self.me["muted"] = m.get("muted", 0)
            self._render_members()
            self._render_channels()
            self._render_me()
            if self.moderation is not None and self.server is not None:
                self.moderation.add_people({m["id"]: m.get("name", "?") for m in self.members if m.get("id")})
            self._update_input()
        elif t == "voice":
            self.voice_order = list(d.get("order") or [])
            self.voice_rooms = {r: list(ids) for r, ids in (d.get("rooms") or {}).items()}
            mine = next((r for r, ids in self.voice_rooms.items() if self.me.get("id") in ids), "")
            if mine != self.my_room:
                self.my_room = mine
                if mine:
                    self.voice.start()
                else:
                    self.voice.stop()
            self._render_voice_bar()
            self._render_channels()
        elif t == "bans":
            self.bans = list(d.get("bans") or [])
            self._render_members()
        elif t == "channels":
            self.channels = list(d.get("channels") or [])
            for c in list(self.history):
                if c not in self.channels:
                    self.history.pop(c)
            if self.cur not in self.channels:
                self.cur = self.channels[0] if self.channels else ""
                self._render_messages()
            self._render_channels()
        elif t == "notice":
            text = tr("ch_notice_" + d.get("code", ""), minutes=d.get("minutes", ""))
            self._system(text)
            self._toast(text, "info")
        elif t == "error":
            text = tr("ch_err_" + d.get("code", ""), n=d.get("n", MAX_TEXT), time=fmt_time(d.get("until")))
            if self.stack.currentIndex() == 1:
                self._system("⚠ " + text)
            else:
                self.status.setText("⚠  " + text)

    def on_closed(self, reason: str):
        self.tick.stop()
        self.voice.stop()
        self.my_room = ""
        if reason != "left":
            self.stop_server()
        self.stack.setCurrentIndex(0)
        self.status.setText("" if reason == "left" else "⚠  " + tr("ch_closed_" + reason))
        self.me = {"id": self.my_id, "role": ""}

    def _toast(self, text, kind="info"):
        toast = getattr(self.ctl, "toast", None)
        if toast is not None:
            toast.emit(text, kind)

    def _send_to_owner(self, payload: dict) -> bool:
        """Honor holders: app-wide timeouts go to the owner through the chat (only while connected)."""
        if self.stack.currentIndex() != 1:
            return False
        self.client.send(payload)
        return True

    # ------------------------------------------------------------------ voice
    def join_voice(self, room):
        if room != self.my_room:
            self.client.send({"t": "vjoin", "room": room})

    def leave_voice(self):
        self.client.send({"t": "vleave"})

    def _toggle_mic(self):
        self.voice.mic_muted = self.mic_btn.isChecked()
        self.mic_btn.setText("🔇" if self.voice.mic_muted else "🎙")

    def _toggle_deaf(self):
        self.voice.deafened = self.deaf_btn.isChecked()
        self.deaf_btn.setText("🔕" if self.voice.deafened else "🎧")

    def _on_speaking(self, ids: set):
        ids = {self.me.get("id") if i == "" else i for i in ids}
        if ids != self.talking:
            self.talking = ids
            self._render_channels()

    def _render_voice_bar(self):
        self.vbar.setVisible(bool(self.my_room))
        self.vroom.setText("🔊 " + chan_title(self.my_room) if self.my_room else "")

    # ------------------------------------------------------------------ rendering
    def _enter_chat(self):
        hosting = self.server is not None
        self.title.setText(("👑  " + tr("ch_my_server")) if hosting else ("🔗  " + self.address))
        if hosting:
            ips = local_ips()
            addr = f"{ips[0]}:{self.server.port}" if ips else f"127.0.0.1:{self.server.port}"
            self.share.setText(tr("ch_share", addr=", ".join(f"{ip}:{self.server.port}" for ip in ips) or addr))
            self.share.setProperty("addr", addr)
        self.share.setVisible(hosting)
        self.copy_btn.setVisible(hosting)
        self.add_chan.setVisible(self.is_leader())
        self.mod_hint.setVisible(self.is_leader())
        self.stack.setCurrentIndex(1)
        self.status.setText("")
        self._render_me()
        self._render_channels()
        self._render_messages()
        self._update_input()
        self.tick.start()
        self.input.setFocus()

    def _render_me(self):
        name = self.me.get("name") or self._name_of(self.me.get("id"))
        self.me_avatar.setPixmap(QPixmap.fromImage(avatar_image(name, avatar_color(self.me.get("id")), 68))
                                 .scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        self.me_name.setText(name)
        role = self.me.get("role")
        self.me_role.setText({LEADER: "👑 " + tr("ch_role_leader"), HONOR: "⭐ " + tr("ch_role_honor")}
                             .get(role, tr("ch_role_member")))

    def _section(self, text, lst):
        it = QListWidgetItem(text.upper())
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setBold(True)
        f.setPointSize(8)
        it.setFont(f)
        it.setForeground(QColor("#949ba4"))
        lst.addItem(it)

    def _render_channels(self):
        self.chan_list.clear()
        self._section(tr("ch_text_channels"), self.chan_list)
        for c in self.channels:
            n = self.unread.get(c, 0)
            it = QListWidgetItem(f"#   {chan_title(c)}" + (f"   ●{n}" if n else ""))
            it.setData(Qt.ItemDataRole.UserRole, {"kind": "text", "name": c})
            if n or c == self.cur:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.chan_list.addItem(it)
            if c == self.cur:
                it.setSelected(True)
                self.chan_list.setCurrentItem(it)
        self._section(tr("ch_voice_channels"), self.chan_list)
        rooms = self.voice_order or list(self.voice_rooms)
        for r in rooms:
            it = QListWidgetItem(f"🔊   {chan_title(r)}")
            it.setData(Qt.ItemDataRole.UserRole, {"kind": "voice", "name": r})
            if r == self.my_room:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setForeground(QColor("#23a55a"))
            self.chan_list.addItem(it)
            for mid in self.voice_rooms.get(r, []):
                name = self._name_of(mid)
                talking = mid in self.talking
                sub = QListWidgetItem(avatar_icon(name, mid, 20, talking), "      " + name)
                sub.setData(Qt.ItemDataRole.UserRole, {"kind": "vuser", "id": mid, "name": name, "room": r})
                if talking:
                    sub.setForeground(QColor("#23a55a"))
                self.chan_list.addItem(sub)
        self.chan_head.setText(f"#  {chan_title(self.cur)}" if self.cur else "")

    def _chan_clicked(self, it):
        data = it.data(Qt.ItemDataRole.UserRole) or {}
        if data.get("kind") == "text":
            self.cur = data["name"]
            self.unread.pop(self.cur, None)
            self._render_channels()
            self._render_messages()
            self._update_input()
        elif data.get("kind") == "voice":
            self.join_voice(data["name"])

    def _render_messages(self):
        msgs = self.history.get(self.cur, [])
        body = messages_html(msgs) or system_html(tr("ch_empty", ch=chan_title(self.cur)))
        self.view.setHtml(body)
        self._scroll_end()

    def _scroll_end(self):
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _render_members(self):
        self.mem_list.clear()
        order = {LEADER: 0, HONOR: 1}
        mems = sorted(self.members, key=lambda m: (order.get(m.get("role"), 2), str(m.get("name", "")).lower()))
        online = [m for m in mems if m.get("online")]
        groups = [(tr("ch_role_leader"), [m for m in online if m.get("role") == LEADER]),
                  (tr("ch_role_honor"), [m for m in online if m.get("role") == HONOR]),
                  (tr("ch_online", n=""), [m for m in online if m.get("role") not in (LEADER, HONOR)]),
                  (tr("ch_offline", n=""), [m for m in mems if not m.get("online")])]
        for title, group in groups:
            if not group:
                continue
            self._section(f"{title.rstrip(' —')} — {len(group)}", self.mem_list)
            for m in group:
                mu = m.get("muted", 0)
                flag = "  🔇" if mu == FOREVER else ("  ⏱" if mu else "")
                you = "  " + tr("ch_you") if m.get("id") == self.me.get("id") else ""
                it = QListWidgetItem(avatar_icon(m.get("name", "?"), m.get("id"), 30),
                                     f"{ROLE_BADGE.get(m.get('role'), '')}{m.get('name', '?')}{you}{flag}")
                it.setData(Qt.ItemDataRole.UserRole, {"kind": "member", **m})
                color = ROLE_COLOR.get(m.get("role"))
                if not m.get("online"):
                    it.setForeground(QColor("#6d7178"))
                elif color:
                    it.setForeground(QColor(color))
                self.mem_list.addItem(it)
        if self.is_leader() and self.bans:
            self._section(tr("ch_banned", n=len(self.bans)), self.mem_list)
            for b in self.bans:
                it = QListWidgetItem("⛔  " + str(b.get("name", "?")))
                it.setForeground(QColor("#ed4245"))
                it.setData(Qt.ItemDataRole.UserRole, {"kind": "ban", **b})
                self.mem_list.addItem(it)

    def _update_input(self):
        mu = self.me.get("muted", 0) or 0
        if mu and mu != FOREVER and mu <= time.time():
            mu = 0
        can = not mu and bool(self.cur)
        self.input.setEnabled(can)
        self.send_btn.setEnabled(can)
        if mu == FOREVER:
            self.input.setPlaceholderText("🔇  " + tr("ch_you_muted"))
        elif mu:
            self.input.setPlaceholderText("⏱  " + tr("ch_you_timeout", time=fmt_time(mu)))
        else:
            self.input.setPlaceholderText(tr("ch_type", ch=chan_title(self.cur)))

    # ------------------------------------------------------------------ actions
    def send(self):
        text = self.input.text().strip()
        if text and self.cur:
            self.client.send({"t": "msg", "ch": self.cur, "text": text})
            self.input.clear()

    def mod(self, action, target, minutes=None):
        p = {"t": "mod", "action": action, "target": target}
        if minutes is not None:
            p["minutes"] = minutes
        self.client.send(p)

    def _add_menu(self):
        if not self.is_leader():
            return
        m = QMenu(self)
        m.addAction("#  " + tr("ch_add_text")).triggered.connect(lambda: self._add_channel(False))
        m.addAction("🔊  " + tr("ch_add_voice")).triggered.connect(lambda: self._add_channel(True))
        m.exec(self.add_chan.mapToGlobal(self.add_chan.rect().bottomLeft()))

    def _add_channel(self, voice=False):
        name, ok = QInputDialog.getText(self, tr("ch_add_voice" if voice else "ch_add_text"), tr("ch_channel_name"))
        if ok and name.strip():
            self.client.send({"t": "chan_add", "name": name.strip(), "voice": voice})

    def _channel_menu(self, pos):
        it = self.chan_list.itemAt(pos)
        data = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not data:
            return
        m = QMenu(self)
        if data["kind"] == "voice":
            if data["name"] != self.my_room:
                m.addAction("🔊  " + tr("ch_voice_join")).triggered.connect(lambda: self.join_voice(data["name"]))
            else:
                m.addAction("📞  " + tr("ch_voice_leave")).triggered.connect(self.leave_voice)
        if self.is_leader() and data["kind"] in ("text", "voice"):
            voice = data["kind"] == "voice"
            m.addAction("🗑  " + tr("ch_del_channel", ch=chan_title(data["name"]))).triggered.connect(
                lambda: self.client.send({"t": "chan_del", "name": data["name"], "voice": voice}))
        if data["kind"] == "vuser":
            return self._member_menu(pos, it, lst=self.chan_list)
        if not m.isEmpty():
            m.exec(self.chan_list.mapToGlobal(pos))

    def _member_menu(self, pos, item=None, lst=None):
        lst = lst or self.mem_list
        it = item or lst.itemAt(pos)
        data = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not data:
            return
        if data.get("kind") == "vuser":
            data = next((dict(m, kind="member") for m in self.members if m.get("id") == data["id"]), None)
            if not data:
                return
        m = QMenu(self)
        name = str(data.get("name", ""))
        in_voice = any(data.get("id") in ids for ids in self.voice_rooms.values())
        if self.is_leader() and data.get("kind") == "ban":
            m.addAction("✅  " + tr("ch_unban")).triggered.connect(lambda: self.mod("unban", data["id"]))
        elif self.is_leader() and data.get("id") != self.me.get("id"):
            tid = data["id"]
            if data.get("role") == HONOR:
                m.addAction("⭐  " + tr("ch_unhonor")).triggered.connect(lambda: self.mod("unhonor", tid))
            else:
                m.addAction("⭐  " + tr("ch_honor")).triggered.connect(lambda: self.mod("honor", tid))
            m.addSeparator()
            if data.get("muted"):
                m.addAction("🔊  " + tr("ch_unmute")).triggered.connect(lambda: self.mod("unmute", tid))
            if data.get("muted") != FOREVER:
                m.addAction("🔇  " + tr("ch_mute")).triggered.connect(lambda: self.mod("mute", tid))
            sub = m.addMenu("⏱  " + tr("ch_timeout"))
            for mins in TIMEOUTS:
                sub.addAction(tr("ch_minutes", n=mins) if mins < 60 else
                              (tr("ch_hour") if mins == 60 else tr("ch_day"))).triggered.connect(
                    lambda _=False, mm=mins: self.mod("timeout", tid, mm))
            if in_voice:
                m.addAction("📞  " + tr("ch_vkick")).triggered.connect(lambda: self.mod("vkick", tid))
            m.addSeparator()
            if data.get("online"):
                m.addAction("👢  " + tr("ch_kick")).triggered.connect(lambda: self.mod("kick", tid))
            m.addAction("⛔  " + tr("ch_ban")).triggered.connect(lambda: self._confirm_ban(tid, name))
            m.addSeparator()
        m.addAction("⧉  " + tr("gm_copy_name")).triggered.connect(lambda: QGuiApplication.clipboard().setText(name))
        anchor = lst.mapToGlobal(pos) if pos is not None else lst.cursor().pos()
        m.exec(anchor)

    def _confirm_ban(self, tid, name):
        if QMessageBox.question(self, tr("ch_ban"), tr("ch_ban_q", name=name)) == QMessageBox.StandardButton.Yes:
            self.mod("ban", tid)
