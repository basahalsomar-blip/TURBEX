import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.env import ScanEnv  # noqa: E402
from core.registry import FakeRegistry  # noqa: E402
from database.db import Database  # noqa: E402


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    d.set_setting("boost_enabled", False)   # tests never touch the real power plan / registry
    yield d
    d.close()


@pytest.fixture
def make_env(tmp_path):
    def _make(reg=None, drives=None):
        pd = tmp_path / "ProgramData"
        pf = tmp_path / "PF"
        pf86 = tmp_path / "PF86"
        for p in (pd, pf, pf86):
            p.mkdir(exist_ok=True)
        return ScanEnv(registry=FakeRegistry(reg or {}), program_data=pd, program_files=pf, program_files_x86=pf86,
                       appdata=tmp_path / "AppData", local_appdata=tmp_path / "Local", drives=drives or [])
    return _make


def touch(p: Path, data: str | bytes = "x" * 10):
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        p.write_bytes(data)
    else:
        p.write_text(data, encoding="utf-8")
    return p
