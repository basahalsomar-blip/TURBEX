"""Each integration is tested in isolation against a fake registry and fixture folders."""
import json

import pytest

from conftest import touch
from core.models import GameSettings, SourceRecord
from integrations.base import IntegrationError
from integrations.battlenet import BattleNetIntegration
from integrations.ea import EAIntegration
from integrations.epic import EpicIntegration
from integrations.gog import GogIntegration
from integrations.riot import RiotIntegration
from integrations.rockstar import RockstarIntegration
from integrations.steam import SteamIntegration
from integrations.ubisoft import UbisoftIntegration
from integrations.xbox import XboxIntegration, publisher_id

UNINST = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"


def src_from(d, gid=1):
    return SourceRecord(id=1, game_id=gid, source=d.source, source_id=d.source_id, install_path=d.install_path,
                        executable=d.executable, installed=d.installed, platform_playtime_min=d.platform_playtime_min,
                        platform_last_played=d.platform_last_played, uninstall_cmd=d.uninstall_cmd,
                        cover_local=d.cover_local, hero_local=d.hero_local, extra=d.extra)


# ------------------------------------------------------------------ Steam
def _steam_fixture(tmp_path):
    root = tmp_path / "Steam"
    lib2 = tmp_path / "D" / "SteamLibrary"
    touch(root / "steam.exe")
    touch(root / "steamapps" / "libraryfolders.vdf", f'''"libraryfolders" {{
      "0" {{ "path" "{str(root).replace(chr(92), chr(92)*2)}" }}
      "1" {{ "path" "{str(lib2).replace(chr(92), chr(92)*2)}" }} }}''')
    touch(root / "steamapps" / "appmanifest_620.acf",
          '"AppState" { "appid" "620" "name" "Portal 2" "installdir" "Portal 2" "StateFlags" "4" }')
    (root / "steamapps" / "common" / "Portal 2").mkdir(parents=True)
    touch(root / "steamapps" / "appmanifest_228980.acf",
          '"AppState" { "appid" "228980" "name" "Steamworks Common Redistributables" "installdir" "x" "StateFlags" "4" }')
    touch(lib2 / "steamapps" / "appmanifest_1091500.acf",
          '"AppState" { "appid" "1091500" "name" "Cyberpunk 2077" "installdir" "Cyberpunk 2077" "StateFlags" "4" }')
    (lib2 / "steamapps" / "common" / "Cyberpunk 2077").mkdir(parents=True)
    touch(root / "config" / "loginusers.vdf", '"users" { "76561197960265738" { "MostRecent" "1" } }')
    touch(root / "userdata" / "10" / "config" / "localconfig.vdf",
          '"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" { "620" { "Playtime" "125" "LastPlayed" "1700000000" } } } } } }')
    touch(root / "appcache" / "librarycache" / "620" / "library_600x900.jpg")
    return root


def test_steam_discovers_all_libraries(tmp_path, make_env):
    root = _steam_fixture(tmp_path)
    env = make_env({("HKCU", r"Software\Valve\Steam"): {"SteamPath": str(root)}})
    s = SteamIntegration()
    assert s.is_available(env)
    games = {g.source_id: g for g in s.discover(env)}
    assert set(games) == {"620", "1091500"}          # redistributable filtered out
    p2 = games["620"]
    assert p2.platform_playtime_min == 125 and p2.platform_last_played == 1700000000
    assert p2.cover_local and p2.cover_local.endswith("library_600x900.jpg")
    assert games["1091500"].installed and "D" in games["1091500"].install_path


def test_steam_launch_plans(tmp_path, make_env):
    root = _steam_fixture(tmp_path)
    env = make_env({("HKCU", r"Software\Valve\Steam"): {"SteamPath": str(root)}})
    s = SteamIntegration()
    g = [x for x in s.discover(env) if x.source_id == "620"][0]
    plan = s.launch_plan(src_from(g), GameSettings(game_id=1), env)
    assert plan.kind == "uri" and plan.target == "steam://rungameid/620"
    plan = s.launch_plan(src_from(g), GameSettings(game_id=1, launch_args="-novid"), env)
    assert plan.kind == "exe" and plan.args == ["-applaunch", "620", "-novid"]
    assert s.uninstall_plan(src_from(g)).target == "steam://uninstall/620"


def test_steam_absent(make_env):
    assert not SteamIntegration().is_available(make_env())


# ------------------------------------------------------------------ Epic
def test_epic_manifests(make_env, tmp_path):
    env = make_env()
    m = env.program_data / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    loc = tmp_path / "Epic" / "Fortnite"
    loc.mkdir(parents=True)
    touch(m / "a.item", json.dumps({"DisplayName": "Fortnite", "AppName": "Fortnite", "MainGameAppName": "Fortnite",
                                    "CatalogNamespace": "fn", "CatalogItemId": "4fe7", "InstallLocation": str(loc),
                                    "LaunchExecutable": "FortniteGame/Binaries/Win64/x.exe", "AppCategories": ["public", "games"]}))
    touch(m / "dlc.item", json.dumps({"DisplayName": "DLC", "AppName": "dlc1", "MainGameAppName": "Fortnite"}))
    touch(m / "ue.item", json.dumps({"DisplayName": "UE", "AppName": "UE_5", "AppCategories": ["engines"]}))
    touch(m / "broken.item", "{not json")
    e = EpicIntegration()
    assert e.is_available(env)
    games = e.discover(env)
    assert [g.title for g in games] == ["Fortnite"]
    plan = e.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)
    assert plan.target == "com.epicgames.launcher://apps/fn%3A4fe7%3AFortnite?action=launch&silent=true"
    with pytest.raises(IntegrationError):
        e.launch_plan(src_from(games[0]), GameSettings(game_id=1, launch_mode="direct"), env)  # exe not on disk


# ------------------------------------------------------------------ GOG
def test_gog_registry(make_env, tmp_path):
    path = tmp_path / "GOG Games" / "Witcher"
    touch(path / "witcher3.exe")
    reg = {("HKLM", r"SOFTWARE\WOW6432Node\GOG.com\Games\1207664663"): {"gameName": "The Witcher 3", "path": str(path),
                                                                         "exe": str(path / "witcher3.exe"), "gameID": "1207664663"},
           ("HKLM", r"SOFTWARE\WOW6432Node\GOG.com\Games\999"): {"gameName": "DLC", "path": str(path), "dependsOn": "1207664663"}}
    env = make_env(reg)
    g = GogIntegration()
    assert g.is_available(env)
    games = g.discover(env)
    assert len(games) == 1 and games[0].installed
    plan = g.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)   # no Galaxy -> direct, DRM-free
    assert plan.kind == "exe" and plan.target.endswith("witcher3.exe")


# ------------------------------------------------------------------ Ubisoft
def test_ubisoft(make_env, tmp_path):
    p = tmp_path / "Ubisoft" / "AC"
    p.mkdir(parents=True)
    env = make_env({("HKLM", r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs\720"): {"InstallDir": str(p).replace("\\", "/") + "/"},
                    ("HKLM", UNINST + r"\Uplay Install 720"): {"DisplayName": "Assassin's Creed Unity", "UninstallString": "x.exe"}})
    u = UbisoftIntegration()
    games = u.discover(env)
    assert games[0].title == "Assassin's Creed Unity" and games[0].installed
    assert u.launch_plan(src_from(games[0]), GameSettings(game_id=1), env).target == "uplay://launch/720/0"


# ------------------------------------------------------------------ EA
def test_ea(make_env, tmp_path):
    p = tmp_path / "EA Games" / "Apex"
    touch(p / "r5apex.exe")
    touch(p / "__Installer" / "installerdata.xml", """<DiPManifest><gameTitles><gameTitle locale="en_US">Apex Legends</gameTitle></gameTitles>
      <contentIDs><contentID>Origin.OFR.50.0002694</contentID></contentIDs>
      <runtime><launcher><filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\Respawn\\Apex\\Install Dir]r5apex.exe</filePath></launcher></runtime></DiPManifest>""")
    env = make_env({("HKLM", UNINST + r"\{abc}"): {"DisplayName": "Apex Legends", "Publisher": "Electronic Arts",
                                                     "InstallLocation": str(p), "UninstallString": "u.exe"}})
    ea = EAIntegration()
    games = ea.discover(env)
    assert games[0].title == "Apex Legends" and games[0].source_id == "Origin.OFR.50.0002694"
    plan = ea.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)
    assert plan.kind == "exe" and plan.target.endswith("r5apex.exe")


# ------------------------------------------------------------------ Battle.net
def test_battlenet(make_env, tmp_path):
    env = make_env()
    touch(env.program_files_x86 / "Battle.net" / "Battle.net.exe")
    p = tmp_path / "Overwatch"
    p.mkdir()
    env.registry = type(env.registry)({("HKLM", UNINST + r"\Overwatch"): {
        "DisplayName": "Overwatch", "InstallLocation": str(p),
        "UninstallString": '"C:\\ProgramData\\Battle.net\\Agent\\Blizzard Uninstaller.exe" --lang=enUS --uid=prometheus --displayname="Overwatch"'}})
    b = BattleNetIntegration()
    games = b.discover(env)
    assert games[0].source_id == "prometheus"
    plan = b.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)
    assert plan.args == ["--exec=launch Pro"]


# ------------------------------------------------------------------ Xbox
def test_xbox_publisher_hash():
    pub = "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"
    assert publisher_id(pub) == "8wekyb3d8bbwe"


def test_xbox_discovery(make_env, tmp_path):
    drive = tmp_path / "E"
    content = drive / "XboxGames" / "Forza" / "Content"
    touch(content / "MicrosoftGame.config", """<Game configVersion="1"><Identity Name="Microsoft.Forza" Publisher="CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"/>
      <ExecutableList><Executable Name="Forza.exe" Id="Game"/></ExecutableList>
      <ShellVisuals DefaultDisplayName="Forza Horizon 5" Square480x480Logo="logo.png"/><StoreId>9NKX70BBCDRN</StoreId></Game>""")
    touch(content / "logo.png")
    env = make_env(drives=[str(drive) + "\\"])
    x = XboxIntegration()
    games = x.discover(env)
    assert games[0].title == "Forza Horizon 5"
    assert games[0].extra["aumid"] == "Microsoft.Forza_8wekyb3d8bbwe!Game"
    plan = x.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)
    assert plan.target == "explorer.exe" and plan.args == ["shell:AppsFolder\\Microsoft.Forza_8wekyb3d8bbwe!Game"]
    assert x.store_target(src_from(games[0]), "x") == "ms-windows-store://pdp/?productid=9NKX70BBCDRN"


# ------------------------------------------------------------------ Riot
def test_riot(make_env, tmp_path):
    env = make_env()
    rc = touch(tmp_path / "Riot Client" / "RiotClientServices.exe")
    base = env.program_data / "Riot Games"
    touch(base / "RiotClientInstalls.json", json.dumps({"rc_default": str(rc)}))
    game = tmp_path / "Riot Games" / "VALORANT" / "live"
    game.mkdir(parents=True)
    touch(base / "Metadata" / "valorant.live" / "valorant.live.product_settings.yaml",
          f'product_install_full_path: "{str(game).replace(chr(92), "/")}"\nproduct_install_root: "x"\n')
    touch(base / "Metadata" / "riot_client" / "riot_client.product_settings.yaml", "a: b")
    r = RiotIntegration()
    games = r.discover(env)
    assert [g.title for g in games] == ["VALORANT"] and games[0].installed
    plan = r.launch_plan(src_from(games[0]), GameSettings(game_id=1), env)
    assert plan.args == ["--launch-product=valorant", "--launch-patchline=live"]


# ------------------------------------------------------------------ Rockstar
def test_rockstar(make_env, tmp_path):
    p = tmp_path / "Rockstar" / "RDR2"
    touch(p / "RDR2.exe")
    env = make_env({("HKLM", UNINST + r"\Rockstar Games Launcher"): {"DisplayName": "Rockstar Games Launcher", "Publisher": "Rockstar Games",
                                                                      "InstallLocation": str(tmp_path)},
                    ("HKLM", UNINST + r"\RDR2"): {"DisplayName": "Red Dead Redemption 2", "Publisher": "Rockstar Games",
                                                  "InstallLocation": str(p)}})
    r = RockstarIntegration()
    games = r.discover(env)
    assert [g.title for g in games] == ["Red Dead Redemption 2"]
    assert games[0].executable.endswith("RDR2.exe")
