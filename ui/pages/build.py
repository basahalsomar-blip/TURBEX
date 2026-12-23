"""PC builder page ("تعديل"): build a compatible PC for a budget, or check that chosen parts fit together."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from app.i18n import tr
from core import pcbuild

KIND_ICONS = {"cpu": "🧠", "mobo": "▦", "ram": "▤", "gpu": "🎮", "storage": "💾", "psu": "🔌", "case": "🖥",
              "cooler": "❄"}
STATE_ICONS = {"ok": "✓", "warn": "⚠", "bad": "✕", "info": "•"}
STATE_COLORS = {"ok": "#22c55e", "warn": "#f59e0b", "bad": "#ef4444", "info": "#94a3b8"}


def check_text(c: pcbuild.Check) -> str:
    fmt = dict(c.fmt)
    if "part" in fmt:
        fmt["part"] = tr("bd_k_" + fmt["part"])
    return tr(c.key, **fmt)


def check_row(c: pcbuild.Check) -> QFrame:
    row = QFrame()
    row.setObjectName("SecCard")
    row.setProperty("state", c.state if c.state in ("warn", "bad") else "")
    h = QHBoxLayout(row)
    h.setContentsMargins(14, 10, 14, 10)
    h.setSpacing(12)
    ic = QLabel(STATE_ICONS[c.state])
    ic.setFixedSize(26, 26)
    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    col = STATE_COLORS[c.state]
    ic.setStyleSheet(f"background: {col}; color: white; border-radius: 13px; font-weight: 900;")
    h.addWidget(ic)
    t = QLabel(check_text(c))
    t.setWordWrap(True)
    h.addWidget(t, 1)
    return row


def part_row(kind: str, part: pcbuild.Part, currency: str) -> QFrame:
    row = QFrame()
    row.setObjectName("AppRow")
    h = QHBoxLayout(row)
    h.setContentsMargins(14, 10, 14, 10)
    h.setSpacing(14)
    ic = QLabel(KIND_ICONS[kind])
    ic.setFixedSize(40, 40)
    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ic.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8b5cf6, stop:1 #6366f1);"
                     "border-radius: 12px; font-size: 14pt; color: white;")
    h.addWidget(ic)
    v = QVBoxLayout()
    v.setSpacing(0)
    k = QLabel(tr("bd_k_" + kind))
    k.setObjectName("Small")
    n = QLabel(part.name)
    n.setObjectName("AppName")
    v.addWidget(k)
    v.addWidget(n)
    h.addLayout(v, 1)
    p = QLabel(pcbuild.money(part.price, currency))
    p.setStyleSheet("font-weight: 800;")
    h.addWidget(p)
    return row


def clear_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().deleteLater()


class BuildPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.result = None
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(14)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        t = QLabel(tr("bd_title"))
        t.setObjectName("H1")
        sub = QLabel(tr("bd_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(t)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        head.addWidget(QLabel(tr("bd_currency")))
        self.currency = QComboBox()
        self.currency.addItem("SAR ﷼", "SAR")
        self.currency.addItem("USD $", "USD")
        self.currency.currentIndexChanged.connect(self._currency_changed)
        head.addWidget(self.currency)
        v.addLayout(head)

        bar = QFrame()
        bar.setObjectName("CatBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 6, 6, 6)
        bl.setSpacing(6)
        self.tabs = QButtonGroup(self)
        for i, key in enumerate(("bd_tab_budget", "bd_tab_check")):
            b = QPushButton(("💰  " if i == 0 else "🧩  ") + tr(key))
            b.setObjectName("CatPill")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.tabs.addButton(b, i)
        bl.addWidget(self.tabs.button(0))
        bl.addWidget(self.tabs.button(1))
        bl.addStretch(1)
        v.addWidget(bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._budget_tab())
        self.stack.addWidget(self._check_tab())
        self.tabs.idClicked.connect(self.stack.setCurrentIndex)
        v.addWidget(self.stack)
        note = QLabel("ⓘ  " + tr("bd_prices_note"))
        note.setObjectName("Small")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        self._recheck()

    # ------------------------------------------------------------------ budget tab
    def _budget_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        card = QFrame()
        card.setObjectName("SecHero")
        h = QHBoxLayout(card)
        h.setContentsMargins(20, 18, 20, 18)
        h.setSpacing(14)
        bv = QVBoxLayout()
        bv.addWidget(QLabel(tr("bd_budget")))
        self.budget = QSpinBox()
        self.budget.setRange(0, 200000)
        self.budget.setSingleStep(250)
        self.budget.setValue(5000)
        self.budget.setMinimumWidth(160)
        self.budget.setGroupSeparatorShown(True)
        bv.addWidget(self.budget)
        h.addLayout(bv)
        uv = QVBoxLayout()
        uv.addWidget(QLabel(tr("bd_use")))
        self.use = QComboBox()
        self.use.addItem("🎮  " + tr("bd_use_gaming"), "gaming")
        self.use.addItem("🎥  " + tr("bd_use_work"), "work")
        uv.addWidget(self.use)
        h.addLayout(uv)
        h.addStretch(1)
        self.go_btn = QPushButton("✨  " + tr("bd_build_btn"))
        self.go_btn.setObjectName("Primary")
        self.go_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go_btn.setMinimumHeight(42)
        self.go_btn.clicked.connect(self.make_build)
        h.addWidget(self.go_btn, 0, Qt.AlignmentFlag.AlignBottom)
        v.addWidget(card)

        self.res_title = QLabel()
        self.res_title.setObjectName("H2")
        v.addWidget(self.res_title)
        self.res_box = QVBoxLayout()
        self.res_box.setSpacing(8)
        v.addLayout(self.res_box)
        foot = QHBoxLayout()
        self.res_total = QLabel()
        self.res_total.setObjectName("SecTitle")
        foot.addWidget(self.res_total)
        foot.addStretch(1)
        self.to_check = QPushButton("🧩  " + tr("bd_to_check"))
        self.to_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.to_check.clicked.connect(self._send_to_check)
        foot.addWidget(self.to_check)
        v.addLayout(foot)
        self.res_info = QLabel()
        self.res_info.setObjectName("Muted")
        self.res_info.setWordWrap(True)
        v.addWidget(self.res_info)
        self.res_title.hide()
        self.to_check.hide()
        return w

    def cur(self) -> str:
        return self.currency.currentData() or "SAR"

    def make_build(self):
        use = self.use.currentData()
        usd = pcbuild.to_usd(self.budget.value(), self.cur())
        self.result = pcbuild.build_for_budget(usd, use)
        self._show_result()

    def _show_result(self):
        clear_layout(self.res_box)
        cur = self.cur()
        b = self.result
        if b is None:
            self.res_title.hide()
            self.to_check.hide()
            self.res_total.setText("")
            self.res_info.setText("⚠  " + tr("bd_too_low",
                                             p=pcbuild.money(pcbuild.min_budget(self.use.currentData()), cur)))
            return
        self.res_title.setText("✨  " + tr("bd_result"))
        self.res_title.show()
        for kind in pcbuild.KINDS:
            if kind in b:
                self.res_box.addWidget(part_row(kind, b[kind], cur))
        total = pcbuild.total_price(b)
        left = pcbuild.to_usd(self.budget.value(), cur) - total
        checks = pcbuild.check(b)
        self.res_total.setText(tr("bd_total", p=pcbuild.money(total, cur)))
        self.res_total.setProperty("state", "ok" if not pcbuild.problems(checks) else "bad")
        self.res_total.style().unpolish(self.res_total)
        self.res_total.style().polish(self.res_total)
        bits = [tr("bd_left", p=pcbuild.money(max(0, left), cur)),
                tr("bd_power", w=pcbuild.estimated_power(b)),
                tr("bd_summary_ok") if not pcbuild.problems(checks) else tr("bd_summary_bad", n=pcbuild.problems(checks))]
        self.res_info.setText("   •   ".join(bits))
        self.to_check.show()

    def _send_to_check(self):
        if not self.result:
            return
        for kind, combo in self.combos.items():
            p = self.result.get(kind)
            combo.setCurrentIndex(max(0, combo.findData(p.id if p else "")))
        self.tabs.button(1).setChecked(True)
        self.stack.setCurrentIndex(1)

    # ------------------------------------------------------------------ check tab
    def _check_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        card = QFrame()
        card.setObjectName("Card")
        g = QGridLayout(card)
        g.setContentsMargins(18, 16, 18, 16)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        self.combos = {}
        for r, kind in enumerate(pcbuild.KINDS):
            lab = QLabel(f"{KIND_ICONS[kind]}  {tr('bd_k_' + kind)}")
            lab.setStyleSheet("font-weight: 700;")
            combo = QComboBox()
            combo.addItem(tr("bd_none_opt") if kind in ("gpu", "cooler") else tr("bd_choose"), "")
            for p in pcbuild.parts(kind):
                combo.addItem(p.name, p.id)
            combo.currentIndexChanged.connect(self._recheck)
            self.combos[kind] = combo
            price = QLabel()
            price.setMinimumWidth(90)
            price.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            combo.setProperty("price_label", price)
            g.addWidget(lab, r, 0)
            g.addWidget(combo, r, 1)
            g.addWidget(price, r, 2)
        g.setColumnStretch(1, 1)
        v.addWidget(card)
        foot = QHBoxLayout()
        self.chk_title = QLabel()
        self.chk_title.setObjectName("SecTitle")
        foot.addWidget(self.chk_title)
        foot.addStretch(1)
        clear = QPushButton("↺  " + tr("bd_clear"))
        clear.clicked.connect(lambda: [c.setCurrentIndex(0) for c in self.combos.values()])
        foot.addWidget(clear)
        v.addLayout(foot)
        self.chk_info = QLabel()
        self.chk_info.setObjectName("Muted")
        v.addWidget(self.chk_info)
        self.chk_box = QVBoxLayout()
        self.chk_box.setSpacing(8)
        v.addLayout(self.chk_box)
        return w

    def chosen(self) -> dict:
        return {k: pcbuild.BY_ID.get(c.currentData() or "") for k, c in self.combos.items()}

    def _recheck(self, *_):
        cur = self.cur()
        b = {k: p for k, p in self.chosen().items() if p}
        for kind, combo in self.combos.items():
            p = b.get(kind)
            combo.property("price_label").setText(pcbuild.money(p.price, cur) if p else "")
        clear_layout(self.chk_box)
        if not b:
            self.chk_title.setText("")
            self.chk_info.setText(tr("bd_empty_check"))
            return
        checks = pcbuild.check(b)
        n = pcbuild.problems(checks)
        missing = any(c.key == "bd_c_missing" for c in checks)
        state = "bad" if n else ("warn" if missing or any(c.state == "warn" for c in checks) else "ok")
        self.chk_title.setText(tr("bd_summary_bad", n=n) if n else
                               (tr("bd_summary_partial") if missing else tr("bd_summary_ok")))
        self.chk_title.setProperty("state", state)
        self.chk_title.style().unpolish(self.chk_title)
        self.chk_title.style().polish(self.chk_title)
        self.chk_info.setText(tr("bd_total", p=pcbuild.money(pcbuild.total_price(b), cur)) + "   •   " +
                              tr("bd_power", w=pcbuild.estimated_power(b)))
        order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
        for c in sorted(checks, key=lambda c: order[c.state]):
            self.chk_box.addWidget(check_row(c))

    def _currency_changed(self, *_):
        self._recheck()
        if self.result is not None:
            self._show_result()
