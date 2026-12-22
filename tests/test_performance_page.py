"""The Performance page builds, filters by category and risk, and applies through its engine."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app.i18n import set_language
from core import tweaks
from core.tweaks import Engine, FakeStore
from themes.theme import make_palette, stylesheet


class FakeCtl(QObject):
    toast = Signal(str, str)


def _page(tmp_path, monkeypatch, lang="en"):
    monkeypatch.setenv("TURBEX_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(stylesheet(make_palette("dark", "#7c5cff")))
    set_language(lang)
    from ui.pages.performance import PerformancePage
    p = PerformancePage(FakeCtl())
    p.engine = Engine(FakeStore(), tmp_path / "bk.json")
    p.refresh()
    return p


def test_page_builds_in_both_languages(tmp_path, monkeypatch):
    for lang in ("en", "ar"):
        p = _page(tmp_path, monkeypatch, lang)
        assert len(p.cards) == len(tweaks.CATALOG)
    set_language("en")


def test_category_and_risk_filters(tmp_path, monkeypatch):
    p = _page(tmp_path, monkeypatch)
    p._set_cat("network")
    shown = [c for c in p.cards if p._visible(c)]
    assert shown and all(c.t.category == "network" for c in shown)
    p._set_cat("all")
    p._set_risk("medium")
    shown = [c for c in p.cards if p._visible(c)]
    assert shown and all(c.t.risk == "medium" for c in shown)


def test_toggle_low_risk_card(tmp_path, monkeypatch):
    p = _page(tmp_path, monkeypatch)
    card = next(c for c in p.cards if c.t.id == "show_ext")
    p.toggle(card)
    assert card.applied
    p.toggle(card)
    assert not card.applied
