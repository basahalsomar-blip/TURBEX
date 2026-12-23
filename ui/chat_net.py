"""Chat networking on Qt sockets: the leader's ChatServer and everyone's ChatClient (JSON lines over TCP)."""
from __future__ import annotations

import json
import secrets
import uuid
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QNetworkInterface, QTcpServer, QTcpSocket

from core.chat import ChatCore

MAX_LINE = 64 * 1024
MAX_CLIENTS = 100


def local_ips() -> list:
    """This PC's IPv4 addresses that friends can use to join (LAN / VPN)."""
    out = []
    for a in QNetworkInterface.allAddresses():
        if a.protocol() == QAbstractSocket.NetworkLayerProtocol.IPv4Protocol and not a.isLoopback():
            ip = a.toString()
            if not ip.startswith("169.254."):
                out.append(ip)
    return out


def my_identity(settings) -> str:
    cid = settings.get("chat_id") if settings else None
    if not cid:
        cid = uuid.uuid4().hex
        if settings:
            settings.set("chat_id", cid)
    return cid


def _encode(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


class _LineReader:
    """Splits a socket's bytes into JSON objects; returns None when the peer sends garbage or too much."""

    def __init__(self):
        self.buf = b""

    def feed(self, data: bytes):
        self.buf += data
        out = []
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if not line.strip():
                continue
            try:
                out.append(json.loads(line.decode("utf-8")))
            except (ValueError, UnicodeDecodeError):
                return None
        if len(self.buf) > MAX_LINE:
            return None
        return out


class ChatServer(QObject):
    """Runs on the leader's PC. All rules live in core.chat.ChatCore."""

    def __init__(self, owner_id: str, port: int, password: str = "", state_file: Optional[Path] = None,
                 parent=None):
        super().__init__(parent)
        self.token = secrets.token_hex(16)
        self.state_file = state_file
        state = None
        if state_file and state_file.exists():
            try:
                state = json.loads(state_file.read_text("utf-8"))
            except (OSError, ValueError):
                state = None
        self.core = ChatCore(owner_id, self.token, password, state)
        self.port = port
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self._new)
        self.socks = {}                         # QTcpSocket -> _LineReader
        self.save_timer = QTimer(self)
        self.save_timer.setInterval(3000)
        self.save_timer.timeout.connect(self.save)
        self.save_timer.start()

    def start(self) -> bool:
        return self.server.listen(QHostAddress.SpecialAddress.AnyIPv4, self.port)

    def error(self) -> str:
        return self.server.errorString()

    def stop(self):
        self.save()
        self.server.close()
        for s in list(self.socks):
            s.abort()
        self.socks.clear()

    def save(self):
        if self.state_file and self.core.dirty:
            try:
                tmp = self.state_file.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.core.save(), ensure_ascii=False), "utf-8")
                tmp.replace(self.state_file)
                self.core.dirty = False
            except OSError:
                pass

    def _new(self):
        while self.server.hasPendingConnections():
            s = self.server.nextPendingConnection()
            if len(self.socks) >= MAX_CLIENTS:
                s.abort()
                continue
            self.socks[s] = _LineReader()
            self.core.connect(s, s.peerAddress().toString().replace("::ffff:", ""))
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(lambda s=s: self._gone(s))

    def _read(self, s):
        reader = self.socks.get(s)
        if reader is None:
            return
        items = reader.feed(bytes(s.readAll()))
        if items is None:
            s.abort()
            return
        for d in items:
            self._send(self.core.handle(s, d))

    def _gone(self, s):
        if self.socks.pop(s, None) is not None:
            self._send(self.core.disconnect(s))
        s.deleteLater()

    def _send(self, outs):
        for o in outs:
            if o.to == "*":
                targets = [c for c, mid in self.core.conns.items() if mid]
            else:
                targets = [o.to] if o.to in self.socks else []
            if o.payload is not None:
                data = _encode(o.payload)
                for t in targets:
                    t.write(data)
            if o.close:
                for t in targets:
                    t.flush()
                    QTimer.singleShot(300, t.disconnectFromHost)


class ChatClient(QObject):
    event = Signal(dict)            # every message from the server
    connected = Signal()
    closed = Signal(str)            # reason: "" (you left) or a code such as banned / refused / lost

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sock = QTcpSocket(self)
        self.reader = _LineReader()
        self.hello = {}
        self.reason = ""
        self.sock.connected.connect(self._on_connected)
        self.sock.readyRead.connect(self._read)
        self.ever_connected = False
        self.finished = True
        self.sock.disconnected.connect(lambda: self._finish(self.reason or "lost"))
        self.sock.errorOccurred.connect(self._error)

    def open(self, host: str, port: int, hello: dict):
        self.finished = True                  # a previous session closing now must not report
        self.sock.abort()
        self.hello, self.reason = hello, ""
        self.ever_connected, self.finished = False, False
        self.reader = _LineReader()
        self.sock.connectToHost(host, port)

    def leave(self):
        self.reason = "left"
        self.sock.disconnectFromHost()

    def send(self, payload: dict):
        if self.sock.state() == QAbstractSocket.SocketState.ConnectedState:
            self.sock.write(_encode(payload))

    def _on_connected(self):
        self.ever_connected = True
        self.send(dict(self.hello, t="hello"))
        self.connected.emit()

    def _read(self):
        items = self.reader.feed(bytes(self.sock.readAll()))
        if items is None:
            self.reason = "lost"
            self.sock.abort()
            return
        for d in items:
            if isinstance(d, dict):
                if d.get("t") in ("bye", "error") and d.get("code") in ("banned", "kicked", "replaced",
                                                                       "bad_password", "bad_identity", "bad_hello"):
                    self.reason = d["code"]
                self.event.emit(d)

    def _error(self, err):
        if not self.ever_connected:          # could not reach the server at all
            self._finish("refused")

    def _finish(self, reason: str):
        if not self.finished:
            self.finished = True
            self.closed.emit(reason)


def parse_address(text: str, default_port: int):
    """'192.168.1.5:47800' -> ('192.168.1.5', 47800)."""
    text = (text or "").strip()
    host, port = text, default_port
    if text.count(":") == 1:
        host, p = text.split(":")
        try:
            port = int(p)
        except ValueError:
            return None
    if not host or not (1 <= port <= 65535):
        return None
    return host, port
