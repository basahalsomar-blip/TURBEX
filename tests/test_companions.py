from core.companions import COMPANIONS, find
from core.registry import Registry

TM = next(c for c in COMPANIONS if c.id == "tweakermaker")


class FakeReg(Registry):
    def __init__(self, entries):
        self.entries = entries

    def uninstall_entries(self):
        return self.entries


def test_found_from_uninstall_entry(tmp_path):
    exe = tmp_path / "Somewhere" / "TweakerMaker.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"x")
    reg = FakeReg([{"_key": "TweakerMaker", "_hive": "HKCU", "DisplayName": "Tweaker Maker",
                    "UninstallString": f'"{exe}" --uninstall'}])
    assert find(TM, reg, str(tmp_path / "none")) == str(exe)


def test_found_in_default_folder(tmp_path):
    exe = tmp_path / "Programs" / "TweakerMaker" / "TweakerMaker.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"x")
    assert find(TM, FakeReg([]), str(tmp_path)) == str(exe)


def test_not_installed_when_entry_points_to_missing_file(tmp_path):
    reg = FakeReg([{"_key": "TweakerMaker", "DisplayIcon": str(tmp_path / "gone" / "TweakerMaker.exe")}])
    assert find(TM, reg, str(tmp_path)) is None


def test_other_apps_ignored(tmp_path):
    exe = tmp_path / "TweakerMaker.exe"
    exe.write_bytes(b"x")
    reg = FakeReg([{"_key": "SomethingElse", "DisplayName": "Other", "DisplayIcon": str(exe)}])
    assert find(TM, reg, str(tmp_path / "none")) is None


def test_page_is_official_releases():
    assert TM.page == "https://github.com/tmesa-dev/TweakerMaker/releases/latest"
