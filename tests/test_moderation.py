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


def test_reasons_news_and_filters():
    st = mod.parse_checkin({"state": "timeout", "until": NOW + 60, "role": "member", "reason": "spam" * 100,
                            "news": {"id": "7", "text": "Hi"}})
    assert len(st["reason"]) == 200 and st["news"] == {"id": 7, "text": "Hi"}
    assert mod.parse_checkin({"state": "ok", "until": 0, "news": "junk"})["news"] == {"id": 0, "text": ""}
    rows = mod.clean_rows([
        {"id": "aaaaaaaa1", "name": "A", "version": "1.14.0", "seen": NOW - 60, "state": "ok", "until": 0},
        {"id": "bbbbbbbb1", "name": "B", "version": "1.15.0", "seen": NOW - 9000, "state": "banned", "until": -1,
         "reason": "cheating"},
        {"id": "cccccccc1", "name": "C", "version": "", "seen": NOW - 30, "state": "ok", "until": 0}])
    ids = lambda k: sorted(r["id"] for r in mod.filter_rows(rows, k, "1.15.0", NOW))
    assert ids("all") == ["aaaaaaaa1", "bbbbbbbb1", "cccccccc1"]
    assert ids("online") == ["aaaaaaaa1", "cccccccc1"]
    assert ids("blocked") == ["bbbbbbbb1"]
    assert ids("old") == ["aaaaaaaa1", "cccccccc1"]
    assert [r for r in rows if r["id"] == "bbbbbbbb1"][0]["reason"] == "cheating"


def test_manager_news_and_reason():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ui.moderation_net import ModerationManager

    class Settings(dict):
        def set(self, k, v):
            self[k] = v

    class Ctl:
        settings = Settings()
    mgr = ModerationManager(Ctl(), "me00000002")
    seen = []
    mgr.news.connect(lambda i, t: seen.append((i, t)))
    mgr._on_checkin({"state": "banned", "until": -1, "role": "member", "reason": "spam", "news": {"id": 3, "text": "Hey"}})
    assert seen == [(3, "Hey")] and mgr.reason == "spam" and mgr.state[0] == "banned"
    mgr.dismiss_news(3)
    mgr._on_checkin({"state": "ok", "until": 0, "role": "member", "news": {"id": 3, "text": "Hey"}})
    assert seen == [(3, "Hey")]                                         # dismissed: not shown again
    errors = []
    mgr.failed.connect(errors.append)
    mgr.announce("hi")                                                   # members can't announce
    assert errors == ["pp_err_not_allowed"]
    mgr.deleteLater()


def test_required_version_inbox_and_stats():
    st = mod.parse_checkin({"state": "ok", "until": 0, "role": "member", "min_version": "1.16.0",
                            "inbox": [{"id": 1, "kind": "warn", "text": "Stop", "from": "Boss", "from_role": "owner"},
                                      {"id": 2, "kind": "evil", "text": "hi", "from_role": "x"}, {"text": " "}, "junk"]})
    assert mod.lock_state(st, NOW, version="1.15.0") == ("update", 0)
    assert mod.lock_state(st, NOW, version="1.16.0") == ("ok", 0)
    assert mod.lock_state(dict(st, role="owner"), NOW, version="1.0.0") == ("ok", 0)   # owner never locked
    banned = dict(st, state="banned")
    assert mod.lock_state(banned, NOW, version="1.0.0")[0] == "banned"               # ban wins over update
    assert mod.parse_checkin({"state": "ok", "until": 0, "min_version": "1.2; drop"})["min_version"] == ""
    assert [(m["kind"], m["from_role"]) for m in st["inbox"]] == [("warn", "owner"), ("msg", "member")]
    rows = mod.clean_rows([
        {"id": "aaaaaaaa1", "version": "1.16.0", "seen": NOW, "first": NOW - 3600, "state": "ok", "until": 0},
        {"id": "bbbbbbbb1", "version": "1.16.0", "seen": NOW, "first": NOW - 5 * 86400, "state": "ok", "until": 0},
        {"id": "cccccccc1", "version": "1.14.0", "seen": NOW, "state": "ok", "until": 0}])
    s = mod.stats(rows, NOW)
    assert s["new_today"] == 2 and s["versions"][0] == ("1.16.0", 2)


def test_update_lock_screen():
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from ui.pages.people import LockOverlay
    host = QWidget()
    lock = LockOverlay(host)
    lock.set_state("update", 0)
    assert lock.isVisibleTo(host) and lock.get_update.isVisibleTo(host)
    lock.set_state("banned", mod.FOREVER)
    assert not lock.get_update.isVisibleTo(host)
    host.deleteLater()
