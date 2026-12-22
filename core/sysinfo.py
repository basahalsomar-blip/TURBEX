"""PC specs (CPU, GPU, RAM, disks, board, Windows) and where to get driver updates.

Everything is read with one PowerShell / CIM query (no admin needed). Driver updates are never
downloaded by TURBEX: it opens the official vendor page or Windows Update for the user.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$bb = Get-CimInstance Win32_BaseBoard
$bios = Get-CimInstance Win32_BIOS
$vramByName = @{}
Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' |
  ForEach-Object { $q = $_.'HardwareInformation.qwMemorySize'; if ($q -and $_.DriverDesc) { $vramByName[$_.DriverDesc] = [int64]$q } }
$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  $v = $vramByName[$_.Name]; if (-not $v) { $v = [int64]$_.AdapterRAM }
  [pscustomobject]@{ name=$_.Name; vendor=$_.AdapterCompatibility; driver=$_.DriverVersion;
    date=$(if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') } else { '' });
    vram=$v; res="$($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution)";
    hz=[int]$_.CurrentRefreshRate } })
$mem = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
  [pscustomobject]@{ size=[int64]$_.Capacity; speed=[int]$_.ConfiguredClockSpeed; maker=$_.Manufacturer } })
$disks = @(Get-PhysicalDisk | ForEach-Object {
  [pscustomobject]@{ name=$_.FriendlyName; size=[int64]$_.Size; media="$($_.MediaType)"; bus="$($_.BusType)" } })
$vols = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Fixed' } | ForEach-Object {
  [pscustomobject]@{ letter="$($_.DriveLetter)"; size=[int64]$_.Size; free=[int64]$_.SizeRemaining; fs=$_.FileSystem } })
[pscustomobject]@{
  cpu=[pscustomobject]@{ name=$cpu.Name.Trim(); maker=$cpu.Manufacturer; cores=[int]$cpu.NumberOfCores;
    threads=[int]$cpu.NumberOfLogicalProcessors; mhz=[int]$cpu.MaxClockSpeed };
  os=[pscustomobject]@{ name=$os.Caption; version=$os.Version; build=$os.BuildNumber; arch=$os.OSArchitecture;
    boot=$(if ($os.LastBootUpTime) { $os.LastBootUpTime.ToString('yyyy-MM-dd HH:mm') } else { '' }) };
  pc=[pscustomobject]@{ maker=$cs.Manufacturer; model=$cs.Model; ram=[int64]$cs.TotalPhysicalMemory };
  board=[pscustomobject]@{ maker=$bb.Manufacturer; model=$bb.Product };
  bios=[pscustomobject]@{ maker=$bios.Manufacturer; version=$bios.SMBIOSBIOSVersion;
    date=$(if ($bios.ReleaseDate) { $bios.ReleaseDate.ToString('yyyy-MM-dd') } else { '' }) };
  gpus=$gpus; mem=$mem; disks=$disks; vols=$vols
} | ConvertTo-Json -Depth 4 -Compress
"""


@dataclass
class Gpu:
    name: str = ""
    vendor: str = ""
    driver: str = ""
    driver_date: str = ""
    vram: int = 0
    resolution: str = ""
    refresh: int = 0


@dataclass
class Specs:
    cpu: dict = field(default_factory=dict)
    os: dict = field(default_factory=dict)
    pc: dict = field(default_factory=dict)
    board: dict = field(default_factory=dict)
    bios: dict = field(default_factory=dict)
    gpus: list = field(default_factory=list)     # [Gpu]
    mem: list = field(default_factory=list)      # [{"size", "speed", "maker"}]
    disks: list = field(default_factory=list)
    vols: list = field(default_factory=list)

    @property
    def ram_total(self) -> int:
        return sum(int(m.get("size") or 0) for m in self.mem) or int(self.pc.get("ram") or 0)


def _list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def parse(raw: str) -> Specs:
    d = json.loads(raw)
    s = Specs(cpu=d.get("cpu") or {}, os=d.get("os") or {}, pc=d.get("pc") or {}, board=d.get("board") or {},
              bios=d.get("bios") or {}, mem=_list(d.get("mem")), disks=_list(d.get("disks")), vols=_list(d.get("vols")))
    for g in _list(d.get("gpus")):
        s.gpus.append(Gpu(name=str(g.get("name") or ""), vendor=str(g.get("vendor") or ""),
                          driver=str(g.get("driver") or ""), driver_date=str(g.get("date") or ""),
                          vram=int(g.get("vram") or 0), resolution=str(g.get("res") or "").strip("x"),
                          refresh=int(g.get("hz") or 0)))
    # virtual / remote display adapters are not real graphics cards
    s.gpus = [g for g in s.gpus if not re.search(r"basic display|remote|virtual|parsec|meta|citrix", g.name, re.I)] \
        or s.gpus
    return s


def collect() -> Specs:
    if sys.platform != "win32":
        return Specs()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, timeout=90)
    out = (r.stdout or "").strip()
    if not out:
        raise RuntimeError((r.stderr or "no output").strip()[:300])
    return parse(out)


# ------------------------------------------------------------------ driver updates
@dataclass(frozen=True)
class DriverLink:
    vendor: str          # nvidia | amd | intel | other
    url: str


NVIDIA_URL = "https://www.nvidia.com/en-us/software/nvidia-app/"
AMD_URL = "https://www.amd.com/en/support/download/drivers.html"
INTEL_URL = "https://www.intel.com/content/www/us/en/support/detect.html"
WINDOWS_UPDATE = "ms-settings:windowsupdate-optionalupdates"


def vendor_of(text: str) -> str:
    t = (text or "").lower()
    if "nvidia" in t or "geforce" in t or "quadro" in t:
        return "nvidia"
    if "amd" in t or "radeon" in t or "advanced micro" in t or "ryzen" in t:
        return "amd"
    if "intel" in t:
        return "intel"
    return "other"


def gpu_driver_link(g: Gpu) -> DriverLink:
    v = vendor_of(g.vendor + " " + g.name)
    return DriverLink(v, {"nvidia": NVIDIA_URL, "amd": AMD_URL, "intel": INTEL_URL}.get(v, WINDOWS_UPDATE))


def cpu_driver_link(cpu: dict) -> DriverLink:
    """CPUs have no driver of their own: AMD ships chipset drivers, Intel its Driver & Support Assistant."""
    v = vendor_of(str(cpu.get("maker", "")) + " " + str(cpu.get("name", "")))
    return DriverLink(v, {"amd": AMD_URL, "intel": INTEL_URL}.get(v, WINDOWS_UPDATE))


def fmt_bytes(n: int) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB", "MB") else f"{n:.1f} {unit}".replace(".0 ", " ")
        n /= 1024
    return f"{n:.1f} TB"
