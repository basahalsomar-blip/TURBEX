"""App update page: current version, check / download / install from GitHub, what's new."""
from __future__ import annotations

import datetime as dt
import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QScrollArea, QTextBrowser, QVBoxLayout, QWidget)

from app.i18n import tr
from app.version import GITHUB_REPO, __version__
from ui.widgets.common import StatTile, h_label


class UpdatePage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.s = ctl.settings
        self.rel = None
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(18)

        # hero ------------------------------------------------------------------
        hero = QFrame()
        hero.setObjectName("UpdHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(30, 26, 30, 26)
        hl.setSpacing(26)
        logo = QLabel("⬆")
        logo.setObjectName("UpdLogo")
        logo.setFixedSize(96, 96)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(logo)
        tv = QVBoxLayout()
        tv.setSpacing(4)
        kick = QLabel("TURBEX")
        kick.setObjectName("UpdKicker")
        self.title = QLabel(tr("upd_title_idle"))
        self.title.setObjectName("SecTitle")
        self.title.setWordWrap(True)
        self.sub = QLabel(tr("upd_current", v=__version__))
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        tv.addWidget(kick)
        tv.addWidget(self.title)
        tv.addWidget(self.sub)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        self.bar.hide()
        tv.addSpacing(4)
        tv.addWidget(self.bar)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.check_btn = QPushButton("⟳  " + tr("check_updates"))
        self.check_btn.setObjectName("Primary")
        self.check_btn.clicked.connect(self.check)
        self.install_btn = QPushButton("⬇  " + tr("update_install"))
        self.install_btn.setObjectName("Primary")
        self.install_btn.clicked.connect(self._install)
        self.install_btn.hide()
        self.page_btn = QPushButton("↗  " + tr("release_page"))
        self.page_btn.clicked.connect(self._open_release)
        for b in (self.check_btn, self.install_btn, self.page_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            btns.addWidget(b)
        btns.addStretch(1)
        tv.addSpacing(6)
        tv.addLayout(btns)
        hl.addLayout(tv, 1)
        v.addWidget(hero)

        # info tiles --------------------------------------------------------------
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.i_ver = self._info(tiles, tr("upd_installed"), __version__)
        self.i_new = self._info(tiles, tr("upd_latest"), "—")
        self.i_last = self._info(tiles, tr("upd_last_check"), self._last_check_text())
        v.addLayout(tiles)

        # what's new --------------------------------------------------------------
        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 18)
        cl.setSpacing(10)
        self.notes_title = h_label(tr("upd_whats_new"))
        cl.addWidget(self.notes_title)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(200)
        self.notes.setObjectName("Notes")
        self.notes.setMarkdown(tr("upd_notes_none"))
        cl.addWidget(self.notes)
        v.addWidget(card)

        # options -----------------------------------------------------------------
        opt = QFrame()
        opt.setObjectName("Card")
        ol = QVBoxLayout(opt)
        ol.setContentsMargins(22, 18, 22, 18)
        ol.setSpacing(10)
        ol.addWidget(h_label(tr("upd_options")))
        auto = QCheckBox(tr("auto_update_check"))
        auto.setChecked(bool(self.s.get("auto_update_check")))
        auto.toggled.connect(lambda on: self.s.set("auto_update_check", on))
        ol.addWidget(auto)
        row = QHBoxLayout()
        lab = QLabel(tr("update_repo"))
        lab.setMinimumWidth(180)
        row.addWidget(lab)
        self.repo = QLineEdit(self.s.get("update_repo") or "")
        self.repo.setPlaceholderText(GITHUB_REPO)
        self.repo.setMinimumWidth(300)
        self.repo.editingFinished.connect(lambda: self.s.set("update_repo", self.repo.text().strip()))
        row.addWidget(self.repo)
        row.addStretch(1)
        ol.addLayout(row)
        note = QLabel(tr("upd_safe_note"))
        note.setObjectName("Small")
        note.setWordWrap(True)
        ol.addWidget(note)
        v.addWidget(opt)
        v.addStretch(1)

        ctl.update_found.connect(lambda rel, _m: self.show_release(rel))
        ctl.update_status.connect(self.status)
        ctl.update_progress.connect(self._progress)
        if ctl.pending_release:
            self.show_release(ctl.pending_release)

    def _info(self, layout, label, value):
        t = StatTile(label)
        t.set(value)
        layout.addWidget(t)
        t.setText = t.set          # same call as a QLabel
        return t

    def _last_check_text(self):
        ts = self.s.get("last_update_check") or 0
        return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "—"

    def _set_state(self, state):
        self.title.setProperty("state", state)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)

    # ------------------------------------------------------------------ actions
    def check(self):
        self.s.set("update_repo", self.repo.text().strip())
        self.check_btn.setEnabled(False)
        self.title.setText(tr("checking_updates"))
        self._set_state("")
        self.ctl.check_updates(manual=True)

    def status(self, msg, kind):
        self.check_btn.setEnabled(True)
        self.i_last.setText(self._last_check_text())
        if kind == "success" and self.rel is None:
            self.title.setText(tr("upd_title_latest"))
            self._set_state("ok")
            self.i_new.setText(__version__)
            self.sub.setText(msg)
        elif kind == "error":
            self.title.setText(tr("upd_title_error"))
            self._set_state("bad")
            self.sub.setText(msg)
            self.install_btn.setEnabled(True)
            self.bar.hide()
        else:
            self.sub.setText(msg)

    def show_release(self, rel):
        self.rel = rel
        self.check_btn.setEnabled(True)
        self.title.setText(tr("update_available", v=rel.version))
        self._set_state("warn")
        self.sub.setText(tr("upd_ready", v=rel.version, cur=__version__))
        self.i_new.setText(rel.version)
        self.i_last.setText(self._last_check_text())
        self.notes_title.setText(tr("upd_whats_new_v", v=rel.version))
        self.notes.setMarkdown(rel.notes or rel.name)
        self.install_btn.show()
        self.install_btn.setEnabled(True)

    def _progress(self, p):
        self.bar.show()
        self.bar.setValue(p)
        self.sub.setText(tr("update_downloading", p=p))

    def _install(self):
        if self.ctl.pending_release:
            self.install_btn.setEnabled(False)
            self.ctl.install_update(self.ctl.pending_release)

    def _open_release(self):
        repo = self.ctl.update_repo()
        url = self.rel.url if self.rel else f"https://github.com/{repo}/releases/tag/v{__version__}"
        if os.name == "nt":
            os.startfile(url)
        else:
            QDesktopServices.openUrl(QUrl(url))
