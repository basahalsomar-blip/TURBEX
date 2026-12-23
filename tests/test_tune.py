"""Account checklist, startup programs and the wheel modes."""
from types import SimpleNamespace

from app.i18n import S
from core import tune


class FakeSettings(dict):
    def set(self, k, v):
        self[k] = v


def test_account_checklist():
    s = FakeSettings()
    assert tune.load_checks(s) == set() and tune.account_score(set()) == 0
    tune.save_checks(s, {"steam_guard", "email_2fa"})
    assert tune.load_checks(s) == {"steam_guard", "email_2fa"}
    assert tune.account_score({k for k, _ in tune.ACCOUNT_STEPS}) == 100
    assert tune.load_checks(FakeSettings(account_checks='["bogus", "epic_2fa"]')) == {"epic_2fa"}
    assert tune.load_checks(FakeSettings(account_checks="nope")) == set()
    for k, url in tune.ACCOUNT_STEPS:
        assert "acc_" + k in S and url.startswith("https://")


def test_startup_items(tmp_path):
    (tmp_path / "Spotify.lnk").write_bytes(b"x")
    (tmp_path / "desktop.ini").write_bytes(b"x")
    reg = [("HKCU", "Discord", r'"C:\Users\x\AppData\Local\Discord\Update.exe" --processStart Discord.exe'),
           ("HKLM", "SecurityHealth", r"C:\Windows\system32\SecurityHealthSystray.exe"),
           ("HKLM", "discord", "dup.exe")]
    items = tune.startup_items(reg, [str(tmp_path)])
    assert [i["name"] for i in items] == ["Discord", "SecurityHealth", "Spotify"]
    assert items[0]["exe"] == "Update.exe" and items[1]["exe"] == "SecurityHealthSystray.exe"
    assert items[2]["where"] == "folder"
    assert tune.startup_items([], []) == []
    for k in ("su_count", "su_none", "su_manage"):
        assert k in S


def test_wheel_modes():
    from ui.pages.extras import WHEEL_MODES, wheel_pool
    gs = [SimpleNamespace(id=1, title="A", installed=True, favorite=True, last_played=10, hidden=False),
          SimpleNamespace(id=2, title="B", installed=True, favorite=False, last_played=None, hidden=False),
          SimpleNamespace(id=3, title="C", installed=False, favorite=True, last_played=None, hidden=False),
          SimpleNamespace(id=4, title="D", installed=True, favorite=False, last_played=5, hidden=False)]
    assert [g.id for g in wheel_pool(gs, "installed")] == [1, 2, 4]
    assert [g.id for g in wheel_pool(gs, "favorites")] == [1]
    assert [g.id for g in wheel_pool(gs, "never")] == [2]
    assert [g.id for g in wheel_pool(gs, "forgotten")] == [2, 4, 1]
    for m in WHEEL_MODES:
        assert "wheel_mode_" + m in S
