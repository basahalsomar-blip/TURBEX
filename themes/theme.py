"""Theme palettes and the QSS stylesheet built from them."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor


@dataclass
class Palette:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    accent: str
    glass: str        # translucent panel colour (rgba)
    dark: bool = True

    def qc(self, attr: str) -> QColor:
        return QColor(getattr(self, attr))


def make_palette(theme: str, accent: str) -> Palette:
    if theme == "light":
        return Palette("light", "#f3f4f8", "#e9ebf2", "#ffffff", "#f0f1f6", "#dcdfe8", "#14161c", "#5d6475",
                       accent, "rgba(255,255,255,0.72)", dark=False)
    if theme == "midnight":
        return Palette("midnight", "#000000", "#06070a", "#0c0d11", "#14161c", "#1d2029", "#eef0f6", "#8a91a3",
                       accent, "rgba(14,15,20,0.72)")
    return Palette("dark", "#0d0e12", "#101116", "#16181f", "#1d2029", "#262a35", "#eef0f6", "#8d94a6",
                   accent, "rgba(26,28,36,0.66)")


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(int(ca.red() + (cb.red() - ca.red()) * t), int(ca.green() + (cb.green() - ca.green()) * t),
                  int(ca.blue() + (cb.blue() - ca.blue()) * t)).name()


def stylesheet(p: Palette) -> str:
    acc_hover = _mix(p.accent, "#ffffff", 0.15)
    acc_press = _mix(p.accent, "#000000", 0.2)
    acc_soft = QColor(p.accent)
    acc_soft = f"rgba({acc_soft.red()},{acc_soft.green()},{acc_soft.blue()},0.16)"
    on_acc = "#ffffff"
    acc_grad = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {acc_hover}, stop:1 {acc_press})"
    acc_grad_hover = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {_mix(acc_hover, '#ffffff', 0.12)}, stop:1 {p.accent})"
    side_grad = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {_mix(p.sidebar, p.accent, 0.06)}, stop:1 {p.sidebar})"
    risk = {"low": "#22c55e", "medium": "#f59e0b", "high": "#ef4444", "info": p.muted}

    def soft(c, a=0.16):
        q = QColor(c)
        return f"rgba({q.red()},{q.green()},{q.blue()},{a})"
    pills = "\n".join(f'#Pill[kind="{k}"] {{ background: {soft(c)}; color: {c if k != "info" else p.text}; }}'
                      for k, c in risk.items())
    return f"""
* {{ font-family: "Segoe UI Variable Display", "Segoe UI", "Tahoma"; font-size: 10pt; color: {p.text}; outline: none; }}
QMainWindow, #Root {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; padding: 6px 8px; border-radius: 6px; }}

/* ---------- sidebar */
#Sidebar {{ background: {side_grad}; border-right: 1px solid {p.border}; }}
#Sidebar[rtl="true"] {{ border-right: none; border-left: 1px solid {p.border}; }}
#Brand {{ font-size: 19pt; font-weight: 800; letter-spacing: 4px; color: {p.text}; }}
#Tagline {{ font-size: 7pt; letter-spacing: 2px; color: {p.muted}; }}
#SectionLabel {{ font-size: 7.5pt; font-weight: 800; letter-spacing: 1.5px; color: {p.muted}; padding: 10px 14px 4px 14px; }}
#SideSep {{ background: {p.border}; margin: 0 8px; }}
QPushButton#Nav {{ text-align: left; padding: 6px 14px; margin: 0; border: none; border-left: 3px solid transparent;
    border-radius: 10px; font-size: 10pt; font-weight: 600; color: {p.muted}; background: transparent; }}
QPushButton#Nav[rtl="true"] {{ text-align: right; border-left: none; border-right: 3px solid transparent; }}
QPushButton#Nav:hover {{ background: {p.surface2}; color: {p.text}; }}
QPushButton#Nav:checked {{ background: {acc_grad}; color: white; border-left: 3px solid white; }}
QPushButton#Nav[rtl="true"]:checked {{ border-left: none; border-right: 3px solid white; }}
/* ---------- home */
#Greeting {{ font-size: 22pt; font-weight: 900; }}
#LiveMeter {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; }}
#LiveMeter[state="warn"] {{ border-color: {soft('#f59e0b', 0.6)}; }}
#LiveMeter[state="bad"] {{ border-color: {soft('#ef4444', 0.7)}; }}
#MeterName {{ color: {p.muted}; font-size: 9pt; font-weight: 700; }}
#MeterValue {{ font-size: 12pt; font-weight: 900; }}
#SectionBar {{ background: {acc_grad}; border-radius: 2px; }}
#StatCard #StatValue {{ font-size: 20pt; font-weight: 900; color: {p.text}; }}
QPushButton#ToolCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; text-align: left; padding: 0; }}
QPushButton#ToolCard:hover {{ border-color: {p.accent}; background: {acc_soft}; }}
QPushButton#ToolCard:pressed {{ background: {soft(p.accent, 0.25)}; }}
#ToolTitle {{ font-size: 11pt; font-weight: 800; }}
QPushButton#IconBtn {{ padding: 0; font-size: 13pt; border-radius: 19px; }}
#LockOverlay {{ background: {p.bg}; }}
#DiaryCard {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1f2937, stop:1 #4c1d95); border: 1px solid rgba(255,255,255,0.2); border-radius: 18px; }}
#DiaryTitle {{ color: white; font-size: 14pt; font-weight: 900; background: transparent; }}
#DiarySub {{ color: rgba(255,255,255,0.8); background: transparent; }}
#DiaryX {{ background: transparent; color: {p.muted}; border: none; border-radius: 13px; font-weight: 900; }}
#DiaryX:hover {{ background: rgba(229,72,77,0.25); color: #e5484d; }}
#DiaryMood {{ background: rgba(255,255,255,0.10); color: white; border: 1px solid rgba(255,255,255,0.2); border-radius: 12px; padding: 8px 4px; font-size: 11pt; font-weight: 800; min-height: 54px; }}
#DiaryMood:hover {{ background: rgba(255,255,255,0.2); }}
#DiaryMood:checked {{ background: white; color: #4c1d95; }}
#DiaryNote {{ background: rgba(0,0,0,0.3); color: white; border: 1px solid rgba(255,255,255,0.2); border-radius: 10px; padding: 8px; }}
#DiaryRow {{ background: {p.surface2}; border-radius: 10px; border-left: 4px solid {p.accent}; }}
#DiaryRow[mood="love"] {{ border-left: 4px solid #ec4899; }}
#DiaryRow[mood="good"] {{ border-left: 4px solid #22c55e; }}
#DiaryRow[mood="meh"] {{ border-left: 4px solid #a3a3a3; }}
#DiaryRow[mood="rage"] {{ border-left: 4px solid #ef4444; }}
#DiaryIcon {{ font-size: 20pt; background: transparent; }}
#DiaryText {{ background: transparent; }}
#DiaryMoodBox {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 14px; }}
#DiaryMoodBox[mood="love"] {{ border-top: 3px solid #ec4899; }}
#DiaryMoodBox[mood="good"] {{ border-top: 3px solid #22c55e; }}
#DiaryMoodBox[mood="meh"] {{ border-top: 3px solid #a3a3a3; }}
#DiaryMoodBox[mood="rage"] {{ border-top: 3px solid #ef4444; }}
#DiaryBig {{ font-size: 24pt; background: transparent; }}
#DiaryFacts {{ font-weight: 700; background: transparent; }}
#DiaryQuote {{ color: {p.muted}; font-style: italic; background: transparent; }}
#Picker {{ border-radius: 20px; border: 1px solid {p.border}; background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1e1b4b, stop:0.6 #312e81, stop:1 #6d28d9); }}
#PickerTitle {{ color: white; font-size: 17pt; font-weight: 900; background: transparent; }}
#PickerSub {{ color: rgba(255,255,255,0.75); background: transparent; }}
#PickerLabel {{ color: rgba(255,255,255,0.85); font-weight: 800; background: transparent; }}
#PickChip {{ background: rgba(255,255,255,0.10); color: white; border: 1px solid rgba(255,255,255,0.22); border-radius: 15px; padding: 6px 14px; font-weight: 700; }}
#PickChip:hover {{ background: rgba(255,255,255,0.18); }}
#PickChip:checked {{ background: white; color: #312e81; border-color: white; }}
#PickCard {{ background: rgba(10,10,30,0.45); border: 1px solid rgba(255,255,255,0.16); border-radius: 16px; }}
#PickCard[first="true"] {{ border: 2px solid #fbbf24; background: rgba(10,10,30,0.6); }}
#PickBest {{ color: #fbbf24; font-weight: 900; background: transparent; }}
#PickName {{ color: white; font-size: 13pt; font-weight: 900; background: transparent; }}
#PickReason {{ color: rgba(255,255,255,0.8); background: transparent; }}
#Journey {{ background: rgba(255,255,255,0.10); color: white; border: 1px solid rgba(255,255,255,0.25); border-radius: 10px; padding: 8px 14px; font-weight: 800; }}
#Journey:hover {{ background: rgba(255,255,255,0.18); }}
#Journey[st="playing"] {{ background: rgba(59,130,246,0.35); border-color: #3b82f6; }}
#Journey[st="finished"] {{ background: rgba(34,197,94,0.35); border-color: #22c55e; }}
#Journey[st="complete"] {{ background: rgba(245,197,66,0.38); border-color: #f5c542; }}
#Journey[st="want"] {{ background: rgba(168,85,247,0.35); border-color: #a855f7; }}
#Journey[st="dropped"] {{ background: rgba(120,120,120,0.35); border-color: #888888; }}
#JourneyCol {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 12px; border-top: 3px solid {p.accent}; }}
#JourneyCol[st="want"] {{ border-top: 3px solid #a855f7; }}
#JourneyCol[st="playing"] {{ border-top: 3px solid #3b82f6; }}
#JourneyCol[st="finished"] {{ border-top: 3px solid #22c55e; }}
#JourneyCol[st="complete"] {{ border-top: 3px solid #f5c542; }}
#JourneyCol[st="dropped"] {{ border-top: 3px solid #888888; }}
#JourneyHead {{ font-weight: 900; background: transparent; }}
#JourneyItem {{ text-align: left; background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px; padding: 5px 8px; }}
#JourneyItem:hover {{ border-color: {p.accent}; color: {p.accent}; }}
#JourneyBar {{ background: {p.surface2}; border: none; border-radius: 5px; }}
#JourneyBar::chunk {{ background: #22c55e; border-radius: 5px; }}
#LbRow {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; }}
#LbRow[podium="true"] {{ background: {p.surface2}; }}
#LbRow[me="true"] {{ border: 2px solid {p.accent}; }}
#LbRank {{ font-size: 15pt; font-weight: 900; background: transparent; }}
#LbName {{ font-size: 12pt; font-weight: 700; background: transparent; }}
#LbScore {{ font-size: 13pt; font-weight: 900; color: {p.accent}; background: transparent; }}
#LbMe {{ font-size: 12pt; font-weight: 800; color: {p.accent}; padding: 8px; }}
#ArenaCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 18px; }}
#ArenaCard:hover {{ border: 1px solid {p.accent}; }}
#ArenaIcon {{ font-size: 42pt; background: transparent; }}
#ArenaRecord {{ color: {p.accent}; font-weight: 800; background: transparent; }}
#ArenaRankEmoji {{ font-size: 72pt; background: transparent; }}
#ArenaLines {{ font-size: 13pt; color: {p.text}; background: transparent; }}
#ArenaNewRecord {{ font-size: 15pt; font-weight: 900; color: #f5c542; background: transparent; }}
#Mission {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
#MedalRow {{ font-size: 13pt; font-weight: 800; background: transparent; }}
QPushButton#MemoryBar {{ background: {acc_soft}; border: 1px solid {soft(p.accent, 0.45)}; border-radius: 12px; padding: 10px 16px; font-weight: 700; color: {p.text}; text-align: left; }}
QPushButton#MemoryBar:hover {{ border: 1px solid {p.accent}; }}
QPushButton#DailyShot {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; font-size: 12pt; font-weight: 800; color: {p.text}; }}
QPushButton#DailyShot:hover {{ border: 1px solid {p.accent}; }}
#Wrapped {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p.accent}, stop:0.55 #ff5c8a, stop:1 #f59e0b); border-radius: 18px; }}
#WrappedTitle {{ color: white; font-size: 17pt; font-weight: 900; background: transparent; }}
#WrappedCell {{ background: rgba(0, 0, 0, 0.22); border-radius: 12px; }}
#WrappedBig {{ color: white; font-size: 12.5pt; font-weight: 900; background: transparent; }}
#WrappedSmall {{ color: rgba(255, 255, 255, 0.82); font-size: 8.5pt; background: transparent; }}
#LiveVal {{ font-size: 12pt; font-weight: 800; color: {p.text}; background: transparent; }}
QProgressBar#LiveBar {{ background: {p.surface2}; border: none; border-radius: 4px; }}
QProgressBar#LiveBar::chunk {{ background: #22c55e; border-radius: 4px; }}
QProgressBar#LiveBar[level="mid"]::chunk {{ background: #f59e0b; }}
QProgressBar#LiveBar[level="high"]::chunk {{ background: #e5484d; }}
#PastWeek {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; padding: 8px; font-weight: 700; color: {p.muted}; }}
#PastWeek[full="true"] {{ border: 1px solid #22c55e; color: {p.text}; }}
QScrollArea#SideScroll, #SideScrollBody {{ background: transparent; border: none; }}
#Lightbox {{ background: rgba(0, 0, 0, 0.92); }}
#LightCaption {{ color: white; font-weight: 700; background: transparent; }}
QPushButton#LightArrow {{ background: rgba(255, 255, 255, 0.10); color: white; border: none; border-radius: 27px; font-size: 26pt; font-weight: 700; }}
QPushButton#LightArrow:hover {{ background: {p.accent}; }}
#FreeCountdown {{ color: {p.accent}; font-weight: 800; background: transparent; }}
QPushButton#FreeNowBtn {{ background: #22c55e; color: white; border: none; border-radius: 10px; padding: 7px 12px; font-weight: 800; }}
QPushButton#MiniCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; min-height: 64px; text-align: left; }}
QPushButton#MiniCard:hover {{ border: 1px solid {p.accent}; background: {acc_soft}; }}
#MiniIcon {{ font-size: 20pt; background: transparent; }}
#MiniTitle {{ font-size: 8.5pt; font-weight: 700; color: {p.muted}; background: transparent; }}
#MiniValue {{ font-size: 10.5pt; font-weight: 800; color: {p.text}; background: transparent; }}
#FactChip {{ background: {p.surface2}; border-radius: 9px; padding: 6px 10px; font-size: 9pt; }}
#PodiumBox {{ background: {p.surface2}; border-radius: 14px; }}
#PodiumBox[place="1"] {{ background: {_mix(p.surface2, "#f5c542", 0.18)}; border: 1px solid {_mix(p.surface2, "#f5c542", 0.55)}; }}
#PodiumBox[place="2"] {{ background: {_mix(p.surface2, "#c0c6d4", 0.12)}; }}
#PodiumBox[place="3"] {{ background: {_mix(p.surface2, "#cd7f32", 0.14)}; }}
#PodiumMedal {{ font-size: 26pt; background: transparent; }}
#FreeCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; }}
#FreePic {{ background: {p.surface2}; border-top-left-radius: 16px; border-top-right-radius: 16px; font-size: 40pt; }}
#FreeBadge {{ font-weight: 800; color: {p.muted}; background: transparent; }}
#FreeBadge[now="true"] {{ color: #22c55e; }}
QListWidget#ShotGrid {{ background: transparent; border: none; }}
QListWidget#ShotGrid::item {{ border-radius: 10px; padding: 4px; color: {p.muted}; }}
QListWidget#ShotGrid::item:hover {{ background: {p.surface2}; }}
QListWidget#ShotGrid::item:selected {{ background: {acc_soft}; color: {p.text}; }}
#ChCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
#ChCard[done="true"] {{ border: 1px solid #22c55e; background: {_mix(p.surface, "#22c55e", 0.10)}; }}
#ChIcon {{ font-size: 24pt; background: transparent; }}
QProgressBar#ChBar, QProgressBar#ChTotal {{ background: {p.surface2}; border: none; border-radius: 3px; }}
QProgressBar#ChBar::chunk, QProgressBar#ChTotal::chunk {{ background: {acc_grad}; border-radius: 3px; }}
#TimerClock {{ font-size: 54pt; font-weight: 900; color: {p.text}; background: transparent; }}
#NavCount {{ background: {p.surface2}; color: {p.text}; border-radius: 10px; padding: 0 7px; font-size: 8pt; font-weight: 700; min-width: 12px; }}
#NavCount[hot="true"] {{ background: #e5484d; color: white; }}
QPushButton#PlayerCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; min-height: 56px; }}
QPushButton#PlayerCard:hover {{ border: 1px solid {p.accent}; background: {acc_soft}; }}
#PlayerName {{ font-weight: 800; color: {p.text}; background: transparent; }}
#PlayerInfo {{ font-size: 8pt; color: {p.muted}; background: transparent; }}
QProgressBar#PlayerXP {{ background: {p.surface2}; border: none; border-radius: 2px; }}
QProgressBar#PlayerXP::chunk {{ background: {acc_grad}; border-radius: 2px; }}
#ScoreCard {{ background: {acc_soft}; border: 1px solid {soft(p.accent, 0.5)}; border-radius: 16px; }}
#ScoreNum {{ font-size: 34pt; font-weight: 900; color: {p.accent}; min-width: 90px; }}
#TipCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
#TipIcon {{ font-size: 22pt; }}
QPushButton#Star {{ background: transparent; border: none; font-size: 17pt; color: rgba(255,255,255,0.55); padding: 0; }}
QPushButton#Star[on="true"] {{ color: #fbbf24; }}
QPushButton#Star:hover {{ color: #fde68a; }}
#AchBadge[done="true"] {{ background: {acc_soft}; border: 1px solid {soft(p.accent, 0.55)}; border-radius: 12px; }}
#AchBadge[done="false"] {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 12px; }}
#AchBadge[done="false"] #BadgeTitle {{ color: {p.muted}; }}
#BadgeIcon {{ font-size: 20pt; }}
#BadgeTitle {{ font-weight: 800; }}
#LockReason {{ color: {p.text}; font-size: 12pt; font-weight: 700; padding: 10px; }}
#NewsBar {{ background: {acc_grad}; border-radius: 12px; }}
#NewsText {{ color: {on_acc}; font-size: 10.5pt; font-weight: 700; }}
#NewsBar QPushButton#IconBtn {{ background: transparent; color: {on_acc}; border: none; }}
/* ---------- chat (Discord style) */
#ChatSide {{ background: {_mix(p.sidebar, p.bg, 0.4)}; border: 1px solid {p.border}; }}
#ChatMain {{ background: {p.surface}; border-top: 1px solid {p.border}; border-bottom: 1px solid {p.border}; }}
#ChatHead {{ border-bottom: 1px solid {p.border}; }}
#ChatServerName {{ font-size: 11pt; font-weight: 800; }}
#ChatChannelName {{ font-size: 12pt; font-weight: 800; }}
QListWidget#ChatList {{ background: transparent; border: none; padding: 4px 6px; }}
QListWidget#ChatList::item {{ padding: 5px 8px; border-radius: 6px; margin: 1px 0; }}
QListWidget#ChatList::item:hover {{ background: {soft(p.text, 0.06)}; }}
QListWidget#ChatList::item:selected {{ background: {soft(p.text, 0.11)}; color: {p.text}; }}
QTextBrowser#ChatView {{ background: transparent; border: none; padding: 4px 16px; font-size: 10.5pt; }}
#ChatInputBox {{ background: {p.surface2}; border-radius: 10px; }}
QLineEdit#ChatInput {{ background: transparent; border: none; padding: 8px 2px; font-size: 10.5pt; }}
QPushButton#ChatSend {{ background: {p.accent}; color: {on_acc}; border: none; border-radius: 8px; }}
QPushButton#ChatSend:disabled {{ background: {p.surface}; color: {p.muted}; }}
QPushButton#ChatIconBtn {{ background: transparent; border: none; border-radius: 6px; padding: 0 6px; }}
QPushButton#ChatIconBtn:hover {{ background: {soft(p.text, 0.1)}; }}
QPushButton#ChatIconBtn:checked {{ background: {soft('#ed4245', 0.25)}; }}
#ChatUser {{ background: {_mix(p.sidebar, p.bg, 0.75)}; border-top: 1px solid {p.border}; }}
#ChatMeName {{ font-weight: 800; }}
#ChatVoiceBar {{ background: {_mix(p.sidebar, p.bg, 0.6)}; border-top: 1px solid {p.border}; }}
#ChatVoiceOn {{ color: #23a55a; font-weight: 800; }}
QPushButton#ChatHangup {{ background: transparent; border: none; border-radius: 6px; }}
QPushButton#ChatHangup:hover {{ background: {soft('#ed4245', 0.3)}; }}
/* ---------- gamers (Store library style rows) */
#AppRow {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px; }}
#AppRow:hover {{ background: {p.surface2}; border-color: {soft(p.accent, 0.5)}; }}
#AppName {{ font-size: 10.5pt; font-weight: 600; }}
#AppStatus[state="off"] {{ color: {p.muted}; }}
#AppStatus[state="update"] {{ color: {p.accent}; font-weight: 600; }}
QPushButton#StoreBtn {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 6px; padding: 7px 12px; }}
QPushButton#StoreBtn:hover {{ background: {soft(p.accent, 0.18)}; }}
QPushButton#MoreBtn {{ background: transparent; border: none; font-size: 14pt; font-weight: 900; border-radius: 6px; }}
QPushButton#MoreBtn:hover {{ background: {p.surface2}; }}
/* ---------- app update */
#UpdHero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {soft(p.accent, 0.22)}, stop:1 {p.surface});
    border: 1px solid {soft(p.accent, 0.35)}; border-radius: 18px; }}
#UpdLogo {{ background: {acc_grad}; border-radius: 26px; font-size: 34pt; font-weight: 900; color: white; }}
#UpdKicker {{ font-size: 8pt; font-weight: 800; letter-spacing: 4px; color: {p.accent}; }}
/* ---------- protection */
#SecHero {{ background: {acc_soft}; border: 1px solid {soft(p.accent, 0.35)}; border-radius: 18px; }}
#SecTitle {{ font-size: 18pt; font-weight: 800; }}
#SecTitle[state="ok"] {{ color: #22c55e; }}
#SecTitle[state="warn"] {{ color: #f59e0b; }}
#SecTitle[state="bad"] {{ color: #ef4444; }}
#SecCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
#SecCard:hover {{ border-color: {soft(p.accent, 0.6)}; }}
#SecCard[state="bad"] {{ border-color: {soft('#ef4444', 0.6)}; }}
#SecCard[state="warn"] {{ border-color: {soft('#f59e0b', 0.5)}; }}
#SecIcon {{ font-size: 16pt; border-radius: 22px; background: {soft('#8d94a6', 0.15)}; }}
#SecIcon[state="ok"] {{ background: {soft('#22c55e', 0.16)}; }}
#SecIcon[state="warn"] {{ background: {soft('#f59e0b', 0.18)}; }}
#SecIcon[state="bad"] {{ background: {soft('#ef4444', 0.18)}; }}
QPushButton#Coll {{ text-align: left; padding: 6px 14px; border: none; border-radius: 8px; color: {p.muted}; background: transparent; }}
QPushButton#Coll[rtl="true"] {{ text-align: right; }}
QPushButton#Coll:hover {{ background: {p.surface2}; color: {p.text}; }}
QPushButton#Coll:checked {{ color: {p.accent}; }}

/* ---------- top bar */
#TopBar {{ background: transparent; }}
QLineEdit#Search {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; padding: 9px 14px; font-size: 10.5pt; }}
QLineEdit#Search:focus {{ border: 1px solid {p.accent}; }}

/* ---------- buttons */
QPushButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 10px; padding: 8px 16px; font-weight: 600; }}
QPushButton:hover {{ border-color: {_mix(p.border, p.text, 0.25)}; background: {_mix(p.surface2, p.text, 0.05)}; }}
QPushButton:pressed {{ background: {p.surface}; }}
QPushButton:disabled {{ color: {p.muted}; }}
QPushButton#Primary {{ background: {acc_grad}; border: none; color: {on_acc}; }}
QPushButton#Primary:hover {{ background: {acc_grad_hover}; }}
QPushButton#Primary:pressed {{ background: {acc_press}; }}
QPushButton#Play {{ background: {p.accent}; border: none; color: {on_acc}; font-size: 13pt; font-weight: 800;
    letter-spacing: 2px; padding: 14px 42px; border-radius: 14px; }}
QPushButton#Play:hover {{ background: {acc_hover}; }}
QPushButton#Play:pressed {{ background: {acc_press}; }}
QPushButton#Play[state="store"] {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; }}
QPushButton#Play[state="running"] {{ background: #1f9d55; }}
QPushButton#Ghost {{ background: transparent; border: none; color: {p.muted}; padding: 6px 10px; }}
QPushButton#Ghost:hover {{ color: {p.text}; }}
QPushButton#Glass {{ background: {p.glass}; border: 1px solid rgba(255,255,255,0.10); color: #ffffff; }}
QPushButton#Glass:hover {{ background: rgba(255,255,255,0.18); }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: {p.surface2}; }}

/* ---------- inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: 8px; padding: 6px 10px; selection-background-color: {p.accent}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {p.accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; selection-background-color: {acc_soft};
    selection-color: {p.text}; padding: 4px; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {p.border}; background: {p.surface}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: none; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 8px; border: 1px solid {p.border}; background: {p.surface}; }}
QRadioButton::indicator:checked {{ background: {p.accent}; border: 4px solid {p.surface}; }}
QSlider::groove:horizontal {{ height: 4px; background: {p.border}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {p.accent}; }}

/* ---------- surfaces */
#Card, QFrame#Card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; }}
#StatTile {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {_mix(p.surface, p.accent, 0.07)}, stop:1 {p.surface});
    border: 1px solid {p.border}; border-radius: 16px; }}
#StatValue {{ font-size: 22pt; font-weight: 800; color: {_mix(p.text, p.accent, 0.25)}; }}

/* ---------- performance page */
#CatBar {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
QPushButton#CatPill {{ background: transparent; border: none; border-radius: 10px; padding: 9px 16px; color: {p.muted}; font-weight: 700; }}
QPushButton#CatPill:hover {{ background: {p.surface2}; color: {p.text}; }}
QPushButton#CatPill:checked {{ background: {acc_grad}; color: {on_acc}; }}
#TweakCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; }}
#TweakCard:hover {{ border-color: {_mix(p.border, p.accent, 0.55)}; }}
#TweakCard[applied="true"] {{ border-color: {_mix(p.border, '#22c55e', 0.45)}; }}
#TweakTitle {{ font-size: 11.5pt; font-weight: 700; }}
#SpecIcon {{ font-size: 16pt; }}
#SpecValue {{ font-weight: 600; }}
QPushButton#Danger {{ background: transparent; border: 1px solid {soft('#ef4444', 0.45)}; color: #ef4444; padding: 6px 12px; }}
QPushButton#Danger:hover {{ background: {soft('#ef4444', 0.12)}; }}
#TweakWarn {{ color: #f59e0b; font-size: 8.5pt; font-weight: 600; }}
#TweakState {{ color: {p.muted}; font-size: 8.5pt; font-weight: 700; }}
#TweakState[on="true"] {{ color: #22c55e; }}
#Pill {{ border-radius: 9px; padding: 2px 10px; font-size: 8pt; font-weight: 700; }}
{pills}
#Notice {{ background: {soft('#f59e0b', 0.10)}; border: 1px solid {soft('#f59e0b', 0.35)}; border-radius: 14px; }}
#StatLabel {{ color: {p.muted}; font-size: 9pt; }}
#H1 {{ font-size: 22pt; font-weight: 800; }}
#H2 {{ font-size: 13.5pt; font-weight: 700; }}
#Muted {{ color: {p.muted}; }}
#Small {{ color: {p.muted}; font-size: 8.5pt; }}
#Badge {{ border-radius: 9px; padding: 2px 10px; font-size: 8pt; font-weight: 700; }}
#HeroTitle {{ font-size: 30pt; font-weight: 900; color: #ffffff; }}
#HeroSub {{ color: rgba(255,255,255,0.75); font-size: 10.5pt; }}
#Toast {{ background: {p.glass}; border: 1px solid {p.border}; border-radius: 12px; padding: 10px 16px; }}
#Palette {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 18px; }}
#Palette QLineEdit {{ border: none; background: transparent; font-size: 14pt; padding: 14px 18px; }}

/* ---------- lists / tables */
QListView, QListWidget, QTreeWidget, QTableWidget {{ background: transparent; border: none; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {acc_soft}; color: {p.text}; }}
QListWidget::item:hover {{ background: {p.surface2}; }}
QHeaderView::section {{ background: transparent; border: none; border-bottom: 1px solid {p.border}; color: {p.muted};
    padding: 6px; font-weight: 600; }}
QTableWidget {{ gridline-color: transparent; }}
QTableWidget::item {{ padding: 6px; border-bottom: 1px solid {p.border}; }}

/* ---------- scrollbars */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {_mix(p.border, p.text, 0.3)}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 4px; min-width: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}

/* ---------- menus / dialogs */
QMenu {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {acc_soft}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
QDialog {{ background: {p.bg}; }}
QMessageBox {{ background: {p.bg}; }}
QProgressBar {{ background: {p.surface2}; border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; color: {p.muted}; border: none; font-weight: 600; }}
QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.accent}; }}
"""
