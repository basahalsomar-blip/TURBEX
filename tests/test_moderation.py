"""App-wide moderation: owner / honor powers, ban & timeout lock, bad data from the internet, chat hand-off."""
import pytest

from app.i18n import S
from core import moderation as mod
from core.chat import ChatCore

OWNER, HON, P1, P2 = "owner00001", "honor00001", "person0001", "person0002"
NOW = 1_000_000.0


@pytest.fixture
def data():
    d = mod.empty()
    d["owner"] = OWNER
    d["honor"] = [HON]
    mod.add_people(d, {HON: "Hana", P1: "Pat", P2: "Sam"}, now=NOW)
    return d


def test_owner_can_ban_unban_timeout_and_honor(data):
    d = mod.apply(data, OWNER, "ban", P1, now=NOW)
    assert mod.status(d, P1, NOW) == ("banned", mod.FOREVER)
    assert mod.status(data, P1, NOW) == ("ok", 0)                     # original untouched
    d = mod.apply(d, OWNER, "unban", P1, now=NOW)
    assert mod.status(d, P1, NOW) == ("ok", 0)
    d = mod.apply(d, OWNER, "timeout", P2, minutes=60, now=NOW)
    assert mod.status(d, P2, NOW + 10) == ("timeout", NOW + 3600)
    assert mod.status(d, P2, NOW + 3601) == ("ok", 0)                  # timeout runs out by itself
    d = mod.apply(d, OWNER, "honor", P1, now=NOW)
    assert mod.role(d, P1) == mod.HONOR
    d = mod.apply(d, OWNER, "unhonor", P1, now=NOW)
    assert mod.role(d, P1) == mod.MEMBER
    d = mod.apply(d, OWNER, "ban", HON, now=NOW)
    assert HON not in d["honor"]                                        # a ban also removes honor


def test_honor_can_only_timeout_members(data):
    d = mod.apply(data, HON, "timeout", P1, minutes=10, now=NOW)
    assert mod.status(d, P1, NOW)[0] == "timeout"
    d = mod.apply(d, HON, "untimeout", P1, now=NOW)
    assert mod.status(d, P1, NOW)[0] == "ok"
    for action in ("ban", "honor", "unhonor"):
        with pytest.raises(mod.ModError):
            mod.apply(data, HON, action, P1, now=NOW)
    with pytest.raises(mod.ModError):
        mod.apply(data, HON, "timeout", OWNER, minutes=10, now=NOW)
    banned = mod.apply(data, OWNER, "ban", P1, now=NOW)
    with pytest.raises(mod.ModError):
        mod.apply(banned, HON, "untimeout", P1, now=NOW)                # can't lift the owner's ban


def test_members_have_no_powers_and_bad_input(data):
    with pytest.raises(mod.ModError):
        mod.apply(data, P1, "timeout", P2, minutes=10, now=NOW)
    for kwargs in ({"action": "timeout", "target": P1, "minutes": 7},
                   {"action": "ban", "target": "x"},
                   {"action": "ban", "target": OWNER},
                   {"action": "unban", "target": P2}):
        with pytest.raises(mod.ModError):
            mod.apply(data, OWNER, now=NOW, **kwargs)


def test_owner_is_never_locked_and_rows(data):
    data["bans"][OWNER] = {"name": "x", "until": mod.FOREVER, "by": ""}
    assert mod.status(data, OWNER, NOW) == ("ok", 0)
    d = mod.apply(data, OWNER, "ban", P2, now=NOW)
    rows = mod.people_rows(d, now=NOW)
    assert [r["id"] for r in rows][0] == P2 and OWNER not in [r["id"] for r in rows]
    assert {r["id"]: r["role"] for r in rows}[HON] == mod.HONOR


def test_clean_rejects_bad_data():
    bad = {"owner": "../../x", "honor": ["ok_id_0001", 5, "no"], "bans": {"ok_id_0002": {"until": "soon"},
           "ok_id_0003": {"until": -1, "name": "N" * 100}, "bad id": {"until": -1}}, "people": [1, 2]}
    d = mod.clean(bad)
    assert d["owner"] == "" and d["honor"] == ["ok_id_0001"]
    assert list(d["bans"]) == ["ok_id_0003"] and len(d["bans"]["ok_id_0003"]["name"]) == 40
    assert d["people"] == {}
    assert mod.clean("nonsense") == mod.empty()


def test_add_people_only_changes_when_needed(data):
    assert not mod.add_people(data, {P1: "Pat"}, now=NOW + 10)
    assert mod.add_people(data, {P1: "Patrick"}, now=NOW + 10)
    assert not mod.add_people(data, {"bad": "x"}, now=NOW)


def test_chat_hands_honor_timeouts_to_the_owner():
    core = ChatCore(OWNER, "tok")
    for conn in ("O", "h"):
        core.connect(conn, "10.0.0.9")
    core.handle("O", {"t": "hello", "id": OWNER, "name": "Boss", "token": "tok"})
    core.handle("h", {"t": "hello", "id": HON, "name": "Hana"})
    out = core.handle("h", {"t": "mod", "action": "app_timeout", "target": P1, "minutes": 60, "name": "Pat"})
    req = [o for o in out if o.to == "O"][0].payload
    assert req == {"t": "app_mod", "action": "timeout", "target": P1, "by": HON, "minutes": 60, "name": "Pat"}
    core.disconnect("O")
    out = core.handle("h", {"t": "mod", "action": "app_timeout", "target": P1, "minutes": 60})
    assert out[0].payload["code"] == "owner_offline"


def test_people_page_and_lock_screen(tmp_path):
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from ui.moderation_net import ModerationManager
    from ui.pages.people import LockOverlay, PeoplePage

    class Ctl:
        settings = None
    mgr = ModerationManager(Ctl(), HON)
    d = mod.empty()
    d["owner"], d["honor"] = OWNER, [HON]
    mod.add_people(d, {P1: "Pat", HON: "Hana"})
    mgr._store(d)
    assert mgr.can_see() and mgr.role == mod.HONOR
    page = PeoplePage(Ctl(), mgr)
    assert page.list.count() == 2                                      # Pat + Hana (owner hidden)
    sent = []
    mgr.honor_send = lambda p: sent.append(p) or True
    mgr.act("timeout", P1, 60, "Pat")
    assert sent[0]["action"] == "app_timeout"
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
    for key in ("nav_people", "pp_lock_banned", "pp_lock_timeout_d", "pp_err_need_chat", "ch_err_owner_offline",
                "ch_notice_app_mod_sent") + tuple("pp_done_" + a for a in mod.OWNER_ACTIONS):
        assert key in S, key
