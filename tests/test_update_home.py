"""App update page and the home page quick tools."""
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app.i18n import S
from app.version import __version__


class FakeSettings:
    def __init__(self):
        self.d = {"auto_update_check": True, "update_repo": "", "last_update_check": 0}

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v):
        self.d[k] = v


class FakeCtl(QObject):
    update_found = Signal(object, bool)
    update_status = Signal(str, str)
    update_progress = Signal(int)
    toast = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.settings = FakeSettings()
        self.pending_release = None
        self.checks = 0
        self.installed = None

    def check_updates(self, manual=False):
        self.checks += 1

    def update_repo(self):
        return "owner/repo"

    def install_update(self, rel):
        self.installed = rel


def test_update_page_flow():
    QApplication.instance() or QApplication([])
    from ui.pages.update_page import UpdatePage
    ctl = FakeCtl()
    p = UpdatePage(ctl)
    assert p.install_btn.isHidden()
    p.check()
    assert ctl.checks == 1 and not p.check_btn.isEnabled()
    ctl.update_status.emit("up to date", "success")
    assert p.title.property("state") == "ok" and p.check_btn.isEnabled()
    rel = SimpleNamespace(version="9.9.9", notes="### New\n- stuff", name="v9.9.9", url="https://x")
    ctl.pending_release = rel
    ctl.update_found.emit(rel, True)
    assert not p.install_btn.isHidden() and p.title.property("state") == "warn"
    p._install()
    assert ctl.installed is rel and not p.install_btn.isEnabled()
    ctl.update_progress.emit(40)
    assert p.bar.value() == 40
    ctl.update_status.emit("boom", "error")
    assert p.install_btn.isEnabled() and p.title.property("state") == "bad"
    assert __version__


def test_home_tools_are_translated():
    QApplication.instance() or QApplication([])
    from ui.pages.home import TOOLS, ToolCard
    for key, icon, c1, c2 in TOOLS:
        assert "home_tool_" + key in S and "home_tool_" + key + "_d" in S
        ToolCard(key, icon, c1, c2)
    for k in ("greet_morning", "greet_afternoon", "greet_evening", "nav_update"):
        assert k in S


def test_install_command_has_no_cmd_quoting():
    """v1.8.0 bug: cmd.exe + start "" got its quotes escaped and Windows tried to open "\\\\"."""
    import subprocess
    from pathlib import Path
    from core import updater
    args = updater.install_command(Path(r"C:\Users\O'Neil\AppData\Local\Temp\TURBEX-update\TURBEX-Setup-1.8.1.exe"))
    assert args[0] == "powershell.exe" and "cmd.exe" not in args
    script = args[-1]
    assert "Start-Process -FilePath 'C:\\Users\\O''Neil\\AppData" in script
    assert f"-ArgumentList '{updater.SETUP_ARGS}'" in script and '"' not in script
    line = subprocess.list2cmdline(args)
    assert '\\"' not in line


def test_home_meters_and_stat_cards():
    QApplication.instance() or QApplication([])
    from ui.pages.home import METERS, STATS, LiveMeter, StatCard
    key, icon, color = METERS[0]
    m = LiveMeter(key, icon, color)
    m.set(42)
    assert m.state == "ok" and m.val.text() == "42%" and m.bar.value() == 42
    m.set(75)
    assert m.state == "warn"
    m.set(95)
    assert m.state == "bad" and m.property("state") == "bad"
    for attr, label, icon, c1, c2 in STATS:
        assert label in S
        c = StatCard(label, icon, c1, c2)
        c.set("7")
        assert c.value.text() == "7"
