"""PC specs page: CPU, graphics, memory, storage, board / BIOS, Windows, with driver update buttons."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from app.i18n import tr
from core import sysinfo
from ui.widgets.common import StatTile, h_label


def _open(url: str):
    QDesktopServices.openUrl(QUrl(url))


class SpecCard(QFrame):
    def __init__(self, icon: str, title: str):
        super().__init__()
        self.setObjectName("Card")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(20, 16, 20, 16)
        self.v.setSpacing(8)
        head = QHBoxLayout()
        ic = QLabel(icon)
        ic.setObjectName("SpecIcon")
        head.addWidget(ic)
        head.addWidget(h_label(title))
        head.addStretch(1)
        self.head = head
        self.v.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(6)
        self.v.addLayout(self.grid)
        self.rows = 0

    def add_button(self, text, fn, primary=False):
        b = QPushButton(text)
        if primary:
            b.setObjectName("Primary")
        b.clicked.connect(fn)
        self.head.addWidget(b)
        return b

    def clear(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.rows = 0

    def row(self, label: str, value: str):
        if not value:
            return
        k = QLabel(label)
        k.setObjectName("Muted")
        val = QLabel(value)
        val.setObjectName("SpecValue")
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.grid.addWidget(k, self.rows, 0)
        self.grid.addWidget(val, self.rows, 1)
        self.grid.setColumnStretch(1, 1)
        self.rows += 1

    def note(self, text: str):
        lab = QLabel(text)
        lab.setObjectName("Small")
        lab.setWordWrap(True)
        self.grid.addWidget(lab, self.rows, 0, 1, 2)
        self.rows += 1


class SpecsPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.specs = None
        self.loading = False
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(18)
        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(h_label(tr("specs_title"), "H1"))
        sub = QLabel(tr("specs_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        self.copy_btn = QPushButton("⧉  " + tr("specs_copy"))
        self.copy_btn.clicked.connect(self._copy)
        self.reload_btn = QPushButton("⟳  " + tr("specs_reload"))
        self.reload_btn.clicked.connect(self.load)
        head.addWidget(self.copy_btn)
        head.addWidget(self.reload_btn)
        v.addLayout(head)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_cpu = StatTile(tr("specs_cpu"))
        self.t_gpu = StatTile(tr("specs_gpu"))
        self.t_ram = StatTile(tr("specs_ram"))
        self.t_disk = StatTile(tr("specs_storage"))
        for t in (self.t_cpu, self.t_gpu, self.t_ram, self.t_disk):
            tiles.addWidget(t)
        v.addLayout(tiles)

        # gaming score
        self.score_card = QFrame()
        self.score_card.setObjectName("ScoreCard")
        sh = QHBoxLayout(self.score_card)
        sh.setContentsMargins(22, 16, 22, 16)
        sh.setSpacing(18)
        self.score_num = QLabel("—")
        self.score_num.setObjectName("ScoreNum")
        sh.addWidget(self.score_num)
        sv = QVBoxLayout()
        sv.setSpacing(2)
        self.score_title = QLabel(tr("score_title"))
        self.score_title.setObjectName("H2")
        self.score_desc = QLabel()
        self.score_desc.setObjectName("Muted")
        self.score_desc.setWordWrap(True)
        sv.addWidget(self.score_title)
        sv.addWidget(self.score_desc)
        sh.addLayout(sv, 1)
        self.score_card.hide()
        v.addWidget(self.score_card)

        # live usage: CPU, RAM, main drive (updates every second while this page is open)
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QProgressBar
        live = QFrame()
        live.setObjectName("Card")
        ll = QHBoxLayout(live)
        ll.setContentsMargins(20, 14, 20, 14)
        ll.setSpacing(18)
        self.live_bars = {}
        for key, icon in (("cpu", "⚙"), ("ram", "▤"), ("disk", "🖴")):
            col = QVBoxLayout()
            col.setSpacing(4)
            lab = QLabel(f"{icon}  {tr('live_' + key)}")
            lab.setObjectName("Muted")
            val = QLabel("—")
            val.setObjectName("LiveVal")
            bar = QProgressBar()
            bar.setObjectName("LiveBar")
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            for w in (lab, val, bar):
                col.addWidget(w)
            ll.addLayout(col, 1)
            self.live_bars[key] = (val, bar)
        v.addWidget(live)
        self.live_timer = QTimer(self)
        self.live_timer.setInterval(1000)
        self.live_timer.timeout.connect(self._live_tick)

        self.status = QLabel(tr("specs_loading"))
        self.status.setObjectName("Muted")
        v.addWidget(self.status)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.c_cpu = SpecCard("⚙", tr("specs_cpu"))
        self.cpu_btn = self.c_cpu.add_button(tr("specs_update_cpu"), self._update_cpu, primary=True)
        self.c_gpu = SpecCard("🎮", tr("specs_gpu"))
        self.gpu_btn = self.c_gpu.add_button(tr("specs_update_gpu"), self._update_gpu, primary=True)
        self.c_ram = SpecCard("▤", tr("specs_ram"))
        self.c_disk = SpecCard("🖴", tr("specs_storage"))
        self.c_board = SpecCard("▦", tr("specs_board"))
        self.c_board.add_button(tr("specs_windows_update"), lambda: _open(sysinfo.WINDOWS_UPDATE))
        self.c_os = SpecCard("⊞", tr("specs_windows"))
        for i, c in enumerate((self.c_cpu, self.c_gpu, self.c_ram, self.c_disk, self.c_board, self.c_os)):
            grid.addWidget(c, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        v.addStretch(1)

    def showEvent(self, e):
        super().showEvent(e)
        self.live_timer.start()
        self._live_tick()
        if self.specs is None and not self.loading:
            self.load()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.live_timer.stop()

    def _live_tick(self):
        try:
            import os
            import psutil
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/")
        except Exception:
            return
        fb = sysinfo.fmt_bytes
        for key, pct, text in (("cpu", cpu, f"{cpu:.0f}%"),
                               ("ram", mem.percent, f"{mem.percent:.0f}%  ·  {fb(mem.used)} / {fb(mem.total)}"),
                               ("disk", disk.percent, tr("live_free", f=fb(disk.free)))):
            val, bar = self.live_bars[key]
            val.setText(text)
            bar.setValue(int(pct))
            bar.setProperty("level", "high" if pct >= 85 else ("mid" if pct >= 60 else "low"))
            bar.style().unpolish(bar)
            bar.style().polish(bar)

    def load(self):
        from ui.controller import Worker
        self.loading = True
        self.reload_btn.setEnabled(False)
        self.status.setText(tr("specs_loading"))
        self.status.show()
        w = Worker(sysinfo.collect)
        w.s.done.connect(self._loaded)
        w.s.failed.connect(self._failed)
        QThreadPool.globalInstance().start(w)

    def _failed(self, msg):
        self.loading = False
        self.reload_btn.setEnabled(True)
        self.status.setText(tr("specs_error", d=str(msg)[:200]))

    def _loaded(self, s: sysinfo.Specs):
        self.loading = False
        self.reload_btn.setEnabled(True)
        self.status.hide()
        self.show_specs(s)

    def show_specs(self, s: sysinfo.Specs):
        self.specs = s
        fb = sysinfo.fmt_bytes
        cpu = s.cpu
        self.t_cpu.set(f"{cpu.get('cores') or '—'}C / {cpu.get('threads') or '—'}T")
        self.t_cpu.label.setText(str(cpu.get("name") or tr("specs_cpu")))
        g0 = s.gpus[0] if s.gpus else None
        self.t_gpu.set(fb(g0.vram) if g0 and g0.vram else "—")
        self.t_gpu.label.setText(g0.name if g0 else tr("specs_gpu"))
        self.t_ram.set(fb(s.ram_total) if s.ram_total else "—")
        speed = max([int(m.get("speed") or 0) for m in s.mem] + [0])
        self.t_ram.label.setText(tr("specs_ram") + (f" · {speed} MT/s" if speed else ""))
        total = sum(int(d.get("size") or 0) for d in s.disks)
        self.t_disk.set(fb(total) if total else "—")
        self.t_disk.label.setText(tr("specs_disks_n", n=len(s.disks)))
        self._show_score(s)

        c = self.c_cpu
        c.clear()
        c.row(tr("specs_model"), str(cpu.get("name") or ""))
        c.row(tr("specs_maker"), str(cpu.get("maker") or ""))
        c.row(tr("specs_cores"), f"{cpu.get('cores')} / {cpu.get('threads')}" if cpu.get("cores") else "")
        c.row(tr("specs_clock"), f"{cpu.get('mhz')} MHz" if cpu.get("mhz") else "")
        c.note(tr("specs_cpu_note"))

        c = self.c_gpu
        c.clear()
        for g in s.gpus:
            c.row(tr("specs_model"), g.name)
            c.row(tr("specs_vram"), fb(g.vram) if g.vram else "")
            c.row(tr("specs_driver"), f"{g.driver}  ({g.driver_date})" if g.driver_date else g.driver)
            c.row(tr("specs_display"), f"{g.resolution} @ {g.refresh} Hz" if g.refresh and g.resolution else "")
        c.note(tr("specs_gpu_note"))

        c = self.c_ram
        c.clear()
        c.row(tr("specs_total"), fb(s.ram_total) if s.ram_total else "")
        for i, m in enumerate(s.mem, 1):
            sp = f" · {m.get('speed')} MT/s" if m.get("speed") else ""
            c.row(tr("specs_slot", n=i), f"{fb(int(m.get('size') or 0))}{sp} · {str(m.get('maker') or '').strip()}")

        c = self.c_disk
        c.clear()
        for d in s.disks:
            kind = " · ".join(x for x in (str(d.get("media") or ""), str(d.get("bus") or ""))
                              if x and x not in ("Unspecified", "0"))
            c.row(str(d.get("name") or ""), f"{fb(int(d.get('size') or 0))}" + (f" · {kind}" if kind else ""))
        for vol in s.vols:
            c.row(f"{vol.get('letter')}:", tr("specs_free", free=fb(int(vol.get("free") or 0)),
                                             size=fb(int(vol.get("size") or 0))))

        c = self.c_board
        c.clear()
        c.row(tr("specs_pc"), " ".join(x for x in (str(s.pc.get("maker") or ""), str(s.pc.get("model") or "")) if x))
        c.row(tr("specs_board"), " ".join(x for x in (str(s.board.get("maker") or ""),
                                                      str(s.board.get("model") or "")) if x))
        c.row("BIOS", " · ".join(x for x in (str(s.bios.get("version") or ""), str(s.bios.get("date") or "")) if x))

        c = self.c_os
        c.clear()
        c.row(tr("specs_edition"), str(s.os.get("name") or ""))
        c.row(tr("specs_build"), " · ".join(x for x in (str(s.os.get("version") or ""), str(s.os.get("arch") or "")) if x))
        c.row(tr("specs_boot"), str(s.os.get("boot") or ""))

    def _show_score(self, s):
        from core import pc_score
        vram = max([g.vram or 0 for g in s.gpus] + [0])
        threads = int(s.cpu.get("threads") or 0)
        score = pc_score.gaming_score(vram, s.ram_total or 0, threads)
        key, emoji = pc_score.tier(score)
        self.score_num.setText(str(score))
        self.score_title.setText(f"{emoji}  {tr('score_title')}: {tr('tier_' + key)}")
        desc = tr("tier_" + key + "_d")
        weak = pc_score.weakest(vram, s.ram_total or 0, threads)
        if weak:
            desc += "   ·   " + tr("score_weak_" + weak)
        self.score_desc.setText(desc + "\n" + tr("score_note"))
        self.score_card.show()

    # ------------------------------------------------------------------ actions
    def _update_gpu(self):
        if self.specs and self.specs.gpus:
            for g in self.specs.gpus:
                _open(sysinfo.gpu_driver_link(g).url)
                break
        else:
            _open(sysinfo.WINDOWS_UPDATE)

    def _update_cpu(self):
        _open(sysinfo.cpu_driver_link(self.specs.cpu if self.specs else {}).url)

    def _copy(self):
        s = self.specs
        if not s:
            return
        fb = sysinfo.fmt_bytes
        lines = [f"CPU: {s.cpu.get('name')} ({s.cpu.get('cores')}C/{s.cpu.get('threads')}T)"]
        lines += [f"GPU: {g.name} {fb(g.vram) if g.vram else ''} driver {g.driver}" for g in s.gpus]
        lines.append(f"RAM: {fb(s.ram_total)}")
        lines += [f"Disk: {d.get('name')} {fb(int(d.get('size') or 0))}" for d in s.disks]
        lines.append(f"Board: {s.board.get('maker')} {s.board.get('model')} · BIOS {s.bios.get('version')}")
        lines.append(f"OS: {s.os.get('name')} {s.os.get('version')}")
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.ctl.toast.emit(tr("specs_copied"), "success")
