"""Performance page tweaks: catalog loading, apply / undo round trips for every action type."""
import json

from app.i18n import S
from core import tweaks
from core.tweaks import (BY_ID, CATALOG, CATEGORIES, RESTARTS, RISKS, Dns, Engine, Env, FakeRunner, FakeStore,
                         PowerPlan, RegKey, Tasks, TweakError, Val)


def _engine(tmp_path, data=None, readonly=(), runner=None, env=None, keys=()):
    return Engine(FakeStore(data or {}, readonly, keys), tmp_path / "bk.json",
                  runner or FakeRunner(), env or Env(build=22631, edition="Professional", ram_kb=16 * 1024 * 1024))


def test_catalog_loads_tweaker_maker_file():
    ids = [t.id for t in CATALOG]
    assert len(ids) == len(set(ids))
    assert len(CATALOG) >= 60
    assert "dns_cloudflare" in BY_ID and "classic_context_menu" in BY_ID and "flush_dns" in BY_ID
    for t in CATALOG:
        assert t.category in CATEGORIES, t.id
        assert t.risk in RISKS
        assert t.restart in RESTARTS
        assert t.title_en and t.title_ar and t.desc_en and t.desc_ar
        assert t.values or t.dynamic or t.action
    for cat in CATEGORIES:
        assert any(t.category == cat for t in CATALOG), cat
        assert "cat_" + cat in S
    for r in RISKS:
        assert "risk_" + r in S
    for r in RESTARTS[1:]:
        assert "restart_" + r in S and "hint_" + r in S


def test_every_action_type_converts():
    kinds = {type(v) for t in CATALOG for v in t.values}
    assert {Val, RegKey, PowerPlan, Dns, Tasks} <= kinds
    svc = BY_ID["xbox_services_off"].values[0]
    assert svc.hive == "HKLM" and svc.name == "Start" and svc.value == 4 and svc.only_if_key_exists


def test_apply_and_undo_restores_original_value(tmp_path):
    t = BY_ID["transparency_off"]
    v = t.values[0]
    e = _engine(tmp_path, {(v.hive, v.key, v.name): 1})
    assert not e.is_applied(t)
    e.apply(t)
    assert e.is_applied(t)
    e.revert(t)
    assert e.store.get(v.hive, v.key, v.name) == 1
    assert not e.is_applied(t)


def test_undo_removes_values_that_did_not_exist(tmp_path):
    t = BY_ID["suggested_apps_off"]
    e = _engine(tmp_path)
    e.apply(t)
    assert e.is_applied(t)
    e.revert(t)
    for v in t.values:
        assert e.store.get(v.hive, v.key, v.name) is tweaks._MISSING


def test_backup_survives_restart(tmp_path):
    t = BY_ID["menu_show_delay"]
    v = t.values[0]
    store = FakeStore({(v.hive, v.key, v.name): "400"})
    env = Env(build=22631)
    Engine(store, tmp_path / "bk.json", FakeRunner(), env).apply(t)
    assert store.get(v.hive, v.key, v.name) == "100"
    Engine(store, tmp_path / "bk.json", FakeRunner(), env).revert(t)
    assert store.get(v.hive, v.key, v.name) == "400"


def test_old_130_backup_is_migrated(tmp_path):
    t = BY_ID["show_file_extensions"]
    v = t.values[0]
    (tmp_path / "bk.json").write_text(json.dumps({"show_ext": [[v.hive, v.key, v.name, "dword", True, 1]]}))
    e = _engine(tmp_path, {(v.hive, v.key, v.name): 0})
    assert e.is_applied(t)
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


def test_service_only_touched_when_installed(tmp_path):
    t = BY_ID["xbox_services_off"]
    e = _engine(tmp_path)
    assert not e.is_available(t)
    key = r"SYSTEM\CurrentControlSet\Services\XblAuthManager"
    e = _engine(tmp_path, {("HKLM", key, "Start"): 3})
    assert e.is_available(t)
    e.apply(t)
    assert e.store.get("HKLM", key, "Start") == 4
    e.revert(t)
    assert e.store.get("HKLM", key, "Start") == 3


def test_placeholders_resolve(tmp_path):
    e = _engine(tmp_path)
    vals = e.reg_values(BY_ID["svchost_split"])
    assert vals[0].value == 16 * 1024 * 1024
    tel = [v for v in e.reg_values(BY_ID["telemetry_min"]) if v.name == "AllowTelemetry"][0]
    assert tel.value == 1
    e2 = _engine(tmp_path, env=Env(build=22631, edition="Enterprise"))
    tel = [v for v in e2.reg_values(BY_ID["telemetry_min"]) if v.name == "AllowTelemetry"][0]
    assert tel.value == 0


def test_requirements(tmp_path):
    assert not _engine(tmp_path, env=Env(build=19045)).is_available(BY_ID["classic_context_menu"])
    assert _engine(tmp_path, env=Env(build=22631)).is_available(BY_ID["classic_context_menu"])
    assert not _engine(tmp_path).is_available(BY_ID["office_telemetry_off"])
    assert not _engine(tmp_path, env=Env(build=22631, gpus=["Intel(R) UHD Graphics"])).is_available(BY_ID["hags_on"])
    assert _engine(tmp_path, env=Env(build=22631, gpus=["NVIDIA GeForce RTX 4070"])).is_available(BY_ID["hags_on"])


def test_classic_context_menu_key(tmp_path):
    t = BY_ID["classic_context_menu"]
    o = [v for v in t.values if isinstance(v, RegKey)][0]
    e = _engine(tmp_path)
    e.apply(t)
    assert e.is_applied(t) and e.store.key_exists(o.hive, o.key)
    e.revert(t)
    assert not e.store.key_exists(o.hive, o.cleanup_key)


def test_power_plan_round_trip(tmp_path):
    r = FakeRunner(scheme="balanced")
    t = BY_ID["performance_power_plan"]
    e = _engine(tmp_path, runner=r)
    e.apply(t)
    assert r.scheme.startswith("copy-") and e.is_applied(t)
    e.revert(t)
    assert r.scheme == "balanced" and r.schemes == {"balanced"}


def test_dns_group_is_exclusive_and_restores_dhcp(tmp_path):
    r = FakeRunner(adapters=[{"i": 7, "g": "{AD}", "s": ["192.168.1.1"], "dhcp": ["192.168.1.1"]}])
    e = _engine(tmp_path, runner=r)
    cf, gg = BY_ID["dns_cloudflare"], BY_ID["dns_google"]
    e.apply(cf)
    assert r.adapters[0]["s"] == ["1.1.1.1", "1.0.0.1"] and e.is_applied(cf)
    e.apply(gg)
    assert r.adapters[0]["s"] == ["8.8.8.8", "8.8.4.4"]
    assert e.is_applied(gg) and not e.is_applied(cf)
    e.revert(gg)
    assert r.adapters[0]["s"] == ["192.168.1.1"]


def test_tasks_only_reenable_what_was_enabled(tmp_path):
    t = BY_ID["ceip_tasks_off"]
    paths = [v for v in t.values if isinstance(v, Tasks)][0].paths
    r = FakeRunner(tasks={paths[0]: True, paths[1]: False})
    e = _engine(tmp_path, runner=r)
    e.apply(t)
    assert r.tasks[paths[0]] is False and e.is_applied(t)
    e.revert(t)
    assert r.tasks[paths[0]] is True and r.tasks[paths[1]] is False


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


def test_action_tweak_runs_and_is_never_applied(tmp_path):
    ran = []
    t = tweaks.Tweak("x", "network", "low", "X", "X", "x", "x", action=lambda: ran.append(1))
    e = _engine(tmp_path)
    e.apply(t)
    assert ran == [1]
    assert not e.is_applied(t)
