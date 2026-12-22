"""Game Boost: real, documented Windows settings applied while a game runs, all reversible.

What it does (each one can be switched on/off globally and per game):
  priority  - raises the game's process priority (High / Above normal) once its process appears.
              Priority ends with the process; nothing to undo.
  power     - switches to the "Ultimate/High performance" power plan for the session and restores
              the previous plan afterwards. PCs that only have "Balanced" (modern standby laptops)
              get the "Best performance" power mode instead, also restored afterwards.
  gpu       - Windows graphics preference "High performance" for the game's exe
              (HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences, same as Settings > Display > Graphics).
  fso       - disables fullscreen optimizations for the game's exe (AppCompatFlags\\Layers, same as the
              exe's Properties > Compatibility checkbox).
  close_bg  - closes the background apps the user listed, and reopens them after the session.
Global:     Windows Game Mode switch (HKCU\\Software\\Microsoft\\GameBar).

TURBEX records the original value of every registry entry it changes (setting "boost_backup"), so
"Undo" puts back exactly what was there before. No admin rights are needed for any of this.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger(__name__)

GPU_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"
FSO_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
GAMEBAR_KEY = r"Software\Microsoft\GameBar"
FSO_FLAG = "DISABLEDXMAXIMIZEDWINDOWEDMODE"

ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
OVERLAY_BEST = "ded574b5-45a0-4f42-8737-46345c09c238"
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

# helpers that live next to games but are not the game
_SKIP_EXE = re.compile(r"crash|report|unins|setup|redist|vc_?redist|dxsetup|directx|dotnet|easyanticheat_setup|"
                       r"updater|helper|cefprocess|webhelper", re.I)


# ------------------------------------------------------------------ registry (HKCU only)
class Reg:
    """Minimal HKCU string-value store. Tests use FakeReg."""

    def get(self, key: str, name: str) -> Optional[str]:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                return str(winreg.QueryValueEx(k, name)[0])
        except OSError:
            return None

    def set(self, key: str, name: str, value: str) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

    def delete(self, key: str, name: str) -> None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
        except OSError:
            pass

    def get_dword(self, key: str, name: str) -> Optional[int]:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                return int(winreg.QueryValueEx(k, name)[0])
        except (OSError, ValueError):
            return None

    def set_dword(self, key: str, name: str, value: int) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, int(value))


class FakeReg(Reg):
    def __init__(self):
        self.d: dict = {}

    def get(self, key, name):
        v = self.d.get((key, name))
        return None if v is None else str(v)

    def set(self, key, name, value):
        self.d[(key, name)] = value

    def delete(self, key, name):
        self.d.pop((key, name), None)

    def get_dword(self, key, name):
        v = self.d.get((key, name))
        return None if v is None else int(v)

    def set_dword(self, key, name, value):
        self.d[(key, name)] = int(value)


# ------------------------------------------------------------------ options
@dataclass
class BoostOptions:
    priority: str = "high"          # "high" | "above_normal" | "" (off)
    power: bool = True
    gpu: bool = True
    fso: bool = False
    close_bg: bool = False
    bg_apps: list = field(default_factory=list)      # process names, e.g. ["Discord.exe"]
    reopen_bg: bool = True

    @property
    def any(self) -> bool:
        return bool(self.priority or self.power or self.gpu or self.fso or (self.close_bg and self.bg_apps))


# Per-game profiles. Each game picks one (or "auto" = the suggestion below).
#   gpu      - graphics-heavy games (Call of Duty, Cyberpunk...): strong GPU + exclusive fullscreen path
#   fps      - frame-rate / CPU-bound games (Forza, Valorant, CS2...): top CPU priority, performance
#              power plan, background apps closed, fullscreen optimizations off
#   balanced - light touch: graphics card choice + slightly higher priority
PROFILES = {
    "gpu": dict(priority="above_normal", power=True, gpu=True, fso=True, close_bg=False),
    "fps": dict(priority="high", power=True, gpu=True, fso=True, close_bg=True),
    "balanced": dict(priority="above_normal", power=False, gpu=True, fso=False, close_bg=False),
}
PROFILE_IDS = ("auto", "gpu", "fps", "balanced", "custom", "off")

_FPS_TITLES = re.compile(
    r"forza|valorant|counter[- ]?strike|\bcs2\b|\bcs:?go\b|fortnite|apex|overwatch|rocket league|rainbow six|"
    r"\bsiege\b|league of legends|dota|\bf1\b|assetto|trackmania|beamng|need for speed|the crew|dirt|"
    r"\bwrc\b|grid|stumble|fall guys|pubg|marvel rivals|the finals|deadlock|osu|minecraft|roblox|"
    r"street fighter|tekken|mortal kombat", re.I)
_GPU_TITLES = re.compile(
    r"call of duty|warzone|battlefield|cyberpunk|red dead|grand theft auto|\bgta\b|alan wake|hogwarts|"
    r"starfield|elden ring|flight simulator|witcher|assassin'?s creed|black myth|stalker|s\.t\.a\.l\.k\.e\.r|"
    r"dragon'?s dogma|monster hunter|resident evil|ghost of|god of war|horizon|spider-man|"
    r"the last of us|indiana jones|doom|metro|far cry|ark|dayz|rust\b|star citizen", re.I)
_FPS_CATS = {"racing", "fps", "multiplayer", "competitive", "sports", "fighting"}


def suggest_profile(title: str, categories=()) -> Optional[str]:
    """Best-guess profile from the game's title / categories. None = no specific need known."""
    if _FPS_TITLES.search(title or ""):
        return "fps"
    if _GPU_TITLES.search(title or ""):
        return "gpu"
    cats = {c.lower() for c in categories or ()}
    if "racing" in cats or "fps" in cats:
        return "fps"
    if cats & _FPS_CATS:
        return "fps"
    return None


def effective_profile(settings_get: Callable, gs, title: str = "", categories=()) -> str:
    mode = getattr(gs, "boost_mode", "auto") or "auto"
    if mode not in PROFILE_IDS:
        mode = "auto"
    if mode == "auto":
        mode = suggest_profile(title, categories) or settings_get("boost_default_profile") or "balanced"
    return mode


def resolve(settings_get: Callable, gs, title: str = "", categories=()) -> Optional[BoostOptions]:
    """Effective options for a game, or None when boosting is off for it."""
    if not settings_get("boost_enabled"):
        return None
    profile = effective_profile(settings_get, gs, title, categories)
    if profile == "off":
        return None
    if profile == "custom":
        base = dict(priority=gs.boost_priority if gs.boost_priority is not None else "high",
                    power=bool(gs.boost_power), gpu=bool(gs.boost_gpu), fso=bool(gs.boost_fso),
                    close_bg=bool(gs.boost_close_bg))
    else:
        base = dict(PROFILES.get(profile, PROFILES["balanced"]))
    opts = BoostOptions(**base, bg_apps=list(settings_get("boost_bg_apps") or []),
                        reopen_bg=bool(settings_get("boost_reopen_bg")))
    return opts if opts.any else None


# ------------------------------------------------------------------ per-exe registry tweaks
class ExeTweaks:
    """GPU preference / fullscreen optimizations per exe, with exact undo."""

    def __init__(self, reg: Reg, load_backup: Callable[[], dict], save_backup: Callable[[dict], None]):
        self.reg, self._load, self._save = reg, load_backup, save_backup

    def _backup(self) -> dict:
        b = self._load() or {}
        b.setdefault("gpu", {})
        b.setdefault("fso", {})
        return b

    def apply_gpu(self, exe: str) -> bool:
        b = self._backup()
        cur = self.reg.get(GPU_KEY, exe)
        if cur and "GpuPreference=2" in cur:
            return False
        if exe not in b["gpu"]:
            b["gpu"][exe] = cur          # None = there was no value
            self._save(b)
        new = re.sub(r"GpuPreference=\d;?", "", cur or "") + "GpuPreference=2;"
        self.reg.set(GPU_KEY, exe, new)
        return True

    def apply_fso(self, exe: str) -> bool:
        b = self._backup()
        cur = self.reg.get(FSO_KEY, exe)
        if cur and FSO_FLAG in cur.split():
            return False
        if exe not in b["fso"]:
            b["fso"][exe] = cur
            self._save(b)
        parts = (cur or "").split()
        if not parts or parts[0] != "~":
            parts = ["~"] + parts
        parts.append(FSO_FLAG)
        self.reg.set(FSO_KEY, exe, " ".join(parts))
        return True

    def revert(self, exes=None, kinds=("gpu", "fso")) -> int:
        """Put back the original values (all exes, or only the given ones). Returns how many."""
        b = self._backup()
        n = 0
        for kind in kinds:
            key = GPU_KEY if kind == "gpu" else FSO_KEY
            for exe in list(b[kind]):
                if exes is not None and exe not in exes:
                    continue
                orig = b[kind].pop(exe)
                if orig is None:
                    self.reg.delete(key, exe)
                else:
                    self.reg.set(key, exe, orig)
                n += 1
        self._save(b)
        return n

    def changed(self) -> dict:
        b = self._backup()
        return {"gpu": list(b["gpu"]), "fso": list(b["fso"])}


# ------------------------------------------------------------------ Game Mode
def game_mode_enabled(reg: Reg) -> bool:
    v = reg.get_dword(GAMEBAR_KEY, "AutoGameModeEnabled")
    return v is None or v == 1          # Windows default is on


def set_game_mode(reg: Reg, on: bool) -> None:
    reg.set_dword(GAMEBAR_KEY, "AutoGameModeEnabled", 1 if on else 0)
    reg.set_dword(GAMEBAR_KEY, "AllowAutoGameMode", 1 if on else 0)


# ------------------------------------------------------------------ power
class Power:
    """Power plan via powercfg; falls back to the Windows 10/11 power mode overlay."""

    def __init__(self, run: Optional[Callable] = None):
        self._run = run or self._powercfg

    @staticmethod
    def _powercfg(*args) -> str:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        r = subprocess.run(["powercfg", *args], capture_output=True, text=True, creationflags=flags, timeout=15)
        if r.returncode != 0:
            raise OSError(r.stderr.strip() or f"powercfg exit {r.returncode}")
        return r.stdout

    def active(self) -> Optional[str]:
        m = _GUID.search(self._run("/getactivescheme"))
        return m.group().lower() if m else None

    def schemes(self) -> list:
        return [g.lower() for g in _GUID.findall(self._run("/list"))]

    def best_scheme(self) -> Optional[str]:
        s = self.schemes()
        for g in (ULTIMATE, HIGH_PERF):
            if g in s:
                return g
        return None

    def set_scheme(self, guid: str) -> None:
        self._run("/setactive", guid)

    # overlay ("power mode" slider) - powrprof exports, Windows 10 1709+
    @staticmethod
    def get_overlay() -> Optional[str]:
        if sys.platform != "win32":
            return None
        import ctypes
        import uuid
        g = (ctypes.c_byte * 16)()
        try:
            if ctypes.windll.powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(g)) != 0:
                return None
        except (AttributeError, OSError):
            return None
        return str(uuid.UUID(bytes_le=bytes(bytearray(g))))

    @staticmethod
    def set_overlay(guid: str) -> bool:
        if sys.platform != "win32":
            return False
        import ctypes
        import uuid
        raw = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
        try:
            return ctypes.windll.powrprof.PowerSetActiveOverlayScheme(raw) == 0
        except (AttributeError, OSError):
            return False


class PowerBoost:
    """Reference-counted: the plan is restored when the last boosted game ends.
    The original plan is also saved in settings ("boost_power_restore") so a crash can't leave it on."""

    def __init__(self, power: Power, get_setting: Callable, set_setting: Callable):
        self.p, self.get, self.set = power, get_setting, set_setting
        self.lock = threading.Lock()
        self.users = 0

    def acquire(self) -> Optional[str]:
        """Returns 'scheme' / 'overlay' / None (not available)."""
        with self.lock:
            self.users += 1
            if self.users > 1:
                return (self.get("boost_power_restore") or {}).get("kind")
            try:
                best = self.p.best_scheme()
                cur = self.p.active()
                if best and cur and best != cur:
                    self.set("boost_power_restore", {"kind": "scheme", "guid": cur})
                    self.p.set_scheme(best)
                    return "scheme"
                if best and cur == best:
                    return "scheme"           # already on a performance plan
                ov = self.p.get_overlay()
                if ov is not None and ov != OVERLAY_BEST and self.p.set_overlay(OVERLAY_BEST):
                    self.set("boost_power_restore", {"kind": "overlay", "guid": ov})
                    return "overlay"
            except Exception as e:
                log.warning("power boost unavailable: %s", e)
            return None

    def release(self) -> None:
        with self.lock:
            self.users = max(0, self.users - 1)
            if self.users == 0:
                self.restore()

    def restore(self) -> None:
        r = self.get("boost_power_restore")
        if not r:
            return
        try:
            if r.get("kind") == "scheme":
                self.p.set_scheme(r["guid"])
            elif r.get("kind") == "overlay":
                self.p.set_overlay(r["guid"])
            log.info("power plan restored (%s)", r)
        except Exception as e:
            log.warning("could not restore power plan: %s", e)
        self.set("boost_power_restore", None)


# ------------------------------------------------------------------ processes
PRIORITY_CLASSES = {"high": 0x00000080, "above_normal": 0x00008000}


def set_priority(proc, level: str) -> bool:
    import psutil
    cls = PRIORITY_CLASSES.get(level)
    if not cls:
        return False
    try:
        if sys.platform == "win32":
            proc.nice(cls)
        else:
            proc.nice(-5 if level == "high" else -2)
        return True
    except (psutil.Error, OSError) as e:
        log.info("priority not changed for pid %s: %s", getattr(proc, "pid", "?"), e)
        return False


def close_apps(names: list) -> list:
    """Close the user-listed background apps. Returns their exe paths (to reopen later)."""
    import psutil
    wanted = {n.strip().lower() for n in names if n.strip()}
    if not wanted:
        return []
    me = os.getpid()
    reopen, procs = [], []
    for p in psutil.process_iter(["name", "exe"]):
        if p.pid == me or (p.info.get("name") or "").lower() not in wanted:
            continue
        procs.append(p)
        exe = p.info.get("exe")
        if exe and exe not in reopen:
            reopen.append(exe)
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=5)
    log.info("closed background apps for game: %s", [p.info.get("name") for p in procs])
    return reopen


def reopen_apps(exes: list) -> None:
    for exe in exes:
        if exe and Path(exe).exists():
            try:
                flags = (subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008) if sys.platform == "win32" else 0
                subprocess.Popen([exe], cwd=str(Path(exe).parent), creationflags=flags, close_fds=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                log.warning("could not reopen %s: %s", exe, e)


def is_game_exe(path: str) -> bool:
    return path.lower().endswith(".exe") and not _SKIP_EXE.search(Path(path).name)


# ------------------------------------------------------------------ one boosted session
class BoostSession:
    """Created by the launcher for one game launch."""

    def __init__(self, opts: BoostOptions, tweaks: ExeTweaks, power: PowerBoost,
                 remember_exes: Callable[[list], None]):
        self.o, self.tweaks, self.power = opts, tweaks, power
        self.remember = remember_exes
        self.applied: list = []          # i18n keys of what is active, for the UI
        self._boosted_pids: set = set()
        self._seen_exes: set = set()
        self._reopen: list = []
        self._power_on = False

    def before_launch(self, exes: list) -> None:
        for exe in {e for e in exes if e and is_game_exe(e)}:
            self._exe_tweaks(exe)
        if self.o.close_bg and self.o.bg_apps:
            closed = close_apps(self.o.bg_apps)
            if self.o.reopen_bg:
                self._reopen = closed
            if closed:
                self.applied.append("boost_applied_bg")
        if self.o.power:
            kind = self.power.acquire()
            self._power_on = True
            if kind:
                self.applied.append("boost_applied_power")
        if self.o.gpu and "boost_applied_gpu" not in self.applied:
            self.applied.append("boost_applied_gpu")
        if self.o.fso and "boost_applied_fso" not in self.applied:
            self.applied.append("boost_applied_fso")
        if self.o.priority:
            self.applied.append("boost_applied_priority")

    def _exe_tweaks(self, exe: str) -> None:
        try:
            if self.o.gpu:
                self.tweaks.apply_gpu(exe)
            if self.o.fso:
                self.tweaks.apply_fso(exe)
        except OSError as e:
            log.warning("exe tweak failed for %s: %s", exe, e)

    def on_processes(self, procs: list) -> None:
        """Called by the session tracker with the game's live processes."""
        new_exes = []
        for p in procs:
            if p.pid in self._boosted_pids:
                continue
            self._boosted_pids.add(p.pid)
            try:
                exe = p.exe()
            except Exception:
                exe = ""
            if exe and not is_game_exe(exe):
                continue
            if self.o.priority:
                set_priority(p, self.o.priority)
            if exe and exe not in self._seen_exes:
                self._seen_exes.add(exe)
                new_exes.append(exe)
                self._exe_tweaks(exe)       # takes effect from the next launch if the game was already running
        if new_exes:
            self.remember(new_exes)

    def end(self) -> None:
        if self._power_on:
            self._power_on = False
            self.power.release()
        if self._reopen:
            reopen_apps(self._reopen)
            self._reopen = []
