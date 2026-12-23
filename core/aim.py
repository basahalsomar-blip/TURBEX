"""Training arena logic: aim trainer targets and scoring, reaction test, ranks and personal records.
No Qt here so it is easy to test."""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field

ROUND_SECONDS = 30
REACTION_ROUNDS = 5

# difficulty -> (start radius px, smallest radius px, target lifetime s, targets on screen)
DIFFICULTY = {
    "easy": (42, 26, 2.6, 2),
    "normal": (34, 18, 1.9, 3),
    "hard": (26, 12, 1.3, 3),
}

AIM_RANKS = ((0, "bronze", "🥉"), (1500, "silver", "🥈"), (3500, "gold", "🥇"), (6000, "diamond", "💎"),
             (9000, "legend", "👑"))
REACTION_RANKS = ((10_000, "bronze", "🥉"), (330, "silver", "🥈"), (270, "gold", "🥇"), (225, "diamond", "💎"),
                  (190, "legend", "👑"))


@dataclass
class Target:
    x: float
    y: float
    r: float
    born: float           # seconds since round start
    life: float

    def size_at(self, t: float) -> float:
        """Grows in fast, then shrinks until it disappears."""
        age = t - self.born
        if age < 0 or age > self.life:
            return 0.0
        grow = min(1.0, age / 0.12)
        shrink = 1.0 - max(0.0, (age - self.life * 0.45) / (self.life * 0.55))
        return self.r * grow * max(0.0, shrink)

    def hit(self, px: float, py: float, t: float) -> bool:
        s = self.size_at(t)
        return s > 0 and math.hypot(px - self.x, py - self.y) <= s

    def expired(self, t: float) -> bool:
        return t - self.born > self.life


@dataclass
class AimRound:
    width: int
    height: int
    difficulty: str = "normal"
    seed: int = 0
    targets: list = field(default_factory=list)
    hits: int = 0
    misses: int = 0          # clicks on nothing
    missed: int = 0          # targets that vanished
    score: int = 0
    combo: int = 0
    best_combo: int = 0
    reaction_sum: float = 0.0

    def __post_init__(self):
        self.rng = random.Random(self.seed or None)

    def params(self):
        return DIFFICULTY.get(self.difficulty, DIFFICULTY["normal"])

    def radius_at(self, t: float) -> float:
        start, smallest, _life, _n = self.params()
        k = min(1.0, max(0.0, t / ROUND_SECONDS))
        return start - (start - smallest) * k

    def spawn(self, t: float) -> Target:
        _s, _m, life, _n = self.params()
        r = self.radius_at(t)
        margin = r + 12
        for _ in range(20):          # keep targets apart
            x = self.rng.uniform(margin, max(margin + 1, self.width - margin))
            y = self.rng.uniform(margin + 40, max(margin + 41, self.height - margin))
            if all(math.hypot(x - o.x, y - o.y) > o.r + r + 10 for o in self.targets):
                break
        tg = Target(x, y, r, t, life)
        self.targets.append(tg)
        return tg

    def update(self, t: float):
        """Drop expired targets and keep the screen filled."""
        alive = []
        for tg in self.targets:
            if tg.expired(t):
                self.missed += 1
                self.combo = 0
            else:
                alive.append(tg)
        self.targets = alive
        want = self.params()[3]
        while len(self.targets) < want and t < ROUND_SECONDS:
            self.spawn(t)

    def click(self, px: float, py: float, t: float):
        """Returns (points, target) for a hit, or (0, None) for a miss."""
        for tg in sorted(self.targets, key=lambda o: o.born):
            if tg.hit(px, py, t):
                self.targets.remove(tg)
                age = max(0.0, t - tg.born)
                speed = max(0.0, 1.0 - age / tg.life)                 # 1 = instant
                dist = math.hypot(px - tg.x, py - tg.y) / max(1.0, tg.size_at(t) or tg.r)
                bull = dist < 0.35                                     # center hit
                self.combo += 1
                self.best_combo = max(self.best_combo, self.combo)
                pts = int(100 + 150 * speed + (60 if bull else 0)) * (1 + min(self.combo, 20) // 5)
                self.score += pts
                self.hits += 1
                self.reaction_sum += age
                return pts, tg
        self.misses += 1
        self.combo = 0
        self.score = max(0, self.score - 25)
        return 0, None

    def accuracy(self) -> float:
        shots = self.hits + self.misses
        return self.hits / shots if shots else 0.0

    def avg_ms(self) -> int:
        return int(self.reaction_sum * 1000 / self.hits) if self.hits else 0

    def result(self) -> dict:
        return {"score": self.score, "hits": self.hits, "misses": self.misses, "missed": self.missed,
                "accuracy": round(self.accuracy() * 100), "avg_ms": self.avg_ms(), "best_combo": self.best_combo,
                "rank": aim_rank(self.score)}


def aim_rank(score: int) -> tuple:
    """(key, emoji) for an aim score."""
    out = AIM_RANKS[0]
    for limit, key, emoji in AIM_RANKS:
        if score >= limit:
            out = (limit, key, emoji)
    return out[1], out[2]


def reaction_rank(ms: int) -> tuple:
    """(key, emoji) for an average reaction time (lower is better)."""
    out = REACTION_RANKS[0]
    for limit, key, emoji in REACTION_RANKS:
        if ms <= limit:
            out = (limit, key, emoji)
    return out[1], out[2]


def reaction_delay(rng: random.Random) -> float:
    """How long to wait before the screen turns green (seconds)."""
    return rng.uniform(1.4, 4.2)


def reaction_summary(times_ms: list) -> dict:
    valid = [t for t in times_ms if t is not None and t > 0]
    if not valid:
        return {"avg": 0, "best": 0, "rounds": 0, "rank": REACTION_RANKS[0][1:]}
    avg = int(sum(valid) / len(valid))
    return {"avg": avg, "best": min(valid), "rounds": len(valid), "rank": reaction_rank(avg)}


# ------------------------------------------------------------------------------- personal records
KEY = "arena_records"


def load_records(settings) -> dict:
    try:
        v = json.loads(settings.get(KEY) or "{}") if settings is not None else {}
    except (TypeError, ValueError):
        v = {}
    return v if isinstance(v, dict) else {}


def save_record(settings, kind: str, value: int) -> bool:
    """Store if it's a new record. kind: aim_<difficulty> (higher is better) or reaction (lower is better).
    Returns True for a new record."""
    if settings is None or not value:
        return False
    rec = load_records(settings)
    old = rec.get(kind)
    better = old is None or (value < old if kind == "reaction" else value > old)
    if better:
        rec[kind] = int(value)
        settings.set(KEY, json.dumps(rec))
    return better


# ------------------------------------------------------------------------------- global leaderboard
BOARDS = ("aim_easy", "aim_normal", "aim_hard", "reaction")


def parse_board(data) -> dict:
    """Clean the server's arena_top answer: {"top": [{"rank","name","score","me"}], "me": {...}|None, "players"}."""
    if not isinstance(data, dict):
        return {"top": [], "me": None, "players": 0}
    top = []
    for row in data.get("top") or []:
        if not isinstance(row, dict):
            continue
        try:
            top.append({"rank": int(row.get("rank") or 0), "name": str(row.get("name") or "Player")[:24],
                        "score": int(row.get("score") or 0), "me": bool(row.get("me"))})
        except (TypeError, ValueError):
            continue
    me = data.get("me")
    if isinstance(me, dict) and me.get("rank"):
        me = {"rank": int(me["rank"]), "score": int(me.get("score") or 0)}
    else:
        me = None
    try:
        players = int(data.get("players") or 0)
    except (TypeError, ValueError):
        players = 0
    return {"top": top, "me": me, "players": players}


def fmt_score(kind: str, score: int) -> str:
    return f"{score} ms" if kind == "reaction" else f"{score:,}"


def submit_score(settings, kind: str, score: int) -> dict:
    """Send a score to the global board (network: run in a worker)."""
    from ui.chat_net import my_identity
    from ui.moderation_net import device_key, rpc
    return rpc("arena_submit", {"p_id": my_identity(settings), "p_key": device_key(settings),
                                "p_kind": kind, "p_score": int(score)}) or {}


def fetch_board(settings, kind: str) -> dict:
    from ui.chat_net import my_identity
    from ui.moderation_net import rpc
    me = my_identity(settings) if settings is not None else ""
    return parse_board(rpc("arena_top", {"p_kind": kind, "p_id": me}))
