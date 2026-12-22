"""Popup shown when GitHub has a newer TURBEX: version, what's new (release notes), Update now / Later / Skip."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser,
                               QVBoxLayout)

from app.i18n import language as current_language, tr
from app.version import __version__
from core.updater import notes_for


class UpdateDialog(QDialog):
    def __init__(self, ctl, rel, parent=None):
        super().__init__(parent)
        self.ctl, self.rel = ctl, rel
        self.setWindowTitle(tr("update_available", v=rel.version))
        self.setMinimumSize(520, 440)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        title = QLabel(tr("update_available", v=rel.version))
        title.setObjectName("H1")
        v.addWidget(title)
        sub = QLabel(tr("update_versions", new=rel.version, old=__version__))
        sub.setObjectName("Muted")
        v.addWidget(sub)
        h = QLabel(tr("whats_new"))
        h.setObjectName("H2")
        v.addWidget(h)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(notes_for(rel.notes, current_language()) or rel.name)
        v.addWidget(notes, 1)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.hide()
        v.addWidget(self.bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        self.skip = QPushButton(tr("update_skip"))
        self.skip.setObjectName("Ghost")
        self.skip.clicked.connect(self._skip)
        page = QPushButton(tr("release_page"))
        page.setObjectName("Ghost")
        page.clicked.connect(lambda: os.startfile(rel.url) if rel.url else None)
        self.later = QPushButton(tr("update_later"))
        self.later.clicked.connect(self.reject)
        self.go = QPushButton(tr("update_now"))
        self.go.setObjectName("Primary")
        self.go.setDefault(True)
        self.go.clicked.connect(self._install)
        row.addWidget(self.skip)
        row.addWidget(page)
        row.addStretch(1)
        row.addWidget(self.later)
        row.addWidget(self.go)
        v.addLayout(row)
        ctl.update_progress.connect(self._progress)
        ctl.update_status.connect(self._status)

    def _skip(self):
        self.ctl.settings.set("skipped_version", self.rel.version)
        self.reject()

    def _install(self):
        for b in (self.go, self.later, self.skip):
            b.setEnabled(False)
        self.bar.show()
        self.ctl.install_update(self.rel)

    def _progress(self, p):
        self.bar.setValue(p)
        self.status.setText(tr("update_downloading", p=p))

    def _status(self, msg, kind):
        self.status.setStyleSheet({"error": "color:#e5484d;", "success": "color:#1f9d55;"}.get(kind, ""))
        self.status.setText(msg)
        if kind == "error":
            for b in (self.go, self.later, self.skip):
                b.setEnabled(True)
            self.bar.hide()
