"""Chat page ("الاتصال"): Discord-like text chat. The leader's PC hosts the server; friends join by IP.

Leader tools (right-click a member): give / remove honor, mute in chat, timeout, kick, ban from the server, unban.
"""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QSpinBox, QStackedWidget, QTextBrowser, QVBoxLayout,
                               QWidget)

from app.i18n import tr
from core.chat import DEFAULT_PORT, FOREVER, HONOR, LEADER, MAX_NAME, MAX_TEXT, TIMEOUTS
from ui.chat_net import ChatClient, ChatServer, local_ips, my_identity, parse_address

ROLE_COLOR = {LEADER: "#f59e0b", HONOR: "#a855f7"}
ROLE_BADGE = {LEADER: "👑 ", HONOR: "⭐ "}


def chan_title(name: str) -> str:
    key = "ch_chan_" + name
    from app.i18n import S
    return tr(key) if key in S else name


def fmt_time(ts) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(float(ts)))
    except (TypeError, ValueError, OverflowError):
        return ""


def message_html(m: dict) -> str:
    role = m.get("role", "")
    color = ROLE_COLOR.get(role, "#60a5fa")
    name = html.escape(ROLE_BADGE.get(role, "") + str(m.get("name", "?")))
    text = html.escape(str(m.get("text", ""))).replace("\n", "<br>")
    return (f"<div style='margin:4px 0 8px 0'><b style='color:{color}'>{name}</b>"
            f"&nbsp;&nbsp;<span style='color:#8b93a7;font-size:8pt'>{fmt_time(m.get('ts'))}</span>"
            f"<br>{text}</div>")


def system_html(text: str) -> str:
    return f"<div style='margin:4px 0;color:#8b93a7'><i>• {html.escape(text)}</i></div>"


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
        self.me = {"id": self.my_id, "role": ""}
        self.channels, self.history, self.members, self.bans = [], {}, [], []
        self.cur = ""
        self.unread = {}
        self.address = ""

        v = QVBoxLayout(self)
        v.setContentsMargins(32, 8, 32, 24)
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
        v.setContentsMargins(0, 0, 0, 0)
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
        # host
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
        # join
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
        self.client.leave()
        self.stop_server()
        self.stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ chat screen
    def _chat_view(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("H2")
        top.addWidget(self.title)
        top.addStretch(1)
        self.share = QLabel()
        self.share.setObjectName("Muted")
        self.share.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top.addWidget(self.share)
        self.copy_btn = QPushButton("⧉  " + tr("ch_copy"))
        self.copy_btn.clicked.connect(self._copy_share)
        top.addWidget(self.copy_btn)
        out = QPushButton("⎋  " + tr("ch_leave"))
        out.setObjectName("Danger")
        out.clicked.connect(self.leave)
        top.addWidget(out)
        v.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)
        # channels
        cp = QFrame()
        cp.setObjectName("Card")
        cp.setFixedWidth(200)
        cv = QVBoxLayout(cp)
        cv.setContentsMargins(10, 12, 10, 10)
        ch_head = QHBoxLayout()
        lab = QLabel(tr("ch_channels"))
        lab.setObjectName("SectionLabel")
        ch_head.addWidget(lab)
        ch_head.addStretch(1)
        self.add_chan = QPushButton("+")
        self.add_chan.setFixedSize(28, 28)
        self.add_chan.setToolTip(tr("ch_add_channel"))
        self.add_chan.clicked.connect(self._add_channel)
        ch_head.addWidget(self.add_chan)
        cv.addLayout(ch_head)
        self.chan_list = QListWidget()
        self.chan_list.currentRowChanged.connect(self._pick_channel)
        self.chan_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chan_list.customContextMenuRequested.connect(self._channel_menu)
        cv.addWidget(self.chan_list, 1)
        body.addWidget(cp)
        # messages
        mid = QVBoxLayout()
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        mid.addWidget(self.view, 1)
        ir = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setMaxLength(MAX_TEXT)
        self.input.returnPressed.connect(self.send)
        ir.addWidget(self.input, 1)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("Primary")
        self.send_btn.setFixedWidth(52)
        self.send_btn.clicked.connect(self.send)
        ir.addWidget(self.send_btn)
        mid.addLayout(ir)
        body.addLayout(mid, 1)
        # members
        mp = QFrame()
        mp.setObjectName("Card")
        mp.setFixedWidth(240)
        mv = QVBoxLayout(mp)
        mv.setContentsMargins(10, 12, 10, 10)
        ml = QLabel(tr("ch_people"))
        ml.setObjectName("SectionLabel")
        mv.addWidget(ml)
        self.mem_list = QListWidget()
        self.mem_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mem_list.customContextMenuRequested.connect(self._member_menu)
        self.mem_list.itemDoubleClicked.connect(lambda it: self._member_menu(None, it))
        mv.addWidget(self.mem_list, 1)
        self.mod_hint = QLabel(tr("ch_mod_hint"))
        self.mod_hint.setObjectName("Small")
        self.mod_hint.setWordWrap(True)
        mv.addWidget(self.mod_hint)
        body.addWidget(mp)
        v.addLayout(body, 1)
        return w

    def is_leader(self) -> bool:
        return self.me.get("role") == LEADER

    def _copy_share(self):
        QGuiApplication.clipboard().setText(self.share.property("addr") or "")

    # ------------------------------------------------------------------ events from the server
    def on_event(self, d: dict):
        t = d.get("t")
        if t == "welcome":
            self.me = {"id": d.get("you"), "role": d.get("role"), "name": d.get("name")}
            self.channels = list(d.get("channels") or [])
            self.history = {c: list(v) for c, v in (d.get("history") or {}).items()}
            self.unread = {}
            self.cur = self.channels[0] if self.channels else ""
            self._enter_chat()
        elif t == "msg":
            m = d.get("msg") or {}
            ch = m.get("ch")
            self.history.setdefault(ch, []).append(m)
            if ch == self.cur:
                self.view.append(message_html(m))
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
            self._update_input()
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
            code = d.get("code", "")
            text = tr("ch_notice_" + code, minutes=d.get("minutes", ""))
            self.view.append(system_html(text))
            self._scroll_end()
            self._toast(text, "info")
        elif t == "error":
            code = d.get("code", "")
            text = tr("ch_err_" + code, n=d.get("n", MAX_TEXT), time=fmt_time(d.get("until")))
            if self.stack.currentIndex() == 1:
                self.view.append(system_html("⚠ " + text))
                self._scroll_end()
            else:
                self.status.setText("⚠  " + text)

    def on_closed(self, reason: str):
        self.tick.stop()
        if reason != "left":
            self.stop_server()
        self.stack.setCurrentIndex(0)
        self.status.setText("" if reason == "left" else "⚠  " + tr("ch_closed_" + reason))
        self.me = {"id": self.my_id, "role": ""}

    def _toast(self, text, kind="info"):
        toast = getattr(self.ctl, "toast", None)
        if toast is not None:
            toast.emit(text, kind)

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
        self._render_channels()
        self._render_messages()
        self._update_input()
        self.tick.start()
        self.input.setFocus()

    def _render_channels(self):
        self.chan_list.blockSignals(True)
        self.chan_list.clear()
        for c in self.channels:
            n = self.unread.get(c, 0)
            it = QListWidgetItem(f"#  {chan_title(c)}" + (f"   ({n})" if n else ""))
            it.setData(Qt.ItemDataRole.UserRole, c)
            if n:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.chan_list.addItem(it)
            if c == self.cur:
                self.chan_list.setCurrentItem(it)
        self.chan_list.blockSignals(False)

    def _pick_channel(self, row):
        if 0 <= row < len(self.channels):
            self.cur = self.channels[row]
            self.unread.pop(self.cur, None)
            self._render_channels()
            self._render_messages()
            self._update_input()

    def _render_messages(self):
        msgs = self.history.get(self.cur, [])
        body = "".join(message_html(m) for m in msgs) or system_html(tr("ch_empty", ch=chan_title(self.cur)))
        self.view.setHtml(body)
        self._scroll_end()

    def _scroll_end(self):
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _header(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setBold(True)
        f.setPointSize(8)
        it.setFont(f)
        return it

    def _render_members(self):
        self.mem_list.clear()
        order = {LEADER: 0, HONOR: 1}
        mems = sorted(self.members, key=lambda m: (order.get(m.get("role"), 2), str(m.get("name", "")).lower()))
        online = [m for m in mems if m.get("online")]
        offline = [m for m in mems if not m.get("online")]
        for title, group in ((tr("ch_online", n=len(online)), online), (tr("ch_offline", n=len(offline)), offline)):
            self.mem_list.addItem(self._header(title))
            for m in group:
                badge = ROLE_BADGE.get(m.get("role"), "")
                mu = m.get("muted", 0)
                flag = "   🔇" if mu == FOREVER else ("   ⏱" if mu else "")
                you = "  " + tr("ch_you") if m.get("id") == self.me.get("id") else ""
                it = QListWidgetItem(f"{badge}{m.get('name', '?')}{you}{flag}")
                it.setData(Qt.ItemDataRole.UserRole, {"kind": "member", **m})
                color = ROLE_COLOR.get(m.get("role"))
                if color:
                    it.setForeground(QColor(color))
                if not m.get("online"):
                    it.setForeground(QColor("#6b7280"))
                self.mem_list.addItem(it)
        if self.is_leader():
            self.mem_list.addItem(self._header(tr("ch_banned", n=len(self.bans))))
            for b in self.bans:
                it = QListWidgetItem("⛔ " + str(b.get("name", "?")))
                it.setForeground(QColor("#ef4444"))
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

    def _add_channel(self):
        if not self.is_leader():
            return
        name, ok = QInputDialog.getText(self, tr("ch_add_channel"), tr("ch_channel_name"))
        if ok and name.strip():
            self.client.send({"t": "chan_add", "name": name.strip()})

    def _channel_menu(self, pos):
        it = self.chan_list.itemAt(pos)
        if not it or not self.is_leader():
            return
        c = it.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        m.addAction("🗑  " + tr("ch_del_channel", ch=chan_title(c))).triggered.connect(
            lambda: self.client.send({"t": "chan_del", "name": c}))
        m.exec(self.chan_list.mapToGlobal(pos))

    def _member_menu(self, pos, item=None):
        it = item or self.mem_list.itemAt(pos)
        data = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not data:
            return
        m = QMenu(self)
        name = str(data.get("name", ""))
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
            m.addSeparator()
            if data.get("online"):
                m.addAction("👢  " + tr("ch_kick")).triggered.connect(lambda: self.mod("kick", tid))
            m.addAction("⛔  " + tr("ch_ban")).triggered.connect(lambda: self._confirm_ban(tid, name))
            m.addSeparator()
        m.addAction("⧉  " + tr("gm_copy_name")).triggered.connect(lambda: QGuiApplication.clipboard().setText(name))
        anchor = self.mem_list.mapToGlobal(pos) if pos is not None else self.mem_list.cursor().pos()
        m.exec(anchor)

    def _confirm_ban(self, tid, name):
        if QMessageBox.question(self, tr("ch_ban"), tr("ch_ban_q", name=name)) == QMessageBox.StandardButton.Yes:
            self.mod("ban", tid)
