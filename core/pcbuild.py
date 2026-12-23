"""PC builder: an offline parts catalog, compatibility checks and a build-by-budget picker.

Prices are approximate USD street prices; the UI says so and converts to SAR when asked.
Scores are relative (0-100): `game` = gaming performance, `mt` = multi-thread / work performance.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

KINDS = ("cpu", "mobo", "ram", "gpu", "storage", "psu", "case", "cooler")
REQUIRED = ("cpu", "mobo", "ram", "storage", "psu", "case")
SAR_PER_USD = 3.75


@dataclass(frozen=True)
class Part:
    id: str
    kind: str
    name: str
    price: int                       # USD
    socket: str = ""                 # cpu / mobo
    mem: str = ""                    # mobo / ram: DDR4 / DDR5
    form: str = ""                   # mobo: ATX / mATX
    forms: tuple = ()                # case: board sizes it takes
    power: int = 0                   # cpu / gpu: typical gaming-load draw (W)
    igpu: bool = False               # cpu has built-in graphics
    stock_cooler: bool = False       # cpu ships with a cooler
    game: int = 0
    mt: int = 0
    length: int = 0                  # gpu length (mm)
    max_gpu: int = 0                 # case: longest gpu (mm)
    watt: int = 0                    # psu
    cool: int = 0                    # cooler: heat it handles (W)
    gb: int = 0                      # ram / storage size


def _cpu(i, n, p, sock, pw, game, mt, igpu=False, stock=False):
    return Part(i, "cpu", n, p, socket=sock, power=pw, game=game, mt=mt, igpu=igpu, stock_cooler=stock)


def _mobo(i, n, p, sock, mem, form):
    return Part(i, "mobo", n, p, socket=sock, mem=mem, form=form)


def _gpu(i, n, p, pw, length, game):
    return Part(i, "gpu", n, p, power=pw, length=length, game=game)


CATALOG: List[Part] = [
    # CPUs ------------------------------------------------------------------------------
    _cpu("i3_12100f", "Intel Core i3-12100F", 85, "LGA1700", 60, 52, 30, stock=True),
    _cpu("i5_12400f", "Intel Core i5-12400F", 110, "LGA1700", 65, 63, 45, stock=True),
    _cpu("r5_5600", "AMD Ryzen 5 5600", 110, "AM4", 65, 62, 45, stock=True),
    _cpu("i5_13400f", "Intel Core i5-13400F", 170, "LGA1700", 70, 68, 55, stock=True),
    _cpu("r5_7600", "AMD Ryzen 5 7600", 190, "AM5", 65, 78, 60, igpu=True, stock=True),
    _cpu("r7_5700x3d", "AMD Ryzen 7 5700X3D", 200, "AM4", 105, 80, 55),
    _cpu("r5_9600x", "AMD Ryzen 5 9600X", 210, "AM5", 70, 83, 64, igpu=True),
    _cpu("i5_14600k", "Intel Core i5-14600K", 230, "LGA1700", 180, 85, 78, igpu=True),
    _cpu("u5_245k", "Intel Core Ultra 5 245K", 250, "LGA1851", 160, 80, 80, igpu=True),
    _cpu("u7_265k", "Intel Core Ultra 7 265K", 300, "LGA1851", 200, 85, 93, igpu=True),
    _cpu("i7_14700k", "Intel Core i7-14700K", 330, "LGA1700", 250, 89, 92, igpu=True),
    _cpu("r7_7800x3d", "AMD Ryzen 7 7800X3D", 360, "AM5", 120, 96, 72, igpu=True),
    _cpu("r7_9800x3d", "AMD Ryzen 7 9800X3D", 470, "AM5", 140, 100, 82, igpu=True),
    _cpu("r9_9950x3d", "AMD Ryzen 9 9950X3D", 650, "AM5", 200, 100, 100, igpu=True),
    # Motherboards ----------------------------------------------------------------------
    _mobo("h610m_d4", "H610M (DDR4, mATX)", 80, "LGA1700", "DDR4", "mATX"),
    _mobo("b760m_d4", "B760M (DDR4, mATX)", 110, "LGA1700", "DDR4", "mATX"),
    _mobo("b760_d5", "B760 (DDR5, ATX)", 150, "LGA1700", "DDR5", "ATX"),
    _mobo("z790_d5", "Z790 (DDR5, ATX)", 230, "LGA1700", "DDR5", "ATX"),
    _mobo("b550m", "B550M (DDR4, mATX)", 95, "AM4", "DDR4", "mATX"),
    _mobo("b550", "B550 (DDR4, ATX)", 120, "AM4", "DDR4", "ATX"),
    _mobo("a620m", "A620M (DDR5, mATX)", 95, "AM5", "DDR5", "mATX"),
    _mobo("b650m", "B650M (DDR5, mATX)", 125, "AM5", "DDR5", "mATX"),
    _mobo("b650", "B650 (DDR5, ATX)", 150, "AM5", "DDR5", "ATX"),
    _mobo("x870", "X870 (DDR5, ATX)", 250, "AM5", "DDR5", "ATX"),
    _mobo("b860", "B860 (DDR5, ATX)", 170, "LGA1851", "DDR5", "ATX"),
    _mobo("z890", "Z890 (DDR5, ATX)", 260, "LGA1851", "DDR5", "ATX"),
    # RAM ---------------------------------------------------------------------------------
    Part("ddr4_16", "ram", "16 GB DDR4-3200 (2×8)", 55, mem="DDR4", gb=16),
    Part("ddr4_32", "ram", "32 GB DDR4-3600 (2×16)", 95, mem="DDR4", gb=32),
    Part("ddr5_16", "ram", "16 GB DDR5-5600 (2×8)", 90, mem="DDR5", gb=16),
    Part("ddr5_32", "ram", "32 GB DDR5-6000 (2×16)", 160, mem="DDR5", gb=32),
    Part("ddr5_64", "ram", "64 GB DDR5-6000 (2×32)", 320, mem="DDR5", gb=64),
    # GPUs --------------------------------------------------------------------------------
    _gpu("rx7600", "AMD Radeon RX 7600 8GB", 250, 165, 240, 40),
    _gpu("rtx4060", "NVIDIA GeForce RTX 4060 8GB", 290, 115, 240, 42),
    _gpu("rtx5060", "NVIDIA GeForce RTX 5060 8GB", 300, 145, 240, 48),
    _gpu("rx9060xt", "AMD Radeon RX 9060 XT 16GB", 360, 160, 260, 55),
    _gpu("rtx5060ti", "NVIDIA GeForce RTX 5060 Ti 16GB", 430, 180, 260, 57),
    _gpu("rtx5070", "NVIDIA GeForce RTX 5070 12GB", 550, 250, 270, 68),
    _gpu("rx9070", "AMD Radeon RX 9070 16GB", 580, 220, 290, 72),
    _gpu("rx9070xt", "AMD Radeon RX 9070 XT 16GB", 650, 304, 310, 78),
    _gpu("rtx5070ti", "NVIDIA GeForce RTX 5070 Ti 16GB", 780, 300, 305, 82),
    _gpu("rtx5080", "NVIDIA GeForce RTX 5080 16GB", 1050, 360, 320, 92),
    _gpu("rtx5090", "NVIDIA GeForce RTX 5090 32GB", 2200, 575, 350, 100),
    # Storage -----------------------------------------------------------------------------
    Part("nvme_500", "storage", "500 GB NVMe SSD", 45, gb=500),
    Part("nvme_1tb", "storage", "1 TB NVMe SSD", 75, gb=1000),
    Part("nvme_2tb", "storage", "2 TB NVMe SSD", 140, gb=2000),
    # Power supplies ----------------------------------------------------------------------
    Part("psu_550", "psu", "550 W 80+ Bronze", 55, watt=550),
    Part("psu_650", "psu", "650 W 80+ Bronze", 70, watt=650),
    Part("psu_750", "psu", "750 W 80+ Gold", 90, watt=750),
    Part("psu_850", "psu", "850 W 80+ Gold", 115, watt=850),
    Part("psu_1000", "psu", "1000 W 80+ Gold", 160, watt=1000),
    Part("psu_1200", "psu", "1200 W 80+ Platinum", 220, watt=1200),
    # Cases -------------------------------------------------------------------------------
    Part("case_matx", "case", "Micro-ATX case (GPU ≤ 320 mm)", 55, forms=("mATX",), max_gpu=320),
    Part("case_mid", "case", "ATX mid tower (GPU ≤ 360 mm)", 80, forms=("ATX", "mATX"), max_gpu=360),
    Part("case_air", "case", "ATX airflow tower (GPU ≤ 400 mm)", 110, forms=("ATX", "mATX"), max_gpu=400),
    Part("case_full", "case", "ATX full tower (GPU ≤ 450 mm)", 160, forms=("ATX", "mATX"), max_gpu=450),
    # CPU coolers -------------------------------------------------------------------------
    Part("cool_120", "cooler", "Single tower air cooler (≈150 W)", 30, cool=150),
    Part("cool_dual", "cooler", "Dual tower air cooler (≈220 W)", 70, cool=220),
    Part("cool_aio360", "cooler", "360 mm liquid cooler (≈300 W)", 130, cool=300),
]

BY_ID: Dict[str, Part] = {p.id: p for p in CATALOG}


def parts(kind: str) -> List[Part]:
    return [p for p in CATALOG if p.kind == kind]


# --------------------------------------------------------------------------- power
def estimated_power(build: Dict[str, Part]) -> int:
    """Typical full-load draw of the whole PC (W)."""
    cpu, gpu = build.get("cpu"), build.get("gpu")
    return (cpu.power if cpu else 0) + (gpu.power if gpu else 0) + 75


def recommended_psu(build: Dict[str, Part]) -> int:
    """Draw plus ~40% headroom for spikes, rounded up to 50 W."""
    return int(math.ceil(estimated_power(build) * 1.4 / 50.0) * 50)


def total_price(build: Dict[str, Part]) -> int:
    return sum(p.price for p in build.values() if p)


# --------------------------------------------------------------------------- compatibility
@dataclass
class Check:
    key: str                 # i18n key (bd_c_*)
    state: str               # ok / warn / bad / info
    fmt: dict = field(default_factory=dict)


def check(build: Dict[str, Optional[Part]]) -> List[Check]:
    b = {k: v for k, v in build.items() if v}
    cpu, mobo, ram, gpu = b.get("cpu"), b.get("mobo"), b.get("ram"), b.get("gpu")
    psu, case, cooler = b.get("psu"), b.get("case"), b.get("cooler")
    out: List[Check] = []
    for k in REQUIRED:
        if k not in b:
            out.append(Check("bd_c_missing", "info", {"part": k}))
    if cpu and mobo:
        if cpu.socket == mobo.socket:
            out.append(Check("bd_c_socket_ok", "ok", {"s": cpu.socket}))
        else:
            out.append(Check("bd_c_socket_bad", "bad", {"a": cpu.socket, "b": mobo.socket}))
    if ram and mobo:
        if ram.mem == mobo.mem:
            out.append(Check("bd_c_mem_ok", "ok", {"m": ram.mem}))
        else:
            out.append(Check("bd_c_mem_bad", "bad", {"a": ram.mem, "b": mobo.mem}))
    if mobo and case:
        out.append(Check("bd_c_form_ok" if mobo.form in case.forms else "bd_c_form_bad",
                         "ok" if mobo.form in case.forms else "bad", {"f": mobo.form}))
    if gpu and case:
        fits = gpu.length <= case.max_gpu
        out.append(Check("bd_c_len_ok" if fits else "bd_c_len_bad", "ok" if fits else "bad",
                         {"l": gpu.length, "m": case.max_gpu}))
    if cpu and not gpu:
        out.append(Check("bd_c_display_igpu", "warn") if cpu.igpu else Check("bd_c_display_bad", "bad"))
    if psu and (cpu or gpu):
        need, draw = recommended_psu(b), estimated_power(b)
        if psu.watt >= need:
            out.append(Check("bd_c_psu_ok", "ok", {"w": psu.watt, "r": need}))
        elif psu.watt >= draw:
            out.append(Check("bd_c_psu_warn", "warn", {"w": psu.watt, "r": need}))
        else:
            out.append(Check("bd_c_psu_bad", "bad", {"w": psu.watt, "r": need}))
    if cpu:
        if cooler:
            ok = cooler.cool >= cpu.power
            out.append(Check("bd_c_cool_ok" if ok else "bd_c_cool_weak", "ok" if ok else "warn", {"t": cpu.power}))
        elif cpu.stock_cooler:
            out.append(Check("bd_c_cool_stock", "ok"))
        else:
            out.append(Check("bd_c_cool_none", "bad"))
    if cpu and gpu and gpu.game - cpu.game > 25:
        out.append(Check("bd_c_bottleneck", "warn"))
    return out


def problems(checks: List[Check]) -> int:
    return sum(1 for c in checks if c.state == "bad")


# --------------------------------------------------------------------------- build by budget
def _cheapest(items):
    return min(items, key=lambda p: p.price) if items else None


def _complete(cpu: Part, gpu: Optional[Part], ram_gb: int, ssd_gb: int) -> Optional[Dict[str, Part]]:
    """Cheapest compatible build around this CPU + GPU."""
    best = None
    for mobo in (m for m in parts("mobo") if m.socket == cpu.socket):
        ram = _cheapest([r for r in parts("ram") if r.mem == mobo.mem and r.gb == ram_gb])
        case = _cheapest([c for c in parts("case") if mobo.form in c.forms and (not gpu or gpu.length <= c.max_gpu)])
        if not ram or not case:
            continue
        b = {"cpu": cpu, "mobo": mobo, "ram": ram, "case": case,
             "storage": _cheapest([s for s in parts("storage") if s.gb == ssd_gb])}
        if gpu:
            b["gpu"] = gpu
        if not cpu.stock_cooler or cpu.power > 95:
            b["cooler"] = _cheapest([c for c in parts("cooler") if c.cool >= cpu.power])
        b["psu"] = _cheapest([p for p in parts("psu") if p.watt >= recommended_psu(b)])
        if not b["psu"] or ("cooler" in b and not b["cooler"]):
            continue
        if best is None or total_price(b) < total_price(best):
            best = b
    return best


def _score(b: Dict[str, Part], use: str) -> float:
    cpu, gpu = b["cpu"], b.get("gpu")
    g = gpu.game if gpu else 12
    if use == "work":
        return 0.65 * cpu.mt + 0.35 * g
    return 0.7 * g + 0.3 * cpu.game - 0.6 * max(0, g - cpu.game - 20)


def _candidates(use: str, ram_gb: int, ssd_gb: int):
    for cpu in parts("cpu"):
        gpus: list = list(parts("gpu"))
        if use == "work" and cpu.igpu:
            gpus.append(None)
        for gpu in gpus:
            b = _complete(cpu, gpu, ram_gb, ssd_gb)
            if b:
                yield b


def min_budget(use: str = "gaming") -> int:
    return min(total_price(b) for b in _candidates(use, 16, 500))


def build_for_budget(budget_usd: float, use: str = "gaming") -> Optional[Dict[str, Part]]:
    """Best-scoring compatible build that fits the budget (USD), then spend what is left on RAM / SSD."""
    if budget_usd <= 0:
        return None
    ram0, ssd0 = (16, 500) if budget_usd < 900 else (16, 1000) if budget_usd < 1300 else (32, 1000)
    best, best_key = None, None
    for b in _candidates(use, ram0, ssd0):
        price = total_price(b)
        if price > budget_usd:
            continue
        key = (round(_score(b, use), 2), -price)
        if best_key is None or key > best_key:
            best, best_key = b, key
    if best is None:
        return None
    # leftover upgrades, most useful first
    ups = [("ram", 32), ("storage", 1000), ("storage", 2000)]
    if use == "work":
        ups.append(("ram", 64))
    for kind, size in ups:
        cur = best[kind]
        if cur.gb >= size:
            continue
        mem = best["mobo"].mem if kind == "ram" else None
        opt = _cheapest([p for p in parts(kind) if p.gb == size and (mem is None or p.mem == mem)])
        if opt and total_price(best) - cur.price + opt.price <= budget_usd:
            best = dict(best, **{kind: opt})
    return best


def to_usd(amount: float, currency: str) -> float:
    return amount / SAR_PER_USD if currency == "SAR" else float(amount)


def money(usd: float, currency: str) -> str:
    v = usd * SAR_PER_USD if currency == "SAR" else usd
    return f"{v:,.0f} {'SAR' if currency == 'SAR' else 'USD'}"
