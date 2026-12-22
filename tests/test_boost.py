import os
import subprocess
import sys
import time

import psutil
import pytest

from core import boost
from core.boost import FakeReg, ExeTweaks, FSO_KEY, GPU_KEY, PowerBoost
from core.models import GameSettings


def settings_get(over=None):
    from settings.app_settings import DEFAULTS
    d = dict(DEFAULTS)
    d.update(over or {})
    return d.get


def test_profile_suggestions():
    assert boost.suggest_profile("Call of Duty®: Black Ops 6") == "gpu"
    assert boost.suggest_profile("Forza Horizon 5") == "fps"
    assert boost.suggest_profile("Counter-Strike 2") == "fps"
    assert boost.suggest_profile("Cyberpunk 2077") == "gpu"
    assert boost.suggest_profile("Some Indie Game") is None
    assert boost.suggest_profile("Some Indie Game", ["Racing"]) == "fps"


def test_resolve_profiles():
    gs = GameSettings(game_id=1)
    cod = boost.resolve(settings_get(), gs, "Call of Duty")
    assert cod.gpu and cod.fso and cod.priority == "above_normal" and not cod.close_bg
    forza = boost.resolve(settings_get(), gs, "Forza Horizon 5")
    assert forza.priority == "high" and forza.power and forza.close_bg
    other = boost.resolve(settings_get(), gs, "Indie")          # default profile = balanced
    assert other.gpu and not other.power
    gs.boost_mode = "off"
    assert boost.resolve(settings_get(), gs, "Forza") is None
    gs.boost_mode = "custom"
    gs.boost_priority, gs.boost_power, gs.boost_gpu, gs.boost_fso, gs.boost_close_bg = "", False, True, False, False
    c = boost.resolve(settings_get(), gs, "Forza")
    assert c.gpu and not c.priority and not c.power
    gs.boost_mode = "fps"
    assert boost.resolve(settings_get({"boost_enabled": False}), gs, "Forza") is None


def test_exe_tweaks_apply_and_exact_undo():
    reg = FakeReg()
    store = {}
    t = ExeTweaks(reg, lambda: store.get("b", {}), lambda b: store.__setitem__("b", b))
    a, b = r"C:\G\a.exe", r"C:\G\b.exe"
    reg.set(FSO_KEY, b, "~ RUNASADMIN")              # user's own compatibility flag must survive
    assert t.apply_gpu(a) and t.apply_fso(a) and t.apply_fso(b)
    assert reg.get(GPU_KEY, a) == "GpuPreference=2;"
    assert reg.get(FSO_KEY, a) == "~ DISABLEDXMAXIMIZEDWINDOWEDMODE"
    assert reg.get(FSO_KEY, b) == "~ RUNASADMIN DISABLEDXMAXIMIZEDWINDOWEDMODE"
    assert not t.apply_gpu(a)                        # idempotent
    assert t.revert([a], ["gpu"]) == 1 and reg.get(GPU_KEY, a) is None
    assert t.revert() == 2
    assert reg.get(FSO_KEY, a) is None and reg.get(FSO_KEY, b) == "~ RUNASADMIN"


class FakePower(boost.Power):
    def __init__(self, schemes, active):
        self.s, self.a, self.ov = schemes, active, None
        super().__init__(run=self.run)

    def run(self, *args):
        if args[0] == "/getactivescheme":
            return f"Power Scheme GUID: {self.a}  (x)"
        if args[0] == "/list":
            return "\n".join(f"Power Scheme GUID: {g}  (x)" for g in self.s)
        if args[0] == "/setactive":
            self.a = args[1]
            return ""

    def get_overlay(self):
        return self.ov

    def set_overlay(self, g):
        self.ov = g
        return True


def test_power_plan_switch_and_restore_refcounted():
    bal = "381b4222-f694-41f0-9685-ff5bb260df2e"
    p = FakePower([bal, boost.HIGH_PERF], bal)
    store = {}
    pb = PowerBoost(p, store.get, store.__setitem__)
    assert pb.acquire() == "scheme" and p.a == boost.HIGH_PERF
    assert pb.acquire() == "scheme"                  # second game
    pb.release()
    assert p.a == boost.HIGH_PERF                    # one game still running
    pb.release()
    assert p.a == bal and store["boost_power_restore"] is None


def test_power_overlay_fallback_and_crash_recovery():
    bal = "381b4222-f694-41f0-9685-ff5bb260df2e"
    p = FakePower([bal], bal)
    p.ov = "00000000-0000-0000-0000-000000000000"
    store = {}
    pb = PowerBoost(p, store.get, store.__setitem__)
    assert pb.acquire() == "overlay" and p.ov == boost.OVERLAY_BEST
    # TURBEX "crashes" here; a new instance restores on start
    PowerBoost(p, store.get, store.__setitem__).restore()
    assert p.ov == "00000000-0000-0000-0000-000000000000"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows priority classes")
def test_real_process_priority_and_background_app_close_reopen(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        proc = psutil.Process(child.pid)
        assert boost.set_priority(proc, "above_normal")
        assert proc.nice() == psutil.ABOVE_NORMAL_PRIORITY_CLASS
        assert boost.set_priority(proc, "high")
        assert proc.nice() == psutil.HIGH_PRIORITY_CLASS
    finally:
        child.kill()
    # close a "background app" by name and get its exe back for reopening
    exe = tmp_path / "bgapp_turbex_test.exe"
    import shutil
    shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
    bg = subprocess.Popen([str(exe), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
    time.sleep(0.5)
    assert bg.poll() is None
    reopen = boost.close_apps(["bgapp_turbex_test.exe"])
    assert bg.wait(timeout=10) is not None
    assert [os.path.normcase(x) for x in reopen] == [os.path.normcase(str(exe))]


def test_session_end_to_end_with_fakes(db):
    db.set_setting("boost_enabled", True)
    reg = FakeReg()
    bal = "381b4222-f694-41f0-9685-ff5bb260df2e"
    power = FakePower([bal, boost.HIGH_PERF], bal)
    from launcher.launcher import GameLauncher
    gl = GameLauncher(db, reg=reg, power=power)
    gs = GameSettings(game_id=1, boost_mode="fps")
    opts = boost.resolve(gl._setting, gs, "Forza Horizon 5")
    s = boost.BoostSession(opts, gl.tweaks, gl.power, lambda e: None)
    s.before_launch([r"C:\Games\Forza\ForzaHorizon5.exe", r"C:\Games\Forza\CrashReporter.exe"])
    assert reg.get(GPU_KEY, r"C:\Games\Forza\ForzaHorizon5.exe") == "GpuPreference=2;"
    assert reg.get(GPU_KEY, r"C:\Games\Forza\CrashReporter.exe") is None     # helpers are skipped
    assert power.a == boost.HIGH_PERF
    assert "boost_applied_power" in s.applied and "boost_applied_priority" in s.applied
    s.end()
    assert power.a == bal
    assert gl.tweaks.revert() == 2
