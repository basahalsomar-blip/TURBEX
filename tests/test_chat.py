"""Chat: leader powers (honor, mute, timeout, kick, ban, unban), limits, persistence and a real local server."""
import time

import pytest

from app.i18n import S
from core import chat
from core.chat import FOREVER, ChatCore

LEADER_ID = "leader0001"
A, B = "alice00001", "bobby00001"


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def payloads(outs, to=None, t=None):
    return [o.payload for o in outs if o.payload and (to is None or o.to == to) and (t is None or o.payload["t"] == t)]


@pytest.fixture
def srv():
    clock = Clock()
    core = ChatCore(LEADER_ID, "secret-token", now=clock)
    core.clock = clock
    for conn, ip in (("L", "127.0.0.1"), ("a", "10.0.0.2"), ("b", "10.0.0.3")):
        core.connect(conn, ip)
    core.handle("L", {"t": "hello", "id": LEADER_ID, "name": "Boss", "token": "secret-token"})
    core.handle("a", {"t": "hello", "id": A, "name": "Alice"})
    core.handle("b", {"t": "hello", "id": B, "name": "Bob"})
    return core


def say(core, conn, text, ch="general"):
    return core.handle(conn, {"t": "msg", "ch": ch, "text": text})


def test_leader_needs_the_host_token():
    core = ChatCore(LEADER_ID, "tok")
    core.connect("x", "10.0.0.9")
    out = core.handle("x", {"t": "hello", "id": LEADER_ID, "name": "Fake"})
    assert out[0].close and out[0].payload["code"] == "bad_identity"
    core.connect("y", "127.0.0.1")
    out = core.handle("y", {"t": "hello", "id": LEADER_ID, "name": "Boss", "token": "tok"})
    assert payloads(out, "y", "welcome")[0]["role"] == chat.LEADER


def test_messages_reach_everyone_and_history_is_kept(srv):
    out = say(srv, "a", "hello")
    msg = payloads(out, "*", "msg")[0]["msg"]
    assert msg["name"] == "Alice" and msg["text"] == "hello" and msg["role"] == chat.MEMBER
    assert srv.history["general"][-1]["text"] == "hello"
    assert payloads(say(srv, "a", "x", ch="nope"), "a", "error")[0]["code"] == "no_channel"
    assert payloads(say(srv, "a", "y" * (chat.MAX_TEXT + 1)), "a", "error")[0]["code"] == "too_long"


def test_only_leader_moderates(srv):
    out = srv.handle("a", {"t": "mod", "action": "ban", "target": B})
    assert payloads(out, "a", "error")[0]["code"] == "not_leader"
    assert B not in srv.bans
    out = srv.handle("L", {"t": "mod", "action": "ban", "target": LEADER_ID})
    assert payloads(out, "L", "error")[0]["code"] == "not_yourself"


def test_honor(srv):
    out = srv.handle("L", {"t": "mod", "action": "honor", "target": A})
    assert srv.members[A].role == chat.HONOR
    assert payloads(out, "a", "notice")[0]["code"] == "honored"
    assert payloads(say(srv, "a", "hi"), "*", "msg")[0]["msg"]["role"] == chat.HONOR
    srv.handle("L", {"t": "mod", "action": "unhonor", "target": A})
    assert srv.members[A].role == chat.MEMBER


def test_mute_and_unmute(srv):
    srv.handle("L", {"t": "mod", "action": "mute", "target": A})
    assert srv.members[A].muted_until == FOREVER
    assert payloads(say(srv, "a", "hi"), "a", "error")[0]["code"] == "muted"
    assert payloads(say(srv, "b", "hi"), "*", "msg")                    # others still talk
    srv.handle("L", {"t": "mod", "action": "unmute", "target": A})
    assert payloads(say(srv, "a", "back"), "*", "msg")


def test_timeout_ends_by_itself(srv):
    out = srv.handle("L", {"t": "mod", "action": "timeout", "target": B, "minutes": 5})
    assert payloads(out, "b", "notice")[0]["minutes"] == 5
    err = payloads(say(srv, "b", "hi"), "b", "error")[0]
    assert err["code"] == "timeout" and err["until"] == srv.clock.t + 300
    assert payloads(srv.handle("L", {"t": "mod", "action": "timeout", "target": B, "minutes": 7}), "L",
                    "error")[0]["code"] == "bad_minutes"
    srv.clock.t += 301
    assert payloads(say(srv, "b", "free"), "*", "msg")


def test_kick_and_ban_and_unban(srv):
    out = srv.handle("L", {"t": "mod", "action": "kick", "target": B})
    bye = [o for o in out if o.to == "b"]
    assert bye[0].close and bye[0].payload["code"] == "kicked"
    assert B not in srv.online_ids()
    assert say(srv, "b", "still here?") == []                           # ignored while closing
    srv.disconnect("b")
    srv.connect("b2", "10.0.0.3")
    assert payloads(srv.handle("b2", {"t": "hello", "id": B, "name": "Bob"}), "b2", "welcome")   # kick != ban

    out = srv.handle("L", {"t": "mod", "action": "ban", "target": A})
    assert [o for o in out if o.to == "a" and o.close][0].payload["code"] == "banned"
    assert payloads(out, "L", "bans")[0]["bans"][0]["id"] == A
    srv.disconnect("a")
    srv.connect("a2", "10.0.0.2")
    assert srv.handle("a2", {"t": "hello", "id": A, "name": "Alice"})[0].payload["code"] == "banned"
    srv.connect("a3", "10.0.0.2")                                       # new identity, same IP: still banned
    assert srv.handle("a3", {"t": "hello", "id": "newid00001", "name": "Al"})[0].payload["code"] == "banned"
    members = payloads(out, "*", "members")[0]["members"]
    assert A not in {m["id"] for m in members}

    srv.handle("L", {"t": "mod", "action": "unban", "target": A})
    assert A not in srv.bans
    srv.connect("a4", "10.0.0.2")
    assert payloads(srv.handle("a4", {"t": "hello", "id": A, "name": "Alice"}), "a4", "welcome")


def test_people_list_and_offline(srv):
    m = {x["id"]: x for x in srv.members_payload()["members"]}
    assert m[LEADER_ID]["role"] == chat.LEADER and m[A]["online"] and m[B]["online"]
    out = srv.disconnect("b")
    assert {x["id"]: x for x in payloads(out, "*", "members")[0]["members"]}[B]["online"] is False


def test_rate_limit_and_password_and_names():
    clock = Clock()
    core = ChatCore(LEADER_ID, "t", password="pw", now=clock)
    core.connect("a", "1.2.3.4")
    assert core.handle("a", {"t": "hello", "id": A, "name": "Ann", "pw": "no"})[0].payload["code"] == "bad_password"
    core.connect("b", "1.2.3.5")
    core.handle("b", {"t": "hello", "id": A, "name": "Ann", "pw": "pw"})
    for i in range(chat.RATE_N):
        assert payloads(say(core, "b", f"m{i}"), "*", "msg")
    assert payloads(say(core, "b", "spam"), "b", "error")[0]["code"] == "slow"
    clock.t += chat.RATE_SEC + 0.1
    assert payloads(say(core, "b", "ok"), "*", "msg")
    core.connect("c", "1.2.3.6")
    w = payloads(core.handle("c", {"t": "hello", "id": B, "name": "ann", "pw": "pw"}), "c", "welcome")[0]
    assert w["name"] != "ann"                                           # same name as someone online


def test_channels_and_persistence(srv):
    srv.handle("L", {"t": "chan_add", "name": "Clan Wars"})
    assert "clan-wars" in srv.channels
    assert payloads(srv.handle("a", {"t": "chan_add", "name": "x"}), "a", "error")[0]["code"] == "not_leader"
    say(srv, "a", "gg", ch="clan-wars")
    srv.handle("L", {"t": "mod", "action": "ban", "target": B})
    srv.handle("L", {"t": "mod", "action": "honor", "target": A})
    again = ChatCore(LEADER_ID, "new-token", state=srv.save())
    assert "clan-wars" in again.channels and again.history["clan-wars"][-1]["text"] == "gg"
    assert B in again.bans and again.members[A].role == chat.HONOR
    srv.handle("L", {"t": "chan_del", "name": "clan-wars"})
    assert "clan-wars" not in srv.channels


def test_texts_are_translated():
    codes = ("muted", "timeout", "slow", "too_long", "not_leader", "not_yourself", "no_member", "no_channel",
             "bad_channel", "too_many_channels", "last_channel", "bad_password")
    for c in codes:
        assert "ch_err_" + c in S
    for c in ("lost", "refused", "banned", "kicked", "replaced", "bad_password", "bad_identity", "bad_hello"):
        assert "ch_closed_" + c in S
    for c in ("honored", "unhonored", "muted", "unmuted", "timeout"):
        assert "ch_notice_" + c in S
    for c in chat.DEFAULT_CHANNELS:
        assert "ch_chan_" + c in S


def _dispose(app, *objs):
    """Destroy Qt objects now (not in a later test's garbage collection)."""
    import gc
    from PySide6.QtCore import QCoreApplication, QEvent
    for o in objs:
        sock = getattr(o, "sock", None)
        if sock is not None:
            sock.abort()
    end = time.time() + 0.3
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    for o in objs:
        o.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()


def test_real_server_two_people(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from ui.chat_net import ChatClient, ChatServer, parse_address

    assert parse_address("192.168.1.5:47800", 1) == ("192.168.1.5", 47800)
    assert parse_address("host", 47800) == ("host", 47800) and parse_address("a:b", 1) is None

    srv = ChatServer(LEADER_ID, 0, "", tmp_path / "chat.json")
    assert srv.server.listen()                      # any free port on localhost
    port = srv.server.serverPort()
    got = {"L": [], "a": []}
    closed = []
    lead, alice = ChatClient(), ChatClient()
    lead.event.connect(got["L"].append)
    alice.event.connect(got["a"].append)
    alice.closed.connect(closed.append)

    def wait(cond, secs=5):
        end = time.time() + secs
        while time.time() < end and not cond():
            app.processEvents()
            time.sleep(0.01)
        assert cond()

    lead.open("127.0.0.1", port, {"id": LEADER_ID, "name": "Boss", "token": srv.token})
    wait(lambda: any(e["t"] == "welcome" for e in got["L"]))
    alice.open("127.0.0.1", port, {"id": A, "name": "Alice"})
    wait(lambda: any(e["t"] == "welcome" for e in got["a"]))
    alice.send({"t": "msg", "ch": "general", "text": "salam"})
    wait(lambda: any(e["t"] == "msg" and e["msg"]["text"] == "salam" for e in got["L"]))
    lead.send({"t": "mod", "action": "ban", "target": A})
    wait(lambda: closed == ["banned"])
    srv.core.dirty = True
    srv.stop()
    assert (tmp_path / "chat.json").exists()
    _dispose(app, lead, alice, srv)


def test_chat_page_builds():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ui.pages.chat import ChatPage, message_html
    p = ChatPage(ctl=None)
    assert p.stack.currentIndex() == 0
    p.on_event({"t": "welcome", "you": LEADER_ID, "role": "leader", "name": "Boss", "channels": ["general"],
                "history": {"general": [{"name": "<b>x</b>", "text": "<script>", "role": "member", "ts": 0}]}})
    assert p.stack.currentIndex() == 1 and p.is_leader()
    assert "&lt;script&gt;" in message_html({"name": "a", "text": "<script>"})
    p.on_event({"t": "members", "members": [{"id": LEADER_ID, "name": "Boss", "role": "leader", "online": True,
                                              "muted": 0},
                                             {"id": A, "name": "Alice", "role": "member", "online": False,
                                              "muted": -1}]})
    assert p.mem_list.count() >= 4
    p.on_event({"t": "members", "members": [{"id": LEADER_ID, "name": "Boss", "role": "leader", "online": True,
                                              "muted": -1}]})
    assert not p.input.isEnabled()
    p.on_closed("kicked")
    assert p.stack.currentIndex() == 0 and p.status.text()
    _dispose(QApplication.instance(), p)


# ---------------------------------------------------------------------------------------------- voice
def test_voice_rooms_relay_audio_only_inside_the_room(srv):
    out = srv.handle("a", {"t": "vjoin", "room": "lounge"})
    assert payloads(out, "*", "voice")[0]["rooms"]["lounge"] == [A]
    srv.handle("b", {"t": "vjoin", "room": "lounge"})
    srv.handle("L", {"t": "vjoin", "room": "gaming"})
    out = srv.handle("a", {"t": "a", "d": "QUJD"})
    assert [o.to for o in out] == ["b"] and out[0].payload == {"t": "a", "f": A, "d": "QUJD"}
    assert srv.handle("a", {"t": "a", "d": "x" * (chat.MAX_AUDIO + 1)}) == []
    assert payloads(srv.handle("a", {"t": "vjoin", "room": "nope"}), "a", "error")[0]["code"] == "no_channel"
    srv.handle("b", {"t": "vleave"})
    assert srv.handle("a", {"t": "a", "d": "QUJD"}) == []               # alone in the room


def test_muted_people_are_silent_in_voice_and_vkick(srv):
    srv.handle("a", {"t": "vjoin", "room": "lounge"})
    srv.handle("b", {"t": "vjoin", "room": "lounge"})
    srv.handle("L", {"t": "mod", "action": "timeout", "target": A, "minutes": 1})
    assert srv.handle("a", {"t": "a", "d": "QUJD"}) == []
    out = srv.handle("L", {"t": "mod", "action": "vkick", "target": B})
    assert payloads(out, "b", "notice")[0]["code"] == "vkicked"
    assert B not in srv.voice
    assert payloads(srv.handle("L", {"t": "mod", "action": "vkick", "target": B}), "L",
                    "error")[0]["code"] == "not_in_voice"


def test_voice_left_on_disconnect_and_ban_and_audio_rate(srv):
    srv.handle("a", {"t": "vjoin", "room": "lounge"})
    srv.handle("b", {"t": "vjoin", "room": "lounge"})
    sent = sum(1 for _ in range(chat.AUDIO_PER_SEC + 20) if srv.handle("a", {"t": "a", "d": "QUJD"}))
    assert sent == chat.AUDIO_PER_SEC
    srv.clock.t += 1.0
    assert srv.handle("a", {"t": "a", "d": "QUJD"})
    out = srv.disconnect("b")
    assert B not in payloads(out, "*", "voice")[0]["rooms"]["lounge"]
    srv.handle("L", {"t": "mod", "action": "ban", "target": A})
    assert A not in srv.voice


def test_voice_room_add_delete_and_saved(srv):
    srv.handle("L", {"t": "chan_add", "name": "Squad", "voice": True})
    assert "squad" in srv.voice_rooms and "squad" not in srv.channels
    srv.handle("a", {"t": "vjoin", "room": "squad"})
    again = ChatCore(LEADER_ID, "x", state=srv.save())
    assert "squad" in again.voice_rooms
    srv.handle("L", {"t": "chan_del", "name": "squad", "voice": True})
    assert "squad" not in srv.voice_rooms and A not in srv.voice


def test_voice_audio_helpers():
    from array import array
    from ui import voice
    silent = bytes(voice.FRAME_BYTES)
    loud = array("h", [8000, -8000] * (voice.SAMPLES // 2)).tobytes()
    assert voice.rms(silent) == 0 and voice.rms(loud) > voice.GATE
    g = voice.VoiceGate(hang=2)
    assert not g.feed(silent) and g.feed(loud) and g.feed(silent) and g.feed(silent) and not g.feed(silent)
    big = array("h", [30000] * voice.SAMPLES).tobytes()
    mixed = array("h")
    mixed.frombytes(voice.mix([big, big]))
    assert mixed[0] == 32767                                           # clipped, no overflow
    mx = voice.Mixer()
    mx.push("p", loud, now=10.0)
    assert mx.pull() is None                                           # waits for PRIME frames
    mx.push("p", loud, now=10.0)
    assert mx.pull() == loud and mx.pull() == loud and mx.pull() is None
    assert mx.speaking(now=10.1) == {"p"} and mx.speaking(now=11) == set()
    mx.push("p", b"short")
    assert len(mx.queues["p"]) == 0


def test_chat_avatars_and_grouping():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ui.pages.chat import avatar_image, messages_html
    img = avatar_image("Sara", "#5865f2", 40)
    assert img.width() == 40 and not img.isNull()
    msgs = [{"from": A, "name": "A", "text": "1", "ts": 100}, {"from": A, "name": "A", "text": "2", "ts": 160},
            {"from": B, "name": "B", "text": "3", "ts": 170}]
    out = messages_html(msgs)
    assert out.count("<img") == 2                                      # second message grouped under the first
