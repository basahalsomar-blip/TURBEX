"""Gamers catalog detection and the Gamers page."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app.i18n import S
from core import gamer_apps, programs

STARTS = [{"name": "Crosshair V2", "app_id": "47492CenterpointGaming.CrosshairV2_rz8d8f65gztyc!App"},
          {"name": "Discord", "app_id": "com.squirrel.Discord.Discord"},
          {"name": "Steam Support Center", "app_id": "http://support.steampowered.com/"},
          {"name": "NVIDIA Control Panel", "app_id": "NVIDIACorp.NVIDIAControlPanel_x!App"}]
PROGS = [programs.Program("k", "Discord", "1.0.9", "Discord Inc.", installed="2026-12-13", uninstall="x.exe")]


def _by(states):
    return {s.app.id: s for s in states}


def test_catalog_is_valid_and_translated():
    ids = [a.id for a in gamer_apps.APPS]
    assert len(ids) == len(set(ids))
    for a in gamer_apps.APPS:
        assert a.category in gamer_apps.CATEGORIES
        assert a.winget or a.store
        assert "gm_cat_" + a.category in S
    for c in gamer_apps.CATEGORIES:
        assert "gm_cat_" + c in S


def test_detect_store_and_win32_apps():
    s = _by(gamer_apps.detect(STARTS, PROGS))
    assert s["crosshair"].installed and s["crosshair"].app_id.endswith("!App")
    assert s["discord"].installed and s["discord"].date == "2026-12-13" and s["discord"].program
    # "Steam Support Center" must not count as Steam, "NVIDIA Control Panel" not as NVIDIA App
    assert not s["steam"].installed
    assert not s["nvidia"].installed


def test_store_uri():
    app = next(a for a in gamer_apps.APPS if a.id == "crosshair")
    assert gamer_apps.store_uri(app) == "ms-windows-store://search/?query=Crosshair%20V2"


class FakeCtl(QObject):
    toast = Signal(str, str)


def test_page_rows_and_filters():
    QApplication.instance() or QApplication([])
    from ui.pages.gamers import GamersPage, _fmt_date
    assert _fmt_date("2026-12-13") == "12/13/2026"
    p = GamersPage(FakeCtl())
    p.set_states(gamer_apps.detect(STARTS, PROGS))
    assert p.list.count() == len(gamer_apps.APPS)
    p._set_cat("installed")
    assert p.list.count() == 2
    p._set_cat("all")
    p.search.setText("cross")
    assert p.list.count() == 1
    row = p.list.itemAt(0).widget()
    assert row.btn.text() == S["gm_open"][0] or row.btn.text() == S["gm_open"][1]
