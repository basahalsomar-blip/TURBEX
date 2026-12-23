"""What should I play now: ranking by time and mood, reasons, variety."""
from types import SimpleNamespace

from app.i18n import S
from core import suggest

NOW = 1_800_000_000
DAY = 86400


def g(i, title, tracked=0, last=None, installed=True, hidden=False):
    return SimpleNamespace(id=i, title=title, tracked_seconds=tracked, last_played=last, installed=installed,
                           hidden=hidden, cover_path="")


def lib():
    return [g(1, "Long RPG", 90 * 3600, NOW - 2 * DAY), g(2, "Quick Rogue", 10 * 3600, NOW - 20 * DAY),
            g(3, "Never Played"), g(4, "Old Favorite", 40 * 3600, NOW - 40 * DAY),
            g(5, "Not Installed", installed=False), g(6, "Hidden", hidden=True)]


def sessions():
    out = []
    for _ in range(5):
        out.append({"game_id": 1, "duration_s": 150 * 60})
        out.append({"game_id": 2, "duration_s": 25 * 60})
    out.append({"game_id": 3, "duration_s": 20})          # under a minute: ignored
    return out


def ids(picks):
    return [p["game"].id for p in picks]


def test_avg_sessions():
    a = suggest.avg_sessions(sessions())
    assert a == {1: 150 * 60, 2: 25 * 60}


def test_only_installed_and_visible():
    for mood in suggest.MOODS:
        got = ids(suggest.suggest(lib(), sessions(), {}, {}, "mid", mood, n=10, now=NOW))
        assert 5 not in got and 6 not in got and sorted(got) == [1, 2, 3, 4]


def test_moods():
    j = {1: {"status": "playing"}, 3: {"status": "want"}}
    top = lambda t, m, r=None: ids(suggest.suggest(lib(), sessions(), r or {}, j, t, m, now=NOW))[0]
    assert top("long", "continue") == 1
    assert top("short", "new") == 3
    assert top("mid", "comfort", {4: 5}) == 4
    picks = suggest.suggest(lib(), sessions(), {}, j, "long", "continue", now=NOW)
    assert picks[0]["reasons"][0] == ("rs_playing", {}) and len(picks[0]["reasons"]) <= 3
    new = suggest.suggest(lib(), sessions(), {}, j, "short", "new", now=NOW)
    assert ("rs_want", {}) in new[0]["reasons"] and ("rs_new", {}) in new[0]["reasons"]


def test_time_fit():
    short = suggest.suggest(lib(), sessions(), {}, {}, "short", "comfort", n=4, now=NOW)
    fit = {p["game"].id: p["reasons"] for p in short}
    assert any(k == "rs_fits" for k, _ in fit[2]) and not any(k == "rs_fits" for k, _ in fit[1])


def test_variety_and_bad_input():
    a = ids(suggest.suggest(lib(), sessions(), {}, {}, "mid", "any", seed=1, n=4, now=NOW))
    b = ids(suggest.suggest(lib(), sessions(), {}, {}, "mid", "any", seed=1, n=4, now=NOW))
    assert a == b                                          # same seed, same picks
    seen = {tuple(ids(suggest.suggest(lib(), sessions(), {}, {}, "mid", "any", seed=s, now=NOW))) for s in range(12)}
    assert len(seen) > 1                                   # "another one" changes things
    assert suggest.suggest([], [], {}, {}, "mid", "any", now=NOW) == []
    assert len(suggest.suggest(lib(), None, {}, {}, "weird", "weird", now=NOW)) == 3


def test_strings():
    for k in ("pk_title", "pk_again", "pk_best", "pk_empty", "rs_try", "rs_fits", "rs_rated", "rs_missed"):
        assert k in S
    for m in suggest.MOODS:
        assert "pk_" + m in S
    for t in suggest.TIMES:
        assert "pk_" + t in S
