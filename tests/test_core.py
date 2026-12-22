import time

from core import vdf
from core.models import DiscoveredGame
from core.textnorm import normalize_title
from gamestats import stats
from integrations.base import command_line_plan, split_args


def test_vdf_nested_and_case():
    d = vdf.loads('''
    "AppState" { "appid" "10" "Name" "Counter-Strike" "path" "C:\\\\Games\\\\x"
      // comment
      "UserConfig" { "language" "english" } }''')
    st = d.iget("appstate")
    assert st.iget("appid") == "10"
    assert st.iget("name") == "Counter-Strike"
    assert st.iget("path") == "C:\\Games\\x"
    assert d.ipath("AppState", "userconfig", "LANGUAGE") == "english"


def test_normalize_dedupe_keys():
    assert normalize_title("DOOM™ Eternal") == normalize_title("Doom Eternal")
    assert normalize_title("The Witcher 3: Wild Hunt - Game of the Year Edition") == normalize_title("The Witcher 3 Wild Hunt")
    assert normalize_title("Rocket League®") == "rocketleague"
    assert normalize_title("Portal") != normalize_title("Portal 2")
    assert normalize_title("Final Fantasy VII") == normalize_title("Final Fantasy 7")


def test_split_args_and_cmdline():
    assert split_args('-fullscreen "D:\\ROMs\\a b.iso"') == ["-fullscreen", "D:\\ROMs\\a b.iso"]
    assert split_args('--rom="C:\\x y\\g.bin" -w') == ["--rom=C:\\x y\\g.bin", "-w"]
    import subprocess
    assert subprocess.list2cmdline(split_args('-fullscreen "D:\\ROMs\\a b.iso"')) == '-fullscreen "D:\\ROMs\\a b.iso"'
    p = command_line_plan('"C:\\Games\\X\\unins000.exe" /SILENT')
    assert p.target == "C:\\Games\\X\\unins000.exe" and p.args == ["/SILENT"]
    p = command_line_plan("C:\\Program Files\\A\\uninstall.exe --uid=foo")
    assert p.target.endswith("uninstall.exe") and p.args == ["--uid=foo"]


def _dg(src, sid, title, installed=True, **kw):
    return DiscoveredGame(source=src, source_id=sid, title=title, install_path=f"C:\\{sid}", installed=installed, **kw)


def test_sync_dedupes_across_platforms(db):
    db.sync_source("steam", [_dg("steam", "1", "Hades")])
    db.sync_source("epic", [_dg("epic", "Hades", "Hades™")])
    games = db.list_games()
    assert len(games) == 1
    assert sorted(games[0].platforms) == ["epic", "steam"]


def test_sync_marks_missing_not_installed_and_keeps_game(db):
    db.sync_source("steam", [_dg("steam", "1", "A"), _dg("steam", "2", "B")])
    st = db.sync_source("steam", [_dg("steam", "1", "A")])
    assert st["missing"] == 1
    games = {g.title: g for g in db.list_games()}
    assert games["A"].installed and not games["B"].installed


def test_remove_is_library_only_and_excluded_from_rescan(db, tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    db.sync_source("steam", [_dg("steam", "1", "A")])
    gid = db.list_games()[0].id
    db.remove_game(gid)
    assert db.list_games() == []
    st = db.sync_source("steam", [_dg("steam", "1", "A")])
    assert st["excluded"] == 1 and db.list_games() == []
    db.clear_excluded()
    db.sync_source("steam", [_dg("steam", "1", "A")])
    assert len(db.list_games()) == 1
    # manual game removal never touches the file
    mid = db.add_manual_game("Mine", str(exe))
    db.remove_game(mid)
    assert exe.exists()


def test_user_title_and_path_survive_rescan(db, tmp_path):
    db.sync_source("steam", [_dg("steam", "1", "Orig")])
    g = db.list_games()[0]
    db.update_game(g.id, title="My Name")
    db.set_source_path(g.sources[0].id, str(tmp_path), None)
    db.sync_source("steam", [_dg("steam", "1", "Orig")])
    g = db.get_game(g.id)
    assert g.title == "My Name"
    assert g.sources[0].install_path == str(tmp_path)


def test_categories_settings_sessions_stats(db):
    db.sync_source("steam", [_dg("steam", "1", "A"), _dg("steam", "2", "B")])
    a, b = sorted(db.list_games(), key=lambda g: g.title)
    db.create_category("Weekend", kind="collection")
    db.set_game_categories(a.id, ["FPS", "Weekend"])
    assert sorted(db.get_game(a.id).categories) == ["FPS", "Weekend"]
    gs = db.get_game_settings(a.id)
    gs.launch_args = "-novid"
    gs.close_after = ["Discord.exe"]
    db.save_game_settings(gs)
    assert db.get_game_settings(a.id).close_after == ["Discord.exe"]
    now = int(time.time())
    s1 = db.start_session(a.id, "steam", now - 3600)
    db.end_session(s1, now - 1800)
    s2 = db.start_session(b.id, "steam", now - 600)
    db.end_session(s2, now - 300)
    summ = stats.summary(db)
    assert summ.total_seconds == 2100 and summ.sessions == 2
    assert summ.per_game[0].title == "A"
    days = stats.daily_buckets(db, 7)
    assert len(days) == 7 and sum(v for _, v in days) == 2100
    assert len(stats.monthly_buckets(db, 12)) == 12
    g = db.get_game(a.id)
    assert g.tracked_seconds == 1800 and g.launch_count == 1


def test_platform_playtime_not_mixed(db):
    db.sync_source("steam", [_dg("steam", "1", "A", platform_playtime_min=600)])
    g = db.list_games()[0]
    assert g.platform_playtime_min == 600 and g.tracked_seconds == 0
    assert stats.summary(db).total_seconds == 0


def test_dangling_sessions_get_zero(db):
    db.sync_source("steam", [_dg("steam", "1", "A")])
    gid = db.list_games()[0].id
    db.start_session(gid, "steam", int(time.time()) - 5000)
    db.close_dangling_sessions()
    assert stats.summary(db).total_seconds == 0


def test_backup_restore(db, tmp_path):
    db.sync_source("steam", [_dg("steam", "1", "A")])
    db.backup_to(tmp_path / "b.db")
    db.remove_game(db.list_games()[0].id)
    db.restore_from(tmp_path / "b.db")
    assert len(db.list_games()) == 1
