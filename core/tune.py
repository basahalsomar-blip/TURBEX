"""Gamer account safety checklist and the programs that start with Windows."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# (key, url to the right settings page)
ACCOUNT_STEPS = (
    ("steam_guard", "https://store.steampowered.com/twofactor/manage"),
    ("epic_2fa", "https://www.epicgames.com/account/password"),
    ("discord_2fa", "https://discord.com/channels/@me"),
    ("email_2fa", "https://myaccount.google.com/security"),
    ("xbox_2fa", "https://account.microsoft.com/security"),
    ("unique_pw", "https://haveibeenpwned.com/"),
    ("pw_manager", "https://bitwarden.com/"),
    ("recovery", "https://account.microsoft.com/security"),
)


def load_checks(settings) -> set:
    if settings is None:
        return set()
    try:
        v = json.loads(settings.get("account_checks") or "[]")
    except (TypeError, ValueError):
        return set()
    keys = {k for k, _ in ACCOUNT_STEPS}
    return {x for x in v if x in keys} if isinstance(v, list) else set()


def save_checks(settings, done: set):
    if settings is None:
        return
    settings.set("account_checks", json.dumps(sorted(done)))


def account_score(done: set) -> int:
    return round(100 * len(done) / len(ACCOUNT_STEPS))


# ------------------------------------------------------------------------------- startup programs
RUN_KEYS = (("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"),
            ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run"),
            ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"))


def _exe_name(command: str) -> str:
    c = (command or "").strip()
    if c.startswith('"'):
        c = c[1:].split('"', 1)[0]
    else:
        low = c.lower()
        i = low.find(".exe")
        c = c[:i + 4] if i >= 0 else c.split(" ", 1)[0]
    return os.path.basename(c)


def startup_items(reg_values=None, folders=None) -> list:
    """[{"name", "exe", "where"}] programs that start with Windows (Run keys + Startup folders)."""
    out, seen = [], set()
    if reg_values is None:
        reg_values = _read_run_keys()
    for where, name, cmd in reg_values:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            out.append({"name": name, "exe": _exe_name(cmd), "where": where})
    if folders is None:
        folders = _startup_folders()
    for f in folders:
        try:
            for e in os.scandir(f):
                if e.is_file() and not e.name.lower().endswith(".ini"):
                    name = Path(e.name).stem
                    if name.lower() not in seen:
                        seen.add(name.lower())
                        out.append({"name": name, "exe": e.name, "where": "folder"})
        except OSError:
            continue
    return sorted(out, key=lambda x: x["name"].lower())


def _read_run_keys() -> list:
    if sys.platform != "win32":
        return []
    import winreg
    roots = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    vals = []
    for hive, path in RUN_KEYS:
        try:
            with winreg.OpenKey(roots[hive], path) as k:
                i = 0
                while True:
                    try:
                        name, val, _t = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    vals.append((hive, name, str(val)))
                    i += 1
        except OSError:
            continue
    return vals


def _startup_folders() -> list:
    out = []
    for env, rel in (("APPDATA", r"Microsoft\Windows\Start Menu\Programs\Startup"),
                     ("PROGRAMDATA", r"Microsoft\Windows\Start Menu\Programs\Startup")):
        base = os.environ.get(env)
        if base and os.path.isdir(os.path.join(base, rel)):
            out.append(os.path.join(base, rel))
    return out
