"""Performance page tweaks: documented Windows settings, each with a risk level, all reversible.

The catalog is the Tweaker Maker catalog (assets/tweaks/catalog.json, format "tweaker-maker-tweaks")
plus a few TURBEX-only tweaks defined below. Supported action types:

  reg       - a registry value (HKCU/HKLM); "only_if_key_exists" skips it when the key is absent
  reg_key   - creates a key with an empty default value (classic context menu); undo deletes it
  service   - a service start type (stored in HKLM\\SYSTEM\\CurrentControlSet\\Services\\<name>\\Start)
  fsutil    - "disablelastaccess" (NtfsDisableLastAccessUpdate in the registry)
  powerplan - duplicates the built-in Ultimate/High performance plan and activates it
  dns       - sets IPv4 DNS servers on the connected adapters
  tasks     - disables scheduled tasks

Before anything is changed its original state is saved to tweaks_backup.json in the data folder,
so "Undo" puts back exactly what was there. HKLM / service / DNS / task tweaks need admin rights.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger(__name__)

CATEGORIES = ("games", "performance", "network", "privacy", "windows", "visual")
RISKS = ("low", "medium", "high")
RESTARTS = ("none", "explorer", "logoff", "reboot", "shutdown")

DWORD = "dword"
SZ = "sz"
_MISSING = object()
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


# ================================================================== registry store
class Store:
    """Registry access. get() returns _MISSING when the value does not exist."""

    def get(self, hive, key, name): raise NotImplementedError
    def set(self, hive, key, name, kind, value): raise NotImplementedError
    def delete(self, hive, key, name): raise NotImplementedError
    def subkeys(self, hive, key) -> list: raise NotImplementedError
    def key_exists(self, hive, key) -> bool: raise NotImplementedError
    def create_key(self, hive, key) -> None: raise NotImplementedError
    def delete_tree(self, hive, key) -> None: raise NotImplementedError


class WinStore(Store):
    def __init__(self):
        import winreg
        self.w = winreg
        self.hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}

    def _open(self, hive, key, access):
        return self.w.OpenKey(self.hives[hive], key, 0, access | self.w.KEY_WOW64_64KEY)

    def get(self, hive, key, name):
        try:
            with self._open(hive, key, self.w.KEY_READ) as k:
                return self.w.QueryValueEx(k, name)[0]
        except OSError:
            return _MISSING

    def set(self, hive, key, name, kind, value):
        w = self.w
        with w.CreateKeyEx(self.hives[hive], key, 0, w.KEY_SET_VALUE | w.KEY_WOW64_64KEY) as k:
            if kind == DWORD:
                w.SetValueEx(k, name, 0, w.REG_DWORD, int(value) & 0xFFFFFFFF)
            else:
                w.SetValueEx(k, name, 0, w.REG_SZ, str(value))

    def delete(self, hive, key, name):
        try:
            with self._open(hive, key, self.w.KEY_SET_VALUE) as k:
                self.w.DeleteValue(k, name)
        except FileNotFoundError:
            pass

    def subkeys(self, hive, key):
        out = []
        try:
            with self._open(hive, key, self.w.KEY_READ) as k:
                i = 0
                while True:
                    try:
                        out.append(self.w.EnumKey(k, i))
                    except OSError:
                        break
                    i += 1
        except OSError:
            pass
        return out

    def key_exists(self, hive, key):
        try:
            with self._open(hive, key, self.w.KEY_READ):
                return True
        except OSError:
            return False

    def create_key(self, hive, key):
        w = self.w
        w.CreateKeyEx(self.hives[hive], key, 0, w.KEY_SET_VALUE | w.KEY_WOW64_64KEY).Close()

    def delete_tree(self, hive, key):
        for sk in self.subkeys(hive, key):
            self.delete_tree(hive, key + "\\" + sk)
        try:
            self.w.DeleteKeyEx(self.hives[hive], key, self.w.KEY_WOW64_64KEY, 0)
        except FileNotFoundError:
            pass


class FakeStore(Store):
    """In-memory store for tests. readonly_hives raises PermissionError on writes (non-admin).
    Data: {(hive, key, name): value}; a name of "" is the key's default value."""

    def __init__(self, data: Optional[dict] = None, readonly_hives=(), keys=()):
        self.data = {(h, k.lower(), n): v for (h, k, n), v in (data or {}).items()}
        self.keys = {(h, k.lower()) for h, k in keys}
        self.readonly = set(readonly_hives)

    def _w(self, hive):
        if hive in self.readonly:
            raise PermissionError("access denied")

    def get(self, hive, key, name):
        return self.data.get((hive, key.lower(), name), _MISSING)

    def set(self, hive, key, name, kind, value):
        self._w(hive)
        self.keys.add((hive, key.lower()))
        self.data[(hive, key.lower(), name)] = int(value) & 0xFFFFFFFF if kind == DWORD else str(value)

    def delete(self, hive, key, name):
        self._w(hive)
        self.data.pop((hive, key.lower(), name), None)

    def subkeys(self, hive, key):
        prefix = key.lower().rstrip("\\") + "\\"
        out = []
        for h, k in list(self.keys) + [(h, k) for (h, k, _n) in self.data]:
            if h == hive and k.startswith(prefix):
                part = k[len(prefix):].split("\\")[0]
                if part not in out:
                    out.append(part)
        return out

    def key_exists(self, hive, key):
        k = key.lower()
        return (hive, k) in self.keys or any(h == hive and kk == k for (h, kk, _n) in self.data) or \
            bool(self.subkeys(hive, key))

    def create_key(self, hive, key):
        self._w(hive)
        self.keys.add((hive, key.lower()))

    def delete_tree(self, hive, key):
        self._w(hive)
        k = key.lower()
        self.keys = {(h, kk) for h, kk in self.keys if not (h == hive and (kk == k or kk.startswith(k + "\\")))}
        self.data = {(h, kk, n): v for (h, kk, n), v in self.data.items()
                     if not (h == hive and (kk == k or kk.startswith(k + "\\")))}


# ================================================================== system commands
class Runner:
    """Power plans, DNS and scheduled tasks. Tests use FakeRunner."""

    def active_scheme(self) -> Optional[str]: raise NotImplementedError
    def duplicate_scheme(self, guid: str) -> Optional[str]: raise NotImplementedError
    def set_scheme(self, guid: str) -> None: raise NotImplementedError
    def delete_scheme(self, guid: str) -> None: raise NotImplementedError
    def dns_adapters(self) -> list: raise NotImplementedError       # [{"i": ifIndex, "g": "{guid}", "s": [servers]}]
    def dns_set(self, index: int, servers: Optional[list]) -> None: raise NotImplementedError  # None = automatic
    def task_enabled(self, path: str) -> Optional[bool]: raise NotImplementedError  # None = task missing
    def task_set(self, path: str, enabled: bool) -> None: raise NotImplementedError


_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class WinRunner(Runner):
    def _run(self, args, check=True, timeout=60):
        r = subprocess.run(args, capture_output=True, text=True, creationflags=_NO_WINDOW, timeout=timeout,
                           encoding="utf-8", errors="replace")
        if check and r.returncode != 0:
            msg = (r.stderr or r.stdout or "").strip()
            if "denied" in msg.lower() or r.returncode == 5:
                raise PermissionError(msg)
            raise OSError(msg or f"{args[0]} failed ({r.returncode})")
        return r

    def _ps(self, script, check=True):
        return self._run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=check)

    def active_scheme(self):
        m = _GUID.search(self._run(["powercfg", "/getactivescheme"]).stdout)
        return m.group(0).lower() if m else None

    def duplicate_scheme(self, guid):
        r = self._run(["powercfg", "-duplicatescheme", guid], check=False)
        m = _GUID.search(r.stdout or "") if r.returncode == 0 else None
        return m.group(0).lower() if m else None

    def set_scheme(self, guid):
        self._run(["powercfg", "/setactive", guid])

    def delete_scheme(self, guid):
        self._run(["powercfg", "/delete", guid], check=False)

    def dns_adapters(self):
        script = ("Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | ForEach-Object { "
                  "$d = Get-DnsClientServerAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue; "
                  "[pscustomobject]@{i=$_.ifIndex; g=$_.InterfaceGuid; s=@($d.ServerAddresses)} } | ConvertTo-Json -Compress")
        out = (self._ps(script, check=False).stdout or "").strip()
        if not out:
            return []
        try:
            data = json.loads(out)
        except ValueError:
            return []
        return data if isinstance(data, list) else [data]

    def dns_set(self, index, servers):
        if servers:
            addrs = ",".join(f"'{s}'" for s in servers if re.fullmatch(r"[0-9a-fA-F.:]+", s))
            self._ps(f"Set-DnsClientServerAddress -InterfaceIndex {int(index)} -ServerAddresses ({addrs})")
        else:
            self._ps(f"Set-DnsClientServerAddress -InterfaceIndex {int(index)} -ResetServerAddresses")
        self._run(["ipconfig", "/flushdns"], check=False)

    def task_enabled(self, path):
        r = self._run(["schtasks", "/Query", "/TN", path, "/FO", "CSV", "/NH"], check=False)
        if r.returncode != 0:
            return None
        return "disabled" not in (r.stdout or "").lower()

    def task_set(self, path, enabled):
        self._run(["schtasks", "/Change", "/TN", path, "/ENABLE" if enabled else "/DISABLE"])


class FakeRunner(Runner):
    def __init__(self, scheme="balanced-guid", adapters=None, tasks=None):
        self.scheme = scheme
        self.schemes = {scheme}
        self.adapters = adapters if adapters is not None else []
        self.tasks = dict(tasks or {})
        self._n = 0

    def active_scheme(self): return self.scheme

    def duplicate_scheme(self, guid):
        self._n += 1
        g = f"copy-{self._n}"
        self.schemes.add(g)
        return g

    def set_scheme(self, guid): self.scheme = guid
    def delete_scheme(self, guid): self.schemes.discard(guid)
    def dns_adapters(self): return [dict(a, s=list(a["s"])) for a in self.adapters]

    def dns_set(self, index, servers):
        for a in self.adapters:
            if a["i"] == index:
                a["s"] = list(servers) if servers else list(a.get("dhcp", []))

    def task_enabled(self, path): return self.tasks.get(path)
    def task_set(self, path, enabled): self.tasks[path] = enabled


# ================================================================== PC facts
@dataclass
class Env:
    build: int = 0
    edition: str = ""
    ram_kb: int = 0
    gpus: list = field(default_factory=list)

    @staticmethod
    def detect(store: Store) -> "Env":
        e = Env()
        try:
            e.build = int(getattr(sys, "getwindowsversion")().build) if sys.platform == "win32" else 0
        except Exception:
            pass
        cv = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        ed = store.get("HKLM", cv, "EditionID")
        e.edition = "" if ed is _MISSING else str(ed)
        try:
            import psutil
            e.ram_kb = int(psutil.virtual_memory().total // 1024)
        except Exception:
            pass
        cls = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for sk in store.subkeys("HKLM", cls):
            d = store.get("HKLM", cls + "\\" + sk, "DriverDesc")
            if d is not _MISSING:
                e.gpus.append(str(d))
        return e


def requirement_met(req, env: Env, store: Store) -> bool:
    """req: None, a name, or a list of names (all must be met)."""
    if not req:
        return True
    if isinstance(req, (list, tuple)):
        return all(requirement_met(r, env, store) for r in req)
    if req == "win11":
        return env.build >= 22000
    if req == "dedicated_gpu":
        return any(re.search(r"nvidia|geforce|radeon|\bamd\b|\barc\b", g, re.I) for g in env.gpus)
    if req == "office16":
        return store.key_exists("HKCU", r"Software\Microsoft\Office\16.0")
    return True


# ================================================================== model
@dataclass(frozen=True)
class Val:
    hive: str
    key: str
    name: str
    kind: str
    value: object
    only_if_key_exists: bool = False


@dataclass(frozen=True)
class RegKey:
    hive: str
    key: str
    cleanup_key: str
    default: str = ""


@dataclass(frozen=True)
class PowerPlan:
    pass


@dataclass(frozen=True)
class Dns:
    servers: tuple


@dataclass(frozen=True)
class Tasks:
    paths: tuple


@dataclass
class Tweak:
    id: str
    category: str
    risk: str
    title_en: str
    title_ar: str
    desc_en: str
    desc_ar: str
    values: list = field(default_factory=list)        # Val / RegKey / PowerPlan / Dns / Tasks
    dynamic: Optional[Callable[[Store], list]] = None  # Vals computed from the PC (network adapters)
    action: Optional[Callable[[], None]] = None       # one-shot action (nothing to undo)
    restart: str = "none"
    why: dict = field(default_factory=dict)
    impact: dict = field(default_factory=dict)
    warning: dict = field(default_factory=dict)
    requires: Optional[str] = None
    min_build: int = 0
    group: Optional[str] = None                       # only one tweak of a group can be on (DNS providers)
    source: str = "turbex"

    @property
    def admin(self) -> bool:
        if self.dynamic is not None:
            return True
        for v in self.values:
            if isinstance(v, (PowerPlan, Dns, Tasks)) or getattr(v, "hive", "") == "HKLM":
                return True
        return False

    def title(self, lang: str) -> str:
        return self.title_ar if lang == "ar" else self.title_en

    def desc(self, lang: str) -> str:
        return self.desc_ar if lang == "ar" else self.desc_en

    def text(self, attr: str, lang: str) -> str:
        d = getattr(self, attr) or {}
        return d.get(lang) or d.get("en") or ""


def _same(a, b) -> bool:
    if a is _MISSING or b is _MISSING:
        return a is b
    try:
        return int(a) == int(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


# ================================================================== catalog loading
_SERVICE_START = {"disabled": 4, "manual": 3, "demand": 3, "automatic": 2, "auto": 2}
_CAT_MAP = {"gaming": "games"}
_RESTART_MAP = {"none": "none", "logoff": "logoff", "reboot": "reboot", "explorer": "explorer", "shutdown": "shutdown"}


def _key(k: str) -> str:
    return k.replace("/", "\\").strip("\\")


def _convert_action(a: dict) -> list:
    t = a.get("type")
    if t == "reg":
        kind = DWORD if a.get("vtype", "REG_DWORD") == "REG_DWORD" else SZ
        return [Val(a["hive"], _key(a["key"]), a["name"], kind, a["value"], bool(a.get("only_if_key_exists")))]
    if t == "reg_key":
        return [RegKey(a["hive"], _key(a["key"]), _key(a.get("cleanup_key") or a["key"]), str(a.get("default", "")))]
    if t == "service":
        return [Val("HKLM", r"SYSTEM\CurrentControlSet\Services" + "\\" + a["name"], "Start", DWORD,
                    _SERVICE_START.get(str(a.get("start", "disabled")).lower(), 4), True)]
    if t == "fsutil" and a.get("setting") == "disablelastaccess":
        # fsutil behavior set disablelastaccess 1 = "user managed, disabled"
        return [Val("HKLM", r"SYSTEM\CurrentControlSet\Control\FileSystem", "NtfsDisableLastAccessUpdate", DWORD,
                    0x80000001 if int(a.get("value", 1)) else 0x80000000)]
    if t == "powerplan":
        return [PowerPlan()]
    if t == "dns":
        return [Dns(tuple(a.get("servers") or ()))]
    if t == "tasks":
        return [Tasks(tuple("\\" + _key(p) for p in a.get("paths") or ()))]
    raise ValueError(f"unknown action type {t!r}")


def tweak_from_json(d: dict) -> Tweak:
    vals = []
    for a in d.get("actions", []):
        vals += _convert_action(a)
    name, desc = d.get("name", {}), d.get("desc", {})
    return Tweak(
        id=d["id"], category=_CAT_MAP.get(d.get("category"), d.get("category", "windows")),
        risk=d.get("risk", "low") if d.get("risk") in RISKS else "medium",
        title_en=name.get("en", d["id"]), title_ar=name.get("ar") or name.get("en", d["id"]),
        desc_en=desc.get("en", ""), desc_ar=desc.get("ar") or desc.get("en", ""),
        values=vals, restart=_RESTART_MAP.get(d.get("restart", "none"), "reboot"),
        why=d.get("why") or {}, impact=d.get("impact") or {}, warning=d.get("warning") or {},
        requires=d.get("requires"), min_build=int(d.get("min_build") or 0), group=d.get("exclusive_group"),
        source=str(d.get("source") or "tweaker-maker"))


def load_catalog_file(path: Path) -> list:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.exception("could not read tweak catalog %s", path)
        return []
    if data.get("format") != "tweaker-maker-tweaks":
        log.warning("%s is not a tweaker-maker-tweaks file", path)
        return []
    out = []
    for d in data.get("tweaks", []):
        try:
            out.append(tweak_from_json(d))
        except Exception:
            log.exception("skipping tweak %s", d.get("id"))
    return out


# ================================================================== TURBEX-only tweaks
TCPIP_IF = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"


def _nagle_values(store: Store) -> list:
    """TcpAckFrequency / TCPNoDelay on every network interface that has an IP address."""
    out = []
    for sk in store.subkeys("HKLM", TCPIP_IF):
        k = TCPIP_IF + "\\" + sk
        ip = store.get("HKLM", k, "DhcpIPAddress")
        static = store.get("HKLM", k, "IPAddress")
        has_ip = (ip is not _MISSING and str(ip) not in ("", "0.0.0.0")) or \
                 (static is not _MISSING and any(str(a) not in ("", "0.0.0.0") for a in (static or [])))
        if has_ip:
            out += [Val("HKLM", k, "TcpAckFrequency", DWORD, 1), Val("HKLM", k, "TCPNoDelay", DWORD, 1)]
    return out


def _flush_dns():
    subprocess.run(["ipconfig", "/flushdns"], check=True, capture_output=True, creationflags=_NO_WINDOW, timeout=30)


def _T(id, cat, risk, ten, tar, den, dar, values=(), **kw) -> Tweak:
    return Tweak(id, cat, risk, ten, tar, den, dar, list(values), **kw)


CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"

TURBEX_EXTRA = [
    _T("flush_dns", "network", "low", "Flush DNS cache", "مسح ذاكرة DNS",
       "Clears saved website addresses. Fixes sites that will not load after a network change. One-time action.",
       "يمسح عناوين المواقع المحفوظة. يحل مشكلة المواقع اللي ما تفتح بعد تغيير الشبكة. إجراء لمرة واحدة.",
       action=_flush_dns),
    _T("nagle_off", "network", "medium", "Lower ping (turn off Nagle's algorithm)", "بنق أقل (إيقاف خوارزمية Nagle)",
       "Sends small network packets right away instead of grouping them. Can lower ping in some online games.",
       "يرسل حزم الشبكة الصغيرة فوراً بدل ما يجمعها. ممكن يقلل البنق في بعض الألعاب أونلاين.",
       dynamic=_nagle_values, restart="reboot"),
    _T("power_throttling_off", "performance", "high", "Turn off power throttling", "إيقاف تقييد الطاقة",
       "Background apps are never slowed down to save power. On laptops this uses more battery and heat.",
       "التطبيقات في الخلفية ما تنبطأ لتوفير الطاقة. على اللابتوب يستهلك بطارية وحرارة أكثر.",
       [Val("HKLM", r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "PowerThrottlingOff", DWORD, 1)],
       restart="reboot"),
    _T("visual_fx", "visual", "low", "Visual effects for best performance", "المؤثرات البصرية لأفضل أداء",
       "Turns off window animations and shadows. Windows looks plainer but feels faster on weaker PCs.",
       "يطفي حركات النوافذ والظلال. شكل Windows يصير أبسط لكنه أسرع على الأجهزة الضعيفة.",
       [Val("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", DWORD, 2)],
       restart="logoff"),
    _T("end_task", "windows", "low", "\"End task\" on the taskbar", "«إنهاء المهمة» في شريط المهام",
       "Right-click an app on the taskbar to close it when it freezes.",
       "اضغط زر يمين على أي برنامج في شريط المهام عشان تقفله إذا علّق.",
       [Val("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings",
            "TaskbarEndTask", DWORD, 1)], requires="win11"),
    _T("lockscreen_tips_off", "windows", "low", "No tips on the lock screen", "بدون نصائح في شاشة القفل",
       "Removes fun facts, tips and ads from the lock screen.",
       "يشيل المعلومات والنصائح والإعلانات من شاشة القفل.",
       [Val("HKCU", CDM, "RotatingLockScreenOverlayEnabled", DWORD, 0),
        Val("HKCU", CDM, "SubscribedContent-338387Enabled", DWORD, 0)]),
]


def catalog_path() -> Path:
    from app import paths
    return paths.asset("tweaks/catalog.json")


def build_catalog(path: Optional[Path] = None) -> list:
    items = load_catalog_file(path or catalog_path())
    ids = {t.id for t in items}
    return items + [t for t in TURBEX_EXTRA if t.id not in ids]


CATALOG: list = build_catalog()
BY_ID = {t.id: t for t in CATALOG}


# ================================================================== engine
class TweakError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code        # "admin" | "failed" | "unavailable"
        self.detail = detail


class Engine:
    CACHE_S = 5.0

    def __init__(self, store: Optional[Store] = None, backup_path: Optional[Path] = None,
                 runner: Optional[Runner] = None, env: Optional[Env] = None, catalog: Optional[list] = None):
        win = sys.platform == "win32"
        self.store = store if store is not None else (WinStore() if win else FakeStore())
        self.runner = runner if runner is not None else (WinRunner() if win else FakeRunner())
        if backup_path is None:
            from app import paths
            backup_path = paths.data_dir() / "tweaks_backup.json"
        self.backup_path = Path(backup_path)
        self.env = env if env is not None else Env.detect(self.store)
        self.catalog = catalog if catalog is not None else CATALOG
        self._backup = self._load()
        self._cache = {}

    # ---------------------------------------------------------- backup
    # {tweak_id: {"reg": [[hive, key, name, kind, existed, value]], "keys": [[hive, key, existed]], "state": {}}}
    def _load(self) -> dict:
        try:
            raw = json.loads(self.backup_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        out = {}
        for k, v in raw.items():
            v = {"reg": v, "keys": [], "state": {}} if isinstance(v, list) else v
            k = _OLD_IDS.get(k, k)              # 1.3.0 ids -> catalog ids
            if k in out:
                seen = {(e[0], e[1].lower(), e[2]) for e in out[k]["reg"]}
                out[k]["reg"] += [e for e in v.get("reg", []) if (e[0], e[1].lower(), e[2]) not in seen]
            else:
                out[k] = v
        return out

    def _save(self):
        try:
            self.backup_path.parent.mkdir(parents=True, exist_ok=True)
            self.backup_path.write_text(json.dumps(self._backup, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            log.exception("could not save tweak backup")

    def _bk(self, tid) -> dict:
        bk = self._backup.setdefault(tid, {})
        bk.setdefault("reg", [])
        bk.setdefault("keys", [])
        bk.setdefault("state", {})
        return bk

    # ---------------------------------------------------------- cached system queries
    def _cached(self, name, fn):
        hit = self._cache.get(name)
        if hit and time.monotonic() - hit[0] < self.CACHE_S:
            return hit[1]
        try:
            val = fn()
        except Exception:
            log.debug("query %s failed", name, exc_info=True)
            val = None
        self._cache[name] = (time.monotonic(), val)
        return val

    def invalidate(self):
        self._cache.clear()

    # ---------------------------------------------------------- resolving
    def _resolve(self, v: Val) -> Optional[Val]:
        if v.only_if_key_exists and not self.store.key_exists(v.hive, v.key):
            return None
        val = v.value
        if isinstance(val, str) and val.startswith("{") and val.endswith("}"):
            ph = val[1:-1]
            if ph == "ram_kb":
                if not self.env.ram_kb:
                    return None
                val = self.env.ram_kb
            elif ph == "telemetry_min":
                val = 0 if re.search(r"enterprise|education|server", self.env.edition, re.I) else 1
            else:
                return None
        return Val(v.hive, v.key, v.name, v.kind, val)

    def reg_values(self, t: Tweak) -> list:
        out = []
        for v in t.values:
            if isinstance(v, Val):
                r = self._resolve(v)
                if r:
                    out.append(r)
        if t.dynamic:
            try:
                out += t.dynamic(self.store)
            except Exception:
                log.exception("tweak %s: listing values failed", t.id)
        return out

    def _others(self, t: Tweak) -> list:
        return [v for v in t.values if not isinstance(v, Val)]

    def _dns_adapters(self):
        return self._cached("dns", self.runner.dns_adapters) or []

    # ---------------------------------------------------------- state
    def requirement_ok(self, t: Tweak) -> bool:
        if t.min_build and self.env.build and self.env.build < t.min_build:
            return False
        return requirement_met(t.requires, self.env, self.store)

    def is_available(self, t: Tweak) -> bool:
        if not self.requirement_ok(t):
            return False
        if t.action:
            return True
        for o in self._others(t):
            if isinstance(o, Dns) and not self._dns_adapters():
                return False
            if isinstance(o, Tasks) and not any(self._task(p) is not None for p in o.paths):
                return False
        return bool(self.reg_values(t)) or bool(self._others(t))

    def _task(self, path):
        return self._cached("task:" + path, lambda: self.runner.task_enabled(path))

    def is_applied(self, t: Tweak) -> bool:
        if t.action:
            return False
        vals = self.reg_values(t)
        others = self._others(t)
        if not vals and not others:
            return False
        if not all(_same(self.store.get(v.hive, v.key, v.name), v.value) for v in vals):
            return False
        for o in others:
            if isinstance(o, RegKey):
                if not self.store.key_exists(o.hive, o.key) or not _same(self.store.get(o.hive, o.key, ""), o.default):
                    return False
            elif isinstance(o, PowerPlan):
                created = self._backup.get(t.id, {}).get("state", {}).get("plan")
                if not created or self._cached("scheme", self.runner.active_scheme) != created:
                    return False
            elif isinstance(o, Dns):
                ads = self._dns_adapters()
                if not ads or any(list(a.get("s") or [])[:len(o.servers)] != list(o.servers) for a in ads):
                    return False
            elif isinstance(o, Tasks):
                found = [self._task(p) for p in o.paths]
                if not any(f is not None for f in found) or any(f for f in found):
                    return False
        return True

    # ---------------------------------------------------------- apply / undo
    def apply(self, t: Tweak) -> None:
        if not self.requirement_ok(t):
            raise TweakError("unavailable")
        if t.action:
            try:
                t.action()
            except Exception as e:
                raise TweakError("failed", str(e))
            return
        if t.group:
            for other in self.catalog:
                if other.id != t.id and other.group == t.group and self.is_applied(other):
                    self.revert(other)
        try:
            self._apply_regs(t)
            for o in self._others(t):
                self._apply_other(t, o)
        except PermissionError as e:
            self._safe_revert(t)
            raise TweakError("admin", str(e))
        except TweakError:
            self._safe_revert(t)
            raise
        except OSError as e:
            self._safe_revert(t)
            raise TweakError("failed", str(e))
        finally:
            self.invalidate()
            self._save()

    def _safe_revert(self, t):
        try:
            self._restore(t.id)
            self._backup.pop(t.id, None)
        except Exception:
            log.exception("rollback of %s failed", t.id)

    def _apply_regs(self, t: Tweak):
        bk = self._bk(t.id)
        known = {(s[0], s[1].lower(), s[2]) for s in bk["reg"]}
        vals = self.reg_values(t)
        for v in vals:
            if (v.hive, v.key.lower(), v.name) in known:
                continue
            cur = self.store.get(v.hive, v.key, v.name)
            bk["reg"].append([v.hive, v.key, v.name, v.kind, cur is not _MISSING, None if cur is _MISSING else cur])
        self._save()
        for v in vals:
            self.store.set(v.hive, v.key, v.name, v.kind, v.value)

    def _apply_other(self, t: Tweak, o):
        bk = self._bk(t.id)
        st = bk["state"]
        if isinstance(o, RegKey):
            if not bk["keys"]:
                bk["keys"] = [[o.hive, o.cleanup_key, self.store.key_exists(o.hive, o.cleanup_key)],
                              [o.hive, o.key, self.store.key_exists(o.hive, o.key)],
                              ["value", o.hive, o.key, self.store.get(o.hive, o.key, "") is not _MISSING,
                               None]]
                cur = self.store.get(o.hive, o.key, "")
                bk["keys"][2][4] = None if cur is _MISSING else cur
                self._save()
            self.store.set(o.hive, o.key, "", SZ, o.default)
        elif isinstance(o, PowerPlan):
            if st.get("plan") and self._cached("scheme", self.runner.active_scheme) == st["plan"]:
                return
            prev = self.runner.active_scheme()
            new = self.runner.duplicate_scheme(ULTIMATE) or self.runner.duplicate_scheme(HIGH_PERF)
            if not new:
                raise TweakError("failed", "power plan")
            st.update(prev=prev, plan=new)
            self._save()
            self.runner.set_scheme(new)
        elif isinstance(o, Dns):
            ads = self.runner.dns_adapters()
            if not ads:
                raise TweakError("unavailable")
            saved = st.setdefault("dns", {})
            for a in ads:
                key = str(a["i"])
                if key not in saved:
                    static = self.store.get("HKLM", TCPIP_IF + "\\" + str(a.get("g", "")), "NameServer") \
                        if a.get("g") else _MISSING
                    servers = [s for s in re.split(r"[ ,]+", str(static)) if s] if static is not _MISSING else []
                    saved[key] = servers           # [] = automatic (DHCP)
            self._save()
            for a in ads:
                self.runner.dns_set(a["i"], list(o.servers))
        elif isinstance(o, Tasks):
            saved = st.setdefault("tasks", [])
            for p in o.paths:
                en = self.runner.task_enabled(p)
                if en and p not in saved:
                    saved.append(p)
            self._save()
            for p in o.paths:
                if self.runner.task_enabled(p):
                    self.runner.task_set(p, False)

    def revert(self, t: Tweak) -> None:
        if t.action:
            return
        if t.id not in self._backup:
            # applied before TURBEX tracked it: remove the registry values TURBEX would have set
            self._backup[t.id] = {"reg": [[v.hive, v.key, v.name, v.kind, False, None] for v in self.reg_values(t)],
                                  "keys": [], "state": {}}
            for o in self._others(t):
                if isinstance(o, RegKey):
                    self._backup[t.id]["keys"] = [[o.hive, o.cleanup_key, False], [o.hive, o.key, False]]
                elif isinstance(o, Tasks):
                    self._backup[t.id]["state"]["tasks"] = list(o.paths)
                elif isinstance(o, Dns):
                    self._backup[t.id]["state"]["dns"] = {str(a["i"]): [] for a in self._dns_adapters()}
        try:
            self._restore(t.id)
        except PermissionError as e:
            raise TweakError("admin", str(e))
        except OSError as e:
            raise TweakError("failed", str(e))
        finally:
            self.invalidate()
        self._backup.pop(t.id, None)
        self._save()

    def _restore(self, tid: str):
        bk = self._backup.get(tid) or {}
        for hive, key, name, kind, existed, value in bk.get("reg", []):
            if existed:
                self.store.set(hive, key, name, kind, value)
            else:
                self.store.delete(hive, key, name)
        keys = bk.get("keys") or []
        for entry in keys:
            if entry and entry[0] == "value":
                _, hive, key, existed, value = entry
                if existed and self.store.key_exists(hive, key):
                    self.store.set(hive, key, "", SZ, value if value is not None else "")
        for entry in reversed([e for e in keys if e and e[0] != "value"]):
            hive, key, existed = entry
            if not existed:
                self.store.delete_tree(hive, key)
        st = bk.get("state") or {}
        if st.get("plan"):
            if st.get("prev"):
                self.runner.set_scheme(st["prev"])
            self.runner.delete_scheme(st["plan"])
        for idx, servers in (st.get("dns") or {}).items():
            self.runner.dns_set(int(idx), servers or None)
        for p in st.get("tasks") or []:
            if self.runner.task_enabled(p) is False:
                self.runner.task_set(p, True)


ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"

# tweak ids used by TURBEX 1.3.0 -> the catalog tweak that now covers the same setting
_OLD_IDS = {
    "game_mode": "game_mode_on", "fse_global": "fso_off", "sticky_keys_off": "accessibility_shortcuts_off",
    "hags": "hags_on", "menu_delay": "menu_show_delay", "bg_apps_off": "background_apps_off",
    "system_responsiveness": "system_responsiveness", "net_throttling_off": "network_throttling_off",
    "delivery_opt_off": "delivery_optimization_off", "ad_id_off": "advertising_id_off",
    "tailored_off": "tailored_experiences_off", "suggestions_off": "suggested_apps_off",
    "tips_off": "suggested_apps_off", "activity_off": "activity_history_off", "show_ext": "show_file_extensions",
    "show_hidden": "show_hidden_files", "no_auto_reboot": "wu_no_auto_restart", "bing_search_off": "bing_search_off",
    "telemetry_min": "telemetry_min", "mouse_accel_off": "mouse_accel_off", "mmcss_games": "mmcss_games",
    "transparency_off": "transparency_off", "startup_delay_off": "startup_delay_off",
}


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Start TURBEX again elevated (UAC prompt). True when the new process was started."""
    if sys.platform != "win32":
        return False
    import ctypes
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, " ".join(f'"{a}"' for a in sys.argv[1:])
    else:
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in [str(Path(sys.argv[0]).resolve())] + sys.argv[1:])
    params = (params + " --replace --page=performance").strip()
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return int(r) > 32
