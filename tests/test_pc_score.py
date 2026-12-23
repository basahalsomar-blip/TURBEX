"""Gaming score, safety tip rotation and the programs summary."""
import datetime as dt
from types import SimpleNamespace

from app.i18n import S
from core import pc_score

GB = 1024 ** 3


def test_score_and_tiers():
    assert pc_score.gaming_score(0, 0, 0) == 0
    assert pc_score.gaming_score(16 * GB, 64 * GB, 32) == 100                  # capped
    low = pc_score.gaming_score(2 * GB, 8 * GB, 4)
    mid = pc_score.gaming_score(6 * GB, 16 * GB, 8)
    high = pc_score.gaming_score(12 * GB, 32 * GB, 16)
    assert low < mid < high == 100
    assert pc_score.tier(low)[0] == "light" and pc_score.tier(mid)[0] == "medium"
    assert pc_score.tier(70)[0] == "strong" and pc_score.tier(100)[0] == "beast"
    assert pc_score.weakest(2 * GB, 32 * GB, 16) == "gpu"
    assert pc_score.weakest(12 * GB, 8 * GB, 16) == "ram"
    assert pc_score.weakest(12 * GB, 32 * GB, 16) == ""
    for k in ("light", "medium", "strong", "beast"):
        assert "tier_" + k in S and "tier_" + k + "_d" in S
    for k in ("gpu", "ram", "cpu"):
        assert "score_weak_" + k in S


def test_tips_rotate_and_exist():
    days = {pc_score.tip_of_day(dt.date(2026, 1, 1) + dt.timedelta(days=i)) for i in range(pc_score.TIPS)}
    assert days == set(range(1, pc_score.TIPS + 1))
    for i in range(1, pc_score.TIPS + 1):
        assert f"sec_tip_{i}" in S


def test_programs_summary():
    items = [SimpleNamespace(name="A", size_kb=100), SimpleNamespace(name="B", size_kb=0),
             SimpleNamespace(name="C", size_kb=5000), SimpleNamespace(name="D", size_kb=300)]
    s = pc_score.programs_summary(items, top=2)
    assert s == {"count": 4, "size_kb": 5400, "biggest": [("C", 5000), ("D", 300)]}
