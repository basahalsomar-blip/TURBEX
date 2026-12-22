"""Performance page tweaks: documented Windows settings, each with a risk level, all reversible.

Every tweak is a list of registry values (HKCU or HKLM) or a one-shot action. Before a value is
changed, its original state (value or "missing") is saved to tweaks_backup.json in the data folder,
so "Undo" puts back exactly what was there. HKLM tweaks need TURBEX to run as administrator.

Risk levels:
  low     - cosmetic or easily noticed, no side effects on stability.
  medium  - changes how Windows schedules CPU/GPU/network; can behave differently on some PCs.
  high    - can cause problems on some hardware or setups; only for users who know what it does.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger(__name__)

CATEGORIES = ("games", "performance", "network", "privacy", "windows")
RISKS = ("low", "medium", "high")

DWORD = "dword"
SZ = "sz"
_MISSING = object()


# ------------------------------------------------------------------ registry store
class Store:
    """Registry access for tweaks. get() returns _MISSING when the value does not exist."""

    def get(self, hive: str, key: str, name: str):
        raise NotImplementedError

    def set(self, hive: str, key: str, name: str, kind: str, value) -> None:
        raise NotImplementedError

    def delete(self, hive: str, key: str, name: str) -> None:
        raise NotImplementedError

    def subkeys(self, hive: str, key: str) -> list:
        raise NotImplementedError


class WinStore(Store):
    def __init__(self):
        import winreg
        self.w = winreg
        self.hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}

    def get(self, hive, key, name):
        w = self.w
        try:
            with w.OpenKey(self.hives[hive], key, 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                return w.QueryValueEx(k, name)[0]
        except OSError:
            return _MISSING

    def set(self, hive, key, name, kind, value):
        w = self.w
        with w.CreateKeyEx(self.hives[hive], key, 0, w.KEY_SET_VALUE | w.KEY_WOW64_64KEY) as k:
            if kind == DWORD:
                w.SetValueEx(k, name, 0, w.REG_DWORD, int(value) & 0xFFFFFFFF)
            else:
                w.SetValueEx(k, name, 0, w.REG_SZ, str(value))

    def delete(self, hive, key, name):
        w = self.w
        try:
            with w.OpenKey(self.hives[hive], key, 0, w.KEY_SET_VALUE | w.KEY_WOW64_64KEY) as k:
                w.DeleteValue(k, name)
        except FileNotFoundError:
            pass

    def subkeys(self, hive, key):
        w = self.w
        out = []
        try:
            with w.OpenKey(self.hives[hive], key, 0, w.KEY_READ | w.KEY_WOW64_64KEY) as k:
                i = 0
                while True:
                    try:
                        out.append(w.EnumKey(k, i))
                    except OSError:
                        break
                    i += 1
        except OSError:
            pass
        return out


class FakeStore(Store):
    """In-memory store for tests. readonly_hives raises PermissionError on writes (non-admin)."""

    def __init__(self, data: Optional[dict] = None, readonly_hives=()):
        self.data = {(h, k.lower(), n): v for (h, k, n), v in (data or {}).items()}
        self.readonly = set(readonly_hives)

    def get(self, hive, key, name):
        return self.data.get((hive, key.lower(), name), _MISSING)

    def set(self, hive, key, name, kind, value):
        if hive in self.readonly:
            raise PermissionError("access denied")
        self.data[(hive, key.lower(), name)] = int(value) & 0xFFFFFFFF if kind == DWORD else str(value)

    def delete(self, hive, key, name):
        if hive in self.readonly:
            raise PermissionError("access denied")
        self.data.pop((hive, key.lower(), name), None)

    def subkeys(self, hive, key):
        prefix = key.lower().rstrip("\\") + "\\"
        out = []
        for (h, k, _n) in self.data:
            if h == hive and k.startswith(prefix):
                part = k[len(prefix):].split("\\")[0]
                if part not in out:
                    out.append(part)
        return out


# ------------------------------------------------------------------ model
@dataclass(frozen=True)
class Val:
    hive: str
    key: str
    name: str
    kind: str
    value: object


@dataclass
class Tweak:
    id: str
    category: str
    risk: str
    title_en: str
    title_ar: str
    desc_en: str
    desc_ar: str
    values: list = field(default_factory=list)        # list[Val]
    dynamic: Optional[Callable[[Store], list]] = None  # values computed from the PC (e.g. per network adapter)
    action: Optional[Callable[[], None]] = None       # one-shot action (nothing to undo)
    restart: bool = False                             # takes effect after a restart / sign-out

    @property
    def admin(self) -> bool:
        # dynamic values are HKLM network-adapter settings
        return self.dynamic is not None or any(v.hive == "HKLM" for v in self.values)

    def all_values(self, store: Store) -> list:
        vals = list(self.values)
        if self.dynamic:
            try:
                vals += self.dynamic(store)
            except Exception:
                log.exception("tweak %s: listing values failed", self.id)
        return vals

    def title(self, lang: str) -> str:
        return self.title_ar if lang == "ar" else self.title_en

    def desc(self, lang: str) -> str:
        return self.desc_ar if lang == "ar" else self.desc_en


def _same(a, b) -> bool:
    if a is _MISSING or b is _MISSING:
        return a is b
    try:
        return int(a) == int(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


# ------------------------------------------------------------------ catalog
GAMEBAR = r"Software\Microsoft\GameBar"
GAMECFG = r"System\GameConfigStore"
GAMEDVR = r"Software\Microsoft\Windows\CurrentVersion\GameDVR"
MOUSE = r"Control Panel\Mouse"
STICKY = r"Control Panel\Accessibility\StickyKeys"
GFX = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
MMCSS = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
MMCSS_GAMES = MMCSS + r"\Tasks\Games"
VFX = r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects"
PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
DESKTOP = r"Control Panel\Desktop"
SERIALIZE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize"
BGAPPS = r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications"
THROTTLE = r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling"
DELIVERY = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"
TCPIP_IF = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
ADV = r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo"
PRIVACY = r"Software\Microsoft\Windows\CurrentVersion\Privacy"
CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
EXPLORER_POL = r"Software\Policies\Microsoft\Windows\Explorer"
SYS_POL = r"SOFTWARE\Policies\Microsoft\Windows\System"
DATACOL = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
EXP_ADV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
DEV_SET = EXP_ADV + r"\TaskbarDeveloperSettings"
WU_AU = r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"


def _nagle_values(store: Store) -> list:
    """TcpAckFrequency / TCPNoDelay on every network interface that has an IP address."""
    out = []
    for sk in store.subkeys("HKLM", TCPIP_IF):
        k = TCPIP_IF + "\\" + sk
        ip = store.get("HKLM", k, "DhcpIPAddress")
        static = store.get("HKLM", k, "IPAddress")
        has_ip = (ip is not _MISSING and str(ip) not in ("", "0.0.0.0")) or \
                 (static is not _MISSING and any(str(a) not in ("", "0.0.0.0") for a in (static or [])))
        if has_ip:
            out += [Val("HKLM", k, "TcpAckFrequency", DWORD, 1), Val("HKLM", k, "TCPNoDelay", DWORD, 1)]
    return out


def _flush_dns():
    flags = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW
    subprocess.run(["ipconfig", "/flushdns"], check=True, capture_output=True, creationflags=flags, timeout=30)


def _T(id, cat, risk, ten, tar, den, dar, values=(), **kw) -> Tweak:
    return Tweak(id, cat, risk, ten, tar, den, dar, list(values), **kw)


CATALOG: list = [
    # ---------------------------------------------------------------- games
    _T("game_mode", "games", "low", "Game Mode", "وضع الألعاب",
       "Windows prioritises the game you are playing and pauses Windows Update installs during play.",
       "Windows يعطي الأولوية للعبة اللي تلعبها ويوقف تثبيت التحديثات وقت اللعب.",
       [Val("HKCU", GAMEBAR, "AutoGameModeEnabled", DWORD, 1), Val("HKCU", GAMEBAR, "AllowAutoGameMode", DWORD, 1)]),
    _T("game_dvr_off", "games", "low", "Turn off background recording (Game DVR)", "إيقاف التسجيل في الخلفية (Game DVR)",
       "Stops Xbox Game Bar from recording the last minutes of gameplay in the background. Saves CPU, GPU and disk.",
       "يوقف Xbox Game Bar عن تسجيل آخر دقائق اللعب في الخلفية. يوفر من المعالج وكرت الشاشة والقرص.",
       [Val("HKCU", GAMECFG, "GameDVR_Enabled", DWORD, 0), Val("HKCU", GAMEDVR, "AppCaptureEnabled", DWORD, 0)]),
    _T("fse_global", "games", "medium", "Turn off fullscreen optimizations (all games)", "إيقاف تحسينات ملء الشاشة (كل الألعاب)",
       "Games in exclusive fullscreen talk to the GPU directly. Can lower input lag; Alt+Tab may be slower.",
       "الألعاب بملء الشاشة الحصري تتعامل مع كرت الشاشة مباشرة. ممكن يقلل تأخير التحكم، والتنقل بـ Alt+Tab يصير أبطأ.",
       [Val("HKCU", GAMECFG, "GameDVR_FSEBehaviorMode", DWORD, 2),
        Val("HKCU", GAMECFG, "GameDVR_HonorUserFSEBehaviorMode", DWORD, 1)]),
    _T("mouse_accel_off", "games", "low", "Turn off mouse acceleration", "إيقاف تسريع الماوس",
       "Turns off \"Enhance pointer precision\" so the same hand movement always moves the aim the same distance.",
       "يطفي «تحسين دقة المؤشر» عشان نفس حركة يدك تحرك التصويب نفس المسافة دائماً.",
       [Val("HKCU", MOUSE, "MouseSpeed", SZ, "0"), Val("HKCU", MOUSE, "MouseThreshold1", SZ, "0"),
        Val("HKCU", MOUSE, "MouseThreshold2", SZ, "0")], restart=True),
    _T("sticky_keys_off", "games", "low", "Turn off the Sticky Keys shortcut", "إيقاف اختصار مفاتيح التثبيت",
       "Pressing Shift five times no longer pops up the Sticky Keys window in the middle of a game.",
       "الضغط على Shift خمس مرات ما عاد يطلع نافذة مفاتيح التثبيت وسط اللعب.",
       [Val("HKCU", STICKY, "Flags", SZ, "506")]),
    _T("hags", "games", "medium", "Hardware-accelerated GPU scheduling", "جدولة GPU المسرَّعة بالعتاد",
       "The graphics card manages its own memory and queue. Can reduce latency on recent GPUs and drivers.",
       "كرت الشاشة يدير ذاكرته وطابوره بنفسه. ممكن يقلل التأخير على الكروت والتعريفات الحديثة.",
       [Val("HKLM", GFX, "HwSchMode", DWORD, 2)], restart=True),
    _T("mmcss_games", "games", "medium", "Higher CPU/GPU priority for games", "أولوية أعلى للألعاب في المعالج وكرت الشاشة",
       "Raises the Windows multimedia scheduler priority given to games (GPU Priority 8, Priority 6).",
       "يرفع الأولوية اللي يعطيها مُجدول الوسائط في Windows للألعاب (GPU Priority 8 و Priority 6).",
       [Val("HKLM", MMCSS_GAMES, "GPU Priority", DWORD, 8), Val("HKLM", MMCSS_GAMES, "Priority", DWORD, 6),
        Val("HKLM", MMCSS_GAMES, "Scheduling Category", SZ, "High")], restart=True),

    # ---------------------------------------------------------------- performance
    _T("visual_fx", "performance", "low", "Visual effects for best performance", "المؤثرات البصرية لأفضل أداء",
       "Turns off window animations and shadows. Windows looks plainer but feels faster on weaker PCs.",
       "يطفي حركات النوافذ والظلال. شكل Windows يصير أبسط لكنه أسرع على الأجهزة الضعيفة.",
       [Val("HKCU", VFX, "VisualFXSetting", DWORD, 2)], restart=True),
    _T("transparency_off", "performance", "low", "Turn off transparency effects", "إيقاف تأثيرات الشفافية",
       "Taskbar, Start and windows become solid instead of see-through. Lighter on the GPU.",
       "شريط المهام وقائمة ابدأ والنوافذ تصير صلبة بدل الشفافة. أخف على كرت الشاشة.",
       [Val("HKCU", PERSONALIZE, "EnableTransparency", DWORD, 0)]),
    _T("menu_delay", "performance", "low", "Faster menus", "قوائم أسرع",
       "Menus open after 100 ms instead of 400 ms.",
       "القوائم تفتح بعد 100 ملي ثانية بدل 400.",
       [Val("HKCU", DESKTOP, "MenuShowDelay", SZ, "100")], restart=True),
    _T("startup_delay_off", "performance", "low", "No startup app delay", "بدون تأخير لبرامج بدء التشغيل",
       "Startup apps start right after sign-in instead of waiting a few seconds.",
       "برامج بدء التشغيل تشتغل فوراً بعد الدخول بدل ما تنتظر ثواني.",
       [Val("HKCU", SERIALIZE, "StartupDelayInMSec", DWORD, 0)]),
    _T("bg_apps_off", "performance", "medium", "Stop background apps", "إيقاف التطبيقات في الخلفية",
       "Store apps stop running in the background. Some of them will not show notifications until opened.",
       "تطبيقات المتجر ما تشتغل في الخلفية. بعضها ما يطلع إشعارات إلا إذا فتحته.",
       [Val("HKCU", BGAPPS, "GlobalUserDisabled", DWORD, 1)]),
    _T("system_responsiveness", "performance", "medium", "Less CPU reserved for background tasks", "معالج أقل محجوز لمهام الخلفية",
       "Windows reserves 10% of CPU for background tasks instead of 20%, leaving more for games and apps.",
       "Windows يحجز 10% من المعالج لمهام الخلفية بدل 20%، ويبقى أكثر للألعاب والبرامج.",
       [Val("HKLM", MMCSS, "SystemResponsiveness", DWORD, 10)], restart=True),
    _T("power_throttling_off", "performance", "high", "Turn off power throttling", "إيقاف تقييد الطاقة",
       "Background apps are never slowed down to save power. On laptops this uses more battery and heat.",
       "التطبيقات في الخلفية ما تنبطأ لتوفير الطاقة. على اللابتوب يستهلك بطارية وحرارة أكثر.",
       [Val("HKLM", THROTTLE, "PowerThrottlingOff", DWORD, 1)], restart=True),

    # ---------------------------------------------------------------- network
    _T("flush_dns", "network", "low", "Flush DNS cache", "مسح ذاكرة DNS",
       "Clears saved website addresses. Fixes sites that will not load after a network change. One-time action.",
       "يمسح عناوين المواقع المحفوظة. يحل مشكلة المواقع اللي ما تفتح بعد تغيير الشبكة. إجراء لمرة واحدة.",
       action=_flush_dns),
    _T("delivery_opt_off", "network", "low", "Stop sharing updates with other PCs", "إيقاف مشاركة التحديثات مع أجهزة ثانية",
       "Windows Update stops uploading updates to other PCs over your internet, saving upload bandwidth.",
       "Windows Update يوقف رفع التحديثات لأجهزة ثانية عن طريق إنترنتك، ويوفر سرعة الرفع.",
       [Val("HKLM", DELIVERY, "DODownloadMode", DWORD, 0)]),
    _T("net_throttling_off", "network", "medium", "Turn off network throttling", "إيقاف تقييد الشبكة",
       "Windows stops limiting network packets while media plays. Can help online games during music or video.",
       "Windows يوقف تقييد حزم الشبكة وقت تشغيل الوسائط. ممكن يفيد الألعاب أونلاين مع الموسيقى أو الفيديو.",
       [Val("HKLM", MMCSS, "NetworkThrottlingIndex", DWORD, 0xFFFFFFFF)], restart=True),
    _T("nagle_off", "network", "medium", "Lower ping (turn off Nagle's algorithm)", "بنق أقل (إيقاف خوارزمية Nagle)",
       "Sends small network packets right away instead of grouping them. Can lower ping in some online games.",
       "يرسل حزم الشبكة الصغيرة فوراً بدل ما يجمعها. ممكن يقلل البنق في بعض الألعاب أونلاين.",
       dynamic=_nagle_values, restart=True),

    # ---------------------------------------------------------------- privacy
    _T("ad_id_off", "privacy", "low", "Turn off advertising ID", "إيقاف معرّف الإعلانات",
       "Apps can no longer use your advertising ID to show personalised ads.",
       "التطبيقات ما تقدر تستخدم معرّف الإعلانات عشان تعرض لك إعلانات مخصصة.",
       [Val("HKCU", ADV, "Enabled", DWORD, 0)]),
    _T("tailored_off", "privacy", "low", "Turn off tailored experiences", "إيقاف التجارب المخصصة",
       "Microsoft stops using your diagnostic data for personalised tips and ads.",
       "مايكروسوفت توقف استخدام بيانات التشخيص لنصائح وإعلانات مخصصة.",
       [Val("HKCU", PRIVACY, "TailoredExperiencesWithDiagnosticDataEnabled", DWORD, 0)]),
    _T("suggestions_off", "privacy", "low", "No ads or suggested apps in Start", "بدون إعلانات أو تطبيقات مقترحة في ابدأ",
       "Stops suggested apps in Start and Windows silently installing promoted apps.",
       "يوقف التطبيقات المقترحة في ابدأ، ويمنع Windows من تثبيت تطبيقات دعائية بصمت.",
       [Val("HKCU", CDM, "SystemPaneSuggestionsEnabled", DWORD, 0),
        Val("HKCU", CDM, "SubscribedContent-338388Enabled", DWORD, 0),
        Val("HKCU", CDM, "SilentInstalledAppsEnabled", DWORD, 0)]),
    _T("bing_search_off", "privacy", "low", "No web results in Start search", "بدون نتائج ويب في بحث ابدأ",
       "Start search only looks on your PC instead of also sending what you type to Bing.",
       "بحث ابدأ يدور في جهازك بس، بدل ما يرسل اللي تكتبه لـ Bing.",
       [Val("HKCU", EXPLORER_POL, "DisableSearchBoxSuggestions", DWORD, 1)], restart=True),
    _T("activity_off", "privacy", "low", "Turn off activity history", "إيقاف سجل النشاط",
       "Windows stops recording which apps and files you open.",
       "Windows يوقف تسجيل التطبيقات والملفات اللي تفتحها.",
       [Val("HKLM", SYS_POL, "PublishUserActivities", DWORD, 0), Val("HKLM", SYS_POL, "UploadUserActivities", DWORD, 0)]),
    _T("telemetry_min", "privacy", "medium", "Minimum diagnostic data", "أقل بيانات تشخيص",
       "Windows sends only the required diagnostic data to Microsoft. Some feedback features stop working.",
       "Windows يرسل لمايكروسوفت بيانات التشخيص المطلوبة فقط. بعض ميزات الملاحظات ما تشتغل.",
       [Val("HKLM", DATACOL, "AllowTelemetry", DWORD, 1)], restart=True),

    # ---------------------------------------------------------------- windows
    _T("show_ext", "windows", "low", "Show file extensions", "إظهار امتدادات الملفات",
       "File names show .exe, .txt and so on. Makes fake files like photo.jpg.exe easy to spot.",
       "أسماء الملفات تبين ‎.exe و ‎.txt وغيرها. يسهّل كشف الملفات المزيفة مثل photo.jpg.exe.",
       [Val("HKCU", EXP_ADV, "HideFileExt", DWORD, 0)]),
    _T("show_hidden", "windows", "low", "Show hidden files", "إظهار الملفات المخفية",
       "File Explorer shows hidden files and folders such as AppData.",
       "مستكشف الملفات يبين الملفات والمجلدات المخفية مثل AppData.",
       [Val("HKCU", EXP_ADV, "Hidden", DWORD, 1)]),
    _T("end_task", "windows", "low", "\"End task\" on the taskbar", "«إنهاء المهمة» في شريط المهام",
       "Right-click an app on the taskbar to close it when it freezes (Windows 11).",
       "اضغط زر يمين على أي برنامج في شريط المهام عشان تقفله إذا علّق (Windows 11).",
       [Val("HKCU", DEV_SET, "TaskbarEndTask", DWORD, 1)]),
    _T("lockscreen_tips_off", "windows", "low", "No tips on the lock screen", "بدون نصائح في شاشة القفل",
       "Removes fun facts, tips and ads from the lock screen.",
       "يشيل المعلومات والنصائح والإعلانات من شاشة القفل.",
       [Val("HKCU", CDM, "RotatingLockScreenOverlayEnabled", DWORD, 0),
        Val("HKCU", CDM, "SubscribedContent-338387Enabled", DWORD, 0)]),
    _T("tips_off", "windows", "low", "No Windows tips and suggestions", "بدون نصائح واقتراحات Windows",
       "Stops pop-up tips and \"finish setting up your device\" suggestions.",
       "يوقف النصائح المنبثقة واقتراحات «أكمل إعداد جهازك».",
       [Val("HKCU", CDM, "SubscribedContent-338389Enabled", DWORD, 0),
        Val("HKCU", CDM, "SoftLandingEnabled", DWORD, 0)]),
    _T("no_auto_reboot", "windows", "low", "No automatic restart while you are signed in", "بدون إعادة تشغيل تلقائية وأنت مسجل دخول",
       "Windows Update will not restart the PC by itself while you are signed in, e.g. in the middle of a game.",
       "Windows Update ما يعيد تشغيل الجهاز من نفسه وأنت مسجل دخول، مثلاً وسط اللعب.",
       [Val("HKLM", WU_AU, "NoAutoRebootWithLoggedOnUsers", DWORD, 1)]),
]

BY_ID = {t.id: t for t in CATALOG}


# ------------------------------------------------------------------ engine
class TweakError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code        # "admin" | "failed"
        self.detail = detail


class Engine:
    def __init__(self, store: Optional[Store] = None, backup_path: Optional[Path] = None):
        if store is None:
            store = WinStore() if sys.platform == "win32" else FakeStore()
        if backup_path is None:
            from app import paths
            backup_path = paths.data_dir() / "tweaks_backup.json"
        self.store = store
        self.backup_path = Path(backup_path)
        self._backup = self._load()

    # backup file: {tweak_id: [[hive, key, name, kind, existed, value], ...]}
    def _load(self) -> dict:
        try:
            return json.loads(self.backup_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self):
        try:
            self.backup_path.parent.mkdir(parents=True, exist_ok=True)
            self.backup_path.write_text(json.dumps(self._backup, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            log.exception("could not save tweak backup")

    def is_applied(self, t: Tweak) -> bool:
        if t.action:
            return False
        vals = t.all_values(self.store)
        if not vals:
            return False
        return all(_same(self.store.get(v.hive, v.key, v.name), v.value) for v in vals)

    def is_available(self, t: Tweak) -> bool:
        """False when the tweak has nothing to change on this PC (e.g. no network adapter found)."""
        return bool(t.action) or bool(t.all_values(self.store))

    def apply(self, t: Tweak) -> None:
        if t.action:
            try:
                t.action()
            except Exception as e:
                raise TweakError("failed", str(e))
            return
        vals = t.all_values(self.store)
        saved = self._backup.get(t.id, [])
        known = {(s[0], s[1].lower(), s[2]) for s in saved}
        for v in vals:
            if (v.hive, v.key.lower(), v.name) in known:
                continue
            cur = self.store.get(v.hive, v.key, v.name)
            saved.append([v.hive, v.key, v.name, v.kind, cur is not _MISSING, None if cur is _MISSING else cur])
        self._backup[t.id] = saved
        self._save()
        done = []
        try:
            for v in vals:
                self.store.set(v.hive, v.key, v.name, v.kind, v.value)
                done.append(v)
        except PermissionError as e:
            self._restore(t.id, only={(d.hive, d.key.lower(), d.name) for d in done})
            raise TweakError("admin", str(e))
        except OSError as e:
            self._restore(t.id, only={(d.hive, d.key.lower(), d.name) for d in done})
            raise TweakError("failed", str(e))

    def revert(self, t: Tweak) -> None:
        if t.action:
            return
        if t.id not in self._backup:
            # applied before TURBEX tracked it: remove the values TURBEX would have set
            vals = t.all_values(self.store)
            self._backup[t.id] = [[v.hive, v.key, v.name, v.kind, False, None] for v in vals]
        try:
            self._restore(t.id)
        except PermissionError as e:
            raise TweakError("admin", str(e))
        except OSError as e:
            raise TweakError("failed", str(e))
        self._backup.pop(t.id, None)
        self._save()

    def _restore(self, tid: str, only: Optional[set] = None):
        for hive, key, name, kind, existed, value in self._backup.get(tid, []):
            if only is not None and (hive, key.lower(), name) not in only:
                continue
            if existed:
                self.store.set(hive, key, name, kind, value)
            else:
                self.store.delete(hive, key, name)


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Start TURBEX again elevated (UAC prompt). True when the new process was started."""
    if sys.platform != "win32":
        return False
    import ctypes
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, " ".join(f'"{a}"' for a in sys.argv[1:])
    else:
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in [str(Path(sys.argv[0]).resolve())] + sys.argv[1:])
    params = (params + " --replace --page=performance").strip()
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return int(r) > 32
