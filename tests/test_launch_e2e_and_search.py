import os
import shutil
import sys
import threading
import time
from pathlib import Path

from core.models import DiscoveredGame
from core.search import SearchIndex, parse
from launcher.launcher import GameLauncher


def test_full_launch_records_session(db, make_env, tmp_path, monkeypatch):
    """Play a 'game' (a copy of python.exe running a script) through GameLauncher.launch and
    check the session is recorded from the real process lifetime."""
    base = Path(sys.base_prefix)
    gdir = tmp_path / "MyGame"
    gdir.mkdir()
    exe = gdir / "mygame.exe"
    shutil.copy(base / "python.exe", exe)
    for dll in base.glob("*.dll"):
        shutil.copy(dll, gdir)
    monkeypatch.setenv("PYTHONHOME", str(base))
    gid = db.add_manual_game("My Game", str(exe), args='-c "import time; time.sleep(13)"')
    done = threading.Event()
    result = {}

    def ended(g, d):
        result["d"] = d
        done.set()
    L = GameLauncher(db, make_env(), on_session_end=ended)
    plan = L.launch(db.get_game(gid))
    assert plan.kind == "exe" and L.is_running(gid)
    assert done.wait(60)
    assert result["d"] is not None and result["d"] >= 9
    assert db.get_game(gid).tracked_seconds == result["d"]


def test_search_syntax_and_ranking(db):
    db.sync_source("steam", [DiscoveredGame("steam", "1", "Portal 2"), DiscoveredGame("steam", "2", "Doom Eternal")])
    db.sync_source("epic", [DiscoveredGame("epic", "f", "Fortnite", installed=False)])
    g = {x.title: x for x in db.list_games()}
    db.set_game_categories(g["Doom Eternal"].id, ["FPS"])
    idx = SearchIndex(db.list_games())
    assert [x.title for x in idx.search("port")] == ["Portal 2"]
    assert [x.title for x in idx.search("platform:epic")] == ["Fortnite"]
    assert [x.title for x in idx.search("cat:fps")] == ["Doom Eternal"]
    assert "Fortnite" not in [x.title for x in idx.search("installed")]
    assert [x.title for x in idx.search("epic games")] == ["Fortnite"]   # matches platform name
    q = parse("is:fav p:steam doom")
    assert q.favorite and q.platforms == ["steam"] and q.words == ["doom"]


def test_search_is_fast_on_big_library(db):
    games = [DiscoveredGame("steam", str(i), f"Game Number {i}") for i in range(10000)]
    db.sync_source("steam", games)
    idx = SearchIndex(db.list_games())
    t = time.perf_counter()
    res = idx.search("number 99")
    assert time.perf_counter() - t < 0.5
    assert res and res[0].title.startswith("Game Number 99")
