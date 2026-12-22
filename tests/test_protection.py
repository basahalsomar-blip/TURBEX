"""Protection status evaluation, score, and the Protection page."""
import datetime as dt

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from core import security

NOW = dt.datetime(2026, 12, 22, 18, 0)

GOOD = {"defender": {"service": True, "av": True, "rtp": True, "tamper": True, "sig_age": 0,
                     "sig_date": "2026-12-22T12:13:14", "quick_age": 0, "quick_date": "2026-12-22T16:00:49",
                     "version": "4.18"},
        "av": [{"name": "Windows Defender", "state": 397568}],
        "firewall": [{"name": "Domain", "on": True}, {"name": "Private", "on": True}, {"name": "Public", "on": True}],
        "uac": 1, "secure_boot": 1, "wu_last": "2026-12-22T16:40:00", "reboot": False}


def _by_id(rep):
    return {c.id: c for c in rep.checks}


def test_all_good():
    rep = security.evaluate(GOOD, NOW)
    assert rep.level == "ok" and rep.score == 100
    assert all(c.state == "ok" for c in rep.checks)
    assert {"antivirus", "realtime", "signatures", "scan", "firewall", "uac", "windows_update",
            "secure_boot"} <= set(_by_id(rep))


def test_problems_lower_score_and_offer_fixes():
    d = dict(GOOD, defender=dict(GOOD["defender"], rtp=False, sig_age=10, quick_date="2026-11-01T10:00:00"),
             firewall=[{"name": "Public", "on": False}, {"name": "Private", "on": True}], uac=0, reboot=True)
    rep = security.evaluate(d, NOW)
    c = _by_id(rep)
    assert rep.level == "bad" and rep.score < 50
    assert c["realtime"].state == "bad" and c["realtime"].fix == security.WS_VIRUS
    assert c["signatures"].state == "bad" and c["signatures"].fix == "update_sig"
    assert c["scan"].state == "warn" and c["scan"].fix == "scan"
    assert c["firewall"].detail["profiles"] == "Public" and c["firewall"].fix == security.WS_FIREWALL
    assert c["uac"].fix == security.UAC_SETTINGS
    assert c["windows_update"].detail.get("reboot")


def test_third_party_antivirus():
    d = {"av": [{"name": "Windows Defender", "state": 393472}, {"name": "Bitdefender", "state": 266240}],
         "firewall": [{"name": "Public", "on": True}], "uac": 1}
    c = _by_id(security.evaluate(d, NOW))
    assert c["antivirus"].state == "ok" and c["antivirus"].detail["name"] == "Bitdefender"
    assert "realtime" not in c


def test_no_antivirus_and_secure_boot_off_is_info():
    c = _by_id(security.evaluate({"av": [], "secure_boot": 0}, NOW))
    assert c["antivirus"].state == "bad"
    assert c["secure_boot"].state == "info"


class FakeCtl(QObject):
    toast = Signal(str, str)


def test_page_builds():
    QApplication.instance() or QApplication([])
    from ui.pages.protection import ProtectionPage
    p = ProtectionPage(FakeCtl())
    p.show_report(security.evaluate(GOOD, NOW))
    assert p.ring.value == 100
    assert p.grid.count() == len(security.evaluate(GOOD, NOW).checks)
    bad = dict(GOOD, uac=0)
    p.show_report(security.evaluate(bad, NOW))
    assert p.title.property("state") == "bad"
