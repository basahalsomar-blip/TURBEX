"""App-wide moderation: reading the server's answers, lock screen, People page (server rules live in Supabase)."""
from app.i18n import S
from core import moderation as mod

NOW = 1_000_000.0


def test_parse_checkin_and_lock():
    assert mod.parse_checkin({"error": "bad_key"}) is None
    assert mod.parse_checkin({"state": "weird", "until": 0}) is None
    assert mod.parse_checkin("nope") is None
    st = mod.parse_checkin({"state": "banned", "until": -1, "role": "member"})
    assert mod.lock_state(st, NOW) == ("banned", mod.FOREVER)
    st = mod.parse_checkin({"state": "timeout", "until": NOW + 60, "role": "hacker"})
    assert st["role"] == mod.MEMBER
    assert mod.lock_state(st, NOW) == ("timeout", NOW + 60)
    assert mod.lock_state(st, NOW + 61) == ("ok", 0)                    # runs out by itself
    owner = mod.parse_checkin({"state": "banned", "until": -1, "role": "owner"})
    assert mod.lock_state(owner, NOW) == ("ok", 0)                     # the owner is never locked
    assert mod.lock_state(None, NOW) == ("ok", 0)


def test_allowed_actions():
    assert all(mod.allowed(mod.OWNER, a) for a in mod.OWNER_ACTIONS)
    assert mod.allowed(mod.HONOR, "timeout") and not mod.allowed(mod.HONOR, "ban")
    assert not any(mod.allowed(mod.MEMBER, a) for a in mod.OWNER_ACTIONS)


def test_clean_rows_and_ago():
    rows = mod.clean_rows([
        {"id": "aaaaaaaa1", "name": "Old", "version": "1.11.0", "seen": NOW - 9000, "role": "member", "state": "ok", "until": 0},
        {"id": "bbbbbbbb1", "name": "", "version": "1.14.0", "seen": NOW, "role": "honor", "state": "ok", "until": 0},
        {"id": "cccccccc1", "name": "Bad", "version": "1.14.0", "seen": NOW, "role": "member", "state": "banned", "until": -1},
        {"id": "dddddddd1", "name": "Boss", "version": "1.14.0", "seen": NOW, "role": "owner", "state": "ok", "until": 0},
        {"id": 5}, "junk", {"id": "eeeeeeee1", "seen": "x"}])
    assert [r["id"] for r in rows] == ["dddddddd1", "cccccccc1", "bbbbbbbb1", "aaaaaaaa1"]
    assert rows[2]["name"] == "TURBEX-bbbbbb"
    assert mod.clean_rows(None) == []
    assert mod.ago(NOW - 30, NOW) == ("now", 0)
    assert mod.ago(NOW - 600, NOW) == ("min", 10)
    assert mod.ago(NOW - 7200, NOW) == ("hour", 2)
    assert mod.ago(NOW - 3 * 86400, NOW) == ("day", 3)


def test_people_page_and_lock_screen():
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from ui.moderation_net import ModerationManager, device_key
    from ui.pages.people import LockOverlay, PeoplePage

    class Settings(dict):
        def set(self, k, v):
            self[k] = v

    class Ctl:
        settings = Settings()
    ctl = Ctl()
    key = device_key(ctl.settings)
    assert len(key) == 48 and device_key(ctl.settings) == key           # made once, then kept
    mgr = ModerationManager(ctl, "me00000001")
    assert not mgr.can_see() and mgr.name() == "TURBEX-me0000"
    mgr.refresh = lambda: None                                          # no network in tests
    mgr._on_checkin({"state": "ok", "until": 0, "role": "honor"})
    assert mgr.can_see()
    mgr._on_list({"people": [{"id": "pppppppp1", "name": "Pat", "version": "1.9.0", "seen": 0, "role": "member",
                              "state": "ok", "until": 0}]})
    page = PeoplePage(ctl, mgr)
    page.render()
    assert page.list.count() == 1 and "⚠" in page.list.item(0).text()  # old version marked
    errors = []
    mgr.failed.connect(errors.append)
    mgr.act("ban", "pppppppp1")                                         # honor can't ban: refused before the network
    assert errors == ["pp_err_not_allowed"]
    mgr._on_checkin({"state": "timeout", "until": 9e12, "role": "member"})
    assert mgr.state[0] == "timeout" and not mgr.can_see()
    host = QWidget()
    lock = LockOverlay(host)
    lock.set_state("banned", mod.FOREVER)
    assert lock.isVisibleTo(host)
    lock.set_state("ok", 0)
    assert not lock.isVisibleTo(host)
    for w in (page, host):
        w.deleteLater()
    mgr.deleteLater()


def test_moderation_texts_exist():
    for key in ("nav_people", "pp_lock_banned", "pp_lock_timeout_d", "pp_count", "pp_hint", "pp_seen_day") + \
            tuple("pp_done_" + a for a in mod.OWNER_ACTIONS):
        assert key in S, key
