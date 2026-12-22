import hashlib
import json
import sys
import time

import pytest

from conftest import touch
from core.models import DiscoveredGame
from integrations import catalog
from launcher.launcher import GameLauncher, LaunchError, SessionTracker
from plugins.loader import load_trusted
from scanner.folder_scan import scan_folders
from scanner.scanner import LibraryScanner


def test_scanner_isolates_failures(db, make_env, monkeypatch):
    steam = catalog.get("steam")
    monkeypatch.setattr(steam, "is_available", lambda env: (_ for _ in ()).throw(RuntimeError("boom")))
    rep = LibraryScanner(db, make_env()).scan()
    by = {r.id: r for r in rep.results}
    assert by["steam"].error and "boom" in by["steam"].error
    assert by["epic"].error is None and not by["epic"].available


def test_launch_validation(db, make_env, tmp_path):
    env = make_env()
    L = GameLauncher(db, env)
    db.sync_source("steam", [DiscoveredGame("steam", "1", "Gone", install_path=str(tmp_path / "nope"), installed=False)])
    g = db.list_games()[0]
    with pytest.raises(LaunchError) as e:
        L.prepare(g)
    assert e.value.key == "not_installed"
    db.sync_source("steam", [DiscoveredGame("steam", "1", "Gone", install_path=str(tmp_path / "nope"), installed=True)])
    with pytest.raises(LaunchError) as e:
        L.prepare(db.get_game(g.id))
    assert e.value.key == "path_missing"


def test_manual_game_launch_plan_and_admin_gate(db, make_env, tmp_path):
    exe = touch(tmp_path / "Game" / "game.exe")
    gid = db.add_manual_game("Indie", str(exe), args="-windowed")
    L = GameLauncher(db, make_env())
    src, settings, plan = L.prepare(db.get_game(gid))
    assert plan.kind == "exe" and plan.args == ["-windowed"] and plan.track_dirs
    gs = db.get_game_settings(gid)
    gs.run_as_admin = True
    db.save_game_settings(gs)
    with pytest.raises(LaunchError) as e:
        L.launch(db.get_game(gid))
    assert e.value.key == "admin_confirm_required"


def test_preferred_source(db, make_env, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    db.sync_source("steam", [DiscoveredGame("steam", "1", "Hades", install_path=str(a))])
    db.sync_source("epic", [DiscoveredGame("epic", "H", "Hades", install_path=str(b))])
    g = db.list_games()[0]
    assert GameLauncher.pick_source(g, db.get_game_settings(g.id)).source == "steam"
    gs = db.get_game_settings(g.id)
    gs.preferred_source = "epic"
    assert GameLauncher.pick_source(g, gs).source == "epic"


def test_session_tracker_records_real_process(db, tmp_path):
    """Starts a real child process from a folder and checks the tracker records its lifetime."""
    import shutil
    import subprocess
    gdir = tmp_path / "FakeGame"
    gdir.mkdir()
    from pathlib import Path
    base = Path(sys.base_prefix)
    exe = gdir / "python_copy.exe"
    shutil.copy(base / "python.exe", exe)
    for dll in base.glob("*.dll"):
        shutil.copy(dll, gdir)
    db.sync_source("manual", [])
    gid = db.add_manual_game("Fake", str(exe))
    ended = {}
    import os
    proc = subprocess.Popen([str(exe), "-c", "import time; time.sleep(14)"],
                            env={**os.environ, "PYTHONHOME": str(base)})
    tr = SessionTracker(db, gid, "manual", [str(gdir)], lambda g, d: ended.update(d=d), poll=1, wait_timeout=10)
    tr.start()
    proc.wait()
    tr.join(timeout=30)
    assert ended.get("d") is not None and 8 <= ended["d"] <= 20
    assert db.get_game(gid).launch_count == 1


def test_tracker_records_nothing_if_process_never_seen(db, tmp_path):
    gid = db.add_manual_game("X", str(tmp_path / "x.exe"))
    ended = {}
    tr = SessionTracker(db, gid, "manual", [str(tmp_path / "nothing")], lambda g, d: ended.update(d=d), wait_timeout=1)
    tr.start(); tr.join(10)
    assert ended == {"d": None} and db.sessions() == []


def test_folder_scan(tmp_path):
    root = tmp_path / "Games"
    touch(root / "Hollow_Knight" / "hollow_knight.exe", "x" * 5000)
    touch(root / "Hollow_Knight" / "unins000.exe", "x" * 9000)
    touch(root / "Celeste" / "Celeste.exe", "x" * 3000)
    touch(root / "Empty" / "readme.txt")
    c = scan_folders([str(root)], known_paths=[str(root / "Celeste")])
    assert [x.title for x in c] == ["Hollow Knight"]
    assert c[0].executable.endswith("hollow_knight.exe")


PLUGIN_SRC = '''
from integrations.base import Integration
from core.models import DiscoveredGame
class ItchIntegration(Integration):
    id = "itch"; name = "itch.io"
    def is_available(self, env): return True
    def discover(self, env): return [DiscoveredGame("itch", "1", "Plugin Game", installed=False)]
    def launch_plan(self, src, settings, env): return self.direct_plan(src, settings)
'''


def test_plugin_trust_and_integrity(tmp_path):
    pdir = tmp_path / "plugins" / "itch"
    touch(pdir / "plugin.py", PLUGIN_SRC)
    h = hashlib.sha256((pdir / "plugin.py").read_bytes()).hexdigest()
    touch(pdir / "plugin.json", json.dumps({"id": "itch", "name": "itch.io", "version": "1", "author": "me",
                                            "entry": "plugin.py", "class": "ItchIntegration", "sha256": h}))
    try:
        r = load_trusted(tmp_path / "plugins", {})
        assert r[0].status == "untrusted" and catalog.get("itch") is None
        r = load_trusted(tmp_path / "plugins", {"itch": h})
        assert r[0].status == "loaded" and catalog.get("itch") is not None
        catalog.unregister("itch")
        (pdir / "plugin.py").write_text(PLUGIN_SRC + "\n# tampered", encoding="utf-8")
        r = load_trusted(tmp_path / "plugins", {"itch": h})
        assert r[0].status == "hash_mismatch" and catalog.get("itch") is None
    finally:
        catalog.unregister("itch")


def test_plugin_cannot_shadow_builtin(tmp_path):
    pdir = tmp_path / "plugins" / "evil"
    touch(pdir / "plugin.py", "x=1")
    h = hashlib.sha256((pdir / "plugin.py").read_bytes()).hexdigest()
    touch(pdir / "plugin.json", json.dumps({"id": "steam", "name": "Steam", "entry": "plugin.py", "class": "X", "sha256": h}))
    r = load_trusted(tmp_path / "plugins", {"steam": h})
    assert r[0].status == "invalid"
