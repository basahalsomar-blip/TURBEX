"""Per-game performance profile UI: menu entries and the box inside the game settings dialog."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QVBoxLayout

from app.i18n import tr
from core import boost

NAMES = {"gpu": "boost_gpu", "fps": "boost_fps", "balanced": "boost_balanced", "custom": "boost_custom", "off": "boost_off"}


def profile_name(pid: str) -> str:
    return tr(NAMES.get(pid, "boost_balanced"))


def suggestion(ctl, game) -> str:
    return boost.suggest_profile(game.title, game.categories) or ctl.settings.get("boost_default_profile") or "balanced"


def mode_label(ctl, game, mode: str) -> str:
    return tr("boost_auto", p=profile_name(suggestion(ctl, game))) if mode == "auto" else profile_name(mode)


def add_profile_menu(menu, ctl, game_id: int):
    g = ctl.game(game_id)
    gs = ctl.db.get_game_settings(game_id)
    sub = menu.addMenu("⚡ " + tr("perf_menu"))
    sub.setEnabled(bool(ctl.settings.get("boost_enabled")))
    for mode in ("auto", "gpu", "fps", "balanced", "off"):
        a = sub.addAction(mode_label(ctl, g, mode))
        a.setCheckable(True)
        a.setChecked((gs.boost_mode or "auto") == mode)
        a.triggered.connect(lambda _=False, m=mode: ctl.set_boost_mode(game_id, m))
    if gs.boost_mode == "custom":
        a = sub.addAction(profile_name("custom"))
        a.setCheckable(True)
        a.setChecked(True)
    return sub


class PerfBox(QFrame):
    """Profile picker + description + custom options, for GameSettingsDialog."""

    def __init__(self, ctl_settings_get, game, gs, parent=None):
        super().__init__(parent)
        self.get, self.game, self.gs = ctl_settings_get, game, gs
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(8)
        head = QLabel("⚡ " + tr("perf_section"))
        head.setObjectName("H2")
        v.addWidget(head)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("perf_profile")))
        self.combo = QComboBox()
        sug = boost.suggest_profile(game.title, game.categories) or self.get("boost_default_profile") or "balanced"
        for mode in boost.PROFILE_IDS:
            self.combo.addItem(tr("boost_auto", p=profile_name(sug)) if mode == "auto" else profile_name(mode), mode)
        self.combo.setCurrentIndex(max(0, self.combo.findData(gs.boost_mode or "auto")))
        row.addWidget(self.combo, 1)
        v.addLayout(row)
        self.desc = QLabel()
        self.desc.setObjectName("Small")
        self.desc.setWordWrap(True)
        v.addWidget(self.desc)
        self.custom = QFrame()
        cv = QVBoxLayout(self.custom)
        cv.setContentsMargins(12, 0, 0, 0)
        pr = QHBoxLayout()
        self.c_prio = QCheckBox(tr("boost_opt_priority"))
        self.prio = QComboBox()
        self.prio.addItem(tr("prio_high"), "high")
        self.prio.addItem(tr("prio_above"), "above_normal")
        pr.addWidget(self.c_prio)
        pr.addWidget(self.prio)
        pr.addStretch(1)
        cv.addLayout(pr)
        self.c_power = QCheckBox(tr("boost_opt_power"))
        self.c_gpu = QCheckBox(tr("boost_opt_gpu"))
        self.c_fso = QCheckBox(tr("boost_opt_fso"))
        self.c_bg = QCheckBox(tr("boost_opt_close_bg"))
        for c in (self.c_power, self.c_gpu, self.c_fso, self.c_bg):
            cv.addWidget(c)
        # custom starts from the current effective profile so the boxes are meaningful
        start = gs if gs.boost_mode == "custom" else None
        eff = boost.PROFILES.get(sug if (gs.boost_mode or "auto") == "auto" else gs.boost_mode, boost.PROFILES["balanced"])
        prio = start.boost_priority if start and start.boost_priority is not None else eff["priority"]
        self.c_prio.setChecked(bool(prio))
        self.prio.setCurrentIndex(1 if prio == "above_normal" else 0)
        self.c_power.setChecked(bool(start.boost_power) if start else eff["power"])
        self.c_gpu.setChecked(bool(start.boost_gpu) if start else eff["gpu"])
        self.c_fso.setChecked(bool(start.boost_fso) if start else eff["fso"])
        self.c_bg.setChecked(bool(start.boost_close_bg) if start else eff["close_bg"])
        v.addWidget(self.custom)
        self.combo.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self):
        mode = self.combo.currentData()
        shown = boost.suggest_profile(self.game.title, self.game.categories) or self.get("boost_default_profile") \
            if mode == "auto" else mode
        self.desc.setText(tr("boost_desc_" + (shown if shown in NAMES else "balanced")))
        self.custom.setVisible(mode == "custom")

    def apply_to(self, gs):
        gs.boost_mode = self.combo.currentData()
        if gs.boost_mode == "custom":
            gs.boost_priority = self.prio.currentData() if self.c_prio.isChecked() else ""
            gs.boost_power = self.c_power.isChecked()
            gs.boost_gpu = self.c_gpu.isChecked()
            gs.boost_fso = self.c_fso.isChecked()
            gs.boost_close_bg = self.c_bg.isChecked()
