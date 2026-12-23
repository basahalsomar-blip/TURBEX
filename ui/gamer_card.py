"""Shareable gamer card: a 1200x675 picture of your player profile (level, hours, top 3 games with covers,
achievements) in one of four styles, with a preview dialog to copy it or save it as PNG."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

from app.i18n import language, tr
from gamestats.stats import fmt_duration

W, H = 1200, 675

# name -> (gradient start, middle, end, accent, glow)
STYLES = {
    "violet": ("#1b1035", "#3b1d7a", "#7c5cff", "#b9a6ff", "#7c5cff"),
    "sunset": ("#2a0f1f", "#a3264f", "#ff8a3d", "#ffd27a", "#ff5c8a"),
    "neon": ("#04121a", "#063a4a", "#00d1b2", "#7dfce6", "#00e5ff"),
    "gold": ("#141008", "#3d2c0a", "#c9971c", "#ffe08a", "#f5c542"),
}
STYLE_ICONS = {"violet": "💜", "sunset": "🌅", "neon": "⚡", "gold": "👑"}
AVATAR_COLORS = ("#7c5cff", "#ff5c8a", "#22c55e", "#f59e0b", "#06b6d4", "#e5484d", "#a855f7", "#14b8a6")


def _font(px: int, bold: bool = True, family: str = "") -> QFont:
    f = QFont(family) if family else QFont()
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def _round_rect(p: QPainter, r: QRectF, radius: float, fill, pen=None):
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.fillPath(path, fill)
    if pen is not None:
        p.setPen(pen)
        p.drawPath(path)


def _cover(path: str, w: int, h: int):
    if not path:
        return None
    img = QImage(path)
    if img.isNull():
        return None
    return img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


def render_card(data: dict, style: str = "violet") -> QImage:
    """Paint the card. `data` comes from gamestats.fun.card_data."""
    c1, c2, c3, accent, glow = STYLES.get(style, STYLES["violet"])
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    lang = language()

    # ---- background: diagonal gradient, soft glows, light streaks
    card = QRectF(0, 0, W, H)
    grad = QLinearGradient(0, 0, W, H)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(0.55, QColor(c2))
    grad.setColorAt(1.0, QColor(c3))
    _round_rect(p, card, 36, QBrush(grad))
    clip = QPainterPath()
    clip.addRoundedRect(card, 36, 36)
    p.setClipPath(clip)
    for cx, cy, rad, alpha in ((W * 0.86, H * 0.12, 360, 90), (W * 0.08, H * 0.95, 300, 70), (W * 0.5, H * 0.5, 520, 25)):
        rg = QRadialGradient(QPointF(cx, cy), rad)
        g = QColor(glow)
        g.setAlpha(alpha)
        rg.setColorAt(0, g)
        g2 = QColor(glow)
        g2.setAlpha(0)
        rg.setColorAt(1, g2)
        p.fillRect(card, QBrush(rg))
    p.save()
    p.translate(W * 0.62, -80)
    p.rotate(28)
    for i, (w, a) in enumerate(((70, 22), (24, 30), (140, 12))):
        col = QColor("#ffffff")
        col.setAlpha(a)
        p.fillRect(QRectF(i * 120, 0, w, H * 1.6), col)
    p.restore()
    # subtle dot grid
    dot = QColor("#ffffff")
    dot.setAlpha(18)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(dot)
    for gx in range(0, W, 28):
        for gy in range(0, 150, 28):
            p.drawEllipse(QPointF(W - 300 + gx * 0.35 + 150, H - 150 + gy), 1.6, 1.6)

    white = QColor("#ffffff")
    soft = QColor(255, 255, 255, 190)
    faint = QColor(255, 255, 255, 120)

    # ---- header: avatar, name, level, XP
    name = data.get("name") or tr("player_default")
    ax, ay, ad = 56, 52, 132
    ring = QColor(accent)
    p.setPen(QPen(ring, 6))
    p.setBrush(QColor(AVATAR_COLORS[sum(map(ord, name)) % len(AVATAR_COLORS)]))
    p.drawEllipse(QRectF(ax, ay, ad, ad))
    p.setPen(white)
    p.setFont(_font(64))
    p.drawText(QRectF(ax, ay, ad, ad), Qt.AlignmentFlag.AlignCenter, name[:1].upper())

    tx = ax + ad + 32
    p.setFont(_font(54))
    p.setPen(white)
    p.drawText(QRectF(tx, ay + 2, 600, 70), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
               p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 600))
    # level pill
    lvl_txt = tr("player_level", n=data.get("level", 1))
    p.setFont(_font(22))
    lw = p.fontMetrics().horizontalAdvance(lvl_txt) + 36
    pill = QRectF(tx, ay + 80, lw, 40)
    acc_fill = QColor(accent)
    acc_fill.setAlpha(235)
    _round_rect(p, pill, 20, acc_fill)
    p.setPen(QColor(c1))
    p.drawText(pill, Qt.AlignmentFlag.AlignCenter, lvl_txt)
    # xp bar
    bar = QRectF(tx + lw + 18, ay + 94, 300, 12)
    _round_rect(p, bar, 6, QColor(255, 255, 255, 50))
    prog = max(0.0, min(1.0, float(data.get("progress", 0))))
    if prog > 0:
        _round_rect(p, QRectF(bar.x(), bar.y(), max(12, bar.width() * prog), bar.height()), 6, QColor(accent))
    p.setFont(_font(16, False))
    p.setPen(faint)
    p.drawText(QRectF(bar.x(), bar.y() + 16, 300, 22), Qt.AlignmentFlag.AlignLeft,
               tr("card_xp", p=int(prog * 100), n=data.get("level", 1) + 1))

    # ---- brand top-right
    p.setFont(_font(34))
    p.setPen(white)
    p.drawText(QRectF(W - 360, 48, 304, 44), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "TURBEX")
    p.setFont(_font(16, False))
    p.setPen(soft)
    p.drawText(QRectF(W - 460, 92, 404, 26), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
               tr("card_tag", y=data.get("year", "")))

    # ---- stat boxes
    stats = (("⏱", fmt_duration(data.get("total", 0), lang) if data.get("total") else "0", tr("card_total")),
             ("🎮", str(data.get("games", 0)), tr("card_games")),
             ("🔥", str(data.get("best_streak", 0)), tr("card_streak")),
             ("🏆", f"{data.get('badges', 0)}/{data.get('badges_of', 0)}", tr("card_badges")))
    bx, by, bw, bh, gap = 56, 236, 262, 118, 18
    for i, (ic, big, small) in enumerate(stats):
        r = QRectF(bx + i * (bw + gap), by, bw, bh)
        _round_rect(p, r, 22, QColor(0, 0, 0, 70), QPen(QColor(255, 255, 255, 40), 1.5))
        p.setFont(_font(30, False))
        p.setPen(white)
        p.drawText(QRectF(r.x() + 20, r.y() + 16, 50, 44), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ic)
        p.setFont(_font(32))
        p.drawText(QRectF(r.x() + 72, r.y() + 14, bw - 86, 48), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(big, Qt.TextElideMode.ElideRight, int(bw - 86)))
        p.setFont(_font(17, False))
        p.setPen(soft)
        p.drawText(QRectF(r.x() + 20, r.y() + 70, bw - 40, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   small)

    # ---- top 3 games with covers
    p.setFont(_font(22))
    p.setPen(white)
    p.drawText(QRectF(56, 380, 600, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "🏆  " + tr("card_top"))
    top = data.get("top") or []
    cw_, ch_, cx0, cy0 = 112, 150, 56, 424
    if not top:
        p.setFont(_font(18, False))
        p.setPen(soft)
        p.drawText(QRectF(cx0, cy0, 700, 40), Qt.AlignmentFlag.AlignLeft, tr("card_no_top"))
    medals = ("🥇", "🥈", "🥉")
    for i, t in enumerate(top[:3]):
        x = cx0 + i * 372
        r = QRectF(x, cy0, cw_, ch_)
        cov = _cover(t.get("cover", ""), cw_, ch_)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        if cov is not None:
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            p.drawImage(QPointF(x - (cov.width() - cw_) / 2, cy0 - (cov.height() - ch_) / 2), cov)
            p.restore()
        else:
            p.fillPath(path, QColor(255, 255, 255, 40))
            p.setFont(_font(46, False))
            p.setPen(white)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "🎮")
        p.setPen(QPen(QColor(accent), 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setFont(_font(30, False))
        p.drawText(QRectF(x + cw_ - 26, cy0 - 18, 44, 44), Qt.AlignmentFlag.AlignCenter, medals[i])
        p.setFont(_font(22))
        p.setPen(white)
        title = p.fontMetrics().elidedText(t.get("title", ""), Qt.TextElideMode.ElideRight, 220)
        p.drawText(QRectF(x + cw_ + 18, cy0 + 30, 230, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        p.setFont(_font(18, False))
        p.setPen(soft)
        p.drawText(QRectF(x + cw_ + 18, cy0 + 66, 230, 28), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fmt_duration(t.get("seconds", 0), lang))

    # ---- footer: badges and streak
    icons = " ".join(data.get("badge_icons") or [])
    p.setFont(_font(24, False))
    p.setPen(white)
    p.drawText(QRectF(56, H - 76, 700, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, icons)
    p.setFont(_font(18, False))
    p.setPen(faint)
    foot = tr("card_footer", n=data.get("library", 0))
    if data.get("streak"):
        foot = f"🔥 {tr('card_now_streak', n=data['streak'])}   ·   " + foot
    p.drawText(QRectF(W - 760, H - 76, 704, 40), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, foot)
    p.setClipping(False)
    # outer border
    p.setPen(QPen(QColor(255, 255, 255, 60), 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(card.adjusted(1, 1, -1, -1), 36, 36)
    p.end()
    return img


class GamerCardDialog(QDialog):
    """Preview with style picker, Copy image and Save as PNG."""

    def __init__(self, ctl, data: dict, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.data = data
        self.setWindowTitle(tr("card_title"))
        self.setModal(True)
        self.resize(980, 680)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(12)
        head = QLabel("🪪  " + tr("card_title"))
        head.setObjectName("H1")
        v.addWidget(head)
        sub = QLabel(tr("card_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(600, 340)
        v.addWidget(self.preview, 1)
        row = QHBoxLayout()
        self.styles = QButtonGroup(self)
        saved = ""
        try:
            saved = ctl.settings.get("card_style") or ""
        except Exception:
            pass
        self.style = saved if saved in STYLES else "violet"
        for key in STYLES:
            b = QPushButton(f"{STYLE_ICONS[key]}  {tr('card_style_' + key)}")
            b.setCheckable(True)
            b.setChecked(key == self.style)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_style(k))
            self.styles.addButton(b)
            row.addWidget(b)
        row.addStretch(1)
        copy = QPushButton("⧉  " + tr("card_copy"))
        copy.setObjectName("Primary")
        copy.clicked.connect(self.copy)
        save = QPushButton("💾  " + tr("card_save"))
        save.clicked.connect(self.save)
        for b in (copy, save):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        v.addLayout(row)
        self.image = QImage()
        self.set_style(self.style)

    def set_style(self, key: str):
        self.style = key
        try:
            self.ctl.settings.set("card_style", key)
        except Exception:
            pass
        self.image = render_card(self.data, key)
        self._show()

    def _show(self):
        pm = QPixmap.fromImage(self.image)
        w = max(300, self.preview.width() - 8)
        h = max(170, self.preview.height() - 8)
        self.preview.setPixmap(pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.image.isNull():
            self._show()

    def copy(self):
        QGuiApplication.clipboard().setImage(self.image)
        self._toast(tr("card_copied"), "success")

    def save(self):
        import os
        default = os.path.join(os.path.expanduser("~"), "Pictures", f"TURBEX-{self.data.get('name') or 'card'}.png")
        path, _ = QFileDialog.getSaveFileName(self, tr("card_save"), default, "PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if self.image.save(path, "PNG"):
            self._toast(tr("card_saved"), "success")
        else:
            self._toast(tr("card_save_failed"), "error")

    def _toast(self, msg, kind):
        sig = getattr(self.ctl, "toast", None)
        if sig is not None:
            sig.emit(msg, kind)


def open_card(ctl, parent=None):
    """Collect your data and show the card dialog."""
    from gamestats import fun
    try:
        sess = ctl.db.sessions()
    except Exception:
        sess = []
    name = ""
    try:
        name = ctl.settings.get("chat_name") or ""
    except Exception:
        pass
    data = fun.card_data(list(getattr(ctl, "games", []) or []), sess, name)
    dlg = GamerCardDialog(ctl, data, parent)
    dlg.exec()
    return dlg

