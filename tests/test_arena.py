"""Training arena: targets, scoring, ranks, records and the screens."""
import random

from app.i18n import S
from core import aim


class FakeSettings(dict):
    def set(self, k, v):
        self[k] = v


def test_target_life_and_hits():
    t = aim.Target(100, 100, 30, born=1.0, life=2.0)
    assert t.size_at(0.5) == 0 and t.size_at(3.5) == 0
    assert abs(t.size_at(1.5) - 30) < 1e-9                       # full size early on
    assert 0 < t.size_at(2.8) < 30                                # shrinking at the end
    assert t.hit(110, 100, 1.5) and not t.hit(140, 100, 1.5)
    assert t.expired(3.1) and not t.expired(2.9)


def test_round_scoring():
    r = aim.AimRound(800, 600, "normal", seed=7)
    r.update(0.0)
    assert len(r.targets) == aim.DIFFICULTY["normal"][3]
    for tg in r.targets:                                          # all inside the arena
        assert tg.r <= tg.x <= 800 - tg.r and tg.r <= tg.y <= 600 - tg.r
    tg = r.targets[0]
    pts, got = r.click(tg.x, tg.y, 0.2)                           # fast, dead center
    assert got is tg and pts >= 250 and r.hits == 1 and r.combo == 1
    pts2, none = r.click(-50, -50, 0.3)                           # click on nothing
    assert pts2 == 0 and none is None and r.misses == 1 and r.combo == 0
    assert r.accuracy() == 0.5
    r.update(10.0)                                                # old ones expire: counted as missed
    assert r.missed >= 2 and len(r.targets) == 3
    assert r.radius_at(0) > r.radius_at(aim.ROUND_SECONDS)
    res = r.result()
    assert res["hits"] == 1 and res["accuracy"] == 50 and res["rank"][0] in {k for _, k, _ in aim.AIM_RANKS}


def test_combo_multiplier():
    r = aim.AimRound(800, 600, "easy", seed=3)
    pts = []
    for i in range(6):
        r.update(i * 0.5)
        tg = r.targets[0]
        pts.append(r.click(tg.x, tg.y, tg.born + 0.15)[0])
    assert r.best_combo == 6 and pts[5] > pts[0]                  # x2 from the 5th hit in a row


def test_ranks_and_reaction():
    assert aim.aim_rank(0)[0] == "bronze" and aim.aim_rank(4000)[0] == "gold" and aim.aim_rank(99999)[0] == "legend"
    assert aim.reaction_rank(400)[0] == "bronze" and aim.reaction_rank(250)[0] == "gold"
    assert aim.reaction_rank(180)[0] == "legend"
    s = aim.reaction_summary([300, 250, None, 200])
    assert s == {"avg": 250, "best": 200, "rounds": 3, "rank": aim.reaction_rank(250)}
    assert aim.reaction_summary([])["avg"] == 0
    rng = random.Random(1)
    assert all(1.4 <= aim.reaction_delay(rng) <= 4.2 for _ in range(50))
    for _, k, _ in aim.AIM_RANKS:
        assert "rank_" + k in S


def test_records():
    s = FakeSettings()
    assert aim.save_record(s, "aim_normal", 3000) is True
    assert aim.save_record(s, "aim_normal", 2000) is False        # higher is better
    assert aim.save_record(s, "aim_normal", 3500) is True
    assert aim.save_record(s, "reaction", 260) is True
    assert aim.save_record(s, "reaction", 300) is False           # lower is better
    assert aim.save_record(s, "reaction", 0) is False
    assert aim.load_records(s) == {"aim_normal": 3500, "reaction": 260}
    assert aim.load_records(FakeSettings(arena_records="bad")) == {}
    assert aim.save_record(None, "reaction", 200) is False


def test_dialog_flow():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.arena import ArenaDialog

    class Ctl(QObject):
        toast = Signal(str, str)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    d = ArenaDialog(ctl)
    assert d.stack.currentIndex() == 0 and "arena_no_record" not in d.rec_aim.text()
    d.aim_view.resize(800, 600)
    d.aim_view.start("hard")
    d.aim_view.grab()
    d.aim_view.stop()
    d._aim_done({"score": 4200, "hits": 30, "misses": 2, "missed": 3, "accuracy": 94, "avg_ms": 410,
                 "best_combo": 12, "rank": aim.aim_rank(4200)})
    assert d.stack.currentWidget() is d.res_page and d.res_record.text()          # new record shown
    d._rx_done([250, 240, 260, 230, 270])
    assert aim.load_records(ctl.settings)["reaction"] == 250
    d.show_menu()
    assert "4,200" in d.rec_aim.text() and "250" in d.rec_rx.text()
    d.rx_view.resize(600, 400)
    d.rx_view.start()
    d.rx_view.grab()
    d.rx_view.stop()
    for k in ("arena_open", "arena_aim_lines", "arena_rx_lines", "rx_go", "rx_early", "arena_new_record"):
        assert k in S
    d.deleteLater()


def test_parse_board():
    raw = {"top": [{"rank": 1, "name": "Ace", "score": 9000, "me": False},
                   {"rank": "2", "name": None, "score": "7000", "me": True}, "junk", {"rank": "x"}],
           "me": {"rank": 2, "score": 7000}, "players": "15"}
    b = aim.parse_board(raw)
    assert [r["name"] for r in b["top"]] == ["Ace", "Player"] and b["top"][1]["me"] is True
    assert b["me"] == {"rank": 2, "score": 7000} and b["players"] == 15
    assert aim.parse_board(None) == {"top": [], "me": None, "players": 0}
    assert aim.parse_board({"top": [], "me": None})["me"] is None
    assert aim.fmt_score("reaction", 230) == "230 ms" and aim.fmt_score("aim_hard", 12345) == "12,345"
    for k in aim.BOARDS:
        assert "lb_" + k in S


def test_leaderboard_view():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.arena import ArenaDialog

    class Ctl(QObject):
        toast = Signal(str, str)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    got = []
    ctl.toast.connect(lambda m, k: got.append(k))
    d = ArenaDialog(ctl)
    d.board.show_board("aim_normal", aim.parse_board({"top": [{"rank": 1, "name": "Me", "score": 5000, "me": True}],
                                                      "me": {"rank": 1, "score": 5000}, "players": 1}))
    assert "#1" in d.board.me.text() and d.board.rows.count() == 2
    d.board.show_board("reaction", aim.parse_board({}))
    assert d.board.status.text() == S["lb_empty"][0] or d.board.status.text() == S["lb_empty"][1]
    d._rx_done([250, 240, 260, 230, 270])
    assert d.last == ("reaction", 250) and d.publish.isEnabled()
    d._published("reaction", {"error": "lb_err_bad"})
    assert got[-1] == "error" and d.publish.isEnabled()
    d.deleteLater()
