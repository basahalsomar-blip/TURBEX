"""PC specs parsing, driver links, installed programs, winget table parsing, and both pages."""
import json

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from core import programs, sysinfo
from core.registry import FakeRegistry

SPECS = {
    "cpu": {"name": "Intel(R) Core(TM) Ultra 7 270K Plus", "maker": "GenuineIntel", "cores": 24, "threads": 24,
            "mhz": 3700},
    "os": {"name": "Microsoft Windows 11 Pro", "version": "10.0.26300", "build": "26300", "arch": "64-bit",
           "boot": "2026-12-22 10:00"},
    "pc": {"maker": "ASUS", "model": "System Product Name", "ram": 34359738368},
    "board": {"maker": "ASUSTeK COMPUTER INC.", "model": "TUF GAMING Z890-PLUS WIFI"},
    "bios": {"maker": "American Megatrends", "version": "3211", "date": "2026-07-28"},
    "gpus": {"name": "NVIDIA GeForce RTX 5070", "vendor": "NVIDIA", "driver": "32.0.16.2140", "date": "2026-11-21",
             "vram": 12884901888, "res": "2560x1440", "hz": 300},
    "mem": [{"size": 17179869184, "speed": 6400, "maker": "Kingston"},
            {"size": 17179869184, "speed": 6400, "maker": "Kingston"}],
    "disks": {"name": "Samsung SSD 990 PRO 2TB", "size": 2000398934016, "media": "SSD", "bus": "NVMe"},
    "vols": [{"letter": "C", "size": 1999000000000, "free": 900000000000, "fs": "NTFS"}],
}


def test_parse_specs_single_objects_and_lists():
    s = sysinfo.parse(json.dumps(SPECS))
    assert s.cpu["cores"] == 24
    assert len(s.gpus) == 1 and s.gpus[0].vram == 12884901888 and s.gpus[0].refresh == 300
    assert s.ram_total == 2 * 17179869184
    assert len(s.disks) == 1


def test_driver_links():
    s = sysinfo.parse(json.dumps(SPECS))
    assert sysinfo.gpu_driver_link(s.gpus[0]).vendor == "nvidia"
    assert sysinfo.cpu_driver_link(s.cpu).vendor == "intel"
    assert sysinfo.cpu_driver_link({"name": "AMD Ryzen 7 9800X3D", "maker": "AuthenticAMD"}).url == sysinfo.AMD_URL
    assert sysinfo.gpu_driver_link(sysinfo.Gpu(name="Radeon RX 9070 XT", vendor="Advanced Micro Devices")).vendor == "amd"
    assert sysinfo.gpu_driver_link(sysinfo.Gpu(name="Weird GPU")).url == sysinfo.WINDOWS_UPDATE


def test_fmt_bytes():
    assert sysinfo.fmt_bytes(12884901888) == "12 GB"
    assert sysinfo.fmt_bytes(0) == "0 B"


def test_list_programs_filters_updates_and_components():
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    reg = FakeRegistry({
        ("HKLM", base + r"\App1"): {"DisplayName": "Discord", "DisplayVersion": "1.0", "Publisher": "Discord Inc.",
                                    "UninstallString": r'"C:\x\Update.exe" --uninstall', "EstimatedSize": 1000,
                                    "InstallDate": "20261201"},
        ("HKLM", base + r"\Comp"): {"DisplayName": "Hidden", "SystemComponent": 1, "UninstallString": "x.exe"},
        ("HKLM", base + r"\KB"): {"DisplayName": "Update for Windows (KB5000001)", "UninstallString": "x.exe"},
        ("HKLM", base + r"\NoUn"): {"DisplayName": "No uninstaller"},
    })
    items = programs.list_programs(reg)
    assert [p.name for p in items] == ["Discord"]
    assert items[0].installed == "2026-12-01" and items[0].size_kb == 1000


def test_parse_winget_table():
    sample = ("   - \r \\ \r"
              "Name                 Id                  Version Available Source\n"
              "-----------------------------------------------------------------\n"
              "Epic Games Launcher  EpicGames.Launcher  0.1     1.3       winget\n"
              "1 upgrades available.\n")
    rows = programs.parse_table(sample)
    assert rows == [["Epic Games Launcher", "EpicGames.Launcher", "0.1", "1.3", "winget"]]


def test_match_updates():
    ps = [programs.Program("k", "Epic Games Launcher", "0.1", uninstall="x")]
    programs.match_updates(ps, [programs.Upgrade("Epic Games Launcher", "EpicGames.EpicGamesLauncher", "0.1", "1.3")])
    assert ps[0].update_id == "EpicGames.EpicGamesLauncher" and ps[0].update_to == "1.3"


def test_split_command():
    assert programs.split_command(r'"C:\Program Files\X\unins000.exe" /S') == (r"C:\Program Files\X\unins000.exe", "/S")
    assert programs.split_command(r"C:\Program Files\Y\uninstall.exe --x") == (r"C:\Program Files\Y\uninstall.exe", "--x")
    assert programs.split_command("MsiExec.exe /X{ABC}") == ("MsiExec.exe", "/X{ABC}")


class FakeCtl(QObject):
    toast = Signal(str, str)


def test_pages_build(tmp_path, monkeypatch):
    monkeypatch.setenv("TURBEX_HOME", str(tmp_path))
    QApplication.instance() or QApplication([])
    from ui.pages.programs import ProgramsPage
    from ui.pages.specs import SpecsPage
    sp = SpecsPage(FakeCtl())
    sp.show_specs(sysinfo.parse(json.dumps(SPECS)))
    assert sp.c_gpu.rows >= 3
    pp = ProgramsPage(FakeCtl())
    pp._listed([programs.Program("k", "Discord", "1.0", "Discord Inc.", uninstall="x", size_kb=10)])
    pp._checked([programs.Upgrade("Discord", "Discord.Discord", "1.0", "1.1")])
    assert pp.table.rowCount() == 1
    pp._set_view("updates")
    assert pp.table.rowCount() == 1
