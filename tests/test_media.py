"""Screenshots finder and the Epic free games parser."""
import datetime as dt
import os

from app.i18n import S
from core import media


def offer(start, end, pct=0):
    return {"startDate": start, "endDate": end, "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": pct}}


SAMPLE = {"data": {"Catalog": {"searchStore": {"elements": [
    {"title": "Mystery Game", "productSlug": "[]", "catalogNs": {"mappings": []},
     "keyImages": [{"type": "OfferImageWide", "url": "https://cdn/m.jpg"}],
     "promotions": {"promotionalOffers": [],
                    "upcomingPromotionalOffers": [{"promotionalOffers": [offer("2026-12-24T16:00:00.000Z", "2026-12-25T16:00:00.000Z")]}]}},
    {"title": "Fortune Seller", "productSlug": "fortune-seller-218103",
     "keyImages": [{"type": "Thumbnail", "url": "https://cdn/t.jpg"}, {"type": "OfferImageWide", "url": "https://cdn/w.jpg"}],
     "promotions": {"promotionalOffers": [{"promotionalOffers": [offer("2026-12-23T16:00:00.000Z", "2026-12-24T16:00:00.000Z")]}],
                    "upcomingPromotionalOffers": []}},
    {"title": "Half price", "productSlug": "half",
     "promotions": {"promotionalOffers": [{"promotionalOffers": [offer("2026-12-23T16:00:00.000Z", "2026-12-24T16:00:00.000Z", 50)]}]}},
    {"title": "No promo", "productSlug": "x", "promotions": None},
    {"title": "Mapped", "productSlug": None, "offerMappings": [{"pageSlug": "mapped-game"}],
     "promotions": {"promotionalOffers": [], "upcomingPromotionalOffers": [{"promotionalOffers": [offer("2026-12-31T16:00:00.000Z", "2027-01-07T16:00:00.000Z")]}]}},
]}}}}


def test_parse_free_games():
    now = dt.datetime(2026, 12, 23, 20, 0, tzinfo=dt.timezone.utc)
    games = media.parse_free_games(SAMPLE, now)
    assert [g["title"] for g in games] == ["Fortune Seller", "Mystery Game", "Mapped"]
    fs = games[0]
    assert fs["state"] == "now" and fs["url"] == "https://store.epicgames.com/p/fortune-seller-218103"
    assert fs["image"] == "https://cdn/w.jpg" and fs["end"].day == 24
    assert games[1]["state"] == "soon" and games[1]["url"] == "https://store.epicgames.com/free-games"
    assert games[2]["url"] == "https://store.epicgames.com/p/mapped-game"
    later = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)                 # the offer is over: not "now"
    assert "Fortune Seller" not in [g["title"] for g in media.parse_free_games(SAMPLE, later)]
    assert media.parse_free_games({}) == [] and media.parse_free_games({"data": None}) == []


def test_screenshots(tmp_path):
    steam = tmp_path / "Steam"
    sd = steam / "userdata" / "123" / "760" / "remote" / "570" / "screenshots"
    sd.mkdir(parents=True)
    home = tmp_path / "home"
    cap = home / "Videos" / "Captures"
    cap.mkdir(parents=True)
    (sd / "a.jpg").write_bytes(b"x")
    (cap / "b.png").write_bytes(b"x")
    (cap / "clip.mp4").write_bytes(b"x")                                      # videos are skipped
    os.utime(sd / "a.jpg", (1000, 1000))
    os.utime(cap / "b.png", (2000, 2000))
    dirs = media.shot_dirs(home, steam)
    assert [s for s, _ in dirs] == ["steam", "xbox"]
    shots = media.list_shots(dirs)
    assert [os.path.basename(s["path"]) for s in shots] == ["b.png", "a.jpg"]
    assert media.list_shots(dirs, limit=1)[0]["source"] == "xbox"
    assert media.shot_dirs(tmp_path / "nobody", tmp_path / "nosteam") == []


def test_pages_build_offline():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.pages.extras import FreeGamesPage, ScreenshotsPage

    class Ctl(QObject):
        toast = Signal(str, str)

    ctl = Ctl()
    ss = ScreenshotsPage(ctl)
    ss._listed([{"path": "C:/x/a.png", "source": "steam", "mtime": 1000},
                {"path": "C:/x/b.png", "source": "xbox", "mtime": 900}])
    assert ss.grid.count() == 2
    ss.filter.setCurrentIndex(1)                                               # Steam only
    assert ss.grid.count() == 1
    fg = FreeGamesPage(ctl)
    fg.show_games([dict(g, image="") for g in media.parse_free_games(
        SAMPLE, dt.datetime(2026, 12, 23, 20, 0, tzinfo=dt.timezone.utc))])
    assert fg.grid.count() == 3
    for k in ("nav_shots", "nav_free", "ss_count", "fg_until", "fg_get", "ss_src_xbox"):
        assert k in S
