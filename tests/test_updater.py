import hashlib
import io
import json

import pytest

from core import updater
from core.updater import Release, UpdateError, expected_sha256, is_newer, parse_release, parse_version, pick_asset


def test_version_compare():
    assert is_newer("v1.0.1", "1.0.0")
    assert is_newer("1.10.0", "1.9.9")
    assert not is_newer("1.0.0", "1.0.0")
    assert not is_newer("1.0.0-beta", "1.0.0")
    assert is_newer("1.0.0", "1.0.0-beta")
    assert parse_version("2") == (2, 0, 0, 1)


def test_asset_and_checksum_selection():
    data = {"tag_name": "v1.2.0", "name": "1.2", "body": "notes", "html_url": "u", "assets": [
        {"name": "Setup.exe.sha256", "browser_download_url": "https://x/s.sha256", "size": 80},
        {"name": "Setup.exe", "browser_download_url": "https://x/Setup.exe", "size": 1000}]}
    r = parse_release(data)
    assert r.version == "1.2.0" and r.asset_name == "Setup.exe" and r.sha256_url == "https://x/s.sha256"
    assert parse_release({**data, "prerelease": True}) is None
    assert pick_asset([{"name": "notes.txt"}]) is None
    h = "a" * 64
    assert expected_sha256(h, "Setup.exe") == h
    assert expected_sha256(f"{h}  Setup.exe\n{'b' * 64}  Other.exe", "Setup.exe") == h
    assert expected_sha256(f"{'b' * 64}  Other.exe", "Setup.exe") is None


def test_bilingual_notes():
    from core.updater import notes_for
    text = "v2\n<!-- en -->\n- Faster scan\n<!-- ar -->\n- فحص أسرع"
    assert notes_for(text, "ar") == "v2\n\n- فحص أسرع"
    assert notes_for(text, "en") == "v2\n\n- Faster scan"
    assert notes_for("- plain", "ar") == "- plain"


def test_invalid_repo():
    with pytest.raises(UpdateError) as e:
        updater.check("not a repo")
    assert e.value.key == "upd_err_repo"


class _Resp(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers or {}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_net(monkeypatch, files):
    def urlopen(req, timeout=0):
        url = req.full_url if hasattr(req, "full_url") else req
        return _Resp(files[url], {"Content-Length": str(len(files[url]))})
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)


def test_check_and_verified_download(monkeypatch, tmp_path):
    payload = b"MZ fake installer" * 1000
    digest = hashlib.sha256(payload).hexdigest()
    api = updater.API.format(repo="me/turbex")
    rel_json = {"tag_name": "v9.0.0", "name": "9", "body": "", "html_url": "h", "assets": [
        {"name": "Setup.exe", "browser_download_url": "https://dl/Setup.exe", "size": len(payload)},
        {"name": "Setup.exe.sha256", "browser_download_url": "https://dl/sha", "size": 70}]}
    files = {api: json.dumps(rel_json).encode(), "https://dl/Setup.exe": payload,
             "https://dl/sha": f"{digest}  Setup.exe".encode()}
    _fake_net(monkeypatch, files)
    rel = updater.check("me/turbex", current="1.0.0")
    assert rel and rel.version == "9.0.0"
    assert updater.check("me/turbex", current="9.0.0") is None
    seen = []
    path = updater.download(rel, progress=lambda d, t: seen.append((d, t)), dest_dir=tmp_path)
    assert path.read_bytes() == payload and seen[-1][0] == len(payload)


def test_tampered_download_is_deleted(monkeypatch, tmp_path):
    rel = Release("9.0.0", "v9.0.0", "9", "", "", "Setup.exe", "https://dl/Setup.exe", 5, "https://dl/sha", "")
    _fake_net(monkeypatch, {"https://dl/Setup.exe": b"EVIL!", "https://dl/sha": ("c" * 64).encode()})
    with pytest.raises(UpdateError) as e:
        updater.download(rel, dest_dir=tmp_path)
    assert e.value.key == "upd_err_checksum"
    assert list(tmp_path.iterdir()) == []


def test_release_without_checksum_is_refused(tmp_path):
    rel = Release("9.0.0", "v9.0.0", "9", "", "", "Setup.exe", "https://dl/Setup.exe", 5, None, "")
    with pytest.raises(UpdateError) as e:
        updater.download(rel, dest_dir=tmp_path)
    assert e.value.key == "upd_err_no_checksum"
