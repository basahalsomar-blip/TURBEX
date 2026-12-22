"""Render branding from assets/logo.svg:
   assets/turbex.ico, assets/turbex.png         app / installer icon
   assets/wizard.bmp (164x314 @ 2x)             installer side image
   assets/wizard_small.bmp (55x58 @ 2x)         installer header image
"""
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parent.parent
assets = root / "assets"
app = QGuiApplication(sys.argv)
svg = QSvgRenderer(str(assets / "logo.svg"))


def logo(size):
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    svg.render(p)
    p.end()
    return img


big = logo(256)
big.save(str(assets / "turbex.ico"), "ICO")
big.save(str(assets / "turbex.png"), "PNG")

# side image
w, h = 328, 628
img = QImage(w, h, QImage.Format.Format_RGB32)
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
g = QLinearGradient(0, 0, w, h)
g.setColorAt(0, QColor("#1a1438"))
g.setColorAt(0.55, QColor("#0d0e12"))
g.setColorAt(1, QColor("#07080b"))
p.fillRect(0, 0, w, h, g)
p.setPen(Qt.PenStyle.NoPen)
for i, a in enumerate((70, 45, 25)):
    c = QColor("#7c5cff")
    c.setAlpha(a)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(-40, 420 + i * 34, 220 - i * 50, 16), 8, 8)
svg.render(p, QRectF((w - 170) / 2, 150, 170, 170))
f = QFont("Segoe UI", 30, QFont.Weight.Black)
f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 6)
p.setFont(f)
p.setPen(QColor("#ffffff"))
p.drawText(QRectF(0, 340, w, 60), Qt.AlignmentFlag.AlignCenter, "TURBEX")
f2 = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
p.setFont(f2)
p.setPen(QColor("#9aa0b4"))
p.drawText(QRectF(0, 395, w, 30), Qt.AlignmentFlag.AlignCenter, "ONE LIBRARY. EVERY GAME.")
p.end()
img.save(str(assets / "wizard.bmp"), "BMP")

small = QImage(110, 116, QImage.Format.Format_RGB32)
small.fill(QColor("#ffffff"))
p = QPainter(small)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
svg.render(p, QRectF(5, 8, 100, 100))
p.end()
small.save(str(assets / "wizard_small.bmp"), "BMP")
print("branding written to", assets)
