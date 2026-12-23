"""Voice for chat rooms: microphone capture with a voice gate, and playback that mixes everyone in the room.

Audio is 16 kHz mono 16-bit PCM in 20 ms frames (640 bytes), sent base64 through the chat server.
"""
from __future__ import annotations

import base64
import math
import time
from array import array
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer, Signal

RATE = 16000
FRAME_MS = 20
SAMPLES = RATE * FRAME_MS // 1000          # 320
FRAME_BYTES = SAMPLES * 2                  # 640
GATE = 0.012                               # RMS (0..1) that counts as speaking
HANG_FRAMES = 15                           # keep sending 300 ms after you stop talking
QUEUE_MAX = 12                             # frames kept per speaker (240 ms)
PRIME = 2                                  # frames buffered before a speaker starts playing


def rms(frame: bytes) -> float:
    """Loudness of a frame, 0..1."""
    a = array("h")
    a.frombytes(frame[: len(frame) - len(frame) % 2])
    if not a:
        return 0.0
    return math.sqrt(sum(s * s for s in a) / len(a)) / 32768.0


def mix(frames: list) -> bytes:
    """Add several frames together, clipping to 16-bit."""
    if not frames:
        return b""
    if len(frames) == 1:
        return frames[0]
    out = array("h", bytes(FRAME_BYTES))
    for f in frames:
        a = array("h")
        a.frombytes(f)
        for i in range(min(len(a), SAMPLES)):
            out[i] = max(-32768, min(32767, out[i] + a[i]))
    return out.tobytes()


class VoiceGate:
    """Decides which mic frames to send: only while you speak (plus a short tail)."""

    def __init__(self, gate=GATE, hang=HANG_FRAMES):
        self.gate, self.hang, self.left = gate, hang, 0

    def feed(self, frame: bytes) -> bool:
        if rms(frame) >= self.gate:
            self.left = self.hang
            return True
        if self.left > 0:
            self.left -= 1
            return True
        return False


class Mixer:
    """Per-speaker jitter buffers; pull() returns one mixed frame, or None when nobody is talking."""

    def __init__(self):
        self.queues = {}
        self.playing = set()
        self.heard = {}

    def push(self, sender: str, frame: bytes, now: float = None):
        if len(frame) != FRAME_BYTES:
            return
        q = self.queues.setdefault(sender, deque(maxlen=QUEUE_MAX))
        q.append(frame)
        self.heard[sender] = time.time() if now is None else now

    def pull(self):
        frames = []
        for sender, q in self.queues.items():
            if sender not in self.playing and len(q) >= PRIME:
                self.playing.add(sender)
            if sender in self.playing:
                if q:
                    frames.append(q.popleft())
                else:
                    self.playing.discard(sender)       # ran dry: buffer again before playing
        return mix(frames) if frames else None

    def speaking(self, now: float = None, within: float = 0.35) -> set:
        now = time.time() if now is None else now
        return {s for s, t in self.heard.items() if now - t <= within}

    def forget(self, sender):
        self.queues.pop(sender, None)
        self.playing.discard(sender)
        self.heard.pop(sender, None)


class VoiceEngine(QObject):
    frame = Signal(str)              # base64 mic frame to send to the server
    speaking = Signal(set)           # ids talking now ("" = you)
    failed = Signal(str)             # no_mic / no_speaker / audio

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mic_muted = False
        self.deafened = False
        self.active = False
        self.gate = VoiceGate()
        self.mixer = Mixer()
        self.buf = b""
        self.source = self.sink = self.in_io = self.out_io = None
        self.me_talking = 0.0
        self.pump = QTimer(self)
        self.pump.setTimerType(Qt.TimerType.PreciseTimer)
        self.pump.setInterval(10)
        self.pump.timeout.connect(self._pump)
        self.talk = QTimer(self)
        self.talk.setInterval(200)
        self.talk.timeout.connect(self._report)

    def start(self):
        if self.active:
            return
        try:
            from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices
        except ImportError:
            self.failed.emit("audio")
            return
        fmt = QAudioFormat()
        fmt.setSampleRate(RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        out_dev = QMediaDevices.defaultAudioOutput()
        if out_dev.isNull():
            self.failed.emit("no_speaker")
        else:
            self.sink = QAudioSink(out_dev, fmt, self)
            self.sink.setBufferSize(FRAME_BYTES * 8)
            self.out_io = self.sink.start()
        in_dev = QMediaDevices.defaultAudioInput()
        if in_dev.isNull():
            self.failed.emit("no_mic")
        else:
            self.source = QAudioSource(in_dev, fmt, self)
            self.source.setBufferSize(FRAME_BYTES * 4)
            self.in_io = self.source.start()
            if self.in_io is not None:
                self.in_io.readyRead.connect(self._mic)
            else:
                self.failed.emit("no_mic")
        self.active = True
        self.pump.start()
        self.talk.start()

    def stop(self):
        self.active = False
        self.pump.stop()
        self.talk.stop()
        for dev in (self.source, self.sink):
            if dev is not None:
                dev.stop()
                dev.deleteLater()
        self.source = self.sink = self.in_io = self.out_io = None
        self.buf = b""
        self.mixer = Mixer()
        self.speaking.emit(set())

    def push(self, sender: str, b64: str):
        if not self.active or self.deafened:
            return
        try:
            self.mixer.push(sender, base64.b64decode(b64, validate=True))
        except (ValueError, TypeError):
            pass

    def _mic(self):
        if self.in_io is None:
            return
        self.buf += bytes(self.in_io.readAll())
        while len(self.buf) >= FRAME_BYTES:
            f, self.buf = self.buf[:FRAME_BYTES], self.buf[FRAME_BYTES:]
            if self.mic_muted or self.deafened:
                continue
            if self.gate.feed(f):
                self.me_talking = time.time()
                self.frame.emit(base64.b64encode(f).decode("ascii"))

    def _pump(self):
        if self.out_io is None or self.sink is None:
            return
        while self.sink.bytesFree() >= FRAME_BYTES:
            f = self.mixer.pull()
            if f is None:
                break
            self.out_io.write(f)

    def _report(self):
        s = self.mixer.speaking()
        if time.time() - self.me_talking <= 0.35 and not self.mic_muted:
            s.add("")
        self.speaking.emit(s)
