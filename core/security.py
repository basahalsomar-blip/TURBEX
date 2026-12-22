"""Protection page: reads Windows security status and runs Microsoft Defender scans / updates.

TURBEX never turns protection off. It only reads the status, starts Defender's own quick scan and
signature update, and opens the right Windows Security page so the user can fix a problem.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$mp = Get-MpComputerStatus
$av = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | ForEach-Object {
  [pscustomobject]@{ name=$_.displayName; state=[int]$_.productState } })
$fw = @(Get-NetFirewallProfile | ForEach-Object { [pscustomobject]@{ name="$($_.Name)"; on=[bool]$_.Enabled } })
$lua = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System').EnableLUA
$sb = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State').UEFISecureBootEnabled
$wu = $null
try { $wu = (New-Object -ComObject Microsoft.Update.AutoUpdate).Results.LastInstallationSuccessDate } catch {}
$reboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
function D($d) { if ($d) { ([datetime]$d).ToString('yyyy-MM-ddTHH:mm:ss') } else { '' } }
[pscustomobject]@{
  defender = if ($mp) { [pscustomobject]@{ service=[bool]$mp.AMServiceEnabled; av=[bool]$mp.AntivirusEnabled;
     rtp=[bool]$mp.RealTimeProtectionEnabled; tamper=[bool]$mp.IsTamperProtected;
     sig_age=[int]$mp.AntivirusSignatureAge; sig_date=(D $mp.AntivirusSignatureLastUpdated);
     quick_age=[int]$mp.QuickScanAge; quick_date=(D $mp.QuickScanEndTime); version="$($mp.AMProductVersion)" } } else { $null };
  av=$av; firewall=$fw; uac=$(if ($lua -ne $null) { [int]$lua } else { -1 });
  secure_boot=$(if ($sb -ne $null) { [int]$sb } else { -1 });
  wu_last=(D $wu); reboot=[bool]$reboot
} | ConvertTo-Json -Depth 4 -Compress
"""

# Windows Security / Settings pages
WS_HOME = "windowsdefender:"
WS_VIRUS = "windowsdefender://threat"
WS_FIREWALL = "windowsdefender://network"
WS_DEVICE = "windowsdefender://devicesecurity"
WS_UPDATE = "ms-settings:windowsupdate"
UAC_SETTINGS = "uac"          # special: opens UserAccountControlSettings.exe


@dataclass
class Check:
    id: str
    state: str                 # ok | warn | bad | info
    detail: dict = field(default_factory=dict)   # format values for the translated detail text
    fix: Optional[str] = None  # page to open (WS_* / UAC_SETTINGS) or action ("scan", "update_sig")


@dataclass
class Report:
    checks: list
    raw: dict

    @property
    def score(self) -> int:
        weights = {"antivirus": 30, "realtime": 20, "signatures": 15, "firewall": 15, "uac": 8, "scan": 4,
                   "windows_update": 5, "secure_boot": 3}
        got = total = 0
        for c in self.checks:
            w = weights.get(c.id, 0)
            if c.state == "info":
                continue
            total += w
            got += w if c.state == "ok" else (w // 2 if c.state == "warn" else 0)
        return round(100 * got / total) if total else 0

    @property
    def level(self) -> str:
        if any(c.state == "bad" for c in self.checks):
            return "bad"
        if any(c.state == "warn" for c in self.checks):
            return "warn"
        return "ok"


def _days_since(iso: str, now: dt.datetime) -> Optional[int]:
    if not iso:
        return None
    try:
        return max(0, (now - dt.datetime.fromisoformat(iso)).days)
    except ValueError:
        return None


def _av_on(state: int) -> bool:
    return ((state >> 12) & 0xF) in (1, 3)


def evaluate(d: dict, now: Optional[dt.datetime] = None) -> Report:
    now = now or dt.datetime.now()
    checks = []
    mp = d.get("defender") or {}
    avs = d.get("av") or []
    avs = avs if isinstance(avs, list) else [avs]
    other = [a for a in avs if str(a.get("name", "")).strip().lower() not in ("windows defender", "microsoft defender",
                                                                              "microsoft defender antivirus")
             and _av_on(int(a.get("state") or 0))]

    # antivirus
    if mp.get("av") or other:
        name = other[0]["name"] if other and not mp.get("av") else "Microsoft Defender"
        checks.append(Check("antivirus", "ok", {"name": name}))
    else:
        checks.append(Check("antivirus", "bad", {}, WS_VIRUS))

    # Defender-specific checks only when Defender is the active antivirus
    if mp.get("av"):
        checks.append(Check("realtime", "ok" if mp.get("rtp") else "bad", {}, None if mp.get("rtp") else WS_VIRUS))
        age = int(mp.get("sig_age") or 0)
        sig_state = "ok" if age <= 2 else ("warn" if age <= 7 else "bad")
        checks.append(Check("signatures", sig_state, {"days": age, "date": (mp.get("sig_date") or "")[:10]},
                            None if sig_state == "ok" else "update_sig"))
        qd = _days_since(mp.get("quick_date") or "", now)
        if qd is None:
            checks.append(Check("scan", "warn", {"days": "—"}, "scan"))
        else:
            checks.append(Check("scan", "ok" if qd <= 7 else "warn", {"days": qd}, None if qd <= 7 else "scan"))
        checks.append(Check("tamper", "ok" if mp.get("tamper") else "warn", {}, None if mp.get("tamper") else WS_VIRUS))

    # firewall
    fw = d.get("firewall") or []
    fw = fw if isinstance(fw, list) else [fw]
    off = [p["name"] for p in fw if not p.get("on")]
    if fw:
        checks.append(Check("firewall", "ok" if not off else "bad", {"profiles": ", ".join(off)},
                            WS_FIREWALL if off else None))

    # UAC
    uac = int(d.get("uac", -1))
    if uac != -1:
        checks.append(Check("uac", "ok" if uac == 1 else "bad", {}, None if uac == 1 else UAC_SETTINGS))

    # Windows Update
    wd = _days_since(d.get("wu_last") or "", now)
    if d.get("reboot"):
        checks.append(Check("windows_update", "warn", {"reboot": True}, WS_UPDATE))
    elif wd is not None:
        checks.append(Check("windows_update", "ok" if wd <= 30 else "warn", {"days": wd},
                            None if wd <= 30 else WS_UPDATE))

    # Secure Boot (firmware setting, can't be fixed from Windows: info only when off)
    sb = int(d.get("secure_boot", -1))
    if sb != -1:
        checks.append(Check("secure_boot", "ok" if sb == 1 else "info", {}, None if sb == 1 else WS_DEVICE))
    return Report(checks, d)


def collect() -> Report:
    if sys.platform != "win32":
        return evaluate({})
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, timeout=120)
    out = (r.stdout or "").strip()
    if not out:
        raise RuntimeError((r.stderr or "no output").strip()[:300])
    return evaluate(json.loads(out))


# ------------------------------------------------------------------ Defender actions
def mpcmdrun() -> Optional[str]:
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender" / "MpCmdRun.exe"
    if base.is_file():
        return str(base)
    plat = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows Defender" / "Platform"
    if plat.is_dir():
        found = sorted(plat.glob("*/MpCmdRun.exe"))
        if found:
            return str(found[-1])
    return None


def _defender(args: list, timeout: int) -> None:
    exe = mpcmdrun()
    if not exe:
        raise RuntimeError("Microsoft Defender is not available")
    r = subprocess.run([exe] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NO_WINDOW, timeout=timeout)
    if r.returncode not in (0, 2):        # 2 = scan finished and found threats (Defender handles them)
        lines = [ln.strip() for ln in (r.stdout or r.stderr or "").splitlines() if ln.strip()]
        raise RuntimeError(lines[-1] if lines else f"MpCmdRun exit code {r.returncode}")


def quick_scan() -> None:
    _defender(["-Scan", "-ScanType", "1"], timeout=3600)


def update_signatures() -> None:
    _defender(["-SignatureUpdate"], timeout=900)
