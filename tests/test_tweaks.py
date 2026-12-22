"""Performance page tweaks: catalog integrity, apply / undo round trips, admin handling."""
from app.i18n import S
from core import tweaks
from core.tweaks import BY_ID, CATALOG, CATEGORIES, RISKS, Engine, FakeStore, TweakError


def _engine(tmp_path, data=None, readonly=()):
    return Engine(FakeStore(data or {}, readonly), tmp_path / "bk.json")


def test_catalog_is_well_formed():
    ids = [t.id for t in CATALOG]
    assert len(ids) == len(set(ids))
    for t in CATALOG:
        assert t.category in CATEGORIES
        assert t.risk in RISKS
        assert t.title_en and t.title_ar and t.desc_en and t.desc_ar
        assert t.values or t.dynamic or t.action
        for v in t.values:
            assert v.hive in ("HKCU", "HKLM")
            assert v.kind in (tweaks.DWORD, tweaks.SZ)
    for cat in CATEGORIES:
        assert any(t.category == cat for t in CATALOG), cat
        assert "cat_" + cat in S
    for r in RISKS:
        assert "risk_" + r in S


def test_apply_and_undo_restores_original_value(tmp_path):
    t = BY_ID["transparency_off"]
    v = t.values[0]
    e = _engine(tmp_path, {(v.hive, v.key, v.name): 1})
    assert not e.is_applied(t)
    e.apply(t)
    assert e.is_applied(t)
    assert e.store.get(v.hive, v.key, v.name) == 0
    e.revert(t)
    assert e.store.get(v.hive, v.key, v.name) == 1
    assert not e.is_applied(t)


def test_undo_removes_values_that_did_not_exist(tmp_path):
    t = BY_ID["suggestions_off"]
    e = _engine(tmp_path)
    e.apply(t)
    assert e.is_applied(t)
    e.revert(t)
    for v in t.values:
        assert e.store.get(v.hive, v.key, v.name) is tweaks._MISSING


def test_backup_survives_restart(tmp_path):
    t = BY_ID["menu_delay"]
    v = t.values[0]
    store = FakeStore({(v.hive, v.key, v.name): "400"})
    Engine(store, tmp_path / "bk.json").apply(t)
    assert store.get(v.hive, v.key, v.name) == "100"
    Engine(store, tmp_path / "bk.json").revert(t)          # new engine reads the saved backup
    assert store.get(v.hive, v.key, v.name) == "400"


def test_applying_twice_keeps_first_backup(tmp_path):
    t = BY_ID["show_ext"]
    v = t.values[0]
    e = _engine(tmp_path, {(v.hive, v.key, v.name): 1})
    e.apply(t)
    e.apply(t)
    e.revert(t)
    assert e.store.get(v.hive, v.key, v.name) == 1


def test_hklm_without_admin_raises_and_changes_nothing(tmp_path):
    t = BY_ID["mmcss_games"]
    assert t.admin
    e = _engine(tmp_path, readonly=("HKLM",))
    try:
        e.apply(t)
        raise AssertionError("expected TweakError")
    except TweakError as err:
        assert err.code == "admin"
    assert not e.is_applied(t)


def test_nagle_applies_to_interfaces_with_an_ip(tmp_path):
    base = tweaks.TCPIP_IF
    data = {("HKLM", base + r"\{A}", "DhcpIPAddress"): "192.168.1.5",
            ("HKLM", base + r"\{B}", "DhcpIPAddress"): "0.0.0.0"}
    t = BY_ID["nagle_off"]
    e = _engine(tmp_path, data)
    assert t.admin and e.is_available(t)
    e.apply(t)
    assert e.store.get("HKLM", base + r"\{A}", "TCPNoDelay") == 1
    assert e.store.get("HKLM", base + r"\{B}", "TCPNoDelay") is tweaks._MISSING
    e.revert(t)
    assert e.store.get("HKLM", base + r"\{A}", "TCPNoDelay") is tweaks._MISSING


def test_nagle_unavailable_without_adapters(tmp_path):
    assert not _engine(tmp_path).is_available(BY_ID["nagle_off"])


def test_action_tweak_runs_and_is_never_applied(tmp_path):
    ran = []
    t = tweaks.Tweak("x", "network", "low", "X", "X", "x", "x", action=lambda: ran.append(1))
    e = _engine(tmp_path)
    e.apply(t)
    assert ran == [1]
    assert not e.is_applied(t)
