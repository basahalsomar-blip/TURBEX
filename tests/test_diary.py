"""Play diary: entries, limits, moods, summary and the prompt."""
from types import SimpleNamespace

from app.i18n import S
from core import diary


class FakeSettings(dict):
    def set(self, k, v):
        self[k] = v


def games():
    return [SimpleNamespace(id=1, title="Elden Ring"), SimpleNamespace(id=2, title="Hades"),
            SimpleNamespace(id=3, title="Celeste")]


def test_add_load_remove():
    s = FakeSettings()
    assert diary.add(s, 1, "love", "  beat the boss!  ", 3600, ts=100)
    assert not diary.add(s, 1, "weird") and not diary.add(None, 1, "good")
    assert diary.load(s) == [{"game_id": 1, "ts": 100, "duration": 3600, "mood": "love", "note": "beat the boss!"}]
    diary.add(s, 1, "rage", "x" * 999, ts=200)
    assert len(diary.load(s)[1]["note"]) == 280
    assert [e["ts"] for e in diary.for_game(s, 1)] == [200, 100]
    assert diary.remove(s, 1, 200) and not diary.remove(s, 1, 999)
    assert len(diary.load(s)) == 1
    for i in range(diary.MAX + 20):
        diary.add(s, 2, "good", ts=1000 + i)
    assert len(diary.load(s)) == diary.MAX
    assert diary.load(FakeSettings(play_diary="bad")) == [] and diary.load(None) == []
    assert diary.load(FakeSettings(play_diary='[{"game_id": "x", "mood": "good"}, {"mood": "??"}]')) == []


def test_should_ask_and_mood():
    s = FakeSettings()
    assert not diary.should_ask(s, 60) and not diary.should_ask(s, None) and diary.should_ask(s, 900)
    s.set("diary_prompt", "off")
    assert not diary.should_ask(s, 9000)
    assert diary.game_mood([]) is None
    mk = lambda *ms: [{"mood": m} for m in ms]
    assert diary.game_mood(mk("love", "love", "good")) == "😍"
    assert diary.game_mood(mk("good", "meh")) == "🙂"
    assert diary.game_mood(mk("rage", "rage", "meh")) == "😤"


def test_summary():
    s = FakeSettings()
    for gid, mood, note in ((1, "love", "wow"), (1, "good", ""), (2, "rage", "ugh"), (2, "rage", ""), (2, "meh", ""),
                            (3, "good", ""), (3, "love", "nice"), (99, "love", "removed game")):
        diary.add(s, gid, mood, note)
    out = diary.summary(s, games())
    assert out["total"] == 7 and out["counts"] == {"love": 2, "good": 2, "meh": 1, "rage": 2}
    assert out["happiest"][0] in ("Elden Ring", "Celeste") and out["happiest"][1] > 80
    assert out["rage"] == ("Hades", 2) and out["good_run"] == 2
    assert out["latest"][0][0] == "Celeste" and len(out["latest"]) == 5
    assert diary.summary(FakeSettings(), games())["happiest"] is None


def test_prompt_widget():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.diary import SessionPrompt, ask

    class Ctl(QObject):
        toast = Signal(str, str)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    ctl.game = lambda gid: SimpleNamespace(id=gid, title="Hades") if gid == 2 else None
    got = []
    ctl.toast.connect(lambda m, k: got.append(k))
    w = SessionPrompt(ctl, 2, "Hades", 1800)
    w.save()                                               # nothing picked yet: no save
    assert diary.load(ctl.settings) == []
    w.pick("love")
    w.note.setText("great run")
    w.save()
    assert diary.load(ctl.settings)[0]["note"] == "great run" and got == ["success"]
    assert ask(ctl, 2, 60) is None and ask(ctl, 7, 1800) is None
    p = ask(ctl, 2, 1800)
    assert p is not None
    p.turn_off()
    assert ctl.settings["diary_prompt"] == "off" and ask(ctl, 2, 1800) is None
    for m in diary.MOODS:
        assert "dy_" + m in S
    for k in ("dy_q", "dy_sub", "dy_sub_manual", "dy_title", "dy_empty", "dy_stats", "dy_happiest", "dy_setting"):
        assert k in S
