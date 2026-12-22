"""Settings page."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app import paths
from app.i18n import tr
from integrations import catalog
from plugins.loader import load_trusted
from settings.app_settings import ACCENTS
from ui.dialogs.dialogs import CandidatesDialog
from ui.widgets.common import h_label


class Section(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("Card")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(22, 18, 22, 18)
        self.v.setSpacing(12)
        self.v.addWidget(h_label(title))

    def add(self, w):
        if isinstance(w, QWidget):
            self.v.addWidget(w)
        else:
            self.v.addLayout(w)
        return w


def labeled(label, widget):
    h = QHBoxLayout()
    l = QLabel(label)
    l.setMinimumWidth(180)
    h.addWidget(l)
    h.addWidget(widget)
    h.addStretch(1)
    return h


class SettingsPage(QScrollArea):
    appearance_changed = Signal()
    language_changed = Signal()

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.s = ctl.settings
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(16)
        v.addWidget(h_label(tr("nav_settings"), "H1"))

        # general ---------------------------------------------------------------
        g = Section(tr("s_general"))
        self.lang = QComboBox()
        self.lang.addItem("English", "en")
        self.lang.addItem("العربية", "ar")
        self.lang.setCurrentIndex(1 if self.s.get("language") == "ar" else 0)
        self.lang.currentIndexChanged.connect(self._lang)
        g.add(labeled(tr("language"), self.lang))
        g.add(self._check("start_with_windows"))
        g.add(self._check("minimize_to_tray"))
        self.on_launch = QComboBox()
        for k in ("nothing", "minimize", "tray"):
            self.on_launch.addItem(tr("on_launch_" + k), k)
        self.on_launch.setCurrentIndex(max(0, self.on_launch.findData(self.s.get("on_game_launch"))))
        self.on_launch.currentIndexChanged.connect(lambda: self.s.set("on_game_launch", self.on_launch.currentData()))
        g.add(labeled(tr("on_launch"), self.on_launch))
        v.addWidget(g)

        # performance -----------------------------------------------------------
        v.addWidget(self._build_performance())

        # updates ---------------------------------------------------------------
        v.addWidget(self._build_updates())

        # appearance ------------------------------------------------------------
        a = Section(tr("s_appearance"))
        self.theme = QComboBox()
        for k in ("dark", "midnight", "light"):
            self.theme.addItem(tr("theme_" + k), k)
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.s.get("theme"))))
        self.theme.currentIndexChanged.connect(self._theme)
        a.add(labeled(tr("theme"), self.theme))
        sw = QHBoxLayout()
        sw.setSpacing(8)
        lab = QLabel(tr("accent"))
        lab.setMinimumWidth(180)
        sw.addWidget(lab)
        for c in ACCENTS:
            b = QPushButton()
            b.setFixedSize(30, 30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: {c}; border-radius: 15px; border: 2px solid rgba(255,255,255,0.15); }}"
                            f"QPushButton:hover {{ border: 2px solid white; }}")
            b.clicked.connect(lambda _=False, col=c: self._accent(col))
            sw.addWidget(b)
        cust = QPushButton(tr("custom"))
        cust.clicked.connect(self._custom_accent)
        sw.addWidget(cust)
        sw.addStretch(1)
        a.add(sw)
        v.addWidget(a)

        # library ---------------------------------------------------------------
        lib = Section(tr("s_library"))
        lib.add(self._check("scan_on_start"))
        lib.add(QLabel(tr("scan_folders")))
        self.folders = QListWidget()
        self.folders.setMaximumHeight(130)
        self.folders.setStyleSheet("QListWidget { border: 1px solid rgba(127,127,127,0.25); border-radius: 10px; padding: 4px; }")
        for f in self.s.get("scan_folders") or []:
            self.folders.addItem(f)
        lib.add(self.folders)
        fb = QHBoxLayout()
        add = QPushButton(tr("add_folder"))
        add.clicked.connect(self._add_folder)
        rem = QPushButton(tr("remove"))
        rem.clicked.connect(self._remove_folder)
        scan = QPushButton(tr("scan_folders_now"))
        scan.setObjectName("Primary")
        scan.clicked.connect(self._scan_folders)
        for b in (add, rem, scan):
            fb.addWidget(b)
        fb.addStretch(1)
        lib.add(fb)
        self.excluded_btn = QPushButton()
        self.excluded_btn.clicked.connect(self._restore_excluded)
        lib.add(self.excluded_btn)
        v.addWidget(lib)

        # platforms -------------------------------------------------------------
        pl = Section(tr("s_platforms"))
        disabled = set(self.s.get("disabled_integrations") or [])
        for integ in catalog.scannable():
            row = QHBoxLayout()
            cb = QCheckBox(integ.name)
            cb.setChecked(integ.id not in disabled)
            cb.toggled.connect(lambda on, i=integ.id: self._toggle_integration(i, on))
            row.addWidget(cb)
            row.addStretch(1)
            try:
                ok = integ.is_available(ctl.env)
            except Exception:
                ok = False
            st = QLabel(("●  " + tr("detected")) if ok else ("○  " + tr("not_detected")))
            st.setStyleSheet(f"color: {'#1f9d55' if ok else '#8d94a6'};")
            row.addWidget(st)
            pl.add(row)
        v.addWidget(pl)

        # notifications ---------------------------------------------------------
        n = Section(tr("s_notifications"))
        n.add(self._check("notify_session_end"))
        n.add(self._check("notify_scan_done"))
        v.addWidget(n)

        # privacy ---------------------------------------------------------------
        pr = Section(tr("s_privacy"))
        note = QLabel(tr("privacy_note", p=str(paths.data_dir())))
        note.setObjectName("Muted")
        note.setWordWrap(True)
        pr.add(note)
        pr.add(self._check("covers_network"))
        pr.add(self._check("covers_title_search"))
        cs = QPushButton(tr("clear_stats"))
        cs.clicked.connect(self._clear_stats)
        row = QHBoxLayout()
        row.addWidget(cs)
        od = QPushButton(tr("open_data_folder"))
        od.clicked.connect(lambda: os.startfile(paths.data_dir()))
        row.addWidget(od)
        ol = QPushButton(tr("open_logs"))
        ol.clicked.connect(lambda: os.startfile(paths.logs_dir()))
        row.addWidget(ol)
        row.addStretch(1)
        pr.add(row)
        v.addWidget(pr)

        # backup ----------------------------------------------------------------
        bk = Section(tr("s_backup"))
        row = QHBoxLayout()
        b1 = QPushButton(tr("backup_now"))
        b1.clicked.connect(self._backup)
        b2 = QPushButton(tr("restore_backup"))
        b2.clicked.connect(self._restore)
        b3 = QPushButton(tr("reset_settings"))
        b3.clicked.connect(self._reset)
        for b in (b1, b2, b3):
            row.addWidget(b)
        row.addStretch(1)
        bk.add(row)
        v.addWidget(bk)

        # plugins ---------------------------------------------------------------
        self.plug = Section(tr("s_plugins"))
        pn = QLabel(tr("plugins_note", p=str(paths.plugins_dir())))
        pn.setObjectName("Muted")
        pn.setWordWrap(True)
        self.plug.add(pn)
        self.plug_list = QVBoxLayout()
        self.plug.add(self.plug_list)
        rb = QPushButton(tr("reload_plugins"))
        rb.clicked.connect(self.refresh_plugins)
        self.plug.add(labeled("", rb))
        v.addWidget(self.plug)
        v.addStretch(1)
        self.plugin_results = []
        self.refresh_plugins()
        self._update_excluded()

    # -------------------------------------------------------------------- performance
    def _build_performance(self):
        from PySide6.QtWidgets import QPlainTextEdit
        from core import boost
        from ui.perf import profile_name
        p = Section(tr("s_performance"))
        en = self._check("boost_enabled")
        p.add(en)
        self.def_prof = QComboBox()
        for mode in ("balanced", "gpu", "fps", "off"):
            self.def_prof.addItem(profile_name(mode), mode)
        self.def_prof.setCurrentIndex(max(0, self.def_prof.findData(self.s.get("boost_default_profile"))))
        self.def_prof.currentIndexChanged.connect(lambda: self.s.set("boost_default_profile", self.def_prof.currentData()))
        p.add(labeled(tr("boost_default_profile"), self.def_prof))
        for key in ("gpu", "fps", "balanced"):
            l = QLabel(f"• {profile_name(key)} — {tr('boost_desc_' + key)}")
            l.setObjectName("Small")
            l.setWordWrap(True)
            p.add(l)
        kind = self.ctl.power_boost_kind()
        pl = QLabel(tr("boost_power_note", p=tr({"scheme": "boost_power_scheme", "overlay": "boost_power_overlay"}
                                               .get(kind, "boost_power_none"))))
        pl.setObjectName("Muted")
        p.add(pl)
        reg = self.ctl.launcher.reg
        gm = QCheckBox(tr("game_mode"))
        gm.setChecked(boost.game_mode_enabled(reg))
        gm.toggled.connect(lambda on: boost.set_game_mode(reg, on))
        p.add(gm)
        p.add(QLabel(tr("boost_bg_apps")))
        self.bg = QPlainTextEdit("\n".join(self.s.get("boost_bg_apps") or []))
        self.bg.setPlaceholderText("Discord.exe\nchrome.exe\nOneDrive.exe")
        self.bg.setMaximumHeight(90)
        self.bg.textChanged.connect(lambda: self.s.set(
            "boost_bg_apps", [x.strip() for x in self.bg.toPlainText().splitlines() if x.strip()]))
        p.add(self.bg)
        p.add(self._check("boost_reopen_bg"))
        row = QHBoxLayout()
        undo = QPushButton(tr("boost_undo"))
        undo.clicked.connect(lambda: self.ctl.toast.emit(tr("boost_undone", n=self.ctl.undo_boost_changes()), "success"))
        row.addWidget(undo)
        row.addStretch(1)
        p.add(row)

        def toggle(on):
            for w in (self.def_prof, self.bg):
                w.setEnabled(on)
            if not on:
                self.ctl.undo_boost_changes()
        en.toggled.connect(toggle)
        for w in (self.def_prof, self.bg):
            w.setEnabled(bool(self.s.get("boost_enabled")))
        return p

    # -------------------------------------------------------------------- updates
    def _build_updates(self):
        from PySide6.QtWidgets import QLineEdit, QProgressBar, QTextBrowser
        from app.version import GITHUB_REPO, __version__
        u = Section(tr("s_updates"))
        ver = QLabel(tr("current_version", v=__version__))
        ver.setObjectName("Muted")
        u.add(ver)
        self.repo = QLineEdit(self.s.get("update_repo") or "")
        self.repo.setPlaceholderText(GITHUB_REPO)
        self.repo.setMinimumWidth(300)
        self.repo.editingFinished.connect(lambda: self.s.set("update_repo", self.repo.text().strip()))
        u.add(labeled(tr("update_repo"), self.repo))
        u.add(self._check("auto_update_check"))
        row = QHBoxLayout()
        self.check_btn = QPushButton(tr("check_updates"))
        self.check_btn.setObjectName("Primary")
        self.check_btn.clicked.connect(self._check_updates)
        row.addWidget(self.check_btn)
        self.upd_status = QLabel()
        self.upd_status.setWordWrap(True)
        row.addWidget(self.upd_status, 1)
        u.add(row)
        # panel shown when a newer release exists
        self.upd_panel = QFrame()
        pl = QVBoxLayout(self.upd_panel)
        pl.setContentsMargins(0, 6, 0, 0)
        self.upd_title = QLabel()
        self.upd_title.setObjectName("H2")
        pl.addWidget(self.upd_title)
        self.upd_notes = QTextBrowser()
        self.upd_notes.setOpenExternalLinks(True)
        self.upd_notes.setMaximumHeight(160)
        pl.addWidget(self.upd_notes)
        self.upd_bar = QProgressBar()
        self.upd_bar.setFixedHeight(6)
        self.upd_bar.hide()
        pl.addWidget(self.upd_bar)
        br = QHBoxLayout()
        self.upd_install = QPushButton(tr("update_install"))
        self.upd_install.setObjectName("Primary")
        self.upd_install.clicked.connect(self._install_update)
        self.upd_page = QPushButton(tr("release_page"))
        br.addWidget(self.upd_install)
        br.addWidget(self.upd_page)
        br.addStretch(1)
        pl.addLayout(br)
        self.upd_panel.hide()
        u.add(self.upd_panel)
        self.ctl.update_found.connect(lambda rel, _manual: self._show_release(rel))
        self.ctl.update_status.connect(self._update_status)
        self.ctl.update_progress.connect(lambda p: (self.upd_bar.show(), self.upd_bar.setValue(p),
                                                   self.upd_status.setText(tr("update_downloading", p=p))))
        if self.ctl.pending_release:
            self._show_release(self.ctl.pending_release)
        return u

    def _check_updates(self):
        self.s.set("update_repo", self.repo.text().strip())
        self.ctl.check_updates(manual=True)

    def _update_status(self, msg, kind):
        color = {"error": "#e5484d", "success": "#1f9d55"}.get(kind, "")
        self.upd_status.setStyleSheet(f"color: {color};" if color else "")
        self.upd_status.setText(msg)
        if kind == "error":
            self.upd_install.setEnabled(True)
            self.upd_bar.hide()

    def _show_release(self, rel):
        self.upd_title.setText(tr("update_available", v=rel.version))
        self.upd_notes.setMarkdown(rel.notes or rel.name)
        try:
            self.upd_page.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.upd_page.clicked.connect(lambda: os.startfile(rel.url))
        self.upd_panel.show()
        self.upd_status.setText("")

    def _install_update(self):
        if self.ctl.pending_release:
            self.upd_install.setEnabled(False)
            self.ctl.install_update(self.ctl.pending_release)

    # -------------------------------------------------------------------- helpers
    def _check(self, key):
        cb = QCheckBox(tr(key))
        cb.setChecked(bool(self.s.get(key)))
        cb.toggled.connect(lambda on: self.s.set(key, on))
        return cb

    def _lang(self):
        self.s.set("language", self.lang.currentData())
        self.language_changed.emit()

    def _theme(self):
        self.s.set("theme", self.theme.currentData())
        self.appearance_changed.emit()

    def _accent(self, c):
        self.s.set("accent", c)
        self.appearance_changed.emit()

    def _custom_accent(self):
        c = QColorDialog.getColor(QColor(self.s.get("accent")), self, tr("accent"))
        if c.isValid():
            self._accent(c.name())

    def _save_folders(self):
        self.s.set("scan_folders", [self.folders.item(i).text() for i in range(self.folders.count())])

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("add_folder"))
        if d:
            d = str(Path(d))
            existing = [self.folders.item(i).text() for i in range(self.folders.count())]
            if d not in existing:
                self.folders.addItem(d)
                self._save_folders()

    def _remove_folder(self):
        for it in self.folders.selectedItems():
            self.folders.takeItem(self.folders.row(it))
        self._save_folders()

    def _scan_folders(self):
        def done(cands):
            dlg = CandidatesDialog(cands, self)
            if dlg.exec():
                for c in dlg.selected():
                    self.ctl.add_manual(c.title, c.executable)
        self.ctl.scan_user_folders(done)

    def _toggle_integration(self, iid, on):
        d = set(self.s.get("disabled_integrations") or [])
        (d.discard if on else d.add)(iid)
        self.s.set("disabled_integrations", sorted(d))

    def _update_excluded(self):
        n = len(self.ctl.db.list_excluded())
        self.excluded_btn.setText(tr("restore_removed") + f"  ({n})")
        self.excluded_btn.setEnabled(n > 0)

    def _restore_excluded(self):
        self.ctl.db.clear_excluded()
        self._update_excluded()
        self.ctl.start_scan()

    def _clear_stats(self):
        if QMessageBox.question(self, tr("clear_stats"), tr("confirm_clear_stats")) == QMessageBox.StandardButton.Yes:
            self.ctl.db.clear_sessions()

    def _backup(self):
        default = str(paths.backups_dir() / time.strftime("turbex-backup-%Y%m%d-%H%M%S.db"))
        f, _ = QFileDialog.getSaveFileName(self, tr("backup_now"), default, "TURBEX backup (*.db)")
        if f:
            self.ctl.db.backup_to(f)
            self.ctl.toast.emit(tr("backup_done", p=f), "success")

    def _restore(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("restore_backup"), str(paths.backups_dir()), "TURBEX backup (*.db)")
        if not f:
            return
        if QMessageBox.question(self, tr("restore_backup"), tr("confirm_restore")) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.ctl.db.restore_from(f)
        except Exception as e:
            QMessageBox.warning(self, tr("restore_backup"), str(e))
            return
        self.ctl.toast.emit(tr("restore_done"), "success")
        self.appearance_changed.emit()

    def _reset(self):
        if QMessageBox.question(self, tr("reset_settings"), tr("confirm_reset")) == QMessageBox.StandardButton.Yes:
            self.s.reset()
            self.language_changed.emit()

    # -------------------------------------------------------------------- plugins
    def refresh_plugins(self):
        while self.plug_list.count():
            it = self.plug_list.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
            elif it.layout():
                while it.layout().count():
                    x = it.layout().takeAt(0)
                    if x.widget():
                        x.widget().deleteLater()
        for info in list(self.plugin_results):
            if info.status == "loaded":
                catalog.unregister(info.id)
        self.plugin_results = load_trusted(paths.plugins_dir(), self.s.get("trusted_plugins") or {})
        if not self.plugin_results:
            l = QLabel(tr("no_plugins"))
            l.setObjectName("Muted")
            self.plug_list.addWidget(l)
        for info in self.plugin_results:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            name = QLabel(f"<b>{info.name or Path(info.folder).name}</b>  {info.version}  ·  {info.author}"
                          f"<br><span style='color:#8d94a6'>{info.status}{' — ' + info.message if info.message else ''}</span>")
            h.addWidget(name, 1)
            if info.status == "untrusted":
                b = QPushButton(tr("trust"))
                b.setObjectName("Primary")
                b.clicked.connect(lambda _=False, i=info: self._trust(i))
                h.addWidget(b)
            elif info.status == "loaded":
                b = QPushButton(tr("untrust"))
                b.clicked.connect(lambda _=False, i=info: self._untrust(i))
                h.addWidget(b)
            self.plug_list.addWidget(row)

    def _trust(self, info):
        msg = tr("confirm_trust", n=info.name, a=info.author or "?", h=info.sha256)
        if QMessageBox.warning(self, tr("trust"), msg, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        t = dict(self.s.get("trusted_plugins") or {})
        t[info.id] = info.sha256
        self.s.set("trusted_plugins", t)
        self.refresh_plugins()

    def _untrust(self, info):
        t = dict(self.s.get("trusted_plugins") or {})
        t.pop(info.id, None)
        self.s.set("trusted_plugins", t)
        self.refresh_plugins()
