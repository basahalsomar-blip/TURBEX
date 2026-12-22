"""Dialogs: add game, edit game, change path, launch settings, folder-scan results."""
from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)

from app import paths
from app.i18n import tr
from core.models import Game
from integrations import catalog


class _Base(QDialog):
    def __init__(self, title, parent=None, width=560):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 22, 24, 20)
        self.lay.setSpacing(14)
        h = QLabel(title)
        h.setObjectName("H2")
        self.lay.addWidget(h)

    def buttons(self, ok_text=None):
        bb = QDialogButtonBox()
        ok = bb.addButton(ok_text or tr("save"), QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("Primary")
        bb.addButton(tr("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        self.lay.addWidget(bb)
        self.ok_button = ok
        return bb

    def _accept(self):
        self.accept()


def file_row(edit: QLineEdit, caption: str, filt: str, parent) -> QHBoxLayout:
    b = QPushButton(tr("browse"))

    def pick():
        start = str(Path(edit.text()).parent) if edit.text() else ""
        f, _ = QFileDialog.getOpenFileName(parent, caption, start, filt)
        if f:
            edit.setText(str(Path(f)))
    b.clicked.connect(pick)
    h = QHBoxLayout()
    h.addWidget(edit, 1)
    h.addWidget(b)
    return h


IMG_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
EXE_FILTER = "Programs (*.exe *.bat *.cmd *.lnk);;All files (*.*)"


def import_cover(src: str, game_id: int) -> str:
    """Copy a user-picked image into TURBEX's covers folder so it survives if the original moves."""
    ext = Path(src).suffix.lower() or ".jpg"
    dst = paths.covers_dir() / f"{game_id}_user{ext}"
    shutil.copyfile(src, dst)
    return str(dst)


class AddGameDialog(_Base):
    def __init__(self, parent=None, exe="", title=""):
        super().__init__(tr("add_game"), parent)
        form = QFormLayout()
        form.setSpacing(10)
        self.exe = QLineEdit(exe)
        self.exe.textChanged.connect(self._guess)
        form.addRow(tr("executable"), file_row(self.exe, tr("executable"), EXE_FILTER, self))
        self.title = QLineEdit(title)
        form.addRow(tr("title"), self.title)
        self.kind_win = QRadioButton(tr("type_windows"))
        self.kind_emu = QRadioButton(tr("type_emulator"))
        self.kind_win.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.kind_win)
        grp.addButton(self.kind_emu)
        kv = QVBoxLayout()
        kv.addWidget(self.kind_win)
        kv.addWidget(self.kind_emu)
        form.addRow(tr("platform_type"), kv)
        self.args = QLineEdit()
        self.args.setPlaceholderText(tr("args_hint_emulator"))
        form.addRow(tr("launch_args"), self.args)
        self.cover = QLineEdit()
        form.addRow(tr("cover_image"), file_row(self.cover, tr("cover_image"), IMG_FILTER, self))
        self.lay.addLayout(form)
        self.err = QLabel("")
        self.err.setStyleSheet("color:#e5484d;")
        self.lay.addWidget(self.err)
        self.buttons(tr("add"))

    def _guess(self, t):
        if t and not self.title.text():
            self.title.setText(Path(t).stem.replace("_", " "))

    def _accept(self):
        if not self.exe.text() or not Path(self.exe.text()).exists():
            self.err.setText(tr("err_exe_missing"))
            return
        if not self.title.text().strip():
            self.title.setFocus()
            return
        self.accept()

    def values(self):
        return dict(title=self.title.text().strip(), exe=self.exe.text().strip(), args=self.args.text().strip(),
                    cover=self.cover.text().strip() or None, kind="emulator" if self.kind_emu.isChecked() else "manual")


class EditGameDialog(_Base):
    def __init__(self, db, game: Game, parent=None):
        super().__init__(tr("edit_details"), parent)
        self.db, self.game = db, game
        form = QFormLayout()
        self.title = QLineEdit(game.title)
        form.addRow(tr("title"), self.title)
        self.cover = QLineEdit(game.cover_path if game.cover_user else "")
        self.cover.setPlaceholderText(game.cover_path or "")
        cov = file_row(self.cover, tr("cover_image"), IMG_FILTER, self)
        reset = QPushButton(tr("reset_cover"))
        reset.setObjectName("Ghost")
        reset.clicked.connect(lambda: self.cover.setText(""))
        cov.addWidget(reset)
        form.addRow(tr("cover_image"), cov)
        self.lay.addLayout(form)
        self.lay.addWidget(QLabel(tr("categories")))
        self.cats = QListWidget()
        self.cats.setMaximumHeight(190)
        for c in db.list_categories():
            it = QListWidgetItem(("📁 " if c["kind"] == "collection" else "🏷 ") + c["name"])
            it.setData(Qt.ItemDataRole.UserRole, c["name"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if c["name"] in game.categories else Qt.CheckState.Unchecked)
            self.cats.addItem(it)
        self.lay.addWidget(self.cats)
        nb = QHBoxLayout()
        self.new_cat = QLineEdit()
        self.new_cat.setPlaceholderText(tr("new_category"))
        addb = QPushButton(tr("add"))
        addb.clicked.connect(self._add_cat)
        nb.addWidget(self.new_cat, 1)
        nb.addWidget(addb)
        self.lay.addLayout(nb)
        self.lay.addWidget(QLabel(tr("notes")))
        self.notes = QPlainTextEdit(game.notes)
        self.notes.setMaximumHeight(90)
        self.lay.addWidget(self.notes)
        self.buttons()

    def _add_cat(self):
        n = self.new_cat.text().strip()
        if not n:
            return
        self.db.create_category(n, "category")
        it = QListWidgetItem("🏷 " + n)
        it.setData(Qt.ItemDataRole.UserRole, n)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked)
        self.cats.addItem(it)
        self.new_cat.clear()

    def _accept(self):
        g = self.game
        fields = {}
        t = self.title.text().strip()
        if t and t != g.title:
            fields["title"] = t
        cov = self.cover.text().strip()
        if cov and cov != g.cover_path:
            if not Path(cov).exists():
                self.cover.setFocus()
                return
            fields["cover_path"] = import_cover(cov, g.id)
            fields["cover_user"] = True
        elif not cov and g.cover_user:
            fields["cover_user"] = False
            fields["cover_path"] = None
        if self.notes.toPlainText() != g.notes:
            fields["notes"] = self.notes.toPlainText()
        if fields:
            self.db.update_game(g.id, **fields)
        names = [self.cats.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.cats.count())
                 if self.cats.item(i).checkState() == Qt.CheckState.Checked]
        self.db.set_game_categories(g.id, names)
        self.accept()


class ChangePathDialog(_Base):
    def __init__(self, db, game: Game, parent=None):
        super().__init__(tr("change_path"), parent)
        self.db, self.game = db, game
        form = QFormLayout()
        self.src = QComboBox()
        for s in game.sources:
            self.src.addItem(catalog.display_name(s.source), s.id)
        self.src.currentIndexChanged.connect(self._load)
        form.addRow(tr("platform"), self.src)
        self.folder = QLineEdit()
        fb = QPushButton(tr("browse"))
        fb.clicked.connect(self._pick_folder)
        fr = QHBoxLayout()
        fr.addWidget(self.folder, 1)
        fr.addWidget(fb)
        form.addRow(tr("path"), fr)
        self.exe = QLineEdit()
        form.addRow(tr("executable"), file_row(self.exe, tr("executable"), EXE_FILTER, self))
        self.lay.addLayout(form)
        self.buttons()
        self._load()

    def _src(self):
        sid = self.src.currentData()
        return next(s for s in self.game.sources if s.id == sid)

    def _load(self):
        s = self._src()
        self.folder.setText(s.install_path or "")
        self.exe.setText(s.executable or "")

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("path"), self.folder.text())
        if d:
            self.folder.setText(str(Path(d)))

    def _accept(self):
        s = self._src()
        exe = self.exe.text().strip() or None
        folder = self.folder.text().strip() or (str(Path(exe).parent) if exe else None)
        self.db.set_source_path(s.id, folder, exe)
        self.accept()


class GameSettingsDialog(_Base):
    def __init__(self, db, game: Game, parent=None, ctl=None):
        super().__init__(tr("game_settings") + " — " + game.title, parent, width=620)
        self.db, self.game, self.ctl = db, game, ctl
        gs = self.gs = db.get_game_settings(game.id)
        form = QFormLayout()
        form.setSpacing(10)
        self.mode = QComboBox()
        self.mode.addItem(tr("mode_auto"), "auto")
        self.mode.addItem(tr("mode_direct"), "direct")
        self.mode.setCurrentIndex(1 if gs.launch_mode == "direct" else 0)
        form.addRow(tr("launch_mode"), self.mode)
        self.pref = QComboBox()
        self.pref.addItem(tr("auto"), "")
        for s in game.sources:
            self.pref.addItem(catalog.display_name(s.source), s.source)
            if s.source == gs.preferred_source:
                self.pref.setCurrentIndex(self.pref.count() - 1)
        if len(game.sources) > 1:
            form.addRow(tr("preferred_source"), self.pref)
        self.args = QLineEdit(gs.launch_args)
        form.addRow(tr("launch_args"), self.args)
        note = QLabel(tr("args_note"))
        note.setObjectName("Small")
        note.setWordWrap(True)
        form.addRow("", note)
        self.exe = QLineEdit(gs.custom_exe)
        form.addRow(tr("custom_exe"), file_row(self.exe, tr("executable"), EXE_FILTER, self))
        self.admin = QCheckBox(tr("run_as_admin"))
        self.admin.setChecked(gs.run_as_admin)
        form.addRow("", self.admin)
        self.lay.addLayout(form)

        self.lay.addWidget(QLabel(tr("companion_apps")))
        self.comp = QListWidget()
        self.comp.setMaximumHeight(90)
        for a in gs.companion_apps:
            self.comp.addItem(a)
        cb = QHBoxLayout()
        add = QPushButton(tr("add"))
        add.clicked.connect(self._add_comp)
        rem = QPushButton(tr("remove"))
        rem.clicked.connect(lambda: [self.comp.takeItem(self.comp.row(i)) for i in self.comp.selectedItems()])
        cb.addWidget(add)
        cb.addWidget(rem)
        cb.addStretch(1)
        self.lay.addWidget(self.comp)
        self.lay.addLayout(cb)

        self.close_en = QCheckBox(tr("close_after"))
        self.close_en.setChecked(gs.close_after_enabled)
        self.lay.addWidget(self.close_en)
        self.close_list = QPlainTextEdit("\n".join(gs.close_after))
        self.close_list.setPlaceholderText(tr("close_after_hint"))
        self.close_list.setMaximumHeight(70)
        self.lay.addWidget(self.close_list)
        self.perf = None
        if ctl is not None:
            from ui.perf import PerfBox
            self.perf = PerfBox(ctl.settings.get, game, gs, self)
            self.perf.setEnabled(bool(ctl.settings.get("boost_enabled")))
            self.lay.addWidget(self.perf)
        self.buttons()

    def _add_comp(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("companion_apps"), "", EXE_FILTER)
        if f:
            self.comp.addItem(str(Path(f)))

    def _accept(self):
        gs = self.gs
        exe = self.exe.text().strip()
        if exe and not Path(exe).exists():
            self.exe.setFocus()
            return
        gs.launch_mode = self.mode.currentData()
        gs.preferred_source = self.pref.currentData() or ""
        gs.launch_args = self.args.text().strip()
        gs.custom_exe = exe
        gs.run_as_admin = self.admin.isChecked()
        gs.companion_apps = [self.comp.item(i).text() for i in range(self.comp.count())]
        gs.close_after = [l.strip() for l in self.close_list.toPlainText().splitlines() if l.strip()]
        gs.close_after_enabled = self.close_en.isChecked() and bool(gs.close_after)
        if self.perf is not None:
            self.perf.apply_to(gs)
        self.db.save_game_settings(gs)
        if self.ctl is not None:
            self.ctl.boost_profile_changed(self.game.id)
        self.accept()


class CandidatesDialog(_Base):
    def __init__(self, candidates, parent=None):
        super().__init__(tr("scan_folder_title"), parent, width=680)
        info = QLabel(tr("scan_folder_body") if candidates else tr("no_candidates"))
        info.setObjectName("Muted")
        info.setWordWrap(True)
        self.lay.addWidget(info)
        self.list = QListWidget()
        self.list.setMinimumHeight(320)
        for c in candidates:
            it = QListWidgetItem(f"{c.title}\n{c.executable}")
            it.setData(Qt.ItemDataRole.UserRole, c)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.lay.addWidget(self.list)
        self.buttons(tr("add"))
        self.ok_button.setEnabled(bool(candidates))

    def selected(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]
