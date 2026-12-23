"""Gamer card: data and drawing in every style."""
import datetime as dt
import time
from types import SimpleNamespace

from app.i18n import S
from gamestats import fun

TODAY = dt.date(2026, 12, 23)


def sess(day, dur=3600, gid=1):
    ts = int(time.mktime(dt.datetime.combine(day, dt.time(20)).timetuple()))
    return {"started_at": ts, "duration_s": dur, "game_id": gid}


def games():
    return [SimpleNamespace(id=i, title=t, installed=True, hidden=False, favorite=False, last_played=None,
                            tracked_seconds=s, platforms=["steam"], cover_path=c, categories=[])
            for i, t, s, c in ((1, "Elden Ring", 9000, ""), (2, "Hades", 3600, "missing.png"),
                               (3, "Celeste", 600, None), (4, "Unplayed", 0, ""))]


def test_card_data():
    s = [sess(TODAY, 7200, 1), sess(TODAY - dt.timedelta(days=1), 1800, 1), sess(TODAY, 3600, 2),
         sess(TODAY - dt.timedelta(days=2), 600, 3), sess(TODAY, 0, 4)]
    d = fun.card_data(games(), s, "  Owner  ", TODAY)
    assert d["name"] == "Owner" and d["total"] == 13200 and d["games"] == 3 and d["library"] == 4
    assert [t["title"] for t in d["top"]] == ["Elden Ring", "Hades", "Celeste"]
    assert d["top"][0]["seconds"] == 9000 and d["top"][2]["cover"] == ""
    assert d["streak"] == 3 and d["best_streak"] == 3 and d["year"] == 2026 and d["year_total"] == 13200
    assert d["level"] == fun.player_level(13200)[0] and 0 <= d["progress"] <= 1
    assert d["badges_of"] >= d["badges"] >= 0 and len(d["badge_icons"]) == min(8, d["badges"])
    empty = fun.card_data([], [], "", TODAY)
    assert empty["total"] == 0 and empty["top"] == [] and empty["level"] == 1


def test_render_every_style(tmp_path):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ui.gamer_card import H, STYLES, W, render_card
    cover = tmp_path / "c.png"
    img = QImage(60, 90, QImage.Format.Format_RGB32)
    img.fill(QColor("#22c55e"))
    img.save(str(cover))
    gs = games()
    gs[0].cover_path = str(cover)
    d = fun.card_data(gs, [sess(TODAY, 9000, 1), sess(TODAY, 3600, 2)], "A very long player name here!", TODAY)
    for key in STYLES:
        out = render_card(d, key)
        assert out.width() == W and out.height() == H and not out.isNull()
        assert out.pixelColor(W // 2, H // 2).alpha() == 255          # painted, not transparent
        assert "card_style_" + key in S
    render_card(fun.card_data([], [], "", TODAY), "unknown")            # empty data + unknown style: no crash
    assert render_card(d, "violet").save(str(tmp_path / "card.png"))


def test_dialog(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.gamer_card import GamerCardDialog

    class Ctl(QObject):
        toast = Signal(str, str)

    class Settings(dict):
        def set(self, k, v):
            self[k] = v

    ctl = Ctl()
    ctl.settings = Settings(card_style="gold")
    got = []
    ctl.toast.connect(lambda m, k: got.append(k))
    dlg = GamerCardDialog(ctl, fun.card_data(games(), [], "Me", TODAY))
    assert dlg.style == "gold"
    dlg.set_style("neon")
    assert ctl.settings["card_style"] == "neon" and not dlg.image.isNull()
    dlg.copy()
    assert got == ["success"]
    for k in ("card_open", "card_title", "card_copy", "card_save", "card_copied", "card_top", "card_xp"):
        assert k in S
    dlg.deleteLater()
