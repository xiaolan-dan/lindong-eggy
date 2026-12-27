# -*- coding: utf-8 -*-
"""灵动岛 · Windows 硬件状态悬浮条

单文件、纯标准库实现（tkinter + ctypes 直调 Win32 API），无需 pip 安装任何第三方包。
Python 3.9+ / Windows 10 及以上。

一条细长胶囊常驻屏幕顶部中央，CPU / 内存 / GPU / 磁盘 / 电池 / 网络 六项指标
全部直接显示在条内，每项左侧一个小圆环显示占用比例（网络那环画的是实时吞吐），
不展开、不收起。

条内除了硬件指标，还可以直接显示「快捷操控」项（v3.7.1）：音量、屏幕亮度、
蓝牙、Wi-Fi 像硬件监控项一样各占一列（左侧圆环 + 名称 + 数值/状态），
左键点一下该列就能改：音量/亮度每次 +10%（音量在静音时点一下先取消静音，
满 100% 再点回 0%/5%），蓝牙/Wi-Fi 点一下开/关；滚轮停在音量/亮度列上可 ±5%。
哪几项显示可在 设置面板 →「操控显示」或 右键菜单 →「操控显示」里随便增减
（只留蓝牙一项也行），存进配置的 "controls"。

两种底色：默认跟随主题渐变，也可以改成轮换播放
`轮换图/` 里的图片（原图居中裁剪铺满，默认每 25 秒一张，
间隔可在设置面板选 10 / 25 / 60 秒，换图时带一段淡入淡出）。

用法：
    python dynamic_island.py

交互：
    位置固定，不能拖动
    左键点岛上的操控列 -> 直接改：音量/亮度 +10%（滚轮 ±5%）、蓝牙/Wi-Fi 开关
    右键        -> 设置菜单（主题、刷新频率、图片轮换、开机自启、全屏/遮挡时隐藏、
                   操控显示、打开任务管理器、下一张图片、收起为图标、退出）
    右侧齿轮    -> 单击同样打开设置菜单（快捷入口）
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import queue
import struct
import subprocess
import tempfile
import sys
import threading
import time
import winreg
import zlib

import tkinter as tk
from tkinter import font as tkfont

APP_NAME = "灵动岛 · 硬件状态"
APP_VERSION = "3.9.0"
DEV_NAME = "Pidan UI 项目组"
DEV_URL = "eggyui.mysxl.cn"
DEV_URL2 = "openpidanui.myasxl.cn"
SCRIPT_PATH = os.path.abspath(__file__)

# 打包成 exe（PyInstaller）后：__file__ 指向解包临时目录，sys.executable 才是 exe 本体。
# APP_DIR = 程序/脚本所在目录（配置、用户自备素材放这儿）
# RES_DIR = 只读资源目录（源码模式就是同一个目录；exe 模式是解包目录）
FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(SCRIPT_PATH)
    RES_DIR = APP_DIR

# ---------------------------------------------------------------- 主题配色
# 每个主题就是一组颜色名 -> 颜色值。所有自绘函数都在运行时读这些模块级名字，
# 所以 apply_theme() 改写它们之后，重画一遍界面就换主题了。
# 浅色系按《蛋仔派对》的思路做：白色外描边 + 粉彩渐变 + 糖果色圆环。
KEY_COLOR = "#000000"     # 窗口抠色（该颜色的像素完全透明）

THEMES = {
    "dark": {
        "label": "深色",
        "BG_TOP": "#181F2A", "BG_BOTTOM": "#0C1117",
        "BORDER": "#252D3A", "BORDER_DEEP": "#323C4C",
        "TRACK": "#2B3547", "TEXT": "#EDF1F7", "MUTED": "#78849A",
        "DIVIDER": "#222B38", "MENU_BG": "#161B24", "MENU_ACTIVE": "#2A3342",
        "ACC": {"cpu": "#4E9BFF", "mem": "#3FD6C4", "gpu": "#6FE39A",
                "disk": "#FFB25C", "net": "#B98BFF", "bat": "#FF7E9E",
                "vol": "#5AC8FA", "bri": "#FFD166", "bt": "#7C9BFF", "wifi": "#4CE0A0"},
        "COL_DOT_OK": "#4E9BFF", "COL_DOT_WARN": "#FFB25C", "COL_DOT_HOT": "#FF5D5D",
        "CARD_BG": "#141A24", "CARD_STROKE": "#2A3445",
        "ITEM_BG": "#242D3C", "ITEM_STROKE": "#303B4E",
        "ACTIVE_BG": "#4E9BFF", "PILL_ON_TEXT": "#FFFFFF", "PILL_OFF_TEXT": "#94A2B8",
        "DANGER_BG": "#3A2027", "DANGER_STROKE": "#5A2A33", "DANGER_TEXT": "#FF8A8A",
        "SW_TRACK": "#2B3547", "SW_KNOB": "#8C97AC", "EDGE_W": 1.2,
    },
    "pink": {
        "label": "粉白",
        "BG_TOP": "#FFF7FA", "BG_BOTTOM": "#FBDFE9",
        "BORDER": "#EDB6CC", "BORDER_DEEP": "#FFFFFF",
        "TRACK": "#F3D2DE", "TEXT": "#5B4551", "MUTED": "#A98C9B",
        "DIVIDER": "#F4DCE5", "MENU_BG": "#FFFFFF", "MENU_ACTIVE": "#FCE4EE",
        "ACC": {"cpu": "#F06A93", "mem": "#28B7AC", "gpu": "#5FBF63",
                "disk": "#E39B2A", "net": "#8C6FE3", "bat": "#3F8AE6",
                "vol": "#2F9BE0", "bri": "#D98A1C", "bt": "#7B6AE0", "wifi": "#22A98C"},
        "COL_DOT_OK": "#FF8FB1", "COL_DOT_WARN": "#FFC44D", "COL_DOT_HOT": "#F2607A",
        "CARD_BG": "#FFFFFF", "CARD_STROKE": "#F0C8D8",
        "ITEM_BG": "#FDF0F5", "ITEM_STROKE": "#F2D2DF",
        "ACTIVE_BG": "#FF7FA8", "PILL_ON_TEXT": "#FFFFFF", "PILL_OFF_TEXT": "#B98FA0",
        "DANGER_BG": "#FCE7EC", "DANGER_STROKE": "#F2C6D0", "DANGER_TEXT": "#D45C6E",
        "SW_TRACK": "#F1D4DF", "SW_KNOB": "#DB9FB3", "EDGE_W": 1.8,
    },
    "snow": {
        "label": "冷白",
        "BG_TOP": "#FFFFFF", "BG_BOTTOM": "#E8EEF6",
        "BORDER": "#C7D6E6", "BORDER_DEEP": "#FFFFFF",
        "TRACK": "#DDE6F1", "TEXT": "#2E3A4B", "MUTED": "#8A96A8",
        "DIVIDER": "#E6EDF5", "MENU_BG": "#FFFFFF", "MENU_ACTIVE": "#EEF4FB",
        "ACC": {"cpu": "#4E9BFF", "mem": "#2FBFB4", "gpu": "#5EC47A",
                "disk": "#E8A13C", "net": "#8E7BEA", "bat": "#E86A87",
                "vol": "#1E9FE0", "bri": "#D98A1C", "bt": "#6B7FE8", "wifi": "#1FA98A"},
        "COL_DOT_OK": "#4E9BFF", "COL_DOT_WARN": "#E8A13C", "COL_DOT_HOT": "#E8556B",
        "CARD_BG": "#FFFFFF", "CARD_STROKE": "#D5E1EF",
        "ITEM_BG": "#F3F8FE", "ITEM_STROKE": "#DCE6F2",
        "ACTIVE_BG": "#4E9BFF", "PILL_ON_TEXT": "#FFFFFF", "PILL_OFF_TEXT": "#8090A6",
        "DANGER_BG": "#FCEEF0", "DANGER_STROKE": "#F3CBD2", "DANGER_TEXT": "#C9505F",
        "SW_TRACK": "#DDE7F2", "SW_KNOB": "#9FB0C6", "EDGE_W": 1.8,
    },
    "mint": {
        "label": "薄荷",
        "BG_TOP": "#F3FCF8", "BG_BOTTOM": "#D8F2E7",
        "BORDER": "#A9DCC5", "BORDER_DEEP": "#FFFFFF",
        "TRACK": "#D2EBE0", "TEXT": "#2C4A3E", "MUTED": "#7FA396",
        "DIVIDER": "#E0F1E9", "MENU_BG": "#FFFFFF", "MENU_ACTIVE": "#E6F7EF",
        "ACC": {"cpu": "#DC6280", "mem": "#17AE97", "gpu": "#4FB264",
                "disk": "#DB9526", "net": "#7A6BD6", "bat": "#3285C8",
                "vol": "#228FD6", "bri": "#C9821E", "bt": "#7563D8", "wifi": "#12A486"},
        "COL_DOT_OK": "#3FD6C4", "COL_DOT_WARN": "#F2B24F", "COL_DOT_HOT": "#F0605F",
        "CARD_BG": "#FFFFFF", "CARD_STROKE": "#BFE4D3",
        "ITEM_BG": "#EFFBF5", "ITEM_STROKE": "#CFEADD",
        "ACTIVE_BG": "#2FC2A6", "PILL_ON_TEXT": "#FFFFFF", "PILL_OFF_TEXT": "#7FA99A",
        "DANGER_BG": "#FCEBEC", "DANGER_STROKE": "#F2C9CD", "DANGER_TEXT": "#CC5A64",
        "SW_TRACK": "#D8F0E6", "SW_KNOB": "#9CC7B7", "EDGE_W": 1.8,
    },
}

THEME_ORDER = ["dark", "pink", "snow", "mint"]
THEME = "dark"

# ---------------------------------------------------------------- 材质
# 材质就是糊在主题渐变上面的一层「表面」：玻璃负责高光和厚度，木头负责年轮。
# 只改胶囊底图，不动布局；文字颜色跟着材质明暗走，保证读得清。
MATERIALS = {
    "plain": {"label": "默认", "kind": "plain"},
    "acrylic": {"label": "亚克力", "kind": "acrylic"},
    "liquid": {"label": "液体", "kind": "liquid"},
    "frosted": {"label": "毛玻璃", "kind": "frosted"},
    "wood": {"label": "木头", "kind": "wood",
             "top": "#8A5B39", "bot": "#4E2E1D",
             "border": "#33200F", "border_deep": "#96683F",
             "text": "#FBF3E4", "divider": "#9A6B44",
             "ring_track": "#7B5133", "halo": 130},
}
MATERIAL_ORDER = ["plain", "acrylic", "liquid", "frosted", "wood"]
MATERIAL = "plain"


def material_spec(name):
    return MATERIALS.get(name) or MATERIALS["plain"]

BG_TOP = "#181F2A"        # 胶囊渐变顶部
BG_BOTTOM = "#0C1117"     # 胶囊渐变底部
BORDER = "#252D3A"        # 胶囊描边
BORDER_DEEP = "#323C4C"   # 外沿亮一档，收边用
TRACK = "#2B3547"         # 圆环轨道
TEXT = "#EDF1F7"          # 主数值
MUTED = "#78849A"
DIVIDER = "#222B38"       # 分隔线
MENU_BG = "#161B24"
MENU_ACTIVE = "#2A3342"
PILL_ON_TEXT = "#FFFFFF"  # 选中胶囊的字
PILL_OFF_TEXT = "#94A2B8" # 未选中胶囊的字
SW_TRACK = "#2B3547"      # 开关轨道
SW_KNOB = "#8C97AC"       # 开关圆钮
EDGE_W = 1.2              # 胶囊描边粗细

ACC = {
    "cpu": "#4E9BFF",
    "mem": "#3FD6C4",
    "gpu": "#6FE39A",
    "disk": "#FFB25C",
    "net": "#B98BFF",
    "bat": "#FF7E9E",
}

COL_DOT_OK = "#4E9BFF"     # 状态球：正常
COL_DOT_WARN = "#FFB25C"   # 状态球：偏忙
COL_DOT_HOT = "#FF5D5D"    # 状态球：高负载


def _cfg_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "LINDONG-EGGY")


def _load_cfg():
    try:
        with open(os.path.join(_cfg_dir(), "config.json"), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_cfg(d):
    try:
        os.makedirs(_cfg_dir(), exist_ok=True)
        with open(os.path.join(_cfg_dir(), "config.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _cfg_patch(upd):
    """只改几个键，别把别的设置（主题、轮换开关）覆盖掉"""
    d = _load_cfg()
    d.update(upd)
    _save_cfg(d)
    return d


THEME_FIELDS = ("BG_TOP", "BG_BOTTOM", "BORDER", "BORDER_DEEP", "TRACK", "TEXT",
                "MUTED", "DIVIDER", "MENU_BG", "MENU_ACTIVE",
                "COL_DOT_OK", "COL_DOT_WARN", "COL_DOT_HOT",
                "PILL_ON_TEXT", "PILL_OFF_TEXT", "SW_TRACK", "SW_KNOB", "EDGE_W")
PANEL_FIELDS = ("CARD_BG", "CARD_STROKE", "ITEM_BG", "ITEM_STROKE",
                "ACTIVE_BG", "DANGER_BG", "DANGER_STROKE", "DANGER_TEXT")


def apply_theme(name):
    """把某个主题的颜色写进模块级变量 + 设置面板的类属性"""
    global THEME, AVATAR_TINTS
    if name not in THEMES:
        name = THEME_ORDER[0]
    th = THEMES[name]
    THEME = name
    for k in THEME_FIELDS:
        globals()[k] = th[k]
    ACC.clear()
    ACC.update(th["ACC"])
    # 头像色偏跟着当前主题的状态色重建（正常/偏忙/高负载）
    AVATAR_TINTS = {
        COL_DOT_WARN: (1.0, 0.86, 0.62),
        COL_DOT_HOT: (1.0, 0.62, 0.50),
    }
    panel = globals().get("SettingsPanel")
    if panel is not None:
        for k in PANEL_FIELDS:
            setattr(panel, k, th[k])

# ---------------------------------------------------------------- 尺寸（96 DPI 下的逻辑像素）
STRIP_H = 44          # 胶囊高度（不变粗）
PAD_L = 80            # 左侧留白（含蛋仔头像，给左圆头留够空间）
PAD_R = 20
COL_GAP = 10
GEAR_W = 34           # 右侧设置快捷入口的占位宽度
GEAR_D = 22           # 齿轮图标直径
ALL_COLUMNS = [
    ("cpu", "CPU", 62),
    ("mem", "内存", 62),
    ("gpu", "GPU", 84),
    ("disk", "磁盘", 62),
    ("bat", "电池", 82),
    ("net", "网络", 132),
]
COLUMN_KEYS = [c[0] for c in ALL_COLUMNS]
COLUMNS = list(ALL_COLUMNS)          # 当前启用的列（运行时按配置换成子集）


def strip_width(cols):
    """按启用的列算胶囊宽度；至少一列，调用方保证"""
    cols = cols or ALL_COLUMNS
    return (PAD_L + sum(c[2] for c in cols) + COL_GAP * (len(cols) - 1)
            + COL_GAP + GEAR_W + PAD_R)


def _sanitize_cols(keys):
    """配置里读出来的列名过滤一遍：只认已知列，空的话退回全部六列"""
    if not isinstance(keys, (list, tuple)):
        return list(COLUMN_KEYS)
    s = set(keys)
    on = [k for k in COLUMN_KEYS if k in s]
    return on or list(COLUMN_KEYS)


# ---------------------------------------------------------------- 快捷操控（v3.7.1：条内列）
# 快捷操控项像硬件监控列一样直接显示在条内：有哪些项由下面这份清单和配置里的
# "controls" 决定（只留一项比如只显示蓝牙也行），左键点该列就能直接改。
ALL_CONTROLS = [
    ("vol", "音量"),
    ("bri", "亮度"),
    ("bt", "蓝牙"),
    ("wifi", "Wi-Fi"),
]
CTRL_KEYS = [c[0] for c in ALL_CONTROLS]
CTRL_WIDTH = {"vol": 68, "bri": 74, "bt": 60, "wifi": 68}   # 各操控列的逻辑宽度
RADIO_KIND = {"bt": "Bluetooth", "wifi": "WiFi"}
BRI_MIN = 5                 # 亮度下限：WMI 设 0 会让部分笔记本屏幕黑掉，留 5% 保底
VOL_STEP = 10               # 点一下音量的步进（百分比）
BRI_STEP = 10               # 点一下亮度的步进（百分比）
WHEEL_STEP = 5              # 滚轮一格调整的百分比


def _sanitize_ctrls(keys):
    """配置里的操控项过滤一遍：只认已知项；允许空清单（操控显示不是必选项）"""
    if not isinstance(keys, (list, tuple)):
        return list(CTRL_KEYS)
    s = set(keys)
    return [k for k in CTRL_KEYS if k in s]


# v3.8.0：条内总项数上限（硬件监控 + 快捷操控合计最多 6 项，可在设置/右键里关掉）
MAX_VISIBLE_ITEMS = 6


def _apply_cap(cols, ctrls, cap_on):
    """把已选硬件列和操控列按上限收敛到 6 项。

    默认优先保留硬件监控列（CPU / 内存 / GPU / 磁盘 / 电池 / 网络，最多 6 项），
    剩下的名额再给操控列（音量 / 亮度 / 蓝牙 / Wi-Fi）。返回 (cols, ctrls)。
    """
    cols = [k for k in COLUMN_KEYS if k in set(cols or [])] or list(COLUMN_KEYS)
    ctrls = [k for k in CTRL_KEYS if k in set(ctrls or [])]
    if not cap_on:
        return cols, ctrls
    if len(cols) + len(ctrls) <= MAX_VISIBLE_ITEMS:
        return cols, ctrls
    keep_cols = cols[:MAX_VISIBLE_ITEMS]
    room = MAX_VISIBLE_ITEMS - len(keep_cols)
    keep_ctrls = ctrls[:max(0, room)]
    return keep_cols, keep_ctrls


STRIP_W = strip_width(ALL_COLUMNS)   # 满六列时的宽度：fit 系数拿它当基准，列少了字号不变
TOP_OFFSET = 6

# 自适应：胶囊宽度按屏幕逻辑宽度取比例，窄屏缩小、宽屏适度放大
FIT_RATIO = 0.50          # 目标宽度 ≈ 屏幕逻辑宽度的 50%（多了网络列，比例相应放宽）
FIT_MIN = 0.75
FIT_MAX = 1.40
FIT_MAX_PCT = 0.92        # 再宽也不超过屏幕的 92%

# 交互：悬停向下"长"出来一点，带弹簧阻尼，回弹有轻微过冲（苹果式手感）
MORPH_GROW = 7            # 悬停时向下多长出的逻辑高度
MORPH_WIN_PAD = 3         # 窗口比最大胶囊再高一点，动画时边缘不被窗口裁掉
SPRING_K = 190.0          # 弹簧刚度
SPRING_D = 17.0           # 阻尼（越大越不弹）
PRESS_DIP = 1.6           # 按下时内容下沉多少逻辑像素

# 图片轮换：胶囊底色换成「轮换图/」里的图，居中裁剪铺满
PHOTO_DIR = "轮换图"
PHOTO_INTERVAL = 25       # 轮换间隔默认值（秒），设置面板里可改，存在配置里
PHOTO_FADE_MS = 320       # 换图时淡入淡出时长
PHOTO_FADE_STEPS = 6      # 淡入淡出分几帧（帧数越多越顺，但每帧要多算一次）
PHOTO_SCRIM_TOP = 0.52    # 顶部压暗强度，保证读数看得清
PHOTO_SCRIM_BOTTOM = 0.66 # 底部再压一点，做出上亮下暗的渐变


# ================================================================ Win32 接口
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
try:
    shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
    shell32.SHQueryUserNotificationState.restype = ctypes.c_long
except Exception:
    pass
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except Exception:                                   # 极老系统上没有 DwmGetWindowAttribute
    dwmapi = None


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wt.DWORD), ("dwHighDateTime", wt.DWORD)]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wt.DWORD),
        ("dwMemoryLoad", wt.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


# 全屏判断用到的几个 API 先把签名钉死：64 位下 HWND/HMONITOR 是 8 字节指针，
# 不声明 restype 会被 ctypes 当 int 截断，拿去比较就会「怎么都不对」
try:
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetAncestor.argtypes = [ctypes.c_void_p, wt.UINT]
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.RECT)]
    user32.IsZoomed.argtypes = [ctypes.c_void_p]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.IsIconic.argtypes = [ctypes.c_void_p]
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wt.DWORD]
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, wt.LPWSTR, ctypes.c_int]
    user32.GetParent.restype = ctypes.c_void_p
    user32.GetParent.argtypes = [ctypes.c_void_p]
except Exception:
    pass


try:
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.c_void_p),
                                   ctypes.c_void_p]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wt.UINT]
except Exception:
    pass

# 桌面 / 任务栏 / 开始菜单这类「不是应用窗口」的类名，算遮挡时全部跳过
_SHELL_CLASSES = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                  "MultitaskingViewFrame", "Windows.UI.Core.CoreWindow", "DV2ControlHost",
                  "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland",
                  "NotifyIconOverflowWindow")


def quns_state() -> int:
    """Windows 自己那套「前台是不是全屏程序」的判断
    （SHQueryUserNotificationState：2=有全屏应用 3=D3D 独占全屏 4=演示模式 7=商店应用全屏）。
    浏览器 F11、视频全屏、独占全屏游戏都会落到 2/3，比拿窗口矩形猜靠谱得多。"""
    try:
        n = ctypes.c_int(0)
        shell32.SHQueryUserNotificationState(ctypes.byref(n))
        return int(n.value)
    except Exception:
        return 0


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wt.BYTE),
        ("BatteryFlag", wt.BYTE),
        ("BatteryLifePercent", wt.BYTE),
        ("SystemStatusFlag", wt.BYTE),
        ("BatteryLifeTime", wt.DWORD),
        ("BatteryFullLifeTime", wt.DWORD),
    ]


kernel32.GetSystemTimes.argtypes = [
    ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)
]
kernel32.GetSystemTimes.restype = wt.BOOL
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
kernel32.GetLogicalDrives.restype = wt.DWORD
kernel32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
kernel32.GetDriveTypeW.restype = wt.UINT
kernel32.GetDiskFreeSpaceExW.argtypes = [
    wt.LPCWSTR,
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
]
kernel32.GetDiskFreeSpaceExW.restype = wt.BOOL
kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SYSTEM_POWER_STATUS)]
kernel32.GetSystemPowerStatus.restype = wt.BOOL

def _ft_value(ft: FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


# ================================================================ 数据采集
class CpuProbe:
    """整体 CPU 占用率（GetSystemTimes 差值法）"""

    def __init__(self):
        self._last = self._read()

    def _read(self):
        idle, kern, user = FILETIME(), FILETIME(), FILETIME()
        kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        return (_ft_value(idle), _ft_value(kern), _ft_value(user))

    def usage(self) -> float:
        idle, kern, user = self._read()
        d_idle = idle - self._last[0]
        d_total = (kern - self._last[1]) + (user - self._last[2])
        self._last = (idle, kern, user)
        if d_total <= 0:
            return 0.0
        return max(0.0, min(1.0, 1.0 - d_idle / d_total))


def _mem_info():
    ms = MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return ms.ullTotalPhys, ms.ullTotalPhys - ms.ullAvailPhys


def _disk_info():
    total = free = 0
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if not (mask & (1 << i)):
            continue
        root = f"{chr(65 + i)}:\\"
        try:
            if kernel32.GetDriveTypeW(root) != 3:      # DRIVE_FIXED
                continue
        except Exception:
            continue
        fb, tb, _ab = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if kernel32.GetDiskFreeSpaceExW(root, ctypes.byref(fb), ctypes.byref(tb), ctypes.byref(_ab)):
            total += tb.value
            free += fb.value
    return total, free


def _battery_info():
    st = SYSTEM_POWER_STATUS()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        return None
    has_battery = not (st.BatteryFlag & 0x80) and st.BatteryLifePercent != 255
    if not has_battery:
        return None
    return int(st.BatteryLifePercent), st.ACLineStatus == 1


def _cpu_info():
    """CPU 名称 / 主频"""
    name, mhz = "", 0
    try:
        key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
            mhz = int(winreg.QueryValueEx(k, "~MHz")[0])
    except Exception:
        pass
    return name, mhz


# ---------------------------------------------------------------- GPU
class NVMLUtil(ctypes.Structure):
    _fields_ = [("gpu", wt.UINT), ("memory", wt.UINT)]


class GpuProbe:
    """GPU：名称走注册表，利用率走 PDH 性能计数器（N/A/I 卡通用），温度走 NVML（仅 NVIDIA）"""

    def __init__(self):
        self.name = self._read_name()
        self.short = self._shorten(self.name)
        self.util = None
        self.temp = None
        self._pdh = None
        self._nvml_handle = None
        self._nvml = None
        self._init_pdh()
        self._init_nvml()

    # -- 注册表取显卡名称（取显存最大的那块，通常是独显）
    @staticmethod
    def _read_name() -> str:
        key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        best, best_mem = "", -1
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                for i in range(24):
                    try:
                        sub = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    if not sub.isdigit():
                        continue
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key + "\\" + sub) as sk:
                            desc = str(winreg.QueryValueEx(sk, "DriverDesc")[0]).strip()
                            try:
                                mem = int(winreg.QueryValueEx(sk, "HardwareInformation.qwMemorySize")[0])
                            except OSError:
                                mem = 0
                    except OSError:
                        continue
                    if not desc:
                        continue
                    if mem >= best_mem:
                        best, best_mem = desc, mem
        except Exception:
            pass
        return best

    @staticmethod
    def _shorten(name: str) -> str:
        if not name:
            return "显卡"
        for junk in ("NVIDIA ", "GeForce ", "AMD ", "Radeon ", "Intel(R) ", "Intel ",
                     "(R)", "(TM)", "Graphics", "显卡"):
            name = name.replace(junk, "")
        name = " ".join(name.split())
        return name[:16] if name else "显卡"

    # -- PDH
    def _init_pdh(self):
        try:
            pdh = ctypes.WinDLL("pdh")
            hq = ctypes.c_void_p()
            if pdh.PdhOpenQueryW(None, 0, ctypes.byref(hq)) != 0:
                return
            hc = ctypes.c_void_p()
            path = r"\GPU Engine(*)\Utilization Percentage"
            if pdh.PdhAddEnglishCounterW(hq, path, 0, ctypes.byref(hc)) != 0:
                pdh.PdhCloseQuery(hq)
                return
            pdh.PdhCollectQueryData(hq)
            self._pdh = (pdh, hq, hc)
        except Exception:
            self._pdh = None

    def _pdh_util(self):
        pdh, hq, hc = self._pdh

        class FMT_VALUE(ctypes.Union):
            _fields_ = [("longValue", ctypes.c_long),
                        ("doubleValue", ctypes.c_double),
                        ("largeValue", ctypes.c_longlong),
                        ("longLongValue", ctypes.c_longlong),
                        ("AnsiStringValue", ctypes.c_char_p),
                        ("WideStringValue", ctypes.c_wchar_p)]

        class FMT_ITEM(ctypes.Structure):
            # 必须带上 CStatus：PDH_FMT_COUNTERVALUE 是 {DWORD CStatus; union value}
            _fields_ = [("szName", ctypes.c_wchar_p),
                        ("CStatus", wt.DWORD),
                        ("FmtValue", FMT_VALUE)]

        pdh.PdhCollectQueryData(hq)
        pdh.PdhGetFormattedCounterArrayW.argtypes = [
            ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
            ctypes.POINTER(wt.DWORD), ctypes.POINTER(FMT_ITEM)]
        size, count = wt.DWORD(0), wt.DWORD(0)
        rc = pdh.PdhGetFormattedCounterArrayW(hc, 512, ctypes.byref(size),
                                             ctypes.byref(count), None)
        if rc != 0 and not size.value:
            return None
        buf = (ctypes.c_char * (size.value + 16))()
        items = ctypes.cast(buf, ctypes.POINTER(FMT_ITEM))
        pdh.PdhGetFormattedCounterArrayW(hc, 512, ctypes.byref(size),
                                         ctypes.byref(count), items)
        # 同一块显卡每个进程各占一条计数器：按引擎类型（3D / Copy / VideoDecode…）
        # 跨进程求和，再取各引擎里的最大值，才是任务管理器那种「显卡占用」
        per_engine = {}
        best = 0.0
        for i in range(count.value):
            if items[i].CStatus != 0:             # 0 = PDH_CSTATUS_VALID_DATA
                continue
            try:
                v = items[i].FmtValue.doubleValue
            except Exception:
                continue
            if v is None or v != v:                # 过滤 NaN
                continue
            name = items[i].szName or ""
            tag = ""
            pos = name.find("engtype_")
            if pos >= 0:
                tag = name[pos:]
            per_engine[tag] = per_engine.get(tag, 0.0) + v
            if v > best:
                best = v
        if per_engine:
            best = max(best, max(per_engine.values()))
        return min(1.0, best / 100.0)

    # -- NVML（仅 NVIDIA 提供温度）
    def _init_nvml(self):
        try:
            nvml = ctypes.WinDLL("nvml.dll")
            nvml.nvmlInit_v2()
            handle = ctypes.c_void_p()
            if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
                return
            self._nvml, self._nvml_handle = nvml, handle
        except Exception:
            self._nvml = None

    def sample(self):
        if self._pdh is not None:
            try:
                self.util = self._pdh_util()
            except Exception:
                self.util = None
        if self._nvml is not None:
            try:
                temp = wt.UINT()
                if self._nvml.nvmlDeviceGetTemperature(self._nvml_handle, 0, ctypes.byref(temp)) == 0:
                    self.temp = int(temp.value)
                u = NVMLUtil()
                if self._nvml.nvmlDeviceGetUtilizationRates(self._nvml_handle, ctypes.byref(u)) == 0:
                    if self.util is None:
                        self.util = u.gpu / 100.0
            except Exception:
                pass


# ================================================================ 采样线程
# ---------------------------------------------------------------- 网络
class _MIB_IFROW(ctypes.Structure):
    """GetIfTable 里的一行网卡信息（只用到名字之前的几个计数字段，其余照结构补齐）"""
    _fields_ = [
        ("wszName", ctypes.c_wchar * 256),
        ("dwIndex", wt.DWORD),
        ("dwType", wt.DWORD),
        ("dwMtu", wt.DWORD),
        ("dwSpeed", wt.DWORD),
        ("dwPhysAddrLen", wt.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8),
        ("dwAdminStatus", wt.DWORD),
        ("dwOperStatus", wt.DWORD),
        ("dwLastChange", wt.DWORD),
        ("dwInOctets", wt.DWORD),
        ("dwOutOctets", wt.DWORD),
        ("dwInUcastPkts", wt.DWORD),
        ("dwInNUcastPkts", wt.DWORD),
        ("dwInDiscards", wt.DWORD),
        ("dwInErrors", wt.DWORD),
        ("dwInUnknownProtos", wt.DWORD),
        ("dwOutUcastPkts", wt.DWORD),
        ("dwOutNUcastPkts", wt.DWORD),
        ("dwOutDiscards", wt.DWORD),
        ("dwOutErrors", wt.DWORD),
        ("dwOutQLen", wt.DWORD),
        ("dwDescrLen", wt.DWORD),
        ("bDescr", ctypes.c_ubyte * 256),
    ]

IF_TYPE_LOOPBACK = 24
IF_TYPE_TUNNEL = 131          # Teredo / 各类隧道适配器会把同一份流量再记一遍
IF_OPER_CONNECTED = 4         # 4 = CONNECTED，5 = OPERATIONAL
IF_TYPE_PHYSICAL = (6, 71, 243, 244)   # 以太网 / Wi-Fi / 移动宽带

_iphlpapi = ctypes.WinDLL("iphlpapi.dll")
_iphlpapi.GetIfTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.ULONG), wt.BOOL]
_iphlpapi.GetIfTable.restype = wt.DWORD


def net_counters():
    """网卡累计收发字节：(rx, tx, 是否有可用网卡)

    GetIfTable 会把同一块网卡拆成好几条记录（不同 GUID，计数器完全一样），
    所以先按「网卡描述」归并、取组内最大值，再跨网卡求和，避免把流量乘 6 倍。
    """
    size = wt.ULONG(0)
    _iphlpapi.GetIfTable(None, ctypes.byref(size), True)   # 先问需要多大缓冲
    if size.value <= ctypes.sizeof(wt.DWORD):
        return 0, 0, False
    buf = ctypes.create_string_buffer(size.value)
    if _iphlpapi.GetIfTable(buf, ctypes.byref(size), True) != 0:
        return 0, 0, False
    n = ctypes.cast(buf, ctypes.POINTER(wt.DWORD)).contents.value
    row_size = ctypes.sizeof(_MIB_IFROW)
    off = ctypes.sizeof(wt.DWORD)
    groups = {}
    up = False
    for i in range(n):
        row = _MIB_IFROW.from_buffer_copy(buf, off + i * row_size)
        if row.dwType == IF_TYPE_LOOPBACK or row.dwType == IF_TYPE_TUNNEL:
            continue
        if row.dwType not in IF_TYPE_PHYSICAL:
            continue
        if row.dwOperStatus < IF_OPER_CONNECTED or row.dwSpeed <= 0:
            continue
        up = True
        key = bytes(row.bDescr[:row.dwDescrLen]) or row.wszName
        old = groups.get(key)
        if old is None:
            groups[key] = (row.dwInOctets, row.dwOutOctets)
        else:
            groups[key] = (max(old[0], row.dwInOctets),
                           max(old[1], row.dwOutOctets))
    rx = sum(g[0] for g in groups.values())
    tx = sum(g[1] for g in groups.values())
    return rx, tx, up


def fmt_speed(bps) -> str:
    """字节/秒 -> 3~4 个字符的短文本（1.2M / 85K / 512B），够窄才塞得进胶囊"""
    v = max(0.0, float(bps))
    for unit, k in (("G", 1024.0 ** 3), ("M", 1024.0 ** 2), ("K", 1024.0)):
        if v >= k:
            x = v / k
            return ("%.1f%s" % (x, unit)) if x < 10 else ("%.0f%s" % (x, unit))
    return "%dB" % int(v)


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.daemon = True
        self.lock = threading.Lock()
        self.data = {}
        self._stop = threading.Event()
        self.cpu = CpuProbe()
        self.gpu = GpuProbe()
        self._tick = 0
        self._net_prev = None
        self.interval = 1.0

    def stop(self):
        self._stop.set()

    def run(self):
        time.sleep(0.2)
        while not self._stop.is_set():
            try:
                self._collect()
            except Exception:
                pass
            self._stop.wait(max(0.5, self.interval))

    def _collect(self):
        d = {}
        d["cpu"] = self.cpu.usage()
        d["mem_total"], d["mem_used"] = _mem_info()
        d["disk_total"], d["disk_free"] = _disk_info()
        d["battery"] = _battery_info()
        d["uptime"] = kernel32.GetTickCount64() / 1000.0
        # 网络：累计计数器做差得到实时速率（32 位计数会回绕，按位掩码处理）
        t_now = time.monotonic()
        rx, tx, up = net_counters()
        prev = self._net_prev
        self._net_prev = (t_now, rx, tx, up)
        if prev is None:
            d["net_rx"] = d["net_tx"] = 0.0
        else:
            dt = max(0.2, t_now - prev[0])
            d["net_rx"] = ((rx - prev[1]) & 0xFFFFFFFF) / dt
            d["net_tx"] = ((tx - prev[2]) & 0xFFFFFFFF) / dt
        d["net_on"] = up
        if self._tick % 3 == 0:
            self.gpu.sample()
        self._tick += 1
        d["gpu_util"] = self.gpu.util
        d["gpu_temp"] = self.gpu.temp
        d["gpu_name"] = self.gpu.short
        with self.lock:
            self.data = d


# ================================================================ 文本格式
def fmt_uptime(sec: float) -> str:
    sec = int(sec)
    days, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if days:
        return f"已运行 {days} 天 {h:02d}:{m:02d}"
    return f"已运行 {h:02d}:{m:02d}:{rem % 60:02d}"


# 负载 -> 蛋仔头像轻微色偏（亮黄 -> 橙 -> 橙红），保留原来"看颜色判断负载"
# 切主题时 apply_theme() 会按新的状态色重建这张表
AVATAR_TINTS = {
    COL_DOT_WARN: (1.0, 0.86, 0.62),
    COL_DOT_HOT: (1.0, 0.62, 0.50),
}


def load_color(ratio: float) -> str:
    if ratio >= 0.85:
        return COL_DOT_HOT
    if ratio >= 0.65:
        return COL_DOT_WARN
    return COL_DOT_OK


# 设置入口图标：用户提供的蛋仔风齿轮贴纸，已抠掉黑底、缩放到 40x40，
# 存成 RGBA 的 base64（纯标准库即可解码），运行时会按胶囊每一行的渐变色做 alpha 合成。
GEAR_STICKER_B64 = (
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAALOxshLa2tuu7O/u//z//f/2+ff/5efm5OTm5Ze1trVIMTAxBQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAHl2dwGTkI4om52ZKYqSigEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABzc3UJ4uTjzLK7vP86TFH/KzpA/zNBSP9bZmr/"
    "m6Oj/+fr6v/k5ubGqaytLgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAFVZWAHAw8Jd4efm2u7y8P/t8vD/6+vr08O+wD8AAAAAAAAAAAAAAAAAAAAA"
    "AAAAANrb24HL0NH/Ijk9/2Okrf931Nv/bcHL/1abpf8wYGX/Izg7/5WZnf/s7/D0sbGyOAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACdnZsV2d3dtOHm6P91fYH/"
    "JDk9/yE1PP9/iY7/8fH09dHS00IAAAAAAAAAAAAAAACtra0u8PDx90VWWf9Ykpr/e+nv/4Hl8P+C5fD/g+Tx/4Xk8P9vvsP/"
    "I0pP/4yVmv/p6em+AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAsbGuK+jp6N+yvb7/LT5G/z5veP92y8//d8nP/ytSW/9rc3n/7e/v87KztTcAAAAAtbW0Nuzv7+CTlpj/"
    "LE9Z/4Lj6/+A5ez/f+fw/37n8P9/5+//fufw/37m8f9ywsf/KEFF//Hx8P9APz0OAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAALe6ujzn6un0jpea/yQ3Qf9lq6//h+Tu/4Hm7v995+3/"
    "gNjh/yhMUv+IkZH/8PHx3tTSz37w8fDxiZGV/x8/Qv95xcr/f+bw/4Dm8P9/5vH/f+bx/3/m8f9/5vH/f+bx/4Lc4/8fNDv/"
    "7/Lx/3Fwbi0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADBwsA3"
    "6+/w8HyGi/8rQ0z/b8vL/4Lj7/+A5u7/gOfu/3/n7f976PD/eMzU/yBBRf+Ej5L/vsTE/1pqbv8mSlL/eMzR/37n7/9+5+3/"
    "gOby/3/m8f9/5vH/f+bx/3/m8f9/5vH/fdfe/yA1PP/09vX/SEdFJgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAvb29H+zr7O5+h4r/KEhR/3vT2/+A5u7/f+bw/3/n8P+A5/D/gOfv/4Dm8/+A5fL/"
    "d8jO/zRdZv8lSFH/SYCG/4Dd4P9+5vH/gOb1/4Hn7v+A5/L/gOby/4Dm8v+A5vL/gOby/4Dm8v92y9P/Kz1F//P09f8AAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADi4+PMnaSo/yVBR/980df/"
    "gObx/3/m8f9/5vH/f+bx/3/m8f9/5vH/f+bx/3/m8f976O//gubu/4To8P995fD/f+bx/3/n8P9/5+z/f+ft/3/n7/9/5vH/"
    "f+bx/3/m8f9/5vH/f+bx/3DDyv81Rk7/6ejr/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAsrGyRN7l5P8gOj7/csDH/37n8P+A5vH/f+bx/3/m8f9/5vH/f+bx/3/m8f9/5vH/f+bx/4Hl8f+C5fL/"
    "f+Xx/3/n7P+A5+3/gOfw/3/l8v9+5u//f+bu/3/m8f9/5vH/f+bx/3/m8f9/5vH/dM3S/yc9Q//x8PP/lZuaGwAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADn6OddtcG+/zBUV/+A5+//g+Xy/4Dm8v+A5vL/"
    "gOby/4Dm8v+A5vL/geby/3/n8/9+6O//gObv/3Td7P9WvN//RaXT/0ii0v9PpNX/S6HX/0Wo0v9YwuD/fN/y/4Dm8v995vT/"
    "fufx/4Hm7/+F4uv/JUNN/6Woq//r7e3t2tnbgJaSlzEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAKOiokHj6en/JTs//3O9x/9/5u//f+bw/3/m8f9/5vH/f+bx/3/m8P9/5/D/f+ft/23S5/9HpNT/c7LZ/7/b6//s+f3/"
    "9/7+//r+/P/2/Pv/5/b7/7jT6f9orNX/RqnW/3ja5f+C5e7/fOb1/3zn8P9rur//Hj1C/11qbP+zvL3/7PLy/+rr6uDn5uWX"
    "zszMR2hoaAcAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAOTc4A+Xl58GboqT/J0lT/4Tj7v9/5vH/f+bx/3/m8f9/5vH/"
    "fuXw/37l8f9IsNr/drTa/+fx9//8+v3///z6//79+v/+/vz//v78//7+///9/////f7+//39/P/b6/P/ZqvX/1e71/+C5uv/"
    "hOTw/37n7P9+193/UYqS/yVLUv8hOD3/WWZr/5igpf/e4ub/5OTk38LCwkp9fX0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "m5mdK+zu7/o5S1H/arvF/4Dm8v+A5vL/f+fz/4Tk6v935O7/SaDS/7nY5v/+/Pr//P78//3/+P////3//v////7////9////"
    "///7/////v///v7//v/8//z+/v/6/P//m8ri/0iq3v995+f/f+Xw/33n7f9/5u//hebv/3fM1f9WmqP/N2Fq/yE0Pf97gYX/"
    "6Ovq/9vY3JXJx8gCAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA2tvb701fZP9frrj/gObx/3/m8f+A5u//eujy/0mi1P/F4u3/"
    "+f7+//7//f////z///////////////////////////////////////////////////////n//f/7+/b/r9Lh/0uu4f9+5+j/"
    "geP6/37n8P9/5vD/fubw/3zo7f+C5u3/ds7U/zdkaf84R0z/09rb/9fa2owAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADl5ubv"
    "RFZb/2W1vv+A5vH/f+bx/3/l8/9Wtdf/rtXp//v9+v///vz////9/////v//////////////////////////////////////"
    "/////////////////v78//39/v/6/vr/lL7e/13G5v+C5uf/fefw/3/m8f+A5vH/gObx/3/m8f9/5vD/guft/06Mkf89Tk//"
    "5+/t+5aamSQAAAAAAAAAAAAAAAAAAAAAoaCgGvX29fUvSUn/ccTO/3/n7/+D5PD/ctzq/2qu0//7/fz//f7+//7++f/+/vv/"
    "+//////+/P/9//3//v////////////////////////////7//v/8//7//f/9//v////8///+///0/Pr/VaLW/4Hh6v9+5/T/"
    "gOby/4Dm8v9+5/L/f+bx/4Dm8P966PH/h+Lo/ypNU/+zvL7/3N3bcQAAAAAAAAAAjo2IGMvLyJrx8/Lzsbm4/yA0PP9619z/"
    "geXz/37o6f9Kqtb/2O3z//7+/P/+//7/+f////v+/f/+/fn//v78//7//f////////////////////////////7+/v/+/fz/"
    "/vz6//3+/v////////////v+/v/A3Ov/ULrf/4Dl8v9/5/D/f+fw/3/n8P9/5/D/gObw/3/n8f9/5u7/SYeL/3iFiP/f4N61"
    "AAAAALq6ukjs7+3pu8TE/0paYP8gQkf/Yqq1/4Hk7/+B5u3/feDy/2epz//9/Pv/+/7+//79/f///vr/6/f7/4y+3v+Uwd7/"
    "8fv9///+/v/////////////////+/v7/8Pf6/4y+3/+UwuD/9Pr7/////////////v79//j9/P9RpdX/gOb0/4Dm8v+A5vL/"
    "gOby/4Dm8v+A5vD/geXw/4Hk8/9epaz/UmZn/+/w7tKuraot7PDv9nKChP8iO0L/V5Wc/4Le6P9/5fD/gObx/4Hk7/9eyeX/"
    "rc7k///+/v/+/////f////79+P93s9j/G4PS/x+Bx/+Sw+H///37/////////////f79//v7/f+Atdn/G4PP/xuD0P+QwuH/"
    "/v7+///////9//7//P79/4y52v9w2fH/f+bt/4Dm8P+A5vH/gOby/4Dm8f+A5vH/f+Tx/2a8wv89T1T/4uTk+uPj4pmcpaj/"
    "KkxY/3zW2/966O//f+bw/3/m8P9/5/D/gObv/0uw2f/a7vj//////////////////P/+/2Wm0f8ahNP/FoXW/3202f/+/v7/"
    "///////////9//r//P77/2Oq2v8ZhdT/G4PQ/3q13v/+/v7///////3//v/8/v3/utjr/1zB4f9+5+z/f+fx/3/n8P9/5/H/"
    "f+fx/3/n8f9/5vD/bcXK/zVFS//p6uv/5OXl21ZlbP9eoar/fuju/4Ll8P+B5fL/gOby/3/m8v9+5+7/S6bX//D7/f//////"
    "///////+/f/+//7/0OLo/0KUzv9Nmcz/2+vx//7+/f/+//////////79+//4/vr/zuLs/0SVzP9Nmcz/3Ozy////////////"
    "/f/+//z+/v/c7fT/UK/X/3/n6v+A5vL/gOby/4Dm8v+A5vL/gObx/4Dm8v9uxcv/NUVL/+rr6//j4+T/OkpQ/2m/xv+A5vH/"
    "gOby/4Dm8v+A5vL/f+by/37l8f9Lp9P//P38/////////////////////////////P////3/////////uNXm/3623v+Ct93/"
    "f7Xb/9bo7//+/v3//f////3////////////////////+//3//P7+/+v2+f9IrNP/geXy/4Dn7v+A5vL/gOby/4Dm8f+B5fD/"
    "gOXw/2y1wf9AUlj/4eHh++vr7P80REn/bsbL/3/n8f9/5/H/f+fx/3/n8f9/5/H/fuXt/0eo0v/5/v3/////////////////"
    "//////////////////////////+21ej/fLTb/3m13/95tN3/1Ofv//7+/v////////////////////////////3//v/9/v3/"
    "5PP6/0et1v+B5fL/gOfu/3/n8f9/5vD/fufx/3zm8f+A5Oz/VZac/2VxdP/l5ePK5OXl/zlKT/9rwcf/gObx/4Dm8f+A5vL/"
    "gOby/4Dm8v9/5ev/RqvV/+z2+v////////////////////////////////////////////z9+v/8/fr//v36//79+v///fj/"
    "/P/+/////////////////////////////P////39/P/Q5vP/T7je/4Hl8v+A5+7/f+by/4Dl8P9/3OX/Y7C3/1CBiv8fOkD/"
    "usC//9LRz4zu7+7dSl1e/2Gvs/9/5u3/gebu/3/m8f+A5vL/f+by/4Hj8f9Rvdz/yd/v////////////////////////////"
    "///////////////////////////////////////////////////////////////////////////+//3//P77/6bL4v9izOP/"
    "f+Xx/3/m8f995u//cL7F/yA9Qv9AUFb/cn2F/8LIy//p6enclpaWGeTl48Vpd3n/U5Sd/4Hm7f+A5u7/gObw/3/n8P9/5/D/"
    "guPz/3DY5f+Hu+D//v7+////////////////////////////////////////////////////////////////////////////"
    "/////////////////////////v/8//j/a6vT/3vj9P9/5vD/f+fw/3/X3P8iPUb/pKes//Dy8fPl5OTH0tDRf4SEhBQAAAAA"
    "4+TilJKanv9Cc37/gObu/4Hm7v9/5+//gObx/4Dm8v+C5u//gebx/1Gjz//5+/3//f/9//7/////////////////////////"
    "/////////////////////////////////////////////////////////v////7//f75/+v0+f9Jp9X/gebx/4Dm8v+A5vH/"
    "R4aL/2pxdf/p6uzprq6uGgAAAAAAAAAAAAAAAAAAAADQ0M9bx8zQ/yRCS/996e7/ieHz/4Dm8P+B5fH/hOTx/4Dm8v9/5u7/"
    "X7/i/6nP5v/8/vv//v/7//////////////////////////////////////////////////////////////////////////7/"
    "///9/////P/8/Pr/irzc/2jR6f+B5fD/f+bx/4Hm8f8vUFz/t8HC/8bIxncAAAAAAAAAAAAAAAAAAAAAAAAAAKelohTu7+76"
    "PUdP/1idof9+5+//f+jx/33n8P976PH/f+fy/3/n7f9+5u//R6HQ/+f29//9/fz/////////////////////////////////"
    "/////////////////////////////////////////f////3/+v7//9Tq9P9Fqtb/guXv/37n7f9/5vD/gOfw/y9RXf+zvb7/"
    "zc/NfwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAANTT0aXCzM3/ND9I/yZGTv85Zmv/SoCI/3XH0/9+5u//g+T0/4Ll8v9x1uf/"
    "aqbY//X9+P/+/f7////5//7//////////////////////////////////////////v////7//v///vv//v/9//39/f/s9/z/"
    "VKLJ/3ff8f9/5+r/gOXy/4Dm8v9/5vH/TYyT/1tsbf/q6+zqY2NjFgAAAAAAAAAAAAAAAAAAAAAAAAAAlZWVCefl5qXv8PH8"
    "wMfJ/52nqv91e3//HkFG/3zU2f9+5/L/guTx/3vo6v9lyOX/eKzY//H7+//9/f7//v/6////////////////////////////"
    "//////////////7//v/9//n//v/7/v7/7fX4/1Wk0v9v0ur/fuXx/3/n7v9/5vD/f+bx/3/m8f9/3eT/IDxC/8TIzP/Q0NCE"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAKGfnS3Pz8xs0NLPmO3s6u11f4T/NVxg/4Dk6v+A5u//hOPy/4Xj7f9hzeL/"
    "WaTS/9rv8v/+/P3////////////////////////////////////////////+//7/+v38/9Ll7v9Koc//dNPm/4Hm7/9/5vD/"
    "f+by/3/m8f9/5vH/f+bx/33m7/9Ukpr/VWFm/+np6e9CQkIHAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "t7e4RO3t8PtHVVr/UIWQ/37n9P986e//fub0/4Hk9v9z3O7/S6HQ/4u82P/g8fn//f77//3//P/+/vz///77//79/v/+/v7/"
    "+/7+/9nr9f97sdn/R6nX/3/e7/996PH/f+fu/4Dm8f+A5vP/gObz/4Dm8v+A5vL/guXw/3/d5f8dODz/4OTl/7GvsT0AAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA1NTVe9fd3v8lPEL/arrD/3/m8f9/5vH/f+by/3/n7/+A5vP/"
    "ZtLs/0qp0f9bpNT/grjV/5/L4/+ozub/ncjj/3q23f9Uo9j/Sa3V/27Y6v+C5uv/fuXw/3/m8f9/5vH/f+bx/3/m8f9/5vH/"
    "f+bx/3/m8f9/5+7/hOXr/yI/RP/S19n/xMHDTAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "5+rqxXyGif9NiI3/f+bx/3/m8f9/5vL/f+bw/3/n7P+D5fD/gOXy/4Hn8f902e7/Z8zo/2TI5/9nzub/eNzs/4bk8/+E4/P/"
    "f+fs/37m8v9/5vH/f+bx/3/m8f9/5vH/f+bx/3/m8f9/5vH/gObx/33n8P9qtLf/MkRJ/+zu8f2Vk5gVAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADy8vSff4uO/0qIjv+A5vL/gOby/4Dm8v+A5vL/gObx/4Dn8P996O//"
    "f+ft/3/n7f+A5u7/fOjx/33m8v996fL/eenu/33o7f+C5PL/geXz/4Dl8v+A5vD/gOfw/4Dm8v+A5vL/gObx/4Ll7/9/5vH/"
    "fd7j/yZJTP+ip6v/3t7grgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAANPU1MpufoD/"
    "UZKY/3/m8f9/5vH/f+bx/3/m8f9/5vH/f+bx/3/m8f9/5vH/geXx/37o7P92wMj/R3qA/zFZYv8uTlr/NFhj/0V7g/9xxMj/"
    "gOXx/33n8/9+5/D/f+bx/3/m8f+B5u7/f+bu/4Tk6/84aG//YWxw/+rt7vSampopAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA4uPjymR0dv9YmaD/f+bx/3/m8f9/5vH/f+bx/3/m8f9/5vH/f+bx/3/m8f+A5vH/"
    "a7W5/yA5PP97hob/rLW1/7nBwv+stLT/foKH/yM4PP9kpaz/geXx/3/m8v9/5vH/f+bx/3/n7f9/5vH/VoiR/0JPV//p6ur+"
    "ycnKWAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADf4eC8dH+C/1SJkv+C5PH/"
    "fufw/4Dn7/+A5/D/fufw/3/n7/9/5+//f+fw/4Dj6P8nSU//p66w/+/t78vf3t59wMHBfeHe333k5eXTwMbI/yM6Qf9jqK//"
    "geft/3/m7/9/5fH/feft/2qwuP8mO0P/2dvd/87OzogAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAANDQz4DAxcb/HjxD/2i1uP+E5e7/gObz/4Hl8P+D5PD/fuby/33m8/+D5PH/V5Sb/0pYXP/x8fP0"
    "hYSFIwAAAAAAAAAAAAAAAMXFxQfv8O+2vsLE/yU8P/8zY2j/VJCX/1+kq/9WkZj/ITlB/7a6vf/k5OS2g4ODAgAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAApaSiEerr6t6srrP/Kz1A/ydTV/9KiJH/"
    "ZLbA/3XR2P91z9b/abK4/0R4fP8kOkH/zM/Q/8zQz4wAAAAAAAAAAAAAAAAAAAAAAAAAAMjIwwrh4+C25ujp/5mhov9mdXX/"
    "UGJl/1xtcP+/w8T/7e7ry6amphAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAnp2dH93d3rjp7+7/sLW1/3J4fP88SVD/KztA/yY9Qf86T1L/eYKH/9jb3P/m5+e2kJuVBwAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAF5jYgK9v79J4uLhmejo6M7m5ubq5OXl3NTV1JWMj4sTAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAALi6uS/W19aH6+3sxu3v7v/8//3/"
    "+v/9/+jr6v7o6ejCz8/PZnh4eAYAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
)

# ================================================================ 抗锯齿位图
# Tk 画布的 oval / arc / 多边形都没有抗锯齿，圆环、圆点、胶囊边缘都会有明显锯齿。
# 这里用 4x 超采样把它们预渲染成位图：外部像素填成抠色（完全透明），视觉上就是平滑圆角。
def _hex_rgb(color: str):
    return (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))


def _rgb_hex(rgb) -> str:
    return "#%02X%02X%02X" % (rgb[0], rgb[1], rgb[2])


def _lerp(a, b, t: float):
    return (int(round(a[0] * (1.0 - t) + b[0] * t)),
            int(round(a[1] * (1.0 - t) + b[1] * t)),
            int(round(a[2] * (1.0 - t) + b[2] * t)))


def _mix_hex(bg, fg, cov: float) -> str:
    if cov <= 0.0:
        return _rgb_hex(bg)
    if cov >= 1.0:
        return _rgb_hex(fg)
    return _rgb_hex(_lerp(bg, fg, cov))


GRAD_STEPS = 96          # 渐变分级（同时让 Tk 的取色缓存命中，铺图更快）


def panel_row_color(y: int, h: int, top_rgb, bottom_rgb) -> str:
    t = max(0.0, min(1.0, float(y) / max(1, h - 1)))
    t = round(t * GRAD_STEPS) / GRAD_STEPS
    col = _lerp(top_rgb, bottom_rgb, t)
    gloss = 1.0 - t / 0.45          # 顶部一点淡淡的聚光
    if gloss > 0.0:
        col = _lerp(col, (255, 255, 255), 0.12 * min(1.0, gloss))
    return _rgb_hex(col)


_PPM_SEQ = [0]


def _noise2(x: int, y: int) -> float:
    """确定性细噪声（-1..1）：玻璃的颗粒感用它，不引随机库、每次结果一样"""
    n = (x * 1973 + y * 9277 + 0x9E37) & 0xFFFF
    n = ((n ^ (n >> 7)) * 7919) & 0xFFFF
    return (((n ^ (n >> 5)) & 255) / 127.5) - 1.0


def _clamp8(v) -> int:
    return 0 if v < 0 else (255 if v > 255 else int(round(v)))


def _photo_from_ppm(master, w: int, h: int, body: bytes):
    """把 P6 原始像素写进临时 ppm 再让 Tk 读回来：比逐点 put 颜色名快得多"""
    _PPM_SEQ[0] += 1
    path = os.path.join(tempfile.gettempdir(),
                        "di_panel_%d_%d.ppm" % (os.getpid(), _PPM_SEQ[0]))
    try:
        with open(path, "wb") as fp:
            fp.write(b"P6\n%d %d\n255\n" % (w, h) + body)
        return tk.PhotoImage(master=master, file=path, format="ppm")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def make_panel_image(master, w: int, h: int, material: str = "plain",
                     want_raw: bool = False):
    """整块胶囊：主题渐变 / 材质表面 + 双层描边 + 圆头抗锯齿

    material="plain" 走原来的快路径：每行直段是同一颜色，按字节重复，
    所以启动几乎不花时间。其它材质（亚克力 / 液体玻璃 / 毛玻璃 / 木头）
    要逐点算高光、噪声和年轮，只在静止高度渲一次，调用方自己缓存。
    want_raw=True 时一并返回原始 RGB 字节，展开动画拿它裁行复用。
    """
    spec = material_spec(material)
    kind = spec["kind"]
    key_rgb = _hex_rgb(KEY_COLOR)
    top_rgb = _hex_rgb(spec.get("top", BG_TOP))
    bot_rgb = _hex_rgb(spec.get("bot", BG_BOTTOM))
    rim_rgb = _hex_rgb(spec.get("border", BORDER))
    deep_rgb = _hex_rgb(spec.get("border_deep", BORDER_DEEP))
    key_bytes = bytes(key_rgb)

    x0, y0, x1, y1 = 1.5, 1.5, w - 1.5, h - 1.5
    r = (y1 - y0) / 2.0
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    half = max(0.0, (x1 - x0) / 2.0 - r)
    hf = float(max(1, h))
    wf = float(max(1, w))
    # 液体玻璃的三团镜面高光：(相对 x, 相对 y, 横向半径, 纵向半径, 强度)
    blobs = ((0.20, 0.36, 0.42, 1.35, 0.30),
             (0.63, 0.62, 0.30, 0.95, 0.16),
             (0.87, 0.28, 0.20, 0.85, 0.12))
    knots = ((w * 0.17, h * 0.45, 1.0), (w * 0.71, h * 0.55, 0.8))

    def interior(x, y, base_rgb):
        """形状内部某个像素的最终颜色：材质在这一步生效"""
        if kind == "plain":
            return base_rgb
        if kind == "wood":
            # 年轮：几乎水平的细纹 + 很慢的起伏 + 两处结疤，全部按像素位置确定，不随机
            phase = 0.55 * math.sin(x * 0.0042 + 0.3) + 0.28 * math.sin(x * 0.013 + 2.0)
            jit = 0.30 * math.sin(x * 0.021 + y * 0.06) + 0.18 * math.sin(x * 0.005 - y * 0.03)
            band = 0.5 + 0.5 * math.sin(y * 0.62 + (phase + jit) * 1.6)
            fine = 0.5 + 0.5 * math.sin(y * 1.9 + (phase + jit) * 2.4 + x * 0.004)
            v = band * 0.75 + fine * 0.25
            v *= 0.86 + 0.14 * math.sin(x * 0.0065 + 1.2)   # 长尺度明暗，破掉重复感
            kl = 0.0
            for kx, ky, kr in knots:
                dx = (x - kx) * 0.45
                dy = y - ky
                d = math.sqrt(dx * dx + dy * dy)
                lim = kr * 9.0
                if d < lim:
                    k = (1.0 - d / lim) * (0.55 + 0.45 * math.sin(d * 1.7))
                    if k > kl:
                        kl = k
            if kl > 0.0:
                v = v * (1.0 - 0.55 * kl) + 0.04 * kl
            c = _lerp(bot_rgb, top_rgb, max(0.0, min(1.0, 0.20 + v * 0.66)))
            groove = 1.0 - abs(math.sin(y * 0.62 + (phase + jit) * 1.6)) * 3.0   # 深色细纹
            if groove > 0.0:
                c = _lerp(c, (52, 30, 16), 0.26 * groove)
            gloss = max(0.0, 1.0 - (y / (hf * 0.55)))     # 清漆的顶面反光
            if gloss > 0.0:
                c = _lerp(c, (255, 244, 224), 0.10 * gloss * gloss * gloss)
            return c
        # ---- 三种玻璃：顶部一条细高光 + 底部厚度暗带 ----
        v = (y + 0.5) / hf
        c = base_rgb
        s = 1.0 - v / 0.16
        if s > 0.0:
            c = _lerp(c, (255, 255, 255), 0.32 * s * s)
        d = (v - 0.74) / 0.26
        if d > 0.0:
            c = _lerp(c, (8, 10, 14), 0.26 * d * d)
        if kind == "liquid":
            for bx, by, brx, bry, amp in blobs:
                dx = (x - wf * bx) / (wf * brx)
                dy = (y - hf * by) / (hf * bry)
                q = 1.0 - (dx * dx + dy * dy)
                if q > 0.0:
                    c = _lerp(c, (255, 255, 255), amp * q * q)
            e = 1.0 - min(x, w - 1 - x) / (hf * 0.52)     # 左右镜片亮边
            if e > 0.0:
                c = _lerp(c, (226, 240, 255), 0.20 * e * e)
        elif kind == "frosted":
            c = _lerp(c, (255, 255, 255), 0.10)           # 磨砂的白雾
            n = _noise2(x, y) * 7.5
            c = (_clamp8(c[0] + n), _clamp8(c[1] + n), _clamp8(c[2] + n))
        else:                                             # acrylic 亚克力
            n = _noise2(x, y) * 1.8
            st = math.sin(x * 0.075 + y * 0.35) * 1.1    # 很淡的斜向拉丝
            c = (_clamp8(c[0] + n + st), _clamp8(c[1] + n + st),
                 _clamp8(c[2] + n + st))
            hi_line = 1.0 - abs(v - 0.05) / 0.06          # 顶上一条细镜面线
            if hi_line > 0.0:
                c = _lerp(c, (255, 255, 255), 0.22 * hi_line)
        return c

    def edge_cov(sd, px):
        """按到边缘的有符号距离给颜色：|grad| = 1，所以覆盖率就是 0.5 - sd"""
        if sd <= -2.6:                       # 内部：交给材质
            return px
        if sd >= 1.2:                        # 完全在形状外
            return key_rgb
        cov = 0.5 - sd
        if cov <= 0.0:
            return key_rgb
        if cov > 1.0:
            cov = 1.0
        edge = deep_rgb if sd > -1.0 else rim_rgb
        return _lerp(key_rgb, edge, cov)

    def arc_rgb(x, dy, base_rgb, y):
        """圆头（曲线段）：边缘带用 2×2 子采样算覆盖率，圆头转角更干净"""
        dxq = abs(x + 0.5 - cx) - half
        if dxq < 0.0:
            dxq = 0.0
        sd = sq(dxq * dxq + dy * dy) - r
        if sd <= -2.6:
            return interior(x, y, base_rgb)
        if sd >= 1.2:
            return key_rgb
        cnt = 0
        for ox in (0.25, 0.75):
            qdx = abs(x + ox - cx) - half
            if qdx < 0.0:
                qdx = 0.0
            for qdy in (dy - 0.25, dy + 0.25):
                if sq(qdx * qdx + qdy * qdy) <= r:
                    cnt += 1
        cov = cnt * 0.25
        edge = deep_rgb if sd > -1.0 else rim_rgb
        return _lerp(key_rgb, edge, cov if cov < 1.0 else 1.0)

    body = bytearray()
    sq = math.sqrt
    for y in range(h):
        if kind == "plain":
            base_rgb = _hex_rgb(panel_row_color(y, h, top_rgb, bot_rgb))
        else:
            # 材质模式下渐变只做底色，聚光交给材质自己做
            base_rgb = _lerp(top_rgb, bot_rgb, (y + 0.5) / hf)
        dy = y + 0.5 - cy
        ady = abs(dy)
        if ady >= r + 1.2:                       # 这一行整行都在形状外
            body += key_bytes * w
            continue
        # 直段（|x-cx| <= half）在这一行里 sd 恒定 = ady - r
        m_lo = max(0, int(math.ceil(cx - half - 0.5)))
        m_hi = min(w - 1, int(math.floor(cx + half - 0.5)))
        arc = sq((r + 1.2) ** 2 - dy * dy)       # 圆头这一段还要算的横向范围
        o_lo = max(0, int(math.floor(cx - half - arc - 0.5)))
        o_hi = min(w - 1, int(math.ceil(cx + half + arc - 0.5)))
        mid_sd = ady - r

        if o_lo > 0:
            body += key_bytes * o_lo
        if kind == "plain":
            mid_rgb = edge_cov(mid_sd, base_rgb)
            mid_bytes = bytes(mid_rgb)
            for x in range(o_lo, m_lo):          # 左圆头
                body += bytes(arc_rgb(x, dy, base_rgb, y))
            if m_hi >= m_lo:
                body += mid_bytes * (m_hi - m_lo + 1)
            for x in range(m_hi + 1, o_hi + 1):  # 右圆头
                body += bytes(arc_rgb(x, dy, base_rgb, y))
        else:
            for x in range(o_lo, o_hi + 1):      # 材质：整行逐点，直段也要纹理
                if m_lo <= x <= m_hi:
                    body += bytes(edge_cov(mid_sd, interior(x, y, base_rgb)))
                else:
                    body += bytes(arc_rgb(x, dy, base_rgb, y))
        tail = w - (o_hi + 1)
        if tail > 0:
            body += key_bytes * tail

    if len(body) != w * h * 3:
        raise RuntimeError("panel bytes %d != %d" % (len(body), w * h * 3))
    img = _photo_from_ppm(master, w, h, bytes(body))
    return (img, bytes(body)) if want_raw else img


# ---------------------------------------------------------------- PNG：解码 / 写带透明通道的位图
def _png_decode(data: bytes):
    """解 8 位 RGB / RGBA、非隔行的 PNG，返回 (宽, 高, RGB 字节)。图片轮换的素材走这条路径。"""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a png")
    pos, w, h, depth, ctype, inter = 8, 0, 0, 0, 0, 0
    idat = []
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if tag == b"IHDR":
            w, h, depth, ctype, _comp, _filt, inter = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
        pos += 12 + ln
    if depth != 8 or ctype not in (2, 6) or inter != 0:
        raise ValueError("unsupported png %d/%d/%d" % (depth, ctype, inter))

    raw = zlib.decompress(b"".join(idat))
    ch = 4 if ctype == 6 else 3
    stride = w * ch
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        out[y * stride:(y + 1) * stride] = line
        prev = line

    if ch == 4:
        rgb = bytearray(w * h * 3)
        for i in range(w * h):
            j, k = i * 4, i * 3
            rgb[k:k + 3] = out[j:j + 3]
        return w, h, rgb
    return w, h, out


def _png_bytes_rgba(w: int, h: int, rows) -> bytes:
    """把逐行 RGBA 字节编成 PNG（图标要压在照片上，必须带透明通道）"""
    return _png_pack(w, h, 6, b"".join(b"\x00" + bytes(r) for r in rows))


def _rgba_photo(master, w: int, h: int, rows, into=None):
    """into 不为空时原地换内容：画布上已经绑着这张图，重建对象会让它消失"""
    data = base64.b64encode(_png_bytes_rgba(w, h, rows)).decode("ascii")
    if into is not None:
        into.configure(data=data)
        return into
    return tk.PhotoImage(master=master, data=data)


def make_photo_panel_image(master, w: int, h: int, src_w: int, src_h: int,
                           src_rows, scrim_top: float, scrim_bot: float):
    """图片版胶囊底：原图居中裁剪铺满，压一层上亮下暗的遮罩，外形与描边同渐变版一致"""
    key_rgb = _hex_rgb(KEY_COLOR)
    key_bytes = bytes(key_rgb)
    top_rgb = _hex_rgb(BG_TOP)
    bot_rgb = _hex_rgb(BG_BOTTOM)
    rim_rgb = _hex_rgb(BORDER)
    deep_rgb = _hex_rgb(BORDER_DEEP)

    # 居中裁剪窗（cover）：按比例裁掉多出来的一边
    if src_w * h > w * src_h:
        cw, chh = src_h * w / float(h), float(src_h)
        x0, y0 = (src_w - cw) / 2.0, 0.0
    else:
        cw, chh = float(src_w), src_w * h / float(w)
        x0, y0 = 0.0, (src_h - chh) / 2.0

    x0p, y0p, x1p, y1p = 1.5, 1.5, w - 1.5, h - 1.5
    r = (y1p - y0p) / 2.0
    cx, cy = (x0p + x1p) / 2.0, (y0p + y1p) / 2.0
    half = max(0.0, (x1p - x0p) / 2.0 - r)
    sq = math.sqrt

    def shade(sd, base_rgb):
        if sd <= -2.6:
            return base_rgb
        if sd >= 1.2:
            return key_rgb
        cov = 0.5 - sd
        if cov <= 0.0:
            return key_rgb
        if cov > 1.0:
            cov = 1.0
        edge = deep_rgb if sd > -1.0 else rim_rgb
        return _lerp(key_rgb, edge, cov)

    def photo_at(x, y):
        fx = x0 + (x + 0.5) * cw / w
        fy = y0 + (y + 0.5) * chh / h
        ix = int(fx)
        iy = int(fy)
        if ix >= src_w - 1:
            ix = src_w - 2
        if iy >= src_h - 1:
            iy = src_h - 2
        tx, ty = fx - ix, fy - iy
        i0 = (iy * src_w + ix) * 3
        i1 = i0 + src_w * 3
        p00 = src_rows[i0:i0 + 3]
        p10 = src_rows[i0 + 3:i0 + 6]
        p01 = src_rows[i1:i1 + 3]
        p11 = src_rows[i1 + 3:i1 + 6]
        w00 = (1.0 - tx) * (1.0 - ty)
        w10 = tx * (1.0 - ty)
        w01 = (1.0 - tx) * ty
        w11 = tx * ty
        rgb = (int(p00[0] * w00 + p10[0] * w10 + p01[0] * w01 + p11[0] * w11 + 0.5),
               int(p00[1] * w00 + p10[1] * w10 + p01[1] * w01 + p11[1] * w11 + 0.5),
               int(p00[2] * w00 + p10[2] * w10 + p01[2] * w01 + p11[2] * w11 + 0.5))
        return rgb

    body = bytearray()
    for y in range(h):
        t = y / float(max(1, h - 1))
        veilt = scrim_top * (1.0 - t) + scrim_bot * t
        veil = _lerp(top_rgb, bot_rgb, t)
        dy = y + 0.5 - cy
        ady = abs(dy)
        if ady >= r + 1.2:
            body += key_bytes * w
            continue
        arc = sq((r + 1.2) ** 2 - dy * dy)
        o_lo = max(0, int(math.floor(cx - half - arc - 0.5)))
        o_hi = min(w - 1, int(math.ceil(cx + half + arc - 0.5)))
        if o_lo > 0:
            body += key_bytes * o_lo
        for x in range(o_lo, o_hi + 1):
            dxq = abs(x + 0.5 - cx) - half
            if dxq < 0.0:
                dxq = 0.0
            sd = sq(dxq * dxq + dy * dy) - r
            px = photo_at(x, y)
            base = _lerp(px, veil, veilt)
            body += bytes(shade(sd, base))
        tail = w - (o_hi + 1)
        if tail > 0:
            body += key_bytes * tail

    if len(body) != w * h * 3:
        raise RuntimeError("photo panel bytes %d != %d" % (len(body), w * h * 3))
    # 顺带把原始像素交出去：淡入淡出要拿它跟下一张混合
    return _photo_from_ppm(master, w, h, bytes(body)), bytes(body)


# ---------------------------------------------------------------- 木头：内嵌实木横纹贴图
# 1280×92 的一条横纹（竖向木纹素材顺时针转 90°，去掉底部水印后裁一条）。
# 走 base64 内嵌，不额外带资源文件；解不出来时 make_panel_image 会退回程序化木纹。
WOOD_TEX_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAABQAAAABcCAYAAAAxkBjcAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAA"
    "DsMAAA7DAcdvqGQAAP+lSURBVHhedP1lex5J8u0Lu93uNlvMzCwzM6MssliyLMnMzCiLmZklQ7t7Zs8++zyfZebbxPNbWbo9"
    "/T/XOS/iqrrrLsjKjIxYKzIya8XHE3H/aT8bb+9PRtn7M5H24WykfTofbU0X46w5P94aL8Tau9MR9vpEmL06HmZvTnLOmTj7"
    "eDaBbYK9Px1vb0/E2Zvjsfb6WKy9OhprLw5H2/NDUezH2Dv+e8d/b45G28tDEfbiYLiTV4cjORZlb49F83+MfTwVj3DfU7FO"
    "Pp2Os8Yz8faZ5zSdS7Tm80nWkpfEMcpzLNzeHg2z14dD7M2RUH5H2IcT0fb+eLS9ORxhz/YG25PdQfbyQKS9PsRzD0TZi31R"
    "9nxvtD3bE4VE85uyHqDshxO5Jp4yRdgTrnu0O9BtVVaV+8NJ6kbvR/lfH4ly27fHeC/+03GJ9vXf8wNh9phrH/Dspwd4xpFE"
    "e8q9Hx+MdaL9Z0cSnDzcH213doXZjW1BdnWzvzXk+rmtfuv4vT0Rdnd3uN3aEWI3twcjQXZtyybOW49s4NyN7vfN7QGcH8z5"
    "4fZgXyT3jbL7eyO4Ttd4ov1bO0LtJve6vjXI6nMCrDZjk9WkbWRfzw+1KznBVpsV5ORKdojV54Zbw+YIJ//dD7fLmYFWkbLB"
    "ShJXI79Zecpqq0pfY9WZSMZqq06TrLPq1A1WkbjOyhPWum1Vynq7nL7RSU3qeqtKXmOl8ausOHaFlSX+yjVrrDaTczLWWlXq"
    "71aRvMpJVcpv7p5VGWusIn21laX+5kT7l3M2WP3WALtK3VzfybvtDLVrvOfV7SF2ZXOAVWVusEtJv1k+z7gQhUSusIvRK604"
    "4XcrTV5rlxLXIGutNGmd+12S/DuyykpTfrWKjN+sdvNaa9iuZ6xD1tjtvf72+Cj6eyrGXpyMsSfHqO/DYXb/QKg9OBhqjw6F"
    "2/NjUfYa/X2L7r6hb7xELx+jp/f3+9u9fZuQjexvsocH/ezJkQB7dizIXp8Jt0/5MdZWmmTdVenWW5PJNs06ypPcsbbSFCTV"
    "Wi+lWFNhon0uSPgpjfTRd+di7Dl98/nxEHtBP31+PNxe0k/fnYvjnFRrL82yjrJst20uSrPGi8n26UKifTyfYO/oT29O0W+Q"
    "t6dj6P/q2/H24TTvcDLa7TfnJVvLhWTXFz/w3hL1z0+8p/rdR85r4lmtlK2lkHPO08eOBtiD/evt0cGN9vSIP78D7cXxYHt1"
    "MtRtnx0Noh/QTw8Fuu37szHWWkRZL2WyTbdmyt1Rkmn91Vusr2qzdZZlWGtxsjVz/+bCOGu7FG/dlck2UJtuw/UZNnAlFUm2"
    "4YZUG7mawTbd+muTrauSc0ujeG/VcTDbMOupjLW+Gkkc9463XqSvOtH6qxKttzzO2osirCkv2FryQ627JMYGOT52JcUm6lNt"
    "rC7RhmtibLgqykaqo23iSpxN1sfZ+JVoG66OsP7yMOsrC7OBiggb5bzxK/Gck2Cjl+NstDrOJijTVF06ksF+mo1WpdhAKWUo"
    "jrGeomjruxRngxWJnJ/K89JsvC7VRnn2cE2iDVUnUJZ4J0PV8TZymfvWqmxJbr+/Ito6i0OtrSDI2guDraeU8nBM0lMeRfuE"
    "2ue8IOov3Lp4zxHqbfrWFpu9s82mbm620YZMG7qSZv01ydRRgpO+6iQbrKVOOVf/+87ppU66y6jDinjKmuLeZ+5aji3e3OJk"
    "4cZm93vuWq4tXN9iSze3ue1sQ45N12XZZG2Wjddk2Fh1uo1Ucn9Ev2fqc23+Gtdf966facj6WVfj1MlYTYqT0epkd2z2arbN"
    "X+caRPvT9ZluqzJ8u7vDyZdb2/i93Waub6Uu0Sn0pqcswbpK4px0U//6reOD1egRbTJ8OZ22poz12TZUk+b+by2IxC+Gu20H"
    "bdVeQJ+9yDYvylrOheObgu3T2UBrOh9sbfnh6FGktRVGUO8R9Av0D516dyYA2xBI3wy1jxciEPqPE/pUHv3pXJR9PBPFPWKt"
    "+QK6Th9tpG+9P4OfPB3lfG/jeWwAfbIRf/ie/vryeKQ9PhRqDw/gvw6G2BNs0rOjkfQzfB/98xX99S39WddK3pzAVx0OtScH"
    "gpy8OIJf59inczzvYorr8++wcer/Ov7sUIg92ONn93ZttMf76cdH8LGHsDOHw53/by/Koo52ULc76U+51lmS6qS/Osd6KzLo"
    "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"
    "sNGft3Pszzs51AH3u55GvSXS52OdTNcngsVpT2TuWorNXuMdribadAPvVg/OqvNkuiGWc+KROM7h3a7H2fyNBFu46Yl+z1yN"
    "gQdEUW9h1Fm4zdfH8p5xvGc0WCrEhko34Qs22mCZHxgtBH8RiO6uRzc3Wn+pHxIALwvEfwShnyHobyQ2K576ButR33PYgfly"
    "ylsKR4P/DecF2sA5Pxu84G+jBYE2eSnUFqtj7Xt9kn2nPb7SLnPllL84zEbzQ2z0YqiN5oVxHfgOXNKTF4IuhlkXPKCvOBJ+"
    "E0u7c//6FHQwxT13sgYuV8r/RcE2UhJJXcfbODxjGHvUiz3qAiv24H+H8fNjl7BX6HUP9rwXe96XF25D2KhR+t8E5Z5CL2fA"
    "PZJp9qfgbnO1KbbUkGFf4MPz2MAJsO0w5e3PD7KJ4iDK6P/vFR9OJf6n9XwyYN8LBLzFmYuMfzwPwb8QDyGBMJyKstc46Dc4"
    "6vcKApxNBMQl4LTjcNgxOO5YDEcMom2cPT8SCziNxdFH4vwBNAcgJAfDf8oLBf8UQDuV4OTdyXh7fSzGXh0FOC6L7/+PZwCy"
    "ZyE751KQZPtwGvCBsXoF4H1xMNieClzsA0DtD0F41l5A064QRPsYub1R9mhnuN3bGmp3NofYrZwgJNhu54bZ3S3hdn9ruD3c"
    "hXDdvd1BTh7s5fr9YU4eUn79vr9Hx4OWt97/jw+E25ODEW6r83Tt7R3+dmOrn93YHmg3doQiYXZ1a7DVbw500rAl6OfvmsyN"
    "Vpm2zqrS11t1xga7nLXJHb+2LcSubw9159Zm+7nzJNUZ612wrTJtjVWkrrbylN+daL8yba3VuHv4ufsVx6+yguhf7GKUJwUx"
    "K60w9lfLj15peeEr7FzoCjsbvMKKYtZaWdImK0nYaJfiNzgpidf+JiuO28j/660weh33Wsu1qy0vYpWdD/vFLnCP/OgV7jkK"
    "AlZnrrPL2Xr+BqtMWWulcWusmPMLI3+z4pjfrCxhrVWlbHBBRwUHq5I5J8ELAJbE/+IF+1J/R35jf6WVJSowuMLKk/kv9Ver"
    "TF9tFZlrrTJ7nVXnbrDarf7WsDPYru8Js5v7IuzW/ki7jb7d2BNhDdRd7eYAq6TOSihbUeJvVqhnJf1updR3ZaafVecEWFVu"
    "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"
    "HPo2j19fpK4U2NTWZyu+YNfUz2eULVglfY1w+/P4eAXSFqknl1mn+yhgyLkS3U+/FUxcRDeW0M8vyBK6u4gPmVJfoK1HsTnj"
    "+OcZ9GYRPflSjY9DlsBei+jkEljsC/bmqwKBXLeAzs0rqFcWxn6ILVSEcB7b6jDeSQFOyk+7KMNPorItcewrbaRg3wJ1Ow+W"
    "0UCIgnwK0C3SZ5boM9/pS9/Bg9/YfqH/LFTRl+CHs/CLeXibglff6sBoDVucfK/bTPtnu2DWl1r8Ocf+vLqVdttsP66CYeCe"
    "S/SfeSWroPMzFfhmxGEI9QP4nTiouO04/GW8REkR8G54Uv9F8d007OVW7MM26n2rE+1P12zHDm+HA2/BRmSBb+DUnKeg4HR1"
    "LsfTwTv4M3C+uLGwr2cf0G9wj3Rauv33Nc5lR4SLJ3jnQa4ZKKB94AaTcKgpZFL+m/sp8WEcWzDlsJAE/4596YXPiNtMl9HH"
    "8M2zFamI3j2besxFx3Jo4wx3fL5K9YndAjspADhJf1VWoDCVuJLu4/q0/DhYQs+Zp/2F2RSUXUAfprAt0oPBi8GaAhz8n+cH"
    "gu3e7gAnWqtPgR4Fhh7sDXTH7u4K/Cm+D2Vo6q7W7XtyMNKeHoq2R/sj+T/Yrm/Z5KbrXs1dbze2rrc7Oza4rwfqK4KP9gW6"
    "L4I95L5//zLYq2NRTrSvY4/3c2/Oub97089rnx4MttenOOdMlD0+FWlPzsQ4ecSxe8fC7ObBQLu618+u7fO3GwcC7fbhULvP"
    "Pe8fjbI7h8ORCLt7JMrJncNRdvuQttF2/0iMPT0R6wXsTnpfSdPXW7XVVxSfqkyIvu769kyCNRXoa6TZbhpqU2GmNV5Ms8b8"
    "dLffWpxj7SW51nZJW334IcX0BTB9xdV9nKE6my3nQfDdwsyF+jJTkvswhP7vu6xFg/mf35/yY93CzJJ35/SlOW+xZk2L1Vec"
    "9PVXLej8/rw3VVbn6HgL99aXxlp5tu6jZ+urUD36iEJNtru/prZ6X3cLshdHg+z18RB7fzLcfQji/ckIe6Ng4qEge7LPzx7u"
    "3mAPdq23x3s32vOD/vaa898cD7J3J4PsPeS/8VyItQJC3XRWgKabrkrH7Oa9ekvTrb8804ZQ5JGaHCTbhimH1ioaRNGVeq61"
    "otzisjgjLS4r6cRBdQCO2zXNCyMnQNkF4e46H2UdZzh+OtQFIxSgUPBCooCFT3S8Ny/SOiH7HQq6nAOscL0Cdf0AXgHoLpF7"
    "ZXfRMfsB2cqm80a/5IxxyhhM35eYfBklLrtMI215AB86rQdavMDbBAB9qjTZRe5HCuJsUAHG89z/HNfQhjo2gS5M0zZztPUM"
    "beLtpzkjuHQ5C0PsdXI549FCSNtyQMWXDrxQneWunaJNxzFS+q/nTIh1ngT0uTUDAM68qy/goiDFAO86oCw1jvcrNZl6FsAS"
    "gdCIf59GOkSIyzGuAJi5Wkj9cgBQ+zMauceQCxj4gogjiIyPRiHmKiFhNek4AoyTnD6GUURKhEpp/ksYTG1nNbKKwVMatICx"
    "ZBQDpQy5KQy7ROuDCPRpFEVZcgqiDhdSF0W8L/1pqjwL0i1Rdh31xPMnMIRyAiIvPjKjoNso7eAFZKnTqqxlycb4ZWCEIcYF"
    "3LOA9yqE9F5KwcCmubpVHS+ip07oj0tXNuOws3E6qZAKCIzWPKTPdZ+LQQcgNUV6fiqgC1JF++q5Om/gInolHUAUOGyjr30+"
    "7P//In5u23w00Dro3/30YQX/RotTXfCv94Keyf3yE3kvnNylNCcj/D/KeWOlbJ3zS0b+2wdEFkUepe/d6HqHgo70my7sRN9F"
    "tYMyKqlT7JGCiYPYov58BfsU9PP2lX2oQKeu6cD+tJ4Msc9HA+wTZZY0HvG31hMh1sV/vWcho9gU6foQ7z6M/RopQFeWZTif"
    "dvmbSLf7zoW5dS06TmodCz8nHSchEW4dDIiF1uPIA9zSpl7wUPfxgm867hMdG+NdpZMSAVqf/uv/PvpAt4K3lLObcirIqjYa"
    "KUpAv+JdW+mYpJc+24WN0Xna9x3voR/rWJdEa3Mg/dxvmPuO8d4TF3HsBRAzdHZcAXIA/xD2oe88xOd8gJeaD5HoF2m/GIEN"
    "iaBew6yN+7TQ7s0nQ6lfSNSZAOpyEwKJOrPBSd/5TbQ9IBcgP10uYkq/cSOPCjjwPAX5RDiXbZTWVFRQYJC+LlFQQbZMXwX7"
    "cjXT9KW4hToFz70sOmWKipjqf9+C1hId01TnxXr6N6Ivin2/kWN/3gbE3QTMId/4rbUQZxREFMHFDszWAqqqUs1lFbgAhvoJ"
    "NpY2kR3u1aBFHnWsBY8vUJcKBlM3KrvWgNR6j17AjL4AaFVwxJtGosCgJ/pPAVBlhP1xK9uJ9nWdznWBVt5Ltk1fGGw7I7st"
    "2wc5wW4IaGl0dhH7u4B9m4dMLZbH2zfe4QeA7p/XM+1/3cy0f9zIAPh7mQRLVwDgemYNQIr3my3nnfFhsls/ByAQgUZf5s+k"
    "ABcgeRI/okCM2mgSO7iAPfwCKFtkOyfSIKJVl8C7c04pOloQaF0XNjnRvupgknqZBXgrI0iZorqXT9SOGlCZAoTOabphg6Zi"
    "UTYI2WgN9aCgogImFdQNBERZhgr6aZq/sk1GqHcF/vQOytjzZU/7dKgvX1mzgYBGrTsUju8SkFW/ow/wn0jyKOePo3fjnD9E"
    "m2oqzBBtrUGAUfVhxDcooP0xZBK9mC+HRCgQWAn5VmY59nwOvyAy82d9lv0DQvBDGQO0iwKDkiXqdAFgroCMRITLZZUo+Hc9"
    "C8nmfPlV7kt7qc0WIUTzkGqRdol+K+D4VQNQHBehl8yiB/pfmcci/spM7kNXvQCZ/BW64wZ60p1f7M/nHN5TNkh6JaIyBh4a"
    "QMc1WDGYF+LqZLqE9hFQxy50ndxobcfWWvvJDW4B8N68IGx8mAuCaJBNmeAd4KuW49hY8JZnf8BDpwJdprgGMzSo4WEQbI0y"
    "pfCpmvLjglb0D2/En/eFHM5BpBbw5QvVIhbpDmdMQfiFNWQzZVtlM0dEUhx50ECKMBP9xgUtFGxDl9BpbV3GoTKIeNdhSFk/"
    "/ayLemijzSXKuFWgXwF/LVMh6SnEduZ7S090agmOEuxhGe9bGgb+0wew/NyUfv3fy/voGQqCTNbgpyG/CuhPVmAXsFvq45p6"
    "7635GoTvC3fvPIUua1pW16l1+Jb1+IBA3jHCBey0HVOADpm4FO5+T5VGOtGUOZ8OfRGOqYgFF2DXwaHKtJlB12fReW1n6Guz"
    "2BbJFHU+Vsh7KJhFm/aeDTCROpExDVY5Yd8XzFKdTnLNJO+nbPGhCwFu/ai+MxvddvC8v42oj/FclVFBGwUElf3igoFs9VsD"
    "QsoU9xHyWdkE+ndfgb91nl+PzVsHttuInQi2mdpIbEK0zddj52vpn5X01XL65iXatRD/hH3R2l/KupYv8L4+Sj1rmhjnuul3"
    "ZUFIiAu8aZrmrAI91bQPujZMGyorcJB2HFQAtizUBQknatB5njvTwPn6wmcd9qVC2I/6oB4U7BPWU7aNyLywnDeICg6rVeYc"
    "+EYDmNTdOLqgNeOEK/XOCvxNYtO0PIj84DT64QXe8fvUbT96pj4l0b4vsDipvo1NWKrX7JZMngPuq9Ez6Rv4rS8c+4rI9sxy"
    "/gi63E9/kwzDJ8bAEuP47gn82BS4ZgauMQ//WKpIs+81WfaHAh1VGbZYBvYEW4yD/4YdLtKMEuwIZZF/lk9WoM0nblYMNkKz"
    "VbzAvuwu7wKZH8TuCMfJf8qXaubHGHZHgyijnDeuARaunaSPjqOL0h/JWEGI013p7SRtq2ND+nDBWUkwdog2Aq/MYAPmwMrz"
    "5an4RuFZtSs+QoFm2lj+WNtp2n36Mu1ZG40+YXMb8IdXsaMN2Bl8lwLR0hsvME1b1SnjGfuqQRd0VME5Bf40JVVBLi9wFkef"
    "SzRlAv51Pd0FBHWOjus8BcJm8Vl/Fx3TVExNyRwv9vrzeLGmZyqIlmDf4Bvf/va8r/ht+W8FFZUNOFfFuRUh2EYFvrzMwO9a"
    "75f3URDyHzfT7F93Mu1ft7PsnzczXLl8WYpf5P/pa7IR8t/yQxKfX/L5dPmmReEnfOys6gOZoyzSXQ3iqs9K9HtO/1HHzl6j"
    "xxok0swEyawCONjXReysgnoKrE3TNvInkkl0dAbsMo/v1BTWaQVx8UPyrWPgbGHRcemIfHMhNgW7Mk1dzYExFumLX6uj7Ptl"
    "3p33+QbWc751+b3meQ/1rUlso7JwxxRER5/Uv+QXJLIZ4nXz4KalWs/XqjwT4sTF4lbpSKZNwd9myuCvFTlOpkszsZvJNngh"
    "BpwArr+oIJnHxSbE6ek74hEehxaPVSIB74Svku4LT/aBubv5v/NMJD4x3JqOhtqnQ0H2dl+AvT8Yas0nYq3pRJx9Pu6TeCeN"
    "x+Ls49FYe3842t4djrTmU0oqire2s7HWeibamk9HWKuSO3jekN4F+6DBbw2Wa5BVW/2WaOBcA+b6OnQ//UY+UMs3aQ2/7pNB"
    "1oH/7jjuh28IwCcFWKdmL53yc2v3uUQGtu0nNdCvDFE4dZXsEdgCHiquO1GSji9Jsv4LsfAh/ChcXgk/SiaRKDnBN5vMm7EU"
    "6n6Lqzt/Q5m8wT/wDbozBa6RHZRd6DkX/O8VTXmp/+kuTrfGC8lu6mbjhRRruphmzfnpTj7npbpjn84ne3IuxT6c1RTPJPt4"
    "VsdSOCfNGs+n2vvTifaGCn9Nxb89GcdvSax9OONt35+JcV8Be3daX66L4Tpli6VYB8/vvJSBpLOfZu0Q3VZeuikvjvtyHi/f"
    "VpRsvVRId1WOtZVnWntltpPm0gx7n59kz7nnkxPh9uxUpL06x7M41oTStZZne+u7VW9GtnDNZmsqzbYPBan25kKivTxLeWn4"
    "d5IznrznmLavTkTasyOh9vRwiNvqt76K/InrGvOoK0T7ny8mW2sRZS/Jsq6yHOsuy3aZbi2QzE+Qj0aIRwdG1pfx1lqIAuIU"
    "9EW/ZmXWcGz4Sq6NX93mPv8/gCPpLNU945enwkZzjyi33w6578K5SLSv6bFayPUdyvAR5fB9RbCVDtKC42hGGVqLYjg/gfpL"
    "tn6cqhaMbccBNeFoGnFwn3FOWqy5HWcg0Rdam+hwnyC7HyGokg+nQ5EQ09ddm1G2Fq5tAei0Aeo6UaZugEB36XLwDtDcybMV"
    "3FOQT5+MHwZ8atFxrf+jKTT6wlgrpKEJgtx4LgDROjX+1oKTUvCvG3CmL412A4IEHjXN0kfGByirgLgCQOowksnyFDoQhIbj"
    "ClL5OoSm8glkqCMoyKTOoH0Bgk5NfQFkK0go0RTPznNBGJUgjAvX8W4CKt4IJJ0K4DaM0dX9BNQV/PME4k29u+yhs96CnR0n"
    "gqz9OGD9WIATHVMwUIERBQIlY0WU5W/y9+M6T8ZPgYZu6l6GUgZynH6g/2UgFWTUf3qOgoAdJ2RklJFF2RAF/Xp4L0mvMp/4"
    "PQhw0VRHNxWWrTL/xtELrY2gabgK/M2yr2CgMskU/FOWomQScDBBe066YCcGhfrXaMQSgO0LROrvWRRyHJou8/fsCgE01aPn"
    "QDyy4wFAr06VOq0R4Y7TgNgzkAD6yGA+7YmjGCnygmKjxcle0AYd8GVv+ciSyJG2+t1PfxkqgNhwvoJzo8UItmbkYpINnktw"
    "MnQ+wUbyIEAcn8bQzlVqpCoHR7gZZ49c3Wrfr20FKOKwcK4jl2gXBfmWR5skviCa9gcL6GMKDp6l3c5JVxVYinX77SfR9SMK"
    "9m2y5qMQuFMhjtT15+EAcXQDF2OROBcAVPBNQToF3tpO4cgggC0npKth7pgCc/pfgTovO1JZfDyf3zqu/zU9WQGPLgUfTwW7"
    "rL1PPLvxiKYbcx/sb19evAsy9pyPpd4i3XFJ+yn6L3ZaW98xScvxEJxskH0+EmTNxyB6pxSM90QBwv+WTaNgKl+cE01pFoD1"
    "gVg5b4kHbJcDQr4p1wr8Si8Bvi4DVACY3wOQBInL4CqJcxmOkhFszDDk0yc6X+f5pntryrL0pB8bqmCsgnqqd9kRBQH/HgD8"
    "GeSjz+k8ne8L5Oo/tZkCuZIO9fGjOHfqtJv+N8A1w9j6UfrXGO80yrsM5YVBDDW1WZlQXiaiAgXKNnR66wKKCgRGobMxTncG"
    "uVaZVCMiZJDXAWyi1vMYAsxr5F7ZJmMA/RFsovqRMow0BdMFaJaDNpp6+XdRRuxUFQCyHoB9A/3WFFFN34Usabq8rlcGkZti"
    "C7lWIElbBf90/o9bm901Ch5+v64AIH3jJr8B7QL6Io0DPLeX/qs2dJlFiPRPeqjsUYE135R5BaQlGoTwiI4Cl9hXfNLfPwKj"
    "oJfvYy8iqNp6H3qB2EH8tf7eJCRFmceajqrswT7+04dh+gsg1xpswO/p64P9ytLFZ87XZtnilWzAbQb9XUE8fIgyfdGTsQsQ"
    "Jmz+AgD8G/XzpwsmeQty/wEB+HZV0768INIsvmRq2ZcIUI0pWET9jQCWB1UOfJgyOpRZouCF9rW+qOyebKCmjMwBmjUKPI6v"
    "mxChqZQA2CE53tRWbJnW0jq3Adlo7Wc3QO69KXS9eYG8o0cm1Yaa/qXp0sog7VPgroS6455DgHwXYIHot+ZpjbwAl1U4Qv1q"
    "mqVbS1FrJIosUzYFYjvP4bcEVNlKp3RMC1nry3YtR1bjYzbgXwLRT+o4D3KN/DcAKGJCe6L7g/RpX8BvEJ3vl/9hO0wfkQyC"
    "JYbRB5FQyTh2Yojf/WfwYfhm9SEFCKfp41Py3+ixsnD0jBHaSVNoFJCUjFIHkwrSVMZB7uJcoMW3ULa2LjsY26AM5HH2FaT7"
    "AuFfQuaqkk1r6njTZ/BbEK15TfHlHGUv9lAeDVQoy1kkZAI/oOCZBuY0wODzsRpwmESXpFe+KToKrCkwOKVMYY5NK5OP+uhS"
    "IO8YbXpyI7ZWSylAqJbxhOxD1xnaBZuvLHF9AVDZ4dpvPU5b8SzhGy87SiKMgv6id1o6QEEiTZ3SiP+iy2ZSlgD6Dy4cK8IH"
    "0xe01XtIfIONwgcSBStUZ8qs7gGfdaEf3VqjDeKo6eCa3q/AXjd9txd7LOnmnTqFc6mjVmye1q7t0PWcq0zgPmUDYmc0pbiH"
    "PqwAoHRS67ApMN1Xgl1AF7sL8Yu0rcN8tLVviRNN3x/kHgpQ+wYu+rhXdx72EbugAZEF7ICyUpV13Qee1EDKIP1EvxW0HqP/"
    "ab2mEQVG0BXJJHUnUUBbxNtHwF2WJud7pBk7w/UiTQr4Tav/LosCLgPgVy1J0XF8PXoQ4OpOAUCfCN/8FDDPsPoNdTpAGRX4"
    "6z65zrpOrHVbLSyv48NOp0M8UZBjOatL4rK5aGcFAL3AAroF1tKU+GGtq0fd9hfiM0r0pcxwF6xRoGbpGrpZpyw4+kNFKDaG"
    "flsioe+WoT8aOJFoQIDnDRb6Y5P9qe9g/EcY4gX/tM7a9xtal1b2HwxC+2ldP2VjjlVRp5djIMnxtnAt0b7eTrbv97GlDzPs"
    "z/tZ9u2GMneFFekj1R4e10chfLNJFFRX8O9rg5ZRyXSDK9JzEdcl/JeyexU0marSoJbqQBmSwpxcD47V/XS+sKVv0X3fl1A1"
    "+DyKTJTRvpWQYgU6FSCnj2jJAckCdl/Ter9oQJt7TajNIOpe0AyfQz+VXRrHv8lmeUEW3hd+p8Gkxcp0mwEjjoirgBf6wW/D"
    "F3g2PEx8QoNcvkGbYcriDdiBT+Q/ne0FX4B/JVqSRbOM3EAZ9rRH2AF7o0E0NysB/6kAoMqoJUim6B8KArrZB/nYT0T6qaCP"
    "9gfxD/3KtOfeg9jXMfrsTEmSLZRTbiUYIAogyZ9puZ5xfJnPF8snjat9y9FBiabm1mBr1NbKwK7F7i4H/yRacmauVmu0pVKn"
    "+EsNSLignxfQm8IHKftVH7BQoM99/AJfq8CfL8jnCxD6sgV9ouCbF3jz9r3f1D99YF68g3L7RL8VENR0YwW3FOTXunh6rp6h"
    "e2vqsaYOf0V8U/3/p3Adfl99bFL4BFvh05mFK17gWKIg8gy+REv/iGtqq5lRWrbEy/TExyFaUkIDrBpsFQ6bo1yzGkAFV/j0"
    "fUi4iDaWjKBrk9hpH9+ao59M018m4WIT8kNah12D/xq0B4e24i8+H1hvn/evt5ZDm6wN3tEFN+w/FwL/od7RlVn6wAJ29Avl"
    "+EpdLrrgozcoJv2fq1GCAPgYfRK2ECfu1KyNM/CIo+vs05F19vnYBmvVYD33dcvkgOeV6TYK3huCBwych8ecjcemUa7T4Nsz"
    "sfyOYxuHvYykjAH2dudae7Vttb3fvd4+7dtkTQf9remQvzXu32gf9q63D3t4jwN+cFz8AryqVxje4UgvKaHlRKg1HlbQz9+e"
    "7dhgD3LX2O3M3+xm+iq7lfG7k5tpq+0Gcv3/IdfSfmPLeZm/2z2ue7htrT3dtd5e7vezD/CctvNgVwUjq/SBJHjeFaQuwyZq"
    "4VvUky/zXR+l0/IXn+GsjdRH4/FN9ungWnu/a5W92f4L77iSd/vdGg/8bu/2/Gqvtq+wl8jrXb/Ax9Y4rqtBPzdTUG1anoJ4"
    "iR2a/SV+Ji7WeNjfPhxcz7uusVe7uffe39wsrA6wiZKdXCwDmyE+NYC9kQhf9+KPuilfl5u1CD4Gr2nwqz8//N8rOi9l/Geo"
    "IsvaC9OsvSDdOouyrPtSjpOu4mzrKMy0tvx0a72YZi15qYDINPb5zbblQgrHUqw9n2uRVvb1uy0/lftkWk9JlrfW2qVMtzZb"
    "Z0GqW8et3a3llmI9xWk2UJYJAMi03pI0JMX6MUYDGKKB8nR+p1KGBIACCoSCD2BcR2o328iV7TZ8ZYf76mo3ZW8pSrIPkKd3"
    "KIi2zYWJ1lGaZj2VWW59t+G6rW6Nt6G6LdbP756qLOuENLcWJ1lzQbw1QbwbIeqfzsf8lA9no+ztqXB7heIpS85lyqFs789E"
    "2kee4Tvv4zlvvzk/wQUp24tTrINtB2S8BSfwSUGzMyHWASEeoFF9X1zV8Y8i5hD0riIICuRkuEpfPMu0wQrVRZI7rut8ot+9"
    "+noa79ZXSt0UJVDnkdw/1N1LX3FtxTl00BG7ALtabN0txA4I6dKovkZuIR1alFjbAZxgL8f6kZEqiFxNCpIKOUgxfaW1D9Da"
    "eymRrb7WyhZAO4iCjuBoR6u0fpW3ePAwTngQo+pbrFmLyGqdpw6cliLiPYBuDygKBEKk+a8FZ9qEI2o8SWc5sdGJfmttqC45"
    "b871po15YLNLwTzApQIKmqKo6YvTy+vPjZcrAzAOIsQ1Ivx6pnOYoc6xaoRNBFjTTScgCHK+GrXvOqtIupcZJNIvYK0Akpsq"
    "qNF1EQiu1xpz3haHXaTAhAyjslvi6WSxzigpK6wLnelAZxTsaTsRAnBX1lcgxgCjKcN2RMED6uSMgkMK9qDXkP/O09Qb4gsc"
    "aatssJZjtCnXNx4S8Ac8n1EgwgsUKLikc/UcfSa8SdlYkAQRBxEIBcF8ATH99k1HdkEzpBuD3av3UQo17a31AyVaA3AMRzNC"
    "2ytIo9HGCX5LFHCdlLOBxPimyioYqAVUZxVExIEoG0lOQ6NDAl5uCgxgWtkvAha+YN8A9S+n4RNvVAMHc4L3OCaD729d9BG9"
    "q4JiAxfRvXwFa9AJSKKm0qqdfKJrvSm2OIrzEBX63iAOcQgDqusGFew6JwfEvXBKg2cTAXboTR4GPt8LrE5hf2boo8qQUFbm"
    "vKZDQwQFUBVc0lRpt/Yh/01fzsSR4xjoqzLWyrpToEMBt076oTJUpRu+abTeaBV1jvPyHVfm6jh1J9G+7zyd08O5HbxL0wk/"
    "e394nb07tMY+HFmPc/G3Fhl8+oICGyO6FocxCEDowha0YmuaTwW5c7TOUzsk23esEWDw6ZCfNR2DTKI3yuhTYFG/lc3ny+zz"
    "yUfAw4eD9E32lfnnE52vazUF2ssMDHbZawo0dqB/qgO9v95DgNUFfCiH9l0foh59wbp+2Qb6ew/gV4GLgWWiJxniHAX7/h7g"
    "029N7Z5E3xSg1jFfv1dASf3emx4nYA0h4n9NhdY0bk33ViCv87T6Em20HAiUKODnE9/xwXzKuJzNqeO6rh1Q34koINAJqOo8"
    "5u8CgL3Ubx/tNYAeK/NpUISerU+8hXoBUlznCXpKn+/DZgzg4AcvUD7swRikQkGOCQ08UB/D2DBlEGlKpYIa45CGcepGxFIB"
    "c/WbbgCY+oO27v15d199SAY41436AUp92Q4Cqsq+9ZEl3UvrX2pfW2Vd6Jwv9ZC2q1qeAHsrQIuINIlwex9loS7O0wcBht4a"
    "TgKLtMM5ZVLSr7FRCmzLXnnBcdk3dOKsgqCeXfIydxG1PWTo70Gt7gv0bS0wf9bP7XvBTpEib19rA8qe6xqdr3N7tLgypH4C"
    "QK3MZmfjAMxay/SP69vsu9ZVw+ZNYMtF5obVRiJ45yB4eZBmCNNsqabVxEEulFEAOVhe80aBFQWaNPVVH73xTfNzGc3YPk3/"
    "1dppCmTowyT6cI6m1ml9w05IvwaWtG6gCMQCQFsBQH21T1/bG4EQ+TI7/77WzKACGhcF3qjf89hFRIGZPvRC7aYpdO2n/Kzl"
    "+Ab6IPoowqoyyRZDpvpLwl1WlT7006bACPdTQFIfbdKSFm20nQin1vZU+7Wf0nqZPId9+Qv5D882QyZ4RjfnK7D2M8MJcYte"
    "4y98omCYxJf9q8GsXtpdWw1cDWiQApvgstaxGSLLPcfxvUf9rPUI7wGw1ah5PzbMBQ3RZ980YgXqpJ/yMVofUrrgrX8lXw8J"
    "wd97y2Oo7NJpDdxRDkTZRhodn9F0vfocF3DQwJZPNND13wykNNrYmyrbL3uLKOt+GJLjBifYSndVPxLtaykJ38DkrDL6qzJt"
    "Ciw7Ca7Vcgs+XyEfIH+g2QmakSC7r2MS3yCOBlR82dcaCGrR4AN2RlmzA9i2sXKIJRjOt+brhAi7yDXE1lsuQJlh8tcanJS9"
    "UD9HsM0a1JBtc/YtT3YRHQErtAv70O69CtDzHBGHbnS2Ox89Q7qwLx30l3Z0pZ2ya43jHuxjj8qMaB3kLsreITvLe3mzLPBn"
    "tF8nuqrlU1xfuBjgPuAi/VQmqta6nKpVph8+2QXtuR/Xdi8HPZzvoH41wKtBSNmzfsqjQLj0QH1Ka7BpytOUspfQbWcrl8X3"
    "2zdFXWsk6ZjPpnprJnnXa993rtaUHc3H9qLjTqhHL/NGpBxd590GFKA5y/tA5DTwOorOjylTSwFgxLekiKcv2DsFpemzEtmd"
    "PvqT1rXtOa3Mby9o6aZyFtOv2CrArUGgfo7rA1uyCcrKkX2QvfA+mMX7SAd+Cj4ETC590Bqjc7VxtlCnQZ0Y8IuORYKJI3/+"
    "5zKRaAfZHt1fH0gauLjJRov96RPYQ86VzNfEuCmBf1zT2m4KxtFmPMu3TIOm4s41JNnSjVT7djvNftzLtB/3M5woAPjjTrb9"
    "cTObazO5VgPL6ndeEFB9T31O/klrKAt/uTWUaQ8FX3wfjJipgSgrw1Brp7HvpiEq+0hBOzC+pu/62tDXtjom+akf2AnfFDmt"
    "6edbz0/2WLZd2Veasi/RvoLECiCPSh/wyxPYHw1KaEqfdGAKXDKrdwAPK7u5h74kG9YJnh1CdyfwQVNwJb2H+uZMNe+sgQpn"
    "rxTEx64o6K3BFmx4q5ZCQSdk2/vx4bJn3iwXYXgNommQG33kmBeMpO7pM7NgnQX8vKaEKsCjbFUFBRW4nqIuFCyUTKO789ip"
    "L9ior5r1UoG9g1e6mUXcS/1L2bYqp8os0RR0BV419VrBVxeAZX+m2gtEe+d4fks66DLjqXstp6BBLmWu+j6Q4fsggQLb+q3M"
    "ek0fVWb839ctU9vq+B9XM5x8V0ZhXSrbNPvrRo79685W+993t9v/ur2F87C3sofy/WrDCmXay3enuf++XEnlvtiasjj+hxOi"
    "Wxr8WUTfNBC0hM4JH0nnhoRF6Osu+5T3kI4qQ0t1I6wiGyR9dUsgYeunKsATcCP1c295Id0jzg1eDJRgq6h7x3+p+x7ZYnRG"
    "/2lKt9Zcn4ZT+JbiEX5uAVM2gtU/Htjotq3HsZvwQmGpIQ1ac16PC4R50gnWEkf8eMDPXu5Ya09yVtmLzb/bhz2brHG/AoJ+"
    "1sx92sHvXfiRXjDoAL5VA25aq9snGiBz00kpq7BFO5iu8dh6+yAOgrw5uMae7/nVXu5dZW/2w0kOrHdLGH08sMGVtemgn7Ud"
    "AbMdC7XWw6E8O9g+7g+yD/sC2PJOB+G0h0Lc75fb19qj7JX2IPMXe7bld/f71c61lH+1Pdu6yp5sXsnxX+3t7nXWchSfAV5u"
    "BXM3HtXHEnkvuNCno4H2Dm79fPd6u8/73kj/xer17Yn4FVYTuywxK6wKqUQq/iZVy/9Xs3+F82+mr+QevN/uTfCtYGs+Td3m"
    "w+u0fNilJOujb/Riw32Z7k34yo/H4WdHNlI3G5x8OApn4vfrXar/FU7e7PjFGg+ssebD8De2CgK+2fOLvd270mEqt+Y4frUT"
    "f9oJhm8HD7WeDLXPtPlH6vLD4QB7e2CTvdyzDlljL3dRV8jbfWutGT3RrEhxLy3L9J62UJBQ+y3YHgUFW8FRjWCq93r2/tVw"
    "wHVwDtrobMi/V3w6F/0frYnWeCbaPp+Ns6Zz8dZ8PsFtG8/E2sdT0fb+RKS9Ox7h5MPJKGuEREs+ndF1MdZ0Ps6aITBO2G/J"
    "S7A2rc92KdMGyrKtr0QfZUiz7qJU6ypU8E8fbFCAS+ekIMn8l2DdOM0+nL8yxpQtNgjJ09ftunG23RhrLR48WAGAqsq24aoc"
    "GyjPsp7iFGu7GE95KRdAqUmAqUAfa0hCFLxKsv7SJJ6hYFq0tQL42wCmXRhLX3aaAnM9kP9Ozm+nc7UBilohfy3Uy2cAayNg"
    "RtsWgJL+U3Cvg/LqXJ0n0b6OueM8v13TcQG8nyF6zcoKUxYEwM/70lKMO+b7rw1A1qEAQWGc+1/SUxRvPQp8Aqi6uX8Pz+3l"
    "GU4JKaf+78IItIv0A9baAB6dmhIK+B5QiqyIj4AUxkupqf2qO4yy1nXSek0/13rCwLrFxutwfvX6Gpm+Cpbi1nYZdNdjbLjf"
    "MARqHIc8XZdl+oCEFhyfdtFwBQ0TaQ+MXBmOCYDSiRNrBxQpmNeqES22mhKiwJ+2OvYZwiLRIvAaLdaosa5R59LIsqSLjqGO"
    "5tZwEuGmDfoLE22kNBXDmeoCH8M4XH3sQgEtraHVQqfU+QKoAqta/FpER2toDOJkRX46tPYUBKcN0tGpTo4Od5+NZj/C2k/y"
    "PAykAhouK1CBKe7jgK6IDG2vdQaG0NkBdLevEN29mMTz4hCB4HhAMG2jrNUzkdZ0IhQjhQGkE0u033iMd4UI69yOc9HWciqc"
    "zo4+IE0nwvkfQ34kGAPrZ6/3bXL7zScjOC9yeRvurpfo/u8P+WMgML4ncBIKRqIHCv58xgC06AMH1I0AtepJHx5RPTVD8loV"
    "MOO9NAVaJFmij4cMcJ5vup7El7nlrRUkEAKp1H/o3gDim6rsI2XdENT20xudaIHnboi1pirJoUjkQD0y5jlT3z09okmZaGtl"
    "LIogKlCg4Isy/nzPV8BQH3HQlEoFLBRU1LNHiiHgvKdvbYixEk3FglAU0V7U9cA5iBC2bSwf/fkpKTZ6Ef2lj4moarRtlLJ5"
    "GZ+aAqcpUF4QQkRzGEA1Ddicrk1DB+ljPEt1Nih7onegPlVngzgKTcNVANWJMi3pkzMKKtbi8JczLL11+nDqlP1nYEygAQCm"
    "BfjbIP2fT26wT8fX0Z4bXHtKtzV9W1PW3fpT3EPZnJ0QNum+2lb9oAO7oKCgT+RY5CgUoPQFKvXbF7zzSfPxAJwFzn7vajfa"
    "JIfyGWKu4xKvb4i4iqBxXxxXK324GQIk8fVlDQCoz6u/t6ID+mCBMjsGFLCBtGj9MmWWdOTxThf82PrT/wOxaQG8N/Vd8N8g"
    "ys8vSgMu9dv7IjE+oRgdweYowKHrJMoy0b11zjggcuoytou2GhQRXQ40S1zAjN8S38c+fADbty/x9E0k3yPFEgUXhpy+KMDB"
    "+/BbGU/6qIkCfsr803aQe/fx/kr71+f6245r6t8mRB8y0QdNvCBgP3bATXOgH43SJzSyL0CmQKKXQShwxvvgI90UZ/qOFzin"
    "Lekr6jeu79AWXpYdhJv2dTYM0XRB9T1ffxHAF9D1BQEV9FMmUgfl9DKSQgCxCnLxPMR3jo738D7tp3iPk+tcH1fWrvqjAiNj"
    "xeg8/mkQ4NR7HpuTJ0CMndZ0D4EpfisrVsFA9es+CUDW2RPKpiwIfaBHokCfLwjoC/Ao0KGAn35LfAEgX5BQ0qfMB87TmqJa"
    "N8l90bYCMlGfad9vbHaZkC4owvX96FkfNkpTo5QtIdH0vOlSyCXk2WUtQDJ9X8DT1++0UPZ4WRj9l/2ySJetp2lwbsF5TeFl"
    "2885fZekv9rSJsrm03RFSI+mL/uWR5hDPydcIJHr0XWReS+rRZk9iZDkJEey5/HJIsxaUH4S0ir7NAgRVXv8N2taX8LmPtgP"
    "TQV261tByJXtp37kZXDRTprOAznUFGUtedEHIfkZOOd66bbkv8FZz+4qgKHMXGWUSty6ou63F2RXYF6LynvZvdRvobKZsWMa"
    "0MBW/F2kn5qWr6C6suWVJd96FH8l4AqA1kCQb/BKz5Zdn8B+as1XPWeIZ+ojJfrAheyKpBty3gfZHRLxLMe2Qsj0cSx9REs2"
    "upd+Jf+nwJJ8nT565fswl7b6UJbI2Fxd9vL6flnegBj38a3l6qsHXxbzfwUbrsEexBuYAUtVZ9tUTQ71nAX2SHV4QVuJSEU3"
    "2K5T/hrf0wuu6AXbSHoKEsA+cU66wRKSTvBkO0SvVTabPt4lm0SfHESPhyHV+sK72lr6Jz10608q+FelugJ7Yvv0/r3YK32U"
    "rJ/yCstI+oSXwbb6aJnvw2U6V3hBfkUfD/F9QKQXu6T684R7cW0/WH6APj50KdWGS9LwheCiAt5FuBUbqY+OyF91YsvahQeV"
    "MaegljLZFDC6mm6LWkrgWjZ179W5cJ1wTCflUXBUg2Oj+PJxLbOiIAu+dZjyiKRLZNP687G/EPeffhZiP60BPGWGIVNVKU60"
    "7+mqBoPRFfZ1TD5ZW12vY87uCVdwf2/NtAiXEapjsp8+26j1qDQwrIwLDQ4rI8e37rAGV8cQ38ffHK6irw2grxrUUSary2Zl"
    "331MR4Ma6LDWEZQtUGBNGY5d+vL9eX2pPsitcaf1XiVD2B+t1ek+qqagDeX+mXlUoYySSO5FPZdjV5R9dTnG5mo90Zc69RXN"
    "RWU+uS+x/jfLSYGZ4UJ/7Lm/TZV7Xz/1vgCq9c8S3BpgCjC7ZV+U4aUAIsfm6jl2LdWWbqTb11sSfTk3ifZNdBmB+gK6ljvQ"
    "lGVfAFPBSwXDNICsab6yc5IZOIqO6z0UYFq4oqwyBaF4n4pQtuHuPfS1V3004AvXuOmLiAJH+ljTz48TKMDUkOqWCFDZ9R4K"
    "RvmyZXVsnmdoCr3W3HVfa63gnS/HUk/x6JMCrBrIVttEunKr/FOVKp8nCvBpirGwqGxx87H1LpAnG60PBMjef7+e4UTrlyro"
    "qvfyTQt1dQ9m0WCQBnw0dVm64ILb1M20glv4a7Wzw7sKPirQjD3SAIym7uvDC/qowl83cu1PZe0r6w1+tkTdfIWvKdClzOev"
    "VzKRHCda7kZrjI3Da4axD8LkeoY3YKjst9SfWXAq58KVhJ91oqnY8lW+4J/aSlnJrj+CFxzmwKePaJouuqzlCdwUdtUjOqav"
    "8PuCdQr4qbxaU05l1m+v7FoTMNWJ9hXUWwJ//8Be/PPWFvvXnW3ufRUEVrDXfVCB8iuL+8uVDM5Hn7DtWv5ASx8o63kE7qxl"
    "mbRkk5ZUmi5Pt5kqcEF5srN9Ds9qIAyuJJ+hY7J5so3C0o4LKtBXokHoFGdHNQCiwY9O7LR4XfvZSGxdmLUoWAQHbsRPN4LL"
    "G08Fwv2DrAU7rljAgAb/S+QPsPFc8/l4CLxvoz3dvtoebv7VifZf7dlg7w/CIx3f22Sv9m1w8nb/JnvH8bf7/e3V7g32fPta"
    "e7KZ83dstObDEdZ8JNw+Hgi0d7s32dud6+319jX2Zvvv9m7H7/Z+l4KEYPw92v5unxQgOrjWPiLv9v1uL3b9ao+3r7AHW1fY"
    "/S3e9tH2lfZk5yp7vns1/6+2Z9tW2aOclXY/c4U9zPzFnueustfb1tqbnRvsza6NTt7ybAX9fAHAxoMKCvIeuzdSznXLwb81"
    "Tl5QtqdbeG7uL7zHL/z/uwsuioN8PLzeJUN8dEFAf3gRXAVe/Qqe/GTnOrvHe9/O/t2upa2yusRf7EoSkrzSSS37lxNXWE2C"
    "J5f5Xcs5tXG/WEPCSrud/rs9zN1gz7ZTj3sCqWvKeRRufiyMbYjj2a/3r7MXe36zpztX2uNtvyAraZtV9oK6eL1vHe2wEe60"
    "wV5s+9We5a6wV5zznvObj2ywTk0Dpt070QHZhy44kQbY2tG1xmMbuPfv1Omv9oT6fcB7381ZwbsgWdr/hbpHD3audoFAtX/j"
    "MXC4kjDORdonsNPTHavsTtYKu8d1z2i3twfWujpq4rmqL93/2a6VPGMlbfC7vTmw5t8rPpwJ+4+CSB9PoSSnuNGpaCcfFPQ7"
    "Fm5vjoba6yMo5JFQe8P23bFQ/o9EkZXdFmlNZ2OsFVDfDrhvu5iAsse5Y5/P0gHy6BSFKQCzZIBaEpLopJPzOvLi+D/aBb/0"
    "/G6MWDcGTV8TU1rlIIZ0EKPaD+Huxgh2aXoAjq4PgzcoQl+U6mSwIAkjEw+o1IiqouFe5okWS9YUJBfEoPNq1LQV8tyMQW7X"
    "CDbgWR8P0FevxgEcg2WAFkBZVz7gSwEcgTMAWPsFfTCCewPKJPqvG9DTA1DT706NePK7tyjRXS/ppXztEJzWMxEAHoFOASHO"
    "4XyJ9ju5b5sMBNJ5PsaJjIZEwaNeyuETBYokAlUCW+567q/Gd3KO+oE89ih7SACPupTB6oMkKvCjkQY3EnEJUAdQ0NYLiklw"
    "JBhkLZ4r0VpACpT1AaQE9lR3AoLuS7TLINn3RdkRjZRgcCW6RpkOClp0SKkh2G0YuhaUT1vfWnwipQogNB7dRMfy5zxlc4j8"
    "iTAsg+jlTCgRhLbTIdZySsCRNhR5XK4DGdyBIoA9Tkv7MrxNEIlPEGspvM9wuy/mLgdU+tCtLpxSGyC0xUXGNepN25yj7fKS"
    "cNS08blYyhplbWo72sY9l/Yd1BRLgfiSdCf9SE9xmnUVprovEbde0JeIpRO0D6KPlCggqDUFWugrf5fmU/pCMG2an+y2Lacp"
    "+0kM/4kIOmy4k4/0u3eHgjBuCmrST87Guuv0n85TwLGT8ur+n+iTH44EWrOyCKWf6KS+TPyZem46FcQ7q92pOxyWpug0n8YZ"
    "naAvnKKd6C9d1L0CzD04IBGBv0vncgaCRBk9GoXyZSr6shU7TytQ5wVQ5PTd13WpYxFTb5FnyLoLmihLQiNr/5NUjtDmWo/N"
    "l20l0fTdYfRApEvneCPpIgEe+NFoqbJuBI4EvBxAQjwQJqCU6ESj78rKGOQd++kzA7TJMG01kof+0ubDFxQYpN9Q/h4McQ9G"
    "uedCIPqnzIIgG1j+wqRbV0cfZYDMC3iPIoNlCmYB0LFP0nvXX5ZH9hSU84LOvCP9Q2R7BoAyDzjTItsKIrqvu1Uk8B9ApIpy"
    "A3ZmAGpaVFYLzI6Uc79L9A/K0KU1wZCeIk2hoj6LQx2pVyBNATVfdq2yZ31Zt32QNp/0Ygt6sYUK5oqwKjgpsuIRdeqUfZ/o"
    "HPVXjRxpBEkZfDrmO9e1mdpDxBlyM1IBgOF93VQwyiBReXxTvzSlyyPnEBXKO1oV6xZ111dPNR1RU8IUIOktDuZ3GFt+6x2V"
    "YaZsBGySxBf4UxDQFwzU/UQkFdzQdEZtffXy92tkn7T+nnTQF/Tzgh1eYO/vuik91jHfeb5z9b+C1r5sokls4By+Q+t+aUr8"
    "OO0u8DlSGOHInU+G8mmrC+gWfUFTxHrwQ8oQcNlN9L8hfMHQ+Vgnw/S5UcClb70039RJZZa4D6tg30cBr0P8p+CIMhmVlajB"
    "jL9PEe9V/9XIMHqtj84IeHQjXdhiiQLsCnb71kvU1D/9r6mM/bS3App6pvZ9UwN1ja5VILNF00GPrmF/g+s3w9xjEnI+W4Fu"
    "l2bYGL55+CI6nA8JLgJYF3KsIN2TwjQEYqwlDQq1pEGyCxq6dY1EvCHgCo7/nayPQrQnICRankDH9aVwBaw05aFNQfEzCgIq"
    "WEhd0w+987kfGGIIHRqmr2pq0qKbksS98X1aEF1rB2ma3QS6OQ0R0Rf9ZjQ9qCoKAgm5rFWGCcRKi47rC6NlIZQnCOIT5rJp"
    "REAnqyFpkNHJ2iibaYhDsD916HcN5aiJ4jh9232lNMZ8XwL2rZWqjBtNKVIQcFLZGtgKZagoW8W3ro6yF741ZEFec9jPgrCm"
    "QqIgguiiL9NOMox+jtA3xyE4zgZic7S4/Eg5/Q27qAXlZXPcVySpm//WMW2B/qrvy1Z6i2prqYUEU/a1Bk8mIDkzVVoTlrbk"
    "fAUzhAuEMRRc8wXQRiFQQ9hcZST3Yb9FhoRRtJU/6ULXNXDVetoDrhJltynDoeU4pMsNvmntXi+I3UtfUEBN+GMA+6+15vrA"
    "ND3Ymk7sTBvksuUiGAFpo69pDeFu7J1mMIxUomvVGeynYDtjIFxh1kyfa1V29fKAq6b4DKC3vu1wRRrtlGVTV3Jt4nK2u8dA"
    "CbiV+u04J6xCn+DafvpgX6EnLpiGD+vHh2mQVv607xL+pTLLhiozrecSGAEc14q0gw07i1KsA4zQTr1KuhUs41j/pTSHK7Tt"
    "pf84KfZE53RAMD28jJ2XfVdmSSnPVzanbF0VtlEBQGSsGl8JIR8q5xxssDejgn3s9oAyEC/xvssByQHK10e5hAG8YCR+l/Yb"
    "KtWXwRPZanCQfoSoHUao27FyMCCkebTM+5LiCH1+pDSLY9noXbaNV2S7YKALMHI/BfQUBHODVWBQ+QLhTy2wPnMl1S2irmVI"
    "Jp1+pdkI+jdAfQnbC+OPleITqc/pikz6ipZ7UXBoedonfV1BQGVF9WEXx7DHM7VZTqZqMlxAUbMbXKYNot/SU5VJ7zJRlUYZ"
    "sn4Gfb1rvBkR05yrYKJEX7BWoNs3UOeC3vQh9YdRDcRRV6MKMKBznqB/3Es6OCw9Qr960RcFEvo1CENfl42arJS9w+6VKRip"
    "vkTfpF6ECeTD5M/k27qxU/JvA/JtChQh2ld2kfsIDf1OWUhTvL+ykzSlUAEqL1AlnIS9uowNrE90gT8FcRQEnLsc5wJRMzUK"
    "wnmiwJjWWZspD7e5Cm+apltT7UqSucX/XWZVugvC/Kn1YG/k2JcGrR+ND6hNtPk6BfySbfF6Ctskm7saD66Js4V6rXfKPvZw"
    "1j0v1j1PASTZQwWZFCjTVgEl99ETl3WmbEVNQVZQLpJnsH853O3rYwpal01TQL8oY6wuxX645RsyzC3f0KD12bwPTmgtN/3W"
    "u2hwx7eunDc9FftdEY6uhdAvAm2kKsym62NtlrLLrk/ra8PY9tmrSTbbkGzTdUqeUNBdeER9Lhabgc+h3GozDUpK1HajtJU+"
    "9KSvP3+/kWZfriYv13+82/9+XV891zRkBWGVRYcdp219A0KqmzneTdn3wrlaz2tavpH+KDzXD27RTAjp5KzWOMRffLmKr6hT"
    "IFyZwOBKrXdYm45k8Fu2XMvX6KNy9ONSZSbTJ4o9vKwBdE0x/e9UVmFr6ZKnTz498STWBS7H6c8jmr1BXxwEg2odb00LVTBQ"
    "y5VogMvLcKcedT988wT4XRheoiDqvDLjwcDT+Cv956Zr0x/0vgpGzmqqN/uz+C1vNgPvQ9+cov+N4hd8A7bCZ5pWPkvfHuV9"
    "RrHPk2VpNoFNGhYPF8+Gi/Wc4Rp4wAiYZAA70wEe02wZ8ciPcFRtFURpPBboMrJawVjyZ74kDB837ziHf1lO0JB4iRxh9v5Y"
    "kL2F5747HuBE+28kR/l9NNA+cc8meFsznPOzpnly3QfFW/b52bMd6+zRltX2IPd3tmvs6fb19mL3Rnuh9fh3r7enO9c60f5L"
    "zn+9P9Be7Qmwl7v97eUunrkv2JqPRlvrMXgo2+YjlOsw5ToYbJ/2Bdh7Bed4xqttv9vLrb/ai62amvqLvdr5q73a9Rv3+Y17"
    "r7Kn7Cvg93gH+7vX2JuDfvbucKC9P6LEliB7dyDAXu/ZZC93UI5t6+w18oayvt+jDMZA+3gw0BrhsU1H8dPwV580Uz8tSnzh"
    "Pm/3bbB3+5W9ttHNPPLNPvLNQNIMpSbaoe1MEBw22A34iet00t7tF+DV8FCv/qLs08loe304wp7sDrKne4Ltxf4wJ0/3hdjj"
    "PUH2aHegk8fI012cs41ztoXam10R9m5PhH3Yhxygng6FW5Pq7GiYm2b84QDvTTlf715rL3ZQZztX29u96+3ToQDeQzOqwt1a"
    "hG3HwSSHNaBJ/z8BLj0pzA32BluLV7h+IQ4rvwxfbjlFWx1aQ7uqfhVc/ZW6/tUebkO2rkJ+d+38cp8yDalLLcd0Gt59QYOg"
    "SfiURPQn3F7t3+Cuebb7d9rGD91STEDJGeAesP2n43725hDtvX8N9bvanu/57d8rmvNi/tOHs28B6DVDQJTB1wRJ/qzAAgr9"
    "EWVWcPATgK2JTtN8XgE/T9oAJJ04eE3d9absCtjEWwudqIkCtQrgUchOSHZnnjei6UmMG/lsB4i1QE5aqJg2nHcrAEvZYG2a"
    "b+4aOBQDCrHJ0zF/gFuAG0XUqPJAvshrAhWJE9fIBTIEAPOmUIgAKRAIiVGQQUEwKrw7j3tyb2UX+NY8msKRKbDVj+HrAvy0"
    "oUxtlN8nref0G2OhoBtlb6IeVNkuay8PosyzBC57AakDAIpBgMkAjlgLSGqkYADjMywgBeBSsEqi7DFt+3gHjRp4WwUAUWaM"
    "i4JZmkqh0VUnCiByTOsYDQA2lXWjDC9N89P0Pn1B0o3eQtK0AKWyfxqPb7QmfV1TpAii1IN08f4dEFF9wVbThHr43XkBJb0Q"
    "wH8o6UXqXV+45Zz2cxA9d20ESuaBXIEXB2B4X01BbIccKtOnk3srY09BB21bKcfnk8FOGgH0TZoiiOFsk06wlSH9oGmGGEEd"
    "EzFQUE9AcrQsnfZKoU6oQ+kOOteJXvZBGAeK091WX/yVHmnUXAB2mOvUCVrORDiD+hkCoQCYAK2ArgjAYBmAkvbRNGaXRUnH"
    "6c5LpV4yqdPNPHsbz94OkNrCc3J450zO82S4fIuNX94FmNsJoN9mfaWbIRk56Hom/SCNPpFmn8+mIsmQDMpxlj5wJo5Oh+Fl"
    "v/28gt6UOx8gj3RdTHPSwfPbziVxbgLGK45yo1+n4rmODo00uS3E4Tz3PZ9EX4y1d8fojyfRSQUsizLc/fSMJgUXz9Iu1E0P"
    "pLoD4PxZmYVapw3S5Qtet6oPqx2kw5qmQz+U3ito2P23ESxtu9THOa/5BH0ToyPjprXius5Gm9Yl0McptNUirF3cq5/7uCAu"
    "JEhbyQDH1Ce1L3AxDNHXGnEK1Dud5rnquyPYDmVWDtKfh9SnISfex10AVLTbhAgmTn6sDDJ4CfCL8Rwqjl4G0SL7EsCYMppE"
    "VgDp3qi8l8mo6eP6gIOmaHfwHl3Ytm4cRjf1oymdmi7djiF2UxnP+aEb/ugFdqI0HB0Lo66D0Kcg7EQYxxTUU+BNgSbegbIo"
    "21TAXgF3R5AoqwiTsiYkXqo/pEIiwILo94w+ugKpV/bDlxu59vXmZvt2a6vNX80EVHoEYJDnDWpaG2BI4r5GvRxU84JtPANC"
    "0g8RF3EbRtdHlB3LdpC60zGR0350QHWrNQO1bqG+quxNpc8EXGY7mWFf09XcuiIiE5WpHM8ElOcC8CX61L6+tpoLkN1qf9za"
    "bl+ubwXc59gkhGkMUCoyNA5A0+K5kjEAmxaPV/axMo9nAKVz+gpfA3VwRecpGxmgCbnQsTl9VKJOX6UViVfwHluuACvkfuAS"
    "IJP7aPFdLcirL84qk1lBjRFlNAEch9AFZTtr8KinEB3HyboP3qAHylpVZpMv+Kytfv/9mPaVWafMOa2v4U2FVOYc+kY9jzmy"
    "JRArAKppIxo9TnWky5tKKCLmZdc5AZS7TBF0YxRbqhF7rbul6TYKrExC+Mch+VoUeQK7pC+HSSYUGFdAHL/Qj2ix5EFs4oD6"
    "HYCzA/3VtI9mgJXAVPsp7K/WXcnHtxQkO+m/mGRaaqCPaxXA9y0Z0Aw4UeC+j76uTDytb6hgooLwY+jLKP5M9SDQ4ltX0/uY"
    "ynJfAdR4WwGbMJ4BKcaGa53OEWz0YD66h40aErjOV7BPQb90myhWgDDbZstzbL5ysy1Wb3GyVLMZUob+1yH1m+2Pa1vtx43t"
    "bsqu1uzzfQVdH19Y4Lem3WhQQJlqPef0fGVuQMIouzKEvGmYEAZluUNOlEmjQNuCgmoQCX0hb0kZApyjr+bpoxPT2JVZ7Mk8"
    "+vMFffyODopIuvWDIHvKBJyq8KY+ibiJzGkdLPcFXxHaemW6pNuXW5luO3cV8quFze/m2o/7W+zb7VwX3J+A/Diij7hF4Hnu"
    "ODrlW4NO01xnIO/zlFFZDAsiOmy1tpw+GqW1gBS4VbaG9EgfcvDWpPMyGzTNVoFbN51bWVHYiIkyiGs1ZV2e8iqSpy/XT5aK"
    "SGVRV1nUWyrlQI8rsnjPLNoz2XrOYufPob8lmRDGzTbO8UHwSxe4p83hOwUBuV+5Ah5etttQSQbnZLgBrtbTMRAiYah4rkl2"
    "vrDpVAy+Lhq/B3Hid8fZOGvjvFYdQ4dbTmnwVAOksfwvv4Q+LwNd30BsN/hAM1eEv9ovRlk7BLiT9u/SIBeYqUMDhaWUg/L2"
    "0L9a6QON+KlGiJb2FZDr0H3wOZ2ayYH+tuCPdK2WVxmmPoRp9b+OfwRTfIDMaZCtA3zcmcfzNchHX/SEZ0IENRulVXiXvtdL"
    "PXTz7BZ88Ud88yeua8I/NyOfz1EeDepdoBz0Vw0m9pfyzLIcJ31aPudSJse5R1E675jk7q1ya+ZMv3AS5H0IfeinPXvRmx50"
    "VwPnWp9oFJs7jB1WwE/4VJkmCnj2YP97aC8FHDWQOVSW6URBxz4FGznu/ZeG71gWzXbgumG2o/iOySr63+WtyDb2N3MMXeFd"
    "JQoATtGf9d9EZS6+MhN/iK+ppZ9f22kLDdvZz3YBuBF00peBqWDcIDbP4WPZEOpjuIhnF2BLkIky/FPVVpvFZkzQrvog2Dw2"
    "Y+nKFo7xDPxbH5iwn7KPYVtUhsmqXKev45w7WYV/coFJBSkz6XsZ9D1l/KDX3GehfoctXd3Fdic+eTuyzX0Z8uv13fi4Pfbt"
    "xk78NDgQfzlIP/OwuIKjCv5loP/gRN0T/R+nH4zzPC8AnO1kgOe6WVAaHKYd+4Rx8LMT1VnURw5YINsmqzO5jjJpdgDYYIzt"
    "UAV1gj3QF5c1k6dXAgbQcj5OOK4ZOmMV9OsK+W4voCO/rqVK5pUBVacttkOZxMriqsee1GEfLydQL5pOCz4pV7BJWW4KumF7"
    "sJH6OM5X/Ks+iKGP5fwAp/xxNRtbmOkyq35cy7X/6+4u+z8P9thft7a55SJmOFc4bFJBKmVyKePuOmW4mkbbp2EvM8AO2Ej2"
    "taaf1lBb5N6a8quPcnxt0PRgfXxNH9lZzgLU4MVyMEzTUN1HFLC1s5exlQqOgZMkmjqqrDFliin77X/d2ey+Gv6DZ3pZf7HO"
    "hitgKJmrijP3FWd8w1RZJL/1tXcFJ8GSmuJaE4VNjwOPJIDH8Bs3Uu37nSz7cS/X/rgLBrop/KGBXsi87sP9ZqhjfRlUvFID"
    "L0NgkBHqdFwBLcrqfcVeGZMJbiBoWoNSDSlgqUx0DJylIGADbUV5fR/BmqhQEDTB/v5xrjnhn8uahYKfxef15GP/LgjnYPsd"
    "BpVOeDh0pFy8FD0Bj/pEdqFPfUa4UBn7wt/09RHsivr4GJzJw99geXC0t5YYGEw4Sn6F3/Jd4+imD2/rmNZqd4PMCiKWalkg"
    "6SP2FLvsPvRCXxdWki/SdgrM5H3IT0FHfCB+WFhpCL7uWyZIuMsFJLlWGGsa3681uYVPNWilZB99UE2zUnxL0HhZw0oqgOvB"
    "34WBRrEpI9jSvguJ4JYolxnXcjQS/A+XhF+1nox0M6neHNxgbw8p2LLJbV/uW2vPdq9hu94+gJs+nwy1j2CuJpeIEetEyRmf"
    "wGAfj+o/T94fDrI3B/zs1cGN9voI9zqmAGCgveEerw4H2IuDfk5eIm8OBdi7I8FO3h9RtlkI1wbZq72B9mJPgD1XYG9fkL0+"
    "wP8KLIL7Xh8J5NoAe3WIex4OtreHQ/gf2R9sr/dpBlmIvTsQao1HNaBPG+djny5hAy/l4Nvxz2fhqkfD7dOBQGs8qA8SbkI2"
    "WNPRjeBJf2sB2ynGoBiNCyKB81rBFkp2UgZ7v+IYy1nfo5fSqds0G4Ln9iuRBn/nlq3QDCMXowiFS2o2X4h3z5+xC8UrFCPw"
    "5zeYFB1W8pLvo5xuRpoG/eA4SkpSgpLWU5yg37ivw9Mv9BEqLU0mnj+MLR6vxu9U5Dq/KR/ajz/txyf04UO69a0J9KCjKNVJ"
    "N2XuvpgBjuS8i0ge18C3e8AlSgoSjtWHKIWLtSTQIL60H31zMyTQc/UPH0dSUF37E8Ke2O7FK1nYKvwL+NLNoFnOUFe/EfYb"
    "1gCeuE1BOLiIOjlLfcM1OjRDAn/txcnE6fHb6LJmfWoWqQaSvMFK+gDYTQOVGrjUf/LxfUr2kU2Aa3RgDzQ7tFVxoXPB1kQd"
    "N8Jz289KH9f+e8Xns1H/0YMaFUGlozSei/opnyAMHyHIH1B4Ta8VOOrF4WlarTcFVQAMwyPjQ8fvpMMqGKRgXstZiIKbTqAs"
    "qjDX0AoaacRUI7rKVGvjnMZjm+gsKJ2mZOrludaTECcK+Ilce9MHtO7I8rRMxJvOQWOItGFg5JA14qjg2d+liwrVs6Rc3rQ5"
    "OW4apDgchZIxpBNzjoJ9zbyzAiSavqsAZhvEqe28/o9zAZbGk+FIGJXJu+ZHWy8GSNNkNV22n3v3QlC7HenUu4c64qn1T3pk"
    "HDVqi3jTKCKW38ubXqr1UjRlT4E81ZOmP3jTJ7xAov7rpD7az0DeTtJBT2wAXGtdpGDeGWVEiTrPB9nnY+vt05E1GCfv/46z"
    "WhjcC/ZpnS1JL4qoxeG1zpbW31I9KtAn0X47das2VPtpYWeNaCuQNgrI0Eh550VNb46kDhSI0vqEgHjEjXJrGjjgtknTyf8m"
    "zZCIFk0vR/T7MwC/BcPZBfjVSHc/BmQQYCcg2sMxBY0F/iVdGJQ+QGAfxqXrPIBZZCKPDlqY6oKCA1yrLNNWGWJl3NFO2m8T"
    "MAd8d3BuJ525EyKqjD2B6l4MYVfhZsq9FQC+FYC9xZP8LRzbZh2F262reAcGYyeyC73fjeyxnpLd7r/mCzn0kSz6zbKcQU6n"
    "26eTyfb5dJI1n/W2n07E0+ESeNc0np9Dv9niRPttFzLpkKkQi3h7fSjGXh2IwQFAFo4no2OpXJvKfhLGPoE+mAgJSbIPJxJ5"
    "Bvd398tG/zajb7oXRONcCh1dQl3IuJ9JcAHFJhycApIKFLZRf21qn5MR9vmEArWeNNHPRW58ot8axdJ52mp6sqYma9uMo2yj"
    "nh0Roj1F4NQu/QWQkQIM6EUMK05WxyS9EL8+6l5ETu3ZeDzCZS02n9LojTJtRaYggdgfX8Bd/a5Dwci8aNcPJD5bIsch0b7P"
    "tug/iaaKu9TwY368n6bCLq+Fp0xZ9W2I3Mcj/k4aj6ovcR8F3TVNzT3HA1KercFm0B8U9B7A0MtuKYtSAXCJ9geVOQJp0Shg"
    "r6Y4Qq4GIWiDcpDse1OhZJO8kcJu3lO/NU1qBMClgLe2PhkXiIdgKYtC/8m5+qZWKUA+wL296eXYp9MaMMBBqI+g5z0Qy34F"
    "X3BwmpKl3/pP0kMf6L/IvfIAARdxGkW5NlO61RaqdtiXmt0A/V1OFmu2c2yrzUPsFmu22Le6bfajYaf9uLrd/mjYiugz/Vvt"
    "Hzd2ALB32z9u77bv13faYt1WgBn3hXwowKiPo8zoS1aaXlKd7YCg1sByxASiM1MDKXQj0MtkhWMKQC7WbYYEbLUvdVsA7BC3"
    "slQbBaQ6B4xz0/pZ+piD7jeFjPL/CD5pWAMB1JGvvlS/qmfVlUZquzSIgE72Ij3opLJ+ewB93Wy76StdZwVasCvKrMU2dUq/"
    "T6MLXKtMOq3zqY+ZaO0vAV6NtGuKl9YhdYD0p/A+ImOUS1lUIyKJGqig/QVGhyCACqy4D9sU0qZOAN1FkGds2bgLCHoBQK1J"
    "Ocl7TbjgIO8HGOk7h/07hc09wXthW9qOx1qr5ISCKPx3lj6GtPNOHefQFexBN3ahW8c5v/lIlH3cH2of9oXY50MRXE9fQwSG"
    "W+mXCvYMSj8pr9btU9CwXR88WQ4C9uKbFLjvoH46sS992J2hggwnA/nYVuq2G1vTg01w98LujmFvJ0r0RTPIMftjALMp9uer"
    "tkAyd0Iud9m3yzvsKzr3FfL87XKufa/dYn+gU5I/0T3p31d0QtOV5qoAW9TxhLLU0IshQNIIPmmcetY6RouVkKmaXPtak2ML"
    "6NxsKcShBAIFKJqF7MxTx4v0paWyTFuUlKJ79JlZ+swC+vMF3f2O7v0JMf9HPSSyPpf9DPclPq375X2xUiAvw2Yh2cqKEwCc"
    "r0d/r+ZCdJVJlLkc6Oe/umwXJP/j9i77fnMXpC+X/qkBqHjspTIfU9AZdAkRydG6cyI82orwzC0HPud41nQlfWtZt7S8wQRA"
    "UF9Fn6Pe9NU4BfD60fl+/PMoOjuGXRsH381y/hLnzYvcgYkG+H8I2zvJe08DjidLc7gX5MBJrmvPjtPx9hny8PkYbY0u9V5M"
    "d/rUKp+Czuh4y0l07oz8Mv9d8KTjbAb2KR37noYNTsFn4JvOZOITs/BpaZCdRHuxL9Ze7o+FYOHvjuLbkPeH4yA9UZCXCIgY"
    "+BNf2HIyhfulY8PS0elUdBzfhi9sli7TB1r0BT/0sEv6jf43H4+xT/SHT6fkL+PtPf1C8o7yvj4SCfEKt5eHwiBhEfbuBH2B"
    "Pv4eH/cGf/QW3/YRmyoc/Jk+/x4C8xI/8XjfBnu4a4M93hVoT3aH2PN9oZA6rjlMWQ9FetkFe4LtyZ4ge7I3yJ5BvF4eCnfP"
    "0v7DXX52f+dG/oPEHQqF9IWw72+PdvvZ032B9hyi9/pIGIA8Ej8fg6jMsZQ5xt4ejeG/KK4Jc/fTsU+8ZxPt0ZqnzEKty53C"
    "7wTeF/zO+8inejNZsAPoWIuW6TkVg18HHyHKkmg8ga/FRrSDFTq5T29hJj4OolScjW9LdwOTzeCGppP4GupRfb2XYwOcO4xu"
    "DBdlYiM8stSJ7exAOrGnXXnYnJ+CXlwAC0Cqegqy8Je6fy6kjq1wArahGyzXQflEvluwPy3HwRYnsL/onmxW91nucQaMiN6J"
    "nPVjb2RzBiBtI0X4yGKRWcqOborE9V0EE+VlW9/5TGx8GtdSDnBY33n8SD4+pySXPox+56XZIGUbZDvE8VEw1HAh/VLXIgMF"
    "uTZash3yttsWavbQR7ZzDnVDvbej/yqTytHHc3soV6fw2HllPHIt79jNPVsovwZx23l2V0Em+DIDjAauA881o9c9YMCRsh02"
    "yf0nL++GzG6Dj1A/JbwHmLYHu6+lkjxsDX7DzrU6vI3/woZpLXBllwr79qIH/fmqFzAxWEtBUwVRJ8o10JeFyP9yDLuijDFl"
    "MHrr58Jh4B5ae6oTnNSNfdeA7SiYZqoEu4M9WIJML5VvdvuzJdg7Ha/IwnYLC4APrmGbwQUKymiGgAbZBsFGyuScqcX/I5M8"
    "fxybPaUBRuzrGHZ2jPtMUr6pCg3ogEeQafY1+DCBXR6FCwzx/v3gJmWDDoN9vOCmrsH34x9HwFljbFVerb2mLEgNFH3BZv9x"
    "Hf/SIPwBdymJRqK4XkFOTY2O4f7K5tdsEmzlJWWMJdkCdn5JAVOumatMsLmKeJuBI+rr4PoC67crGfijXPvr2ma3nVcGNXU6"
    "JVsNFpRoTex5MM0i7zxPOaedvVYZKCP/aekiiYJ3yh6VTHAfN11cA91u3wuQa+q9jzdqX8f0n3yLMlyn8XEj1KWWCNCMszbw"
    "sy85QkktCu659cvAUG6KKf6g6UyofTwRaO+PBdjHY+Bl4X8wcDM2r0M4FWwiG+IyquC6H4+H2NvDgdjsjfZsz3p7fdDPHWsB"
    "G7WcxVZy3sfjYIpjYGu2+t0Kfheu7wWPirv1Yw96wAPCVu2not1gpUskOAfG4D5ax0xrSWua56fDygLb4Jaeebd/rVvXTFlg"
    "+hielxkOFxAvPw2POKpg1yZ7sXu9vdq7Eb8Btj8UtJyxxTvuD7BPWs/tmPBNpDVj9z8dxNbv9rdX2zcifvYWu/4eu/1i5wZ7"
    "sl3TMNdxz41uCSbd94mm4m5ZZY+2aurnGnfs+a51bsrtp6PgKPyGMuH0bMm7g1q3zcuOe3OAsu3lfgcUUOQ/ySF/jvvbS8rr"
    "hGe93L+Jeg2gnoNoE/Ev+PEyZ9PWN2im7LYWzbQsTPS+e0Ad6HsF+lBqM22mQSUt26YkkY8nIrkX/I1rOvAPfdiH4UuZ9JEs"
    "+g0c+EIStp1rj2hQV/WqIGqQm7HXftbjP4rJeEtqhbj4gDL//z4LUNnW2ncJDcI70mF0dJC+1VUAZiwMMs2U0lqv2rrZPW62"
    "j5ZH0QwfzQAKhssGcDzYnTNeE2dTVxJtpl5Ztsk2WUs/qUHvq2NsWksX1OlDRHH25aqWFEi2OWULc46WZdISEktKSMAejWIH"
    "RumDI9icYXC5+xApZRwCkw0uy/Bl7Ehtpk3Ql8Y5f4iyu+8VqL+xdUkmJctZqNWaWREDXlMQL4J31+yOOJu/nmxfbqfb17uZ"
    "9uUu9uMO+7fBkPzWgMHiNTAb7zRSHoFEmmaQ6WMwY1Vx1ItmK/CcMmwxz1EsSmUYU/3CJ0a05B117H1zIdGGK8G7lZxTAQep"
    "TqTc1D32ahK7pAEjDfqNVNEuy/uaIdCNfdOHSnqKI/jNe5VT7mp4zaXQf6/4eDLsP21nARZaSwzSry++uvXuAI2tSMsFOo0y"
    "9S5AhjCwWjdPWVTdOI72PEWEUZILOI+LypKJ5AWiTWuTKGLrFv5VIE9ZBIhvKpmycpSdpy+XaKHC5hN+dOYgyFco5ALCzX9u"
    "4XjEt6aWtl0Qc7eQMM/S2lKehGHwOF/BMgxcF0RAWYcamZZRlCgzTNlomo+vLBlVsDJD2s4HWlseRgcFf7+ckit5f5ROuGzI"
    "ZOBcMAkSra0yrZoAicqk0pQMBUIV+HMjdFS2AoCq7C5NSUCUpupb+06ZjVoPS5FerZXVdNpb/64jT4E2ZdQp+Mb5OGEF3jox"
    "1lr3RZlaLacxNNTTx2PrABDreJ8NgLlNdMwA6zhP/Z5TR+WeJzUF1s8FMHzB059BSMQ3RVGLozvHoxRwiMNEBYYB56r19QaX"
    "HYams/hG3PtwtAM4bI0Oty9P9W65oBFvAAoEtgtAqA+/uKw4QFETwKoJgCT5DABqXpYWQJcnKS6rrQUAqSm03dyjB2LYVSBn"
    "5mUKtGG0tO3Q6AxGsEXGD4OlKbHt/CeQ2aNrL1ImzvMMpUQgNxqHFGlvAf1vDmsLoD8GeFaGnUjMhQxAc7Z9gpS8O5lmr44m"
    "2YvDEJMjifbqWLK9OZFqbzn+7mS6vTme4kTnvT+VgaS7/beQmff8/06k5lgKpCAeJxntAnlvD8fbuyMJ9uZgLIYdMM99P3Nt"
    "27kcdGEzZeQ+PPMN1zzbE2WPdoTZw+2h9mQXhGJvjL3aH+e2T3dHQBREJCAwRxMgAAoISpIx8gB/yJGk8XSKCxS+OwqpOoIc"
    "jsHZ6DPn0fb+iKYJ49BPJOBQkqmneJdm/haHI0f0Gken7dtDOCAngZRLxyU6x5N3BzUlWQG0MBfE+wyRkHNpgrQ0Q1paT2oU"
    "jTaFoH3meZ947kekUfWOvFdb4HxfaYTqQDBl00gWDuyE1hfFKWvdQxzga/rfG8mRQOpOo3BKOcdpsq9RuOd71jqnqn1tJTpH"
    "opG6B1tX2r3Ny2sm7FrtnK9G7hpPUHal5C+fq3vqt4KdAk6yGQJPvjWXdPwTQEeByjaNaCmwfEbZKZ5o5E+B6u48+oimf19I"
    "XpYkADX6Kwcu4oUuNh2nrhDttyqAs0yatN8IKNF6E5JPGpWkTtuVHcP/bRAhEdxOyJfIt/Ybj0baO4307aWd9tEmENpP1K0I"
    "eavOh9jpOv3+eBjAozR2iOPnIwCEAwBFdLELne0/l2XDF3NstGCzjUB4hvOzIUQZNkCf7ad/DtK3RumTyv5R1oWCC2OXcMZs"
    "p8ohAhCL+dotNn95Ow4SwnQpA8CuZRlSANUC+AIbnowoUJ/vZaT5sjr6FdBSIN8FJ73jOs9lfvCf1ozz5L/X6B59F6gPgE6b"
    "psaLPCrT9gy/lW0rm6F6E3DieBP1/Yn6+nQU0guZ/kz/aDoW7+TzUeqDvuIJ/YPfTcfjXYCh9ZTahvY77bV7hzLoIGCaJq/B"
    "Jo26e1ndXnaMMrUV5FWAV9MctZRD2xllMylQix2nfAqUq119orb3JM71nxb6kZYgcAs9Y3OVTTdRmmVTZZDWUuoXci7i2w2J"
    "bDsFQae/fz6WSJnZxxY0n0qhTwIMeZe3h6IAmoBA3tedg61pPJwAqI6zd/ti7PWeCCTcydt9+P/94egKvv64p5+tgMim4xxz"
    "0zwEdPFVp/AnF/DrLrAMqT0P2b64hXbcjI/OwXdn0C4K2CgISZ+gLXrP4ztoX5FS1/5qb44NYLsV9NR7TZdttWlI+QQAdQJb"
    "PlnAe6NH48gk+jAFGVTGzzg6OIz/GYZUjChLyO0rkAph4twpzp2lvhYg0V8qIX9VWyGvOTZfhq5ClKc4b4JyjKPXkjH80Ah1"
    "OXQmBUmyYfrYKHqvckxTtjn0dhFCuoR/XFDWLGRqGLvQgz500ZY99Hnprd7L6SZl6QOYa9DRZfajE24KZIH0RNkaykLaAmHL"
    "cWC8Jw+yXggYL8lGAKsKGF9SBjQAmuuUrTuGPxZhnsRPj9PnlMUwxHOGeJdh1cGldM7JhNBmsaU/q59dRCfpI6PYpbHz+Hpk"
    "DJ89QTlHKW+/yk779qKDA3m8e34mz8uiLNm0ZTb2Kx19SsSuRNmrfWGQlHDsf5TTK+nSx8PokAarsCUfDkkH8UMn8EPI5+Pp"
    "+N1Urom3xzui7dHOGHu8KxYfl2hPkPs7Yu32lki7kRNmN3PD7c6WCLu3VRJm97aE2t3cELuTE4z9DrXHOyN5Ps86mIgkQPBi"
    "7OVu/ODeaHuDvMXXvse3Nh5RYDvBPslH7gq3x9u4fkuw3d0axPO4D/7z6d4Inh9uD3YEcdyP526ye9s24VsD7PGeAHu0x8+e"
    "7Auw5/i5Z/i+R3s22h3I4M3NK+16zq92PWu1Xc1YZ1fTN9j1zE12M9vPbub42Y3sTRxfb3Wpa+xKyu/Ib9aQvobz1zq5lrna"
    "6tNXWV36Srua+Ztdz17Nu/O/1inK0u/fOb7K/fff/9fardz1yAZkI8/ZyL3Wu+3drQF2f3uQPdwZYo92hTrRvo7d3erPfgBk"
    "MhS8AfnD5mv7HHL7eAfvuR1xW397wvbZ7mB8aQh1rOVGlMES5+zF24OR7r9HnPdgC3WBPEGebQmwF9uoo+2B9ox7PdnGf1s3"
    "Ut8bIcabfmapvOB5euazvdyfe7/YH2Ev0Z9XB8E1h7BNtJdwydv9YbRjCG0aZC93Bdkrnvma32/ROc8mRbit77fk9d5QrgE3"
    "HIjAnoPtTwhzgGlOJGOvsH/oXuNRsBE68wEM9W4PvnIPvAYdbjqITebZXcexX9jJNvRZx5oO4aPBa03gv48H4nlOLH4VzMa+"
    "7GUj+t7E/58p+/sDYKp91O0hz64qQN3Esz+x/wl81qjB2xNgsaOJDgNKtP8BGy3s9kb48gD/HUzhPLDyuVyHB9uwpc2aRXIa"
    "O43v+SQcC4ZoxR41YUu1JNObI7STCD2+rQP70V1EX6XPKsD46RjE/xC+jnr9dFjBc/n8SPyMNzjbdSEOnwT+OAmPOAZP0Mwc"
    "5PPxQDcY+v6gn5MP4L/PmqrHc9qPwmV4p17quBd70I1v7OY5vfiqfmy7lngYkm++GG9aDkYfv/sMZtOH6zRbxA1wuACQBqIS"
    "nc/rPAOe5/3aNGCFKGiv4L0CqxLtd56mbeQP0d8WcKMGuHRNjwsCg00Q7evaduqpUwNfLoMYToe/1Rf1PdupLDZsNHxTC+xr"
    "mQgtGdEDj1SmmnhoP7zRmzHGVr4d2z2C7Z0uTbbZsmQ3cKQvmw6cg5fCwfrPhtkI52uAbhafMAMWmsZuz2CnFRidviQ/wTG2"
    "s/iraeyzfNkwdTBAXShDtQ9RvfRyzGUy41PawQviqc2n4bb4WI/LisN6+33wzEHexTe7Y0RT8Cs1WJxjQ/gELwsN3i6swb4G"
    "2tux+0pekTSf0RRJ+gEYWNNPXxzUgMRabN8aT/attSf7wdbowAts4OPdG7Epa7GRa9iusdubsU8Zv2DnVmDTfsF+/o6tWY/9"
    "2WAPtq9z5z7Ysc5d93Svnz2HN0heYFNf7gl0/fvFdmzslg32OJfn5q62J1tX29Otv9vjzb/ag+xf7F4Wkr2C7Qq7m7nC7mR4"
    "che5z7GHOSvs0eZV2KPf7NG2353c57fWR7vN/7eQ25TtbtZKu4/NfpC7yh5S7sfII+3rWPavbvswe6Vbr+4+73Q/nefqGTzz"
    "gZ4Bb3i2c7W92L3Wnu9aY093UMZtq5xoX/Jwy0qeD7/Ywf05rjXb7udqTbhV+Kl1ri+pX2lNuDfU6/tDmxyG+nw8CBuhIB+4"
    "/UjAfwV+8kmzM07T7+irCsIqKcYNBEiKvO8ndHC8EyzTDg5vAm82gjU/oz+t4I6OoiRr41jzBTAu+tTKtksJNsLMwl7CKNxn"
    "kPsM0Hc1SNuOXWk5phleQaYPfrRpreozAfQX9RX68Wl/sOAm9gO4B7pfEgMW8ZYs0Owr9yXrS5HgGyUUhXH/EPp7kHUXBFh/"
    "SbCNVkfY5BX6S12MjV+OtpGqCBuuDLexmiib0PIpV2LdVr/1nyeRNq7ZFrX0w7pEFwycqI2z8eoonh1qM5UhNl8dZgs1kWz1"
    "sTruX6HAPs8oi7OxcmxTGbZHSxApDlUUha2Msq6iSOssjrQuytzNe3RT/h4tsaCAWqViOBwvDDGtI955MQgsF8I7hYKxwrl/"
    "tM1Vxdp0ZRQ4LNxGy0J4Bu9XGUbZImy6PtqmG2Js6irvVK93i6D8kZQ9mneJtCHO778UaAMlIf8jCDjs1nDVzKYobIMC/dGm"
    "ZTY0cDxTq0FkLYuhACJcjPOHKqjnZRnmvUdreN+aROpMWeK8j+7FVr81G2pQCW4K+vEcnT9OPU7WJdjS9XgbqYn694r3R4L/"
    "oy9BvoYQK01V89Qbz4ZYWwEVVaQAF0okA5pPBRZE8VsBPiovX8ExjL37mIM/RicYg0bBSlAITUVQqjr3+Hsmny8Qpa3O14L2"
    "zVwracMw+86RKHD1/wxeuYw5Bf0uQtjzcFLng3GaEqU3KmsPZV4elfBlgmluvbL2FNDTXPsOjKoyF5t5x/fHNgBG6JxHcYDH"
    "gu0t8g7C/+EEhBpj2gTJbAVItwOoOyAOmnb5GSLXqDXbeEYLnU/ToDsKcLLFyKVY65Siqe5wLG6KygUtKKqsKpzj8pRYBSJ8"
    "mVctyqxUthNG2pdO7H1QAgfJ833rwzUeB/Q4Y7EJkqeps17mkkTTNCWaQuxNp01wgTzJMM7JI6meKDtG67bIccxc9qZqTNds"
    "c8RkHOI0VgoZgUhoCo8y7Lp57w6NFODwWwEiCh41nY6zTxKI4kfJaX0wBpKJA286B/gBLLwGTEpeHomx54DL54DKFwci7eVB"
    "gCBE041qHwh38/QFFF8fAAwe1Dx2AONeAOZuf3u6y8+e7QJ4Ik+24Ti2rrdnOzTa44+RDXJpzhLtC3w+3QUo3eEPwPXDMWyw"
    "mwDwhvTfrC7lV6tPBcRn4MgA1fcBrw93BtmdrYGQEH8c2kbOW4+DA9xnCXB74F7H69PWAerXWG0yQJ59HbuR449DDLC7EI0H"
    "EAxtdb7uUZe8xq6lrrc7Wf52LyfQbW9lbHJyNzsQxxGCk4Ds8N/NdIA95zYkQR7if7PaOIhCAoQgGeKQvM7qk1ZbTcIqq0n8"
    "DRIBIdgCyN8eand43vXcAAgERMRXFoiBCMI1SMq1dIhKGvfIWGs3stZ57wxYf7ZL6eHhgHTA/ba1znney/0VB7rS7uAQ7+IY"
    "PVnF719xqiuX5VfKqwVpcfBqh2UR+H+IQ/dkI84ZB085nm4LdKThPuW5k7kOWcs91thNyNCNjN8geIAK7nUPuYPc3rzGbm3+"
    "HbLzG7IK0rWK35wn5w44uL91FfIbpI5y5VIeHL62+k/bW4AGyQ0ceAMA5UriCqtF6lNW8EwcM9c+2bUOUqIRzA1uPYVn+q21"
    "MzimBWQVAH13CCeMM/TWagToH4KY7NViu37/36IA6X5sx4HQnyKdfI7Oqo4eblmPrHOi30/R32c70WvkyfaN1Osau5GGfib+"
    "4uRaCmBGn6XPAVRBAiWq2yfo9DPInbb3c9ehO79xLqQyWdes5B6ruG41QERts8nJg83ruQ8gDlEb3UEXrqfQFhmAuxxIL/r0"
    "GJL8eGsw/SuIsgVSbvoS4iN2eg8BuFcAOU+8gPHbg4GmKQ6a6vDhSLgL7Ir4PYNQq/+KCCrQ6xP9Vh/Vfz7Rb/Vzn+iY6k7P"
    "89WRe76O7we4Kni8L8Se7PSn3deh26vtlsgydSW5zbuL2Ivg++T2Zvpr9nrXD24id3L90KMgJ7fpOzfpQzfo07cg9HfpRw+o"
    "h0fbIdc76CPU9yPZnj2Uj/d+gY5o6oaC0++OB7vtK42Mc/yZFiHeQ38AFN+jb93dKtCMXgN0725dx70gy8iD7bQLcp+6vUcd"
    "S+5KaJ/76Mrj7YDw3Vrc2c/pnwLtzdjYZghQIwTsHWT1JQT0ya4wyqggCTZ0V4Q93RMF+I7g2YF2LXuj1dHvGvTO6oPYuDu0"
    "9+1s1VuAe3dt9d4NqdiJ9LX0NZUJ3aJcKp/KdTtXgYxVTm7TPx8D9l/S7q8Ph9GmkV5AZk8s9hj7Tjme7QhB0IGdaj/amu1z"
    "7PFT9Py52lLCvZ/zjBfb0SP07O0eSC0E/d1u2pdrXnO+tq+w5S+WdU86oX7lGzyQaP/dYa2Vim88ho+XHI2yJvxK8xF8M1tN"
    "72mj/lqPhbmFp/UVuvd7A3gebcj9X+EHXmyl7Xh3yXN05yV18HoH/1OG9+jdpwPBkH9lSyqbgP6+i3eh/I/Qq4e5WqibYyoj"
    "575URtd2+jiESG34Ep14DiF6BIl6uBWCRd9/uUc+i/fYKwm3t9Tju0MR2B+9U6C94TnKBHilgRm2mhLkZVdgWw4F00fUh6in"
    "AyHu/SVvldFGfciHvsaHvkUU+G+iX34+GGwfsFFv9/pT17zXvkCeSX3Sn1SvL/C9CgY9pu8/3YNv2hVMH5LvQ3/Qi6v4EAW0"
    "rqSudn5QAbCGNPxcigT9Sdtk1zPxPfg2ybXMQHxVgNXyX00ykrLJLqf62eW0AKtJDbSqZD8ri19vxXFrrZRtefwGK4tdZxXx"
    "SMI6fq+xsrjfrZJtTRLPSPOzq9z/aoafXcEn1iZRnlT5uA3oL35VOk0/vsv2hsqF/6yIWGlFwb/YpfBfrDJW/p/zsXkq+5WU"
    "1Vad8KtVxK5wUqNFwLGhV1JXukBdQwY+OG0lz+b/uBVWrvPYViIVsbrfqv8hFTG/WlnUL1YaucIuRaywErbl+sog11XG/WJV"
    "8dwrUaL9X9zxqnj8U/Kv1B1lS11lVQkrrDT6f16vc73rfnX38K7Tb+GBVbwDz49bybn/f7b+u7uqJFn3hfFWWIEE8t57B8J7"
    "BJKQN8giEAgQQt577y2eolxX995nn3vOHe+36f428f6enFrVtfe4f8SYa00/MyMjnoiMjNjrSO+m401c85x7tqFv36Qe57tp"
    "x8h9vJ/ag+fo/iH6Du4f6VET79YSiz6hv0UtMQetnuO1wZzL+fVsG3g/UR2/a9hXpXeFatlXT9s0qfIi+raBe9Vxz6d/Jb6h"
    "LvogRL9CDcI1/Nd7NfLODbRTE33yAh5rSzqOTPZz7/FcDlXOa4k9QN/vd9/WQLvU63x+t8KXb8FdHRmSaWCgdPBW2ln2wY/J"
    "p6xNzlr03cuYQ/aKb2rjfqIO7t8DPulENr7lOW/ASm+Er+CRV1zzHH5pjuIdwWT1IbRpmPSsKkyiP8FXIr2jdMl7MGQn+kLO"
    "ZmHHFjBiM89sRq4+l3xNOWnP2d/MNU3saxbvJqF3GCtv084h98GPYMJ23v1turCcp7feI1dcnqrLYD7kTSuYQDzagp6XY7ib"
    "cdqP/OhDD3TxDm8T0XHcX/SKb3wFD7xJPARWOIouP44MOmadGUd2cR34CbznYT6PtN87BiWBvbi2I+6IdfK+3WDUbsZWN23V"
    "gzzoSzlmfWCLvnRV8eQZSeA0OYUSwC5xe+1dwj7rAtcIs/fnIBPBIkqu3wEe70AnvQMPivT7Pbq5M9XvT9J/7X8TDx6E9LsH"
    "uTyAfBpGR4gGwe594FndU9SbCd5Bd75HX71PRU+he4fAeePIzwlNaKtgQr4iueTE2Ye+OgxmO8Ex7D5XUEH2BDoJmT2I/h5H"
    "98qB6dLcQEq1MX0dXZRzmG8+YIPIcxUv0NLJ+VsB6Bfs2XvYukp1oNxm7Ju76ZH0zjQyeEqE3py89W8a59gIOklVR3vQGZ0Z"
    "fK8cVXKKZR9x1J933OEtReppZc4iNq4mpuVAmlEUHnaqotB0zl+xrJvY13dpCSrkLTEFt0Ajt/iWGyet7wq4NI/+y8EOyAVj"
    "63fuYXjvsHPwid5l6j/4gN8vk5At8WDshD3wOn0tjM5+bUVyFsohKAegSL/f0xeqrCoc/B6eeJfMNUnYGNyrA/6Tw++d8Hsi"
    "+J17vwXDi17z/zXP0W8dV2EDkYocvGG/nH0d6SpKsQ+8RptlYaOk73X73+gazlUxBfX1YC7tmYEdwDE5GvuwJ0byjjpSwQlV"
    "nB2ABmmHQdph+NIBG80/5CqmTl4/6kgVVMeuwTeQiikMXzmIfj+AzufanL3Wn72Xa/e5a+ZU5E1RdFraqhWON4/Z3N0Ttvjg"
    "jCmlzHKBF1WnVF3znDd3f5ce+NO/CmjChq/w0gt8qIm17eoY26yMtvWyKFsrjbQ17HuXag1bX0VP54tCbPlJmPlqFriVVAXw"
    "42M5uDVJqYnYMPMKXQbZ2v2LHt276Kr1rsBLK3dPw78qJHYavvc3FW9RkUVfPndXFK7cy7n+ZwRtVZB9ktOv9JxtFp+xjaJT"
    "bE/Z1pMz7PN3UXI/GkPtl6ZwRz8aQu3b02D7WhtkP9Vrf4RbDv+7igI1R9n3ulD7WBloKnokR+Jnrte+Hw26VoV2Quxrub99"
    "LTll38vO2PcKf/tRFQBdtJ8qeTfe72PJBdt6fN62CpUCJdg599eLtapLqywDaaML5suR7qVO4pnVyjEcbtvltAnfvqyVlY/O"
    "2k6xiu+dt49sP5cG2PdKnsM3qxr4R77vQ8kZyN9UtOcT7/2xOtA+VAfYThXvX3HGPkKfKjlecda2S0//pW3OuXaTY/Ej91Kx"
    "Hy93vleUUEvetSJEaW5+qvWih7VEXmlsPlae+5M+VQW6fZ94r50y+KbwjHPWrtJfWhGqolKOyvgG5a5/GkR/hNkvzeH2ny/C"
    "aNsL/9wzfvP0v7TWe+w2QuLOCRu/h2ArOGMLvNBauefw09JeRfuJ9Nsle6eh5x6eBphqXfxxm7130paVW64EpilVPixvaen/"
    "dOLptxyCilJTnjqRHIHa53P+ieQM9EWw+a6T828ZWoQZZ/nIaQbRFINs6sF5t0R5HsZfgNHltFsojNx11imfYahbGiGafRRs"
    "0wjSiXty+AGG75xx/5X/UMVLPAp31y/K8VWsaDEvB9v84yjuFQF5S1iVJ1Geds8RGGrLpaJgWy5hADI4dU8XKfdY9w53pHcS"
    "ectiI/9yzwj2iaJsriDa0exDLfeMsMm7YQj8UIj3R8koElG53uTdV16dtSextHm87VQm25enGfZTY4798uyS/WjKtW/1WW7f"
    "x2otv0iyrfJER/r9gfO3y5JtsyTRLe/Z0MwatA5p6YaWkC0U8H56h9uKJguyCQyrcUhRdUPXlVjzHCDFAypKstmHcdOBgn6D"
    "YfUakPUKI0mGaEv8EcDuYUcyKGRYPEfBN0cDamIAWHH77SX0gt8tcuCoSg9AWdQMwHwGPed3K0DzFSCjDZD+KnavveD/s7+c"
    "28R5Kvv9FJBaEbDHSs5B/nuslG1FIAAYACswL6oAEJee32NlnCdwLDDb4KoDseVeAsu6vvist9V55ZCuc/cBlAs8C9ALDJfr"
    "GVANxxsccNzPFiDN/0r2i6q5Xv9FNbyPqErP5z10rX7Xcq+nUDXHyrVfz+Pdngr0A/5rAOflejfOLdW1DohjhPBOOrfcdx3H"
    "qviv8ufNgPBX8YcBeCjzlMMoXNoPhdsKaH8RQ9vyzdrq/8tdatV++kJt/Arw+VbOOzldMJLkdGoB3KtvZBg08uwW3utllID2"
    "EfqGfuZdm2kjH6lvRM+j9/IcwASGl6oyqc1Fjep3nilDQvScfhboeJ28D8XOFpDZBjDQ7/ZUQGfaQUf6/5JvkcPvBTzRKv7g"
    "+96mAGzSDwESFBUIEMk4DMACqECd/O5RtaycY45kpIv0W0b7EAazgFlfLmA766g7X2XmfdeL2rn/22QB7QOAFYhtG9uXPN9X"
    "il4k/tR/7Re18o76r/0qQ1+vvqU/RXXiQfpLbar9Iv1XO2tcuMpW3NN3nXjFxzuO7zhX99V5enYT5+ncZxhbDfSPjDdn2MEv"
    "+l25yyvaiv+bo/djcGGoYWSpVL7Gga9qln6L10WuihZ9JcP2KefW6t6cL5LBLKO2kX4WySgUyaj2ka79N/GutIln4PB8SEa5"
    "niNj2PE+W92zjvvUcv8KvqGU7y35H1TKN5VzvqiMc0r4X6xjtJOuqcForos6xFg6ZJWM0TIdY5yUcbxKxjxjtkpjSUa1jE19"
    "A+/WhHHTDPBshv+aEvkPNcZD9GdjHN8ENcB/T/m2at6vkvct1ztyX21r+BZRFX3hoxrOq2XfU75LpN91kE8GPePeL3Yjh14y"
    "7p4nHcaIxCiVQY3BXMdYq485zHOPOHqKsVzBe+t7i6AyfldzXhXfrO8rpY8rgzHQ+X4Z4TXhB5wcKedYHbKlIfqA1epd1MZs"
    "9Y5lHBdViNfY10C/NMaqfw7BA0eQLQetNkjOAtqLdpPjoJF2a4aaZKg70jgQ33rkZAHt44hrmri2kXvU6T14lsaAeFHyTH0v"
    "3lI/1PPsOtqljm0DvNLEWHuGodqyO8mjSm/ix6bd5z/j9wvOlUxo4Xo3MaC2pY1940LjxTfOfGPNRzrewvNa6dsX9K2ud+OO"
    "d6yWPEevPKWdW3iWk4c8r0Hfxv0lg17CHxqDNXyXT7brGc+Qmy30YbMcOnybxmU9+xp2x4sbM9ry7uKBFt2HrcaQeL9O3ycZ"
    "kuCNFTmK5ADynEBcE3sAvlGbeDJW7eDGLtfq3u462q4B3VsFjzzhvTR2Knl39XMx/x/zbdpXxf2qebdS+uIx3/DoDFsROtFH"
    "Rex/ggx5ErDXCtk+4tonF/dbedghKw8/bOURR60s/Ig9CTlohRf3WQH3fwAVwI+FF/bCq/vsSdABR8UcL2T/E55dGrSPcQyP"
    "hux341rvKdKYFc+KKthfybtVspUuLNK7neAdoMJTfAPvIkegHHVPQ/dZDec655X6UPyl/7oHpK3kl0/maF8F5/qO6bpq3umv"
    "VIsM8ZyB+51MFd/WhWnfPvoCnkQPKnLwefxR97+G43LmKVJQUX0vk44y1uXI4zm6P+8jbKJ9TYxHOfvk6NN7C4/4SFhG36Zv"
    "/Pd3esck35/qOZD+C7M8oZ+KT3v0hDYqk77gPKcD1M+QTzc4LKN2pi99ukHfr7aWzC3m2kLdj20JxyTfHO/wDa6fRNyjWP3L"
    "fR5BBdznIec/4D0LxDe6ByR+KtA3sE/9KmwjnCM5rX51/cz9JIPEj0XcR9dp68lsvpFnS956cnUv+7iW/5L36j+1lbCQw25c"
    "5zAY96vW9bvfrrbXs3RPPUd8Jr7W+xXxznq3KtpTpPfSf5GeUyuHMuO5Elkn3n2o7+M5GjOlHC/invru+/pWtsU6pncJ9JzU"
    "VRchvQ/39jl/5SAWD2isa78w3ROuFel3Dbz2lLEr53MV9/BhyRruW8X9RfovHCHsIDkkmfaUdxLJkStZ1MgxDy948k2y2slC"
    "3rmO6+u5XwP3qhfxu4n9LVzbwr0aeecaPQeqoy10fh3n1Ou5nCdMKGrgPB1/yn6R5LxkaIPeg9+SoX8Sx2v1DXxnFe2v48/o"
    "01ba9yXj4QVbyVvpjkZ9G1v9b+H7HM7k/V/wHW3IzHfCf24ye5+9ATu+VPQa1OYcS4oa22uv0eOvONcdQ8a/gtqTDriJOE14"
    "TtxUdOx568874RykOk/YzUdt4AJNmHeBL304UbjwTeJ+R2+5l0dyfHEMPf4O/C0SDtd+2TJ6tnB2y25f+Eh4/A0YWM7Bvlxv"
    "Yqk3R88RBt3H94Fzk7xvktOsPWUPOHW/Rxne5HlnlibAVUTgJHbbmV27V3noTtnANe6Xf9S683l/RQFe8XOTmQNXT2PfaRWO"
    "ok4vuK0i+hThJ8eeL9LP5+hT9J+2Okfnjt0OdNsR3eP6Odox0MaundvF1Spi4eccliNXT3Dco7Ebfmy1sueIDVw+5Ej593Rs"
    "nHd1q4CuneQ6Pxu+6ocdehKb+JSpoOH03dPYptzvmnf96LWjptRiquS79jjAOeSmb/rZDOfIMadl7yLlNBbtPFHuwoumImJy"
    "AiniTaTfSqG1qdRZ0HqxV4BCfg7320XKeecpQk65yT9BSrG1UXzelgtO2eIDP8455c7ZKPbuI1rjelcVXSsCH/IN907YzH3O"
    "Z9+a/CAKJIKWiy/YAu84V3DOZvmOeTkQHwVwjfLdKyehrt/N1Qe5HHvsX1J+5oeBtqY0R/T34i3uTTsu0Y4rt8/a+p1ztn73"
    "nG3c4xvvn7H1h6dts+C07fCen3i/L6UXHH3lW0TfyoPta/lFjp2zTyXnTMXTRJ9K/O1D8RlHH5+csc9l/vatMtC+qeiLlt1X"
    "Q2y/VlzkmKqLc8+KIFPBMxU7+6Uu0hU+0z453DYfn7GNx6dNhfNURM87N8R+qFBaRYD9VHLWvheftW/F/vadfvi5PMh+0RL+"
    "Cu5REmIfHl+wD0VB9rk0wj6WRLgVNVtaucI+r0Cs0vkoz2SEfVFqmPp4+7UxwaVcURGZjUfnbQv6oBWrtOcmbbP54DT35Xvp"
    "i0/w03YBPARvbRacsa3Cc7ZNvyrn8g7t9cF943nXDl/KztI+Z2yn6LRtPT5pm49OQCf5fcq2+c4drv0Az20/Pkc/nbHVe3w3"
    "9/9WFsG3RtmXEkVbX4Ro51LuWc79yk7bx1La2pEclbQX91y6e8zmbh6y+VuHbZnfK/eO28r94/DAcdrzhH0oOW1fynmnCn/7"
    "rZr3KT7+zz3zDwL+JU+plp4u8jILdP4iDL8CM2/AyFrOu1EWBNPLARhgq3LIlXrReIrc0yCbvuVnC3dPuSW9viW8bomvBt5u"
    "Xj8vX1+QaR25/mtgakmrtlpf7ipjKdkopDBI/Rf5qtm6ffxeYZAucG8tS559FOho7rGX2FmV1ZTUcbMymW2Sc9qJFC6/UpLg"
    "fmttvASaQurlhFsqVph9FMc8Z5zC7ecfcZ2cX9D8o1ibeRBtk3fDbepehAvRl3NuRlFvD8MdyXG3UOglf9Z7iHTvmYfK/RZH"
    "uyU6WiriHfg/WxDDPaM4HsM9o2zkRgiCUss1Ir3lAnd4HuRbRjB6I5zjYTZxJxIBEUW78Y6809KjOFspUiGIFNuuyLAPVVn2"
    "qSbHvtTmOvpUne32b3B8pZBn8zxFkUzc5HmKBMsPsKHLgTa8S0OX+H9J20AbzAtwER3d2WdRNqdRNidQdMdRLCdQKIoWOWnt"
    "GcftdcpRQOwhQO4BtgK1h+1F4hEMk6MYZEesCWNTYNgHWgVeHFBFsQts1qO0G6W8nVHkkQCJI/ZLIcoJ5Zx/bKXYfcpVilMR"
    "UC56CsPGOX9kGPFbRpYMUTdrHqkS4HJsHHBOx+cJhzCQ+B23357vGkmil9zvjaJdUg7a66T9zoiT8STjUcd0f/13TkkpahmH"
    "cqIBCmR0ytmnKL4X0bRJrB/v55Ei+hTh1xSO0QfJ+GvFMNCMskdHnXPuZZxmmRUtdxyAcJx3Yb8iMZL8MHSPWxNt2sB1mk2v"
    "p11FMuSb42hvLUPieHPMQYyG/dag2XW2ztBQBB7916klQIrOyTtrg5fOOFAjoKPZuc50Rakd/0uUGschXzSZonqGtFzI8QyA"
    "iP9dWkbFe75OOGJtcYCZ+GPWmXzKejLOusiyrvQzHNc58ItmyxVlBHVmnHLUAS+9VTQbPCTSb0VCdWSftK48vesZ687hflAv"
    "1K3IG6hPkUFXdqNGoaErvI+r6KSIMkWPKrqM981X5JnoPP/Psf+MW6qkyDJFFilJ7l8j9hSR1525G7GXeezPaD0v2tHbr63v"
    "d2f6UTfr/Db5kL2S4w9jXI5N8Ykc2a2xcroeBMAdYewcYwwdd6RoyDZF8MUdcMdfJ9J29LWoTbzJtS8wAMQjL2LgV/pb1KoI"
    "BkUsJB0H6DH+oDfwxouYw/A7/OzOEV/pPvCgnO3ww3OA83OdE3vEGjUm445bM3zZFHfMOZFkbFUDsmswUMVfzfCk+K054bg1"
    "wlv13KMG/paxI6eajDwf+RxEztiBygDllYBwOQ2exmC8wn8i/dY+UU0UBi/j0Xe8Ad5vhIdETfFHeC5GMdtavkkOigrGlRxb"
    "njNiH9t9Vs77lrKvDNlSinHvoxJtMchLww46h0NR8H4rxMDS/xrGYR3f3ZB40uoTTlg147Qs9BAGK9dwbmXEEauOOmpVkYfZ"
    "HrancqzxLo2Mnwb6qA4ZUBODHEMOlfKNJWoPGZ/8r6Hfa5En2lYiI8owBnW8iLZ5ojbhmyv49jKuK+UaUTm/K9SufJOoCrlS"
    "xT4fyajWvmruX4sMUns9VV/AE1XREH1XHc078x36X0a7FPOsQj0TI7iavmxIPmH19GVl5CG+kXdAPtXR/03Jp/kmtcEh3mE/"
    "24NWC3+J6mh70VP6virqAMdpb77HtTn3L8PorAnneMRxjNPDVhlEPwVzfRjPo/2aY48ha5F5tJ+cyYrkEbXAg46QWZKHjbyj"
    "HH5yXFdi9MmJ8QSjT04F54TCsHwEFXK8hOe6Nhep/dg64reOPYH35Ox1Dle2MtSraX85B+Ro9Tlb/yc95dtE9XxnI+3aQDvI"
    "uepFL6GfkPFN6IFGDLF69QP3lEOkFGO+5CT9xzsrQkqGpwxnTdrIkS9DWjpMzkx9W9lZzuXb3DHaUZND9YrK4vs0CaX31tgp"
    "5/4i32+NJfGAfvuc2RpnvjGmMaH/RTxXzjc5XSq4fwXfrX36L2eMSNfrPrpfBdeLN+/z/ndP086c52vTRzzjIe9ciq56Cv/X"
    "IW8q4JNC7vGY/YWB+6zoAuOK7eOAvfb4wl4rDj7gjTfGkvvP79LIY1a2S0/gjYKL++we19/lPbUVPeTcx1xTHHoYOmJFITxn"
    "916lXCPnYTnjUuO3RI5AxnNpyAErYfsEPlS/l8FHVeEHoUPIKE2QiQ+RXTy3CWpWJGHsCfS9n6OXjP+3aWftvYvcOgtm8bMW"
    "dK+cLsIHr5LRychrLcdVVGAz8rgJXdrMWPPuc9LRi/hT9jrZH511ATx00UVzvUn1d5Fd7enn2RdovZeDMYrDrPdSsL1NPwtO"
    "OuGWECtirCs30L2DIvgVPabVBVpJ4JYu70aVuZUIXONFXSKXkWGKgmyMQD4h6+RAKqcPamiPpqgjvNdxxtoRe0Z/NSMfnjHW"
    "WrnWFy0p0m9FyCliTlHQiqZUVGUr+vuVVkHoHSF3Hue/RFY8Tz5jz/m2Z8lnkYknkCHHkKHIabBKcyq6hDZrAKs0pZ5w1MD+"
    "usRjVoscqWTslzOuSiORycgfyejyCMkdZG/wPucELmYslHPsaZzuedKaU04hd/14BjoKXFOHbhDV0k/VyMEq5GE1/VINbqtg"
    "nPlkqvSB7lMuB6L0hQjZJceiJnWcPoHv5eirZIzVcp7Gf5XkG/9L4CcnS9A57l6cXykHLP1fix6tQk77nHo+uVTN/ga+Vd8r"
    "GfyYY8XSWdFcD08V8ewHnHsfftfY0jiVU9FN4DLufA5tnzNbMkuySVvtkyyrEYaWYxOer6CtqujvGnRXDePmKTK4PgzdCTXD"
    "+42hkq1aUQKWgGdfIouFHYQ7NSGjyRHh7FbwcBtt+hb+f5cKT0Kv0RUv4bMXyPFn4WAB7t/EmGxkTDYxJp/Dd20cf+OiK+G3"
    "CPAubfKSb32BPGrh/nLYiZ4jP1rp85fw5St49hW828r7vIJ33sBDr+FL/X9GfzUjD7X1/W7iW7V9Hsl45P11bhvXvQS/tIqn"
    "Ie3XPt9W0Y9v4Jd38F4n2FKrGLoz/RxO0wqWdnC9nHWKSOtWVH4W54F536WCvZLkjDsEeVhN9o3DoJe9qqHCpG/AyJIJihJu"
    "Rs83oA+eaWWRHHngwXZw4Rue1caztLT/NdjwTcZRt79dS/qFwxP5zzPawXrvwLyidvCgyPcOWrGhVR7OSZh80L27MKhvNcbQ"
    "ZW9yuieL71Ikp6LxtHw2TVVDD4LpD4OXj1hvLpR31OXtU/4+RQG6PH1KbfPwgttqxZuKSQze5J43T9kwvyfucvxB8K59LPvZ"
    "W/2m/O3TD0Kc7ewj2dJyFPqcgfqttD4KcpFd7a5/ovzfsdj5kdiuXKdiF4pI5JlTWo7+wCsysVLkpcCSI0vRcKL5hzp2kWPB"
    "5goiFIfZSrHSb/G/JJhtEP+1bDbQFh+fM196LTnUfCsLtSJRtFmqpd/n7UP5BftcFWwqBKqtCgiqSI4qJqvIipaSfq68aKpc"
    "/JlzFPH2a2O0/Y1z/uAc0W9NMfajLsK+Vof8eY4qNP/erMJj0faNe3zSstiyAO7jkSK+VAlZpGs+arlmmRcBtq5Cp49538cq"
    "xnneNtmvwndKIbZUeJ5vOuNWW8pJqG+TX8VHiihUijX5X5Sn2RFtuAFt055atr5FO27RztsPA2znkZxYF+1rYbB9pV2/FgXZ"
    "N9rwK235tYQt9L0s2H6pCre/PY10RdL+Vhdpv9aE2jfe62PRWfv85Jz7/YNv+qniAr8D7GvpOUffys7bd9ru58oQd48f0PcK"
    "ri0Psa/c10fa90tNpCP99pGOfXoiJ16Ao0+0wbeyEO4Xbv94GmX/URthf6sItl9LguwH9HNpmP1WHglF8T/CPheG2afCcPtW"
    "EsO3xPCuUbxzhCue56g43DkGP5VG2leu+70+yf7RlGq/KdqujGOF8AXt8wX68JC2u3vONm+fs88FPKuEd+X6z4+C7eNDjj+4"
    "YDsFbGlL5aGWw+4r7/NNDlPa4WupR2qvj0Vn6IvT9IVH2/DpJ/j2K3z8uTjI9Y2csR957o/yaJe25ntplH0ugsfonx/wwy8V"
    "5+3ninMcP28/lQbYN3jlSxHX6L73T9r6neO2dvuYbdz1s014ZfOetsdt+8EJzjllX4pPc78T9nPxUZ518J971kvD/qXkp6oW"
    "qVx2cvopaaBy2Smv3ccaGo79ivpT6KRX3EJRfAG2+NDfFu8raaQYUPn7gmHmCJg+0j6WRdkqH6KE/Apv9SXqV3GLvybz11b7"
    "lFfpYxUdBblk+2VhjlxxD/57CfgjbK003JZp4MWSMJtHEMwjFBbokKWSaFtVRZfKZNuqSrP1imSbexxts4+ibelJAtck8T/G"
    "Rm8HuYTKSqY8V4hgexLvzlOFVUXbKf+GV8Qh1pGKNMw8iLHJu5E2cSfC0fjtUJcA2qMgG+OeE3clEJXP7MJuUukgG+G88ftR"
    "NlUQa9OP4myC+4xwff/1EOu5ctG68wGOeedREmfsLWCvQ3ngLgVZN6BR2868i9aRewHlA1DMUr6Xi6Z8Nsr5IlJOmyE5DpV/"
    "5EGcI+WFU76RsduRNnIz3IauhVi/loxxrq7xLRXV8gkt9RAoeA61YpCLFLX1HAOoGQWuGbb/GRHhnHIAr+cYw4rQeoZBrOWW"
    "vighRXQpAsGL+NPS2UN/zny7WVYZKJBmXRsAVloG05pwyNq0PBcQ2ZGGwtZy0iwtkZTD5gyKT8urztjIZYXzKw+dlh0GsqWt"
    "b2h70aaU4+u+EqXSj3fDXMTiBO0vx62crXMFcujGocToi4dRCNNIeFlLnL3iIXOq4nT3AgLWoxn6ck7LwCEdXylW8YwwrlMU"
    "5Hkbu+GPAjvHcwJQYvAT76SlVxM3eLZyydyKsdm7cbbwUI7XBMaA8nNFs+U9HkoZxjMO5LxNcrRaHI+Si4GkLONNibjXS+Md"
    "f07x7sP0cR/37qE/+66H2fDtKBu/R18/pM8L4m2G+03BX+Pw19jtcPoeHtX3w9PiYzmgV0uSHa0zFrZUBQrFvloUyTgM550Y"
    "U2yXlai3MNpFgCoSdFW5Vhg3a0Xxtsl77pSn2cfKDEfbZamck8TYVh6cKJu5zbPuxtjSw3iUEmMO8v1eeZzovnmRsbCwS4tu"
    "jMV4DnX6Q+NPvxd51mq5nPgpKPhE2p77KIckx+YLABX8VlLx7cp0ZFO6bVXwHrybcuEox6EiVhUxq2hVkX7P3Au3uYe8n8u3"
    "xrc+1BJ7L2ecfiufoXhKlbd80X+DlwFEV864fWPXBVrOO95zdMNHXAMNXj1vfYDFnl3HpX4PXwt0uSddBC/PF/kierV/9MZF"
    "G1NULbyqY5O85yi83J9/nvtd4LeXP3LoaogN5CO3rgTDd4Aw+n1OPAXNPqDfaXOXb/JGuCNNGviu67980fqUQzI/2Pr433st"
    "zAbgnZH7cTbG9aNcP8T1vVzXeSXEOji/i/N0XMf6bkZaJ9e+zj5nrWmn7RlGWRNGQiNAWyQHmYyfxiQ5lfww3E5YS9ope56O"
    "4Zjlb6+47nUuhjGk3z5qy0Hu5QXaW97tHd/Wwbdp237pIsQ+bZF37/I4hvH8DpnYDr1FLr5CTrZknLMXmeftdV6wvbkUaq/y"
    "QuxlbrC15gRBIfYCaskKtmcY583pAW5/e364dVyNsPfXothGcl2YvcwO5j5ckxnMfUPYp3Oi3Dmd1/l22uU9MrYded12iWdi"
    "GDQD8hsA508TkW3Jh3mGn7Vmn7VXuf72Msefc07zfqesOU3GsJ89z8TovhTAsXP8PsP+k85IfpZ+6k9y+1KOW33SAQzePRjC"
    "GH27VJdwwBoxGJ5xP93rBbriRdZ53p3vYtuaxX2hZ+xvSj9jjfRTC23/5upF67wVYZ3ww1v68FVuIHSBbwnluyL5rgh7c5n2"
    "RC+0ZvtbG7robT4651oox/TdYe7c17T/y5wL1pJ+HiP/NMY/bZDgby1J5+1ZIs9Nol1S6F/a+m22dBZ9xnPe8bx3zpFxzum3"
    "dugd7/sOXSYHySvu1RILP0XBR1B9NBQno/8E33zCajE0qzDuqhOO29OUU1afdsYa0s9abfJJK8f4LIk6aEUY3EUYx08wFssj"
    "fE5e2j2Jd0zS9qg100ctGHXP0S0vMAy1fa62pM1baftWePU1/PgOvmuHJ9/wu039mXXGbd/m0Za5Z+0lfdqKkdwqhwht8CzG"
    "cyjJoSMHznN0qiZgnkGt6D8taVTk9X9f5oiByHvJuSLHTLMmyDCU5diuRv/WoDtF1TH8jjngHLJPuU8N95STWM7aKuf4xfiP"
    "Oey2lRjZcnqUhcnxISeF9h2wUp5ZxvOr4g9bbdIxq4O/RLW0SVX8ISvjeU8iOIdtLYZpE9/XmH7SHa/mmnrxbs5ZyJ/fJ60m"
    "3o9+Oc1YPw8F0M5neddTVh13irFwljFxjvHgb7WcU5vAvmT6K419qf5WnXjCSnnXYt6/mPZ4Qlvofzn9WxWvZ56B6FvuU5tw"
    "xuq4tpFrmzMC4OtAb8v/lnT4Lp39qWcZL4wlti/gp7fwaMfVMGRXOIZsNLovHh2ovLxRULSN3AD7sX/sViwYSZPBqbaqYl8l"
    "GRi6CehM5CXyePSWDFxk7EPw3j3tuwDm8gc/BXKfSK4Hx91JcDR5NxGsmIZuzUGv5qK3MmzmYTK6LBm9xv4nWeDpXLD0Jfes"
    "+UcpXMP10MyDRM5N4F3Alvc8mkFXLjxWsQhdm8Y7Jjs8N34nGuL9kfFD18Jt8FqE2/ZfCbNuxpqcj93IvqFrkTbMuB5grCtF"
    "gEg6QDpi9Uk6GD7bNsqywPEZ6FTu/ygJzMT77E40ayvdMgOOnIWkX+Yf8w4FyTZekGoThRk2VphmwwVJNsSxkUeJNl7EMTDA"
    "CLp8AJw1AHYW9T+Itt770dYDbn5/K9zegXnfXA22NmT8q7wL9iY/xN5eDkWGXURWBtjzDMkz5Ed+qHWhc3r53j70Ug84tgsc"
    "2w226L0Tbj3oyC76qBO9+Z6+eXctwF5fhgeyTzmZ+wws3ZwBzyJnW7POMq4Zv0r3oqXtjOF2dHMbMvxl+nF7m3Ma3RboSOc8"
    "53rJ5UZ4vQlZ81zOYekq5GNbLlvko+S7niO5LnqBjJBueH8j1N4ib5+DWRvY34CMac5EBkF1yJ5KdEUVOLde8gh9qQnb5z5i"
    "n49awMHPEpAhkvmxyA5kgSaA3/BNb9B5rxhLrcnIomTeJxVZlY5eQ3d1ZodZbw6UG8o2FNwMZrgcYsolPQK/KDd1L+/fhTzr"
    "5lv7LweATy6CG8AltLWK80zBl+O3lJeaMYN+7MsDb3Kv7uwQ68oKsp7sIO4JrmIcKd+ncK1yzyoHp3IjjtIOCiIYoL2GkP+j"
    "PF+5GOdug8vuJ9oCPD93z8PEy/CVigRNwHdDwjbgjmEwwAj86tuOoX/G0b86ZwKeGEMnjYJfRq6Ck9BR3v4IG+UbRWN85wT8"
    "P8k4mYRvJsHBk7ewj7DTxuAVL21EIFgwFJwYBdaOc5hxHntAuS9HaY+hKxfAXkGMe6UuCnV2Wgff0067vYOXOsEAPVewxfID"
    "+H0e+81/dx/22NUAt/X9HkCeDN0KAruDp27SPtfAfNxb7aRCR9qKxpTrkmeLxq8HYTuEOpqQPFKeTO41dk2VYZWTVykvGNN3"
    "Q2hL5ZW+yG/l5A4Ew17AvlBubmyYO7JL/l2UQ3kAXbG9EuzyMvB9OZge0m8Vb5wvDsOG0Iq2MOe0Wy31iiVuV6c4UlVy/V8r"
    "Q5ZwTE5Bn2NQjkI5BkU+x58qsOq6T8p5C33k9yb2uVdc5IKpovrEndPg4TPIRdURuOgcepsV2P2VYW6rApuqN7Atn0B1jH2o"
    "ibNPtYncL5H7xtmH2miOqWiDip6EOh+FSMs7PceZP33sOQC/1kXY55pgt6zULZuEvrilqGFuGerfW+Psbyo6UR9uqjYtZ52W"
    "aX6tDrJfGiLs78/j7L/aku3/vk23//ddhv0/b1LdPp3/vTaEbYT97Vms/UdrgqM/WmL5r0JhEe64SPf1/fZIS2lVETaU9wrh"
    "PYPtU7Xy80e49/3yNNw+8O5bFUHYbIF8079XRW4qYKo0xHaUn5KtaiuoAI9X3T/cPvH7K+3yozrafqHtfq6Msp8rouyXSjmW"
    "ou1XUQW/le+yjHev5t3rE+0f0N/rEhz9R2Oi/dezZPs/L9Lsf7cku4rgv9dyfmWo/Vodzu8I+6Mu0v6oj7Tfedff+JZf+I6f"
    "K4PtR0UI/6Ptd/rsB8/6qTzS5VAWfS+PsG+lYfa9jPfTPt7tu95VRdqUexP6qSLSvpSE2seiIPtUHOycairi9p/18fa/6+Ps"
    "71URvHuo/fQkxH4qhopoy8d890P44G6QfSiIsJ/Lk+wH9L0sgevj7Qt8+xme/SynYEm0oy8qwlbO+1XE8A5Rzom3I+deQYh9"
    "gj5g72/fC7Kd+3pOjP2tMtl+LUvid5x9QYZ8BCfsYFfuFETaR+zkL+z/Vqpcy/Rl8TnI3zn/vpYEsi/QPhWdd5GEHwsDnFPv"
    "WynfwLdr+7HwIu8NzxWH2m/V8fRBiv3xVPmn4afaWIj2hldEf6Odf5MTFH7/BX7/uRRefhJk37mntj/gB9H34gv2DZ4R/fQk"
    "wH6UBth33uf3ktO2ff/oP/dslIX/S5VbPtLoOzSwN4CCYDpVI6GRamM4Fm2bpeG2Whjscs6tFAS5Cj5rj5S0PNyRKvyo6t8m"
    "BvVWYZRtFSkReOiuUJJXPwTmjcBQRzggiJTzTon0lbhU2zWtUy+NNlWAXX+iwg9yRoQxgMPdMdFqMQb7kwhbLIlwiS+nCwFr"
    "jzCgeR/RJO80gQCapPPHMPL7r1/4iyDGAMYgf5dzCmF+wroun+P/ReuVwHZLWM96FdwULaToOOWqgwZ3HWg9lwAKGHDtctZh"
    "NLzBeHCJmpXDLPM4Ro0fdBxlfJT/gPyMY9BJDKKz1gH46ABAvAEstAIOWgDbzRgIitxqUkQXYLg++qApR0hLIqAbA6ElQRE6"
    "x60Bg6Y++sifEV/1gPsGDJ2GCM1MK/JOyaGV60rvdYZ3Ou0ZIy4XifLocK6MEEB+EwZFc+xBR4381nKpZ8ql4mYCNfuk6CJF"
    "o3Ff9rVyjva3YzQoAlDRS52ZJ1xElqKw+lyevpPWk+sHsDgKED1kHQqFV3QZSm0Qhaf266P9ugEfyr3XgQH7Xvk75NhDkSrh"
    "tGjihhSfFJscNHLKqJKlnE/eUuTNJ14yYUdKYlqhCsDx9rEKhVCbYt8bMuxHc7b9aMqxb3W7y55r050C+tqQY9+bL9mPlnz7"
    "/uyyfW7IRolk2i/PchD6ufZbS5b92pzp8iJ+Y8ApR6LoW12y/dSQioLItD9e5HJujjtPFVpVkdVVca1FuKiAiq6rTWNfpn2o"
    "yEIoZ9rHimz7WptnPxry7UdjPvfP43559nNTnv3+PN/+8eoadNX+/jKfd8hlP+/QmM43pNvPzR59a8ywjZpUW0TozBbHO1os"
    "S7a1ynRbr86wtep0W61MtbWqNFurSLUVzlsuSbClEhR1WaJtVafSBpn2Te0CfW2kLRqyeA776lJpvwTGHWCgWEVVIt3Y2yyl"
    "rcviHO2g9LVUfEdLxiv03Rl8B+/aSHvyLV9qMt0yclfpr4jnPVEy+VTnKPSchen2uSoTxUab8HuzDCAA6fdHrv34NNN2atIB"
    "F8kAiwQARqJtVqXSR16ffW3Mpa+yUPRp7rhXMCbRXfO5Ltu+1Oe4e2xxja5VtK8ifWcRytPIgCk5hZEHWsavY6p4qIIxcvzJ"
    "2Skn4BIARkUk5h+EAqSQI7fl0JWj2ctxpxL/ysf577ycwU5uOXoIsU/L+VXBUdUlR24pxQCyjfdYVvQx761Kjfq/VAI/6zvY"
    "r99L8PUiimVBaQaQmd42FqKfFTFcmMi9vSIvswUA6aIkvlPtlem2y09S+K4Ur6L0o3g3YeG2kM73Xad7zOsczl8oTbOlcozA"
    "yixbrcqxFfh0oRRDuDjVpjAKpwHnq5W5UB78lmZjAPWBW1HISwywK+FsI5CpXsGcfgC4nIe9ck5fBzD/hfow3AYA4kN3o20Y"
    "A3cEY2GIrf4P3cMo5/8oRu8YNIrBqXMGMHbloJRTUg7KqcIUmylOt+midJt4lMp5iZwTa903o6wXY374YYqjwfvJNnAv2fqh"
    "Pn73su3BQO/GUO+6HY8hGWd9UP+dOBu4m+BI/3WP3pvxjvpusf9Okg3fT4WSbRCjqO82Rizf2IUx0Hkj2N5fuwAFOHqLDnl7"
    "+bx1sK/rBkYSIL8TWdaB7HuHDtH+TnRIL8brAN/bg7H1HpnYno+hezkQw5FzkI2i9ssYxRgSr5Gpr5CnL3OOWWv2MbbH+Y+u"
    "uYTxitGhe8tZ+h4DqZt276JPOjGKOjGOOumD9xja7zAyOnhuNwZQP8/toz17MYp66Yu+OxjptO0gbT14n/bmeD9Gut5R79fH"
    "OTo2TDuPYOgPP0jif5L104Zd16Ot/VK4vcwKsdaMIHuZGYSBHcK76x2iaCeeJZ7Qs3i3Ht6nG6P//SW+Mw/9iZHXg+HWfwOe"
    "gY86ci7a6zSM6mR/e8X2TTbthoHZgTEnkoOg7VKwvcKQfM03tmPctdPvr66E2rOcwD+dgTWJJ6w++ZRzDL3KvmCvc3mv3IvW"
    "lhOA4Y7h7NoOHYwxpf4RddE+XbRVz034lu/uv0u70BauPTTZIoeD2uOO2oN99/R9fA/v33c90gaucS7f3M9Y6LvKPTCwe/g+"
    "TbQJK/RgCHdiMHaokIIMR0fn0INeUYrey8IUF61z10n6Rg7bbDACOOF1jr+1yXmR7W9vcwP+dEq+Un7HDH9rTTtrL1LP/Ekv"
    "+e62zEB7nXXBbV/sOsqec78Xcl7AZ+9uhtp7jNw314LsGXq4PvW4NcoZynu1wVfttEcn/CLS7zfwaDu89h6+7oTeYqi2yXGT"
    "F2Yd+TFQLO8Zbi/gg+cZF53zvD0/wjnZ31zi/Hz6HZ7sYfx032I/z20FB+l52r7mnd6y7x1yogN+6LwRTb9EwbtyVsvhHgIP"
    "8z6agBBxTg9933c7xlHvrWj6L4IxEEl/IUfg1cmiNJstyUCWZdqyc+5lojMyMUbliMu2zcqc3W02xmOefa6/zDbH1iuQh08S"
    "kcOS1Un8T7WNyjT3ex5ZLGegZOjyk3Rkbjb34JrybPd7Exn58elVR3L2LfIO848lk9GLNZftU/0VjuWjn3Lds1fLMpxzb7Eo"
    "GX2Q6OT7YnES75nGOdmcq/e6xHV5tlPLs9CTa+VyVuoaMECBZDvXFKVAqcj7ZJu6l4iuU4VZnv0oxTkVJ+BnORUXCpN4xyzu"
    "yz3rLoOJ8jCkczHO9S7cA72t4mza6jlb4Bc9dxvdvFmVYeuVtCV4ZpFvW67Ot6WqSzZXlmkzep+qLFvnPTfBM6vo6PnKFJtG"
    "B085SoKSbZI2nChJslF02fDjeBvi/QeQ9XIgDj1EriCHe27FOOq9Hcv4Qxeggyb4tpkS5H5Jqo2DKyaL+Ubu5e6P/pzGqJsp"
    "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"
    "1mGtmIHntF9O4LUycIF0vos8TXfO67XyHMbIZbDIZdoqm7GBDn6UCH5JhJdSnJP4a9Nl+/H8Crgyy9Y0qamJS3hrHr7TBP4a"
    "438LubnDuNZ2i+u+PAULt+i6y/a5PpNnaeWSt6x0BsP8T6wG73nOJuhPxxPvWwr2ZTwqddMCfaxVPSvce1Xvz7hXJWU5Eyf4"
    "1vE7wdw3GFkbwr3BfLT3vJxj4NClYuEoOQbBVRwfBzOJJtCHY7dDbAA9Pcj41Hgb5b9oQquJGAsLjHmNa419jau1cp7vJt55"
    "N75HE7ySLTu12Ey7E9zr4h85I3UPZPA0elg0yzhdfMjYY5wqF/sOPLTJfbRkdoN7CWsLY/sKQi6Ce/Vfk/Tbu44/0V8DZ+T8"
    "E6adANuqeJSKYGolk1Y4jd86j2w6x7eyX/ejrV17SsZx3+kCOYeVL9/Lhe/l0VcOfY98Oez/Z7TfBwU/0J+y6+QAlA3onIS8"
    "p1JjzTzk+WDpGZHws4p2Fl9wzr+1ilDbqA63zRoV0gxBBoXbp4Y4+96CzYct9gUb7wP2ylZ1HDwZyxbboxJZpYrKjKdtfou2"
    "kAfatwm23igDR5eEYWd4qcN2KsOcU+1TdQR2bKh9r4u0/3yVYv+3I9v+63Wa/dwYbV/kgKsIsy+V4bsUYV+r/k3uP6Rccfqv"
    "cz+Vcy9stF8bEuzvLan2x7NkV8BB+5VTcLso0Da1NPehv60+OGtrIpeD0CtS8amc96qIsI/YzuuFF22NdlkrCoIfglyw1aIK"
    "vxRghxVgX2FnLLNfhUNVEEbFPlZUf+BxMPuC3Fa2yoaqckMqArJA38/fwZ67jW13C3vlxlmPbkLXz9jUtdM2kX/KRvNOuuJo"
    "c2DCRdlXN8/bcJ6fq9Lcn3XQhnIP2Wj+YRu/etQmr6lQzjEbvnTYhvIOue341eM2feO0qwAumr7h3Xss/yTXHrfBHM5XQRsV"
    "2sk5ar0ZB60rdZ91p+3l9373DJGKsgzncb8rut9JU4HaFb537XGQravI681TNp1/1GZ53vz1E/w/bYvw+SLvO3f9vE1fwfa6"
    "fJZvEXkF31zxM60g5Bv1LgPZx/iuw9advp9nH+CdjtEmZ2yeNhLN3vC36Wv+NnUV4n7T187bIuN/iXE7B1afAXdP5V+0iUuM"
    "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"
    "6CzeqYp2V0I6BMvh8woMzNKjc5Cj6BB0ehF6rIpr684mUYU16MRK/l/FvFSXOd5t6DMdnjrWa3luvXxAm7qY4303MOYvGO3O"
    "O/A+RnVG5x/jX6QDMPKBjqBxkV+bzsyKc6ed+aADsA9+eHl9cXh7OzO8uZkR+b+TeeD8a+J+bsYltfDsznz6GNlhurzUD87o"
    "uQju0Anv3LLOGnytPPC+vfCYO+3q7Gs8SX8fnxgaTkyKjj2p8SSy9th49P64eK5zr5fnv7m1OLz/Zkl4+zXturM4vPs6Ix5f"
    "3VzAXEQGXeYZl2bF+/fRho58I1PBAPRbs3IEbGEkZMtpI6ZpX756J4vrc2Jd4K4LWXzOiSQWqYbnxIqF6O5S9IMyvx2e6GGs"
    "3RTOqEZrTtfnTorH9kEnZy8ysIujDmYddmXwW+G+YeDcz6Pz7+nOz8Kz3cxpZEwdOrSOuVyLnGm5gDy6QV/Du51XmRvn6W+o"
    "G3kzcBs583VmePUNvM2x9yZ4Dp7uZWxefZMd3v+wMvzxw6rwx90V4f23y6Cc8Mc3OeHdnSxkLbiPPmljbB1jHZNttN/5300/"
    "vbq9PLz/bk14992q8OpOduhFpnVfQ8fAQ/3OpVvZkd59uzL866f14b9/3hD+/H4V88ooWPiROVXnmEEt5zCmlcfIfx3R0bFO"
    "v+hYbz+fOtYldAnP7rosNjViG5mPjFZOt8I33fTfwI0l4dWtzPCS9us0fv91TvjruxXhr+9XhD+Nkr6dHSNJey4Y0c58ZA60"
    "MU+s0d3F+Fo7cgB55WYJXW7od2Z66EWuvabf/ri1NLznnm6wF0suwSet6KAWMKWb3zUe1tmzODSA2ZMNmnTUIJ/Brr3ns8Kb"
    "ayshS1NkoQfhKfkMeWeUorUE3VjCo/ghLaMkdrCOeAOYJI1UlYeMOO9hLEyJ7wenu7GCacEe3yLT3xhRKkZCtlrWyc1G3IAw"
    "bjSiDj7F/5EJ/f7v8pJYv9Y6tp1mVYAnrYlXhg2Y1sIr2YEt5gZknJeDY+t5V7Mh+rFrBy6tCt3nskIrdp+bWPgOlWA1Iy/d"
    "WCemLRt5CbWhA8RT5XvG8k68D7LJtPxIyDtrMEp+b912x6TbDXHQS9YgbHFRFJluKqwONjfz6TQV/hy8rS0wmJ0ghrIMk3PQ"
    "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"
    "dH3N5hp+xkjA1z/3PHb4XR677f7jmw/C71+s4vUl4HUwLONklF4k3XBELQmhGEloJJ8RgR5jl9CDkoIpajw1txnP5yQIU13Y"
    "sp3DYxSg2Q6t4COPbh5LbBsh22uU2+UV4dGlFTj985nr1g8fx3wdxedw/rElKS3OjWfPh/uNlO8w3W4Y+nQI+hTdZnkQ1ojP"
    "7fJvFI4OthsSRsnqWOt3uI4U/z920eZxJNI3DkcXo9vRsyXojrItzLetrl3nHc+Zb9a1VqfeWYNe/JC1iNx6f1D4ifl7892B"
    "4YeVyAr0zUqJQHTJu0PC9+iM75b9OXyP/ri58q1I3kkI/rTqz3z+jSg3303y46o/RULQqDg3ntyASrhuaqhAr9z7cAS/9Vb4"
    "agnfe/fPnMfbcT7e5Ts/r/5LlMINfH+nTbXGR9LINSDhUsP9iGVN9oyOczJv/NqgKxLp6Iz72guurWgtcxh7UWoJJ8nOdcN4"
    "fcir9/ycn6/hPkrmWVe3yaYjiDV9W44YbME9PzCc8xiBbh/Fe0ZnYb/AS0Yr1popwrhWoEuq8L8rt6I30U/VYPDGvbNCy4E5"
    "oR5sXoZfXLhmJP+NzcUPtbGgGDNlVeif6S/hJ4A92nmcXxdjiy/EIbG0j4EG6NEsRk0aRdaqX4h/KAGlRPKfud+wn/MEu4pr"
    "e8BQbniJ4TrRze3Wr8ev0fep38uc3ofuw5doxfcxECJJyohqtweDJOY+fRL9LM4ZnGvPBhu3qls8V3F+Tnk2StTSLvp6neB1"
    "j0ZClzNf1ftu+tzXnqD/DJzJG3bO0UrWTo18EPO2DPtZCqapYC7XYncbsZ9N6PlmfDGJQMncux++ybz6Syhe+1ao2DwoNOwe"
    "Ab54J2L/2N3ZUgYnJ+APTAh2ee49MZ73bRQzKjTtZZ7tGR6PEmLWWrTRmoRv27F3GDextpkQ+jaWs5kEDnXzdwbjk3zUJIlw"
    "dW4YuVfH70nW1e7JpJ3ZNuhRsRz3V1yZSE9JUPG3/qrznHnFZ80ArETv2LFYMSq7mt9RKncOwZYMxsewpvu42CDG62ljjuYS"
    "T+2HzeYaFxuueW31u4ZGadg9LF5vs5suB7hepIXzjUTgnhHxvOv2j8R+4WshtftYI3v5X75Xzbha5qSRueW6M5vEjessZjaJ"
    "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"
    "LoFsG3BZLsF7FbSsYr7q4FvPUcm5KnYqQ0x3hHhfvmMsY5RkTyod4+Y8djDzbV07bXPrH7ohY72/UsbRMYibCMiSemRU4/GZ"
    "MbujATlejTwuZYy1pz+CcsgvS9KU4oBmckon3ZRda0xb7iQ2q0MftB4zEmcB55/N2CMfkJFlOycgG77G1huF7Tg83FtjGr52"
    "osCrvslYxlh7dgJHNyqQlfs58rpyL7IVez4f+SoZ+ZezYSQ0qgsUNMLPOm+WqPk6Rv7lIVcFAksFErG1pTL0bwl6zzI20Z5G"
    "BhWhhwX+rHXuZpRp37Fe4Drt31QuwTILOUZ8Lv883LDe7WqDGvR3rCc3AntFQNTIRWzbrfoOyMJ4TOBnKTqjeKvZPmOxh8dw"
    "rtGc/0te4+fo65jabNAD9nGpMhE9bCdufTJ9NK9nF88Hq7QpB0c70g2nok34QJzj4erh4Y6R80sZz5XDsBXxF7h+FWNeAx8a"
    "pejGjXPTgDy3C3U541i5jXW9B9sEHvK1Ha2N/DdbwAwCMwbcKCzG5pKSDSc4j922STsOPYr9b3mTPO7xDmOTt7pPBAO1Y7Ks"
    "Eu1JX0tuNKS6YX0T8A8J2Gc2p7/3fT5zkIv9HCPrlwwIvy7oE36Z1ytcn9+T173CrwulnuEGdHNRL57dDVqj/fUT0IuMnXVv"
    "3by4hT3sBsavi6TPeI2ftXQAc2sEMBT9r77hl4Wfhx/ndw/X5nWP5SquL+kRbizrEX7mf76/NpfjvM/CTwt6hF+sIba4b7i+"
    "qC8+myWFUtTaQ9aFa8L6s9ahjfXzITubPljVh/npzeuezKelWXpi2/fE1u0V8tb1Zi77Mjb9mIdku7r5Yk3f29jy1uqVfl3U"
    "Lfw8v1u4Nrtb+H5WOv6yoFt8vk+/SeRrn13y9Q3+e2Nht3BrcTfG1EhuiHPrL9ikwPmzVMU9bPrbi3uEO4s/Dw+W61OkWpQF"
    "rHdTdPPX9I+p6PfM3ui6hrVsvV/LD7hB9JC14zNmdW6z2rf5zH30kzYz1/gVzpWlqrSN3STXf7q/Cl7q6jng5qC2niTo56ZN"
    "3obB8SgY6GceBe793LWc1Sb1N5Yv81y34I9Uo3cA60f/bHAspXBzUc/wC3MrWcrm1hJL2ZiyPxCfTaDVgIShzA3nF5iUJy2x"
    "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"
    "j6+uzQwfuP+fvmE+fzUv/OZ/mdt//W5JpD9/uSB6pOmd1nJmYjxqyHJN/om+lOLzmOfvryIHuP/7qzOZF4w98/43rnt/lbXM"
    "XHnrRgtKbjvrV8N1A7ytgXVbjyyqVWazVquRmxqho5IHv2/UyIfc1MjnWsj4j8foMd1FzSivjceZG/A7DWAast5dnc+cYw5D"
    "768tiGP6+iLzDZmigdtnRG9jsJnGngZ4UvNJ+Dj3cNPFa1pOTI0e0o1HuF5v3X3JO7psJ4rcDo9834nSvBuMs49rDkzlyLld"
    "o0Lpdj1vB3P9UPjoaO41gflF+85MCZ0avZB1zXoY6vEI1q0Ar/r+dSq5XVR7YGzc9CvnfhXIjBplzVF4x2nm49kF4Ic5yCcU"
    "d2RMPfKm+SjtRWbVKPfpz1r6tgl5Jg93U0tjmN7fZTzPjS0NY8pWeX4H/ass972j/KRttYfdnNRbDt7IuCk3WliHypboSYds"
    "reXdlPHVB0bEoxtRH5Ny32v9rWLv0LixWY5y7WdThniNfd8Ynzc+Gn7LkLOltFMyl6nhquX70jnzmuZtAcO6Ib5hUHhulft1"
    "YHGwsuS5fD16watF4n0wfcn2MaEIXTKP356As5+s7hk9+/X21ShY5kayG8VgStMmlHLeSIAqn0u/6ymci275bK3e0ubDBLuC"
    "HwuZtxr/sjy4GgFNc6PzSMkhZNHBYeGFOfu6jH/5u3pDvcKLvX3RPwYjH0eEtksT4Gcab5nrzA8xi16TUmZA9bMRC244a+TQ"
    "4KHhQ4Nqdq2G1T+uMe8ffbAFTL5xcMhZh/61gfaB6V+g3xRtAyNu4912MVd3T+L9wNz8nkv/5G5Aj9g4gL4YFCMIXI9uIra7"
    "KQKOyNqTGXT9rGE5M0SnMWSsmM96IOpRKHZoZX7Vu3l8UAP+ZOaYOG0abTbKKclrZfj/XlBGyj67eaasEG+0x402ePpHZGjx"
    "qyvguHPzaTPy48Q85t5c5tZs5pibnW5wgiO6+EkH95FfaOAWY/wmb/0SmQW9v458umIIODgKPNB6dmxoP88aPjeBc5OiMf/V"
    "FfN0g3kNEz/PtXy2+N07eOJriwkib1uRl5LFBF8iLzvBDJ1ibHCDG+56iWocbESWt4CFNRxavK9dA6BGU3SFrNK2BicNrToA"
    "RP4FtjHq6D82T+jPavpcw5z54ZWnGt6MmNFZxHQpHj9OmZJR2lTXW5Ax7LpHs/zyI2Prx5QZYjPynIbEqGcwDyQNiBohNczG"
    "dFSX5tN/8+HFC8Pr8wtC5xl5GTz6Ejjw6rLw25Ul4fW5echk+DptakIOyMOauY+bnm16knaRm5ot8JZGPZCPjGFckVHM0biB"
    "d2EmYzE/fPgWGf7T6ki//bAivPlmcXiJTOyA2r6YH1qRYVI7n1+Cg9rBM1Zirz41IRnwDwyLKRTcpBGDvhXvgJn+/PXi8OHr"
    "RYz1gpgj3rFuQj42aIQ/xXuDzS2A6Lh3MhdeMSfEHy3gRIsIFbFG8pjzOayTPPhdAXpDIfrCi8PTQzHztfTUglB2elEoPbkg"
    "2tXy90+NBUHubx4RrPtwf6PRdHr7jwsFe8f/65NHG0b+u1DDiOX8dyTPv0ebDRcdHR6ZPHDTmN/p6RZDUa3KNzFYVSQjzz3u"
    "+o9kqPBTrnmwZUK4s3F8uLtlYri3dVK4vWlc+GnN8PDjqqHh5oaR4f52GrZtXPh104jw45qB4Yc1/cOPaweEn2DMN2FAv24a"
    "8jv9ApP5RYvnxkHhvhW1tg4PD7eNiJ9v89tNmPjPKP0/r+4XbnKfX2G6N7nXLejOOv4TvQZNkjkq5syTnmxPVYhN3vgg5rQZ"
    "GO6t6g8NiGSS6jsrTAyNwNhsIsnRwap/zzaZy8cKRTDHnYbR6S0zMlr0C/f0D8+29+C+3XlWz/B0Rx/6oh+fdRPl3uu559p+"
    "0QB427w96zUimeyTvqe/JJM+3l+r59+Q3/PbPNrIs2G+OeYDBEQY9hxDfzePCvc3GK7Ntdzvl+Umux7KbxMYU3M6TmBMxnKN"
    "xk6O68eEe+v0fLS60NSQu2dKyDkwOeQyifIAA/mHoMOTOTLGe8eGpyiuOQjQAhjBCyaflc2sumZi5xROQz/sNJxuRHi2WXfs"
    "ZCDSaPV8i+607jQg8Gh3gYnJd3DfLePDg9XDw72Vw8JT2vR80/iQRzsLd0wORbsQLLvGcf2YYNVBdwL0mDOMNG8vwnt3f9qM"
    "oEFAFqOYFx9GMAEGrGpWjuDTtb4EgFgIUzO/V/S43IEg3jWaCW/uL8OJedY+BAj3foEwzkUw5iHMTVJvlT6rC5UensB3F8mY"
    "YK6wVMyFe6OsW10odxd9QRutxGMYeekhC+FM4t4IxV0pXCbm8IH8bn6yWJAA0rXbpODFtNHCKpLnc3doQOtH3/ZlTQ2IHpTu"
    "uuiNJumiXsp9NFhpiDL/VRHk0d23MhTyCtpr/qkiQ6e2cp45XrEbhg+VMQalhjHtZDzplyIEtbtCKsJ6QWUJdt2Fk3xmFg6Z"
    "FPHRUTn2GCvryqwRJqUAUKvrGWZcSl+UH5zG7xKfmVuGHpvfrMKdcPrIMOY6mLRCOct9Y9l/y+y/QhC+RjF4iWLUiiKpp00F"
    "4CareKpnToVhGszPMu4XQ5shy+xbobHSkLjdCC2YXCHvnwoaIOC6vLIquI/hgVID1KQCAFBpQ0B2nEHJjqSXE4IVwdGkoego"
    "QFnlAtLrRbDbDjjR2PTmAkwaIdbO/1uigjIGAD4S0A1I5aiQUXl5g2B5fxmAANh4D+h4i2B+Axh5i4B7dxHBhuLaBripY86V"
    "7xgWKqAG5mcnoOMD1/wFReS93gn0VdvxcaHl6JguGh3a+d55ehK/o6gDAN7SnjYNUszZauaEBqj6AwJ5hBPnKniGu901h1Ek"
    "mO9VCG5zpZUyd+P8UgnwnTWARAUbMMWaqBE8MObVelQIJhTSgHtzIFp4ROFpbhqvd8fdo/l1mgUEJz2qcPEfSMPSu9gfc1Bs"
    "VGr0eBzJmAD+AMLJ+EZfQo6VY+R/Os+rbCdyjJoZPxWvdsEOQELvNMNj63i/St47ha8yr10PkjvVnDfcsvnUjGiU6jw/NyqE"
    "ti16YKDcVexlrbk7uHMgx0HMn2GAp1H8ZxzPmcx/podXhvWjVGroUilSWWoErDYdmxYa4BNVFk9AmShFqShHVlXBB2uZm7W7"
    "xoYa+Ef9XhQk+G4ryljzAYAT3yvhU+WsT6nUQgzImcJNg6CBgG+UH9ZZA3yonba/AxS9pv1t7pC7HmlzFeNn6KnGZfumOSpR"
    "Gq0HA7CH8g4ju8KUBNh6NtImcwLpDQZwMcSpifnUrIFZxZOxsa81ANrP1fIrZF6h4ZxbNXo7VoAsPczOJIOI4ctVhn0jO8r3"
    "CDDhMV1hd3riCPqdC9l8iN4l8hKNy1DmkaknjV41TYx9C+srFoyBOi/OjEa/3wDFHjsFywCnVsDXSxSizvN6DaGknhzHGDFO"
    "XN/BsfNCl2cPa+SlxXe4Z/RkpE16FKUcjowP49ggeIxzdhpr3nZOC03OY+ZZG/eyKmAC8BMB+XqGjuWZAP7To+iHMZE0Av7l"
    "i5nhf32/KPz3j0vC375mDX8+GyUgJWj3PgJAQ7FeX52RPH26wvz0jvLYgYKgx4/eQCmpevKi8X30gNFrKfOmyTxoogGb/mvk"
    "XVro1w4UoVeM3dszU8JvKAwf4LO/ATrfnR0fXp8aE14eGxFenRgZ3vMev/E+nn91ckzoOD4qdJzQQDguvKYNnfRxB0D1Le3X"
    "CPi3LxdwnBf+AkD9K0DYzxp0OrnHSxSeVyo8F1krerKdn8RxSnjDO77/fGb4Df6ukect7/kWBem3y5PCn65Npb9mJLqh5yRz"
    "HCW37YyGA9ZeHM+p0cird6f9kCmyvnezxhF4QgN8u1YlAt5bDcA3uX3KeTUpvLs+K/z9x0Xhn3dWhP/74drw/zzdGP7nybrw"
    "3/eXh3/cXhINgX+/tSz89eay8KeflgD+F4X33y0Kb60Gf2FReHNuCfxqIWtuNjyLuaFXAs9TZrxhbn1gTv7j2yXhr4D8t7RT"
    "w5eKokZcx0py3N5cmcN7oDzSX3+9PjP840va9SX9en0yCs2E8KfPx9O/k8I/v58R/ueXueF/bs7l8/Twj68mhX98PTn81zdT"
    "wn99PYU+Gw8PHRM+XB0f/v7VtPDPH7nuxwXhH99pzNPoRn910fvPZ9DvyCGO73hu9l16x/x7Q187Pm+v8l2F9JoeXCqRKNEW"
    "hjgFf+DYocHuy3nhN+jtddYT42m+MY2rr1VYWX/OVfmlmyeN8Jj2sxO5t8/0Wbz/RRRh5rZesq+ZF68Z19fMSz1n2/SIYaz1"
    "QO3Q6Mu8bWN8laV1B0dFymRsxvM0iNUix+Qv5i71qDFQI4I8XpLHG9Iqv3F+uN4r9huyOjo0snYyrzLXVjK4syaR03paO8Ya"
    "NcrFYLuGwPf0+BoejVktXXzHDYi3KOHvHFvoNf9VJvlf21aOLC5BHpTsMPUDuHHr2FC0VaMK+Ak9pHCzxhb4PDhQnGL4qBtQ"
    "jcfG0PaJ9BG8jPkjb68ACxWCFQs2pjQfhVs0vmiI0lNtYMjfNCDkbeiXjDLw6lLwuTy54Qg8T88msL1ysYTzpqx4AabPA7cX"
    "cJ9KsKk4x6gB+1KDTDQMbTNUH2wCltLjPXqHc130xtQQy1GyiISFOrJiIX4u6fK08bOpUQyJzNncK1Iun/O39uHa/qF4F+9v"
    "2pR9Q6MXYtHOASFnE3rUhu7h2Uf0nHP5Wy0owntuG4g+NgC9rF94urFvpOhxh8yMBV9MVbDaXKQpUsZChc/RI5/rAIA+ln7r"
    "hj7SI0aNeM6iTQVbxJDgcvTDJ0bTrNWrB1y+dTDt594b+sZQQsMK3Zi3jzQ8VoLbKvePZ56MSUWgkP1x053+y2XcChhbcxQ/"
    "22YkC//dOxR9Azl5nH6EV5UcQqc8QJ9FGoCe0J+j3n8DQ/WJoaHp7KjwEh7RflH8hoylr8zLWARW0YuukvlciwyQ/Ow5w2sN"
    "Wddr1RD/aj3IwKr+rjeraQHE+noAluzSCAqBPwzzLUHPMf3BC3Tn/M3DmSc6EwyLjgW56Om59KU5Ae2HfOchuoOeVeZ61Ju0"
    "tiuSQ89Di32k9C6sX+a1HnUx7yBtiWkOaEeqEm26gtTOlM9RMh0G+hq60ZMNvdDJ+6CjMF98Dv+V1//+Xrxj9m7F6HdeY0oD"
    "z6V70hY++78KdMuUUkZcnKq/Wzm/zDQt6BYW9RLjpM0FcYGbUXoMK6vRWeCbr6/okQ2/uYgsOsO7HR8cKo8MDJVHB4fqY6k6"
    "dAP4oAM59xq55iZKO/9rQUa2IuclKwhXI6fKj4LBLeDD2FaeACvqcShP1UMc2etnDUU1GoxOIP/glxqQjEbwWEM/l3eFjdvH"
    "eoDa36bU+X28mROSXm/VXZER5tSOOc/BCuafNL++kWhGqamzRoeULl1Vygrt+Zs6ruR39fWU1x5dD/zmPbPc6RlluftL7X8+"
    "GwFiUcFSxqgEvlpBW82Has5086dLeoSawskNHqNPxNtuOLvx7GaEmxJx0wLe/gdp5FPfG8//TMfiJo0E/gfjtoBx3WR1o1FZ"
    "7SbhG7DJn75ZFP720/Lwt59XhA8/LAmvv5oXOr+YG15+AcZl7FqQi63Ix5dfgEW+nh/p5Y3ZoQn8VgeOUk62nDMf5+ToIfpG"
    "wzDHzqvojjFP60TwH0cwZMs5MBv4sTpW8h4VmsBPHcjm19y788as0MLcquOaCsZVb+F81kgB87WY96sAl1aCuY2WLTs5J1QY"
    "OXtqXig9YQq9OZGsZFyELm4R3Hx0nwJ0QKMhSg+N/9f/C/Q0yyqDgToGAAAAAElFTkSuQmCC"
)

_wood_tex = None


def wood_texture():
    """解一次内嵌木纹，返回 (宽, 高, RGB字节)；失败返回 None"""
    global _wood_tex
    if _wood_tex is None:
        try:
            _wood_tex = _png_decode(base64.b64decode(WOOD_TEX_B64))
        except Exception:
            _wood_tex = ()
    return _wood_tex or None


def make_texture_panel_image(master, w: int, h: int, src_w: int, src_h: int,
                             src_rows, spec: dict):
    """贴图版胶囊底（木头）：原图居中裁剪铺满 + 顶部清漆反光 + 底部厚度暗带"""
    key_rgb = _hex_rgb(KEY_COLOR)
    key_bytes = bytes(key_rgb)
    rim_rgb = _hex_rgb(spec.get("border", BORDER))
    deep_rgb = _hex_rgb(spec.get("border_deep", BORDER_DEEP))

    # 居中裁剪窗（cover）：按比例裁掉多出来的一边
    if src_w * h > w * src_h:
        cw, chh = src_h * w / float(h), float(src_h)
        x0, y0 = (src_w - cw) / 2.0, 0.0
    else:
        cw, chh = float(src_w), src_w * h / float(w)
        x0, y0 = 0.0, (src_h - chh) / 2.0

    x0p, y0p, x1p, y1p = 1.5, 1.5, w - 1.5, h - 1.5
    r = (y1p - y0p) / 2.0
    cx, cy = (x0p + x1p) / 2.0, (y0p + y1p) / 2.0
    half = max(0.0, (x1p - x0p) / 2.0 - r)
    sq = math.sqrt
    hf = float(max(1, h))

    def shade(sd, base_rgb):
        if sd <= -2.6:
            return base_rgb
        if sd >= 1.2:
            return key_rgb
        cov = 0.5 - sd
        if cov <= 0.0:
            return key_rgb
        if cov > 1.0:
            cov = 1.0
        edge = deep_rgb if sd > -1.0 else rim_rgb
        return _lerp(key_rgb, edge, cov)

    def tex_at(x, y):
        fx = x0 + (x + 0.5) * cw / w
        fy = y0 + (y + 0.5) * chh / h
        ix = int(fx)
        iy = int(fy)
        if ix >= src_w - 1:
            ix = src_w - 2
        if iy >= src_h - 1:
            iy = src_h - 2
        tx, ty = fx - ix, fy - iy
        i0 = (iy * src_w + ix) * 3
        i1 = i0 + src_w * 3
        p00 = src_rows[i0:i0 + 3]
        p10 = src_rows[i0 + 3:i0 + 6]
        p01 = src_rows[i1:i1 + 3]
        p11 = src_rows[i1 + 3:i1 + 6]
        w00 = (1.0 - tx) * (1.0 - ty)
        w10 = tx * (1.0 - ty)
        w01 = (1.0 - tx) * ty
        w11 = tx * ty
        return (int(p00[0] * w00 + p10[0] * w10 + p01[0] * w01 + p11[0] * w11 + 0.5),
                int(p00[1] * w00 + p10[1] * w10 + p01[1] * w01 + p11[1] * w11 + 0.5),
                int(p00[2] * w00 + p10[2] * w10 + p01[2] * w01 + p11[2] * w11 + 0.5))

    body = bytearray()
    for y in range(h):
        v = (y + 0.5) / hf
        dy = y + 0.5 - cy
        ady = abs(dy)
        if ady >= r + 1.2:
            body += key_bytes * w
            continue
        arc = sq((r + 1.2) ** 2 - dy * dy)
        o_lo = max(0, int(math.floor(cx - half - arc - 0.5)))
        o_hi = min(w - 1, int(math.ceil(cx + half + arc - 0.5)))
        if o_lo > 0:
            body += key_bytes * o_lo
        for x in range(o_lo, o_hi + 1):
            dxq = abs(x + 0.5 - cx) - half
            if dxq < 0.0:
                dxq = 0.0
            sd = sq(dxq * dxq + dy * dy) - r
            px = _lerp(tex_at(x, y), (44, 26, 14), 0.16)     # 整体压一点，白字才压得住
            s = 1.0 - v / 0.20                                # 清漆顶光
            if s > 0.0:
                px = _lerp(px, (255, 246, 228), 0.20 * s * s)
            d = (v - 0.76) / 0.24                             # 底部厚度
            if d > 0.0:
                px = _lerp(px, (26, 14, 8), 0.30 * d * d)
            body += bytes(shade(sd, px))
        tail = w - (o_hi + 1)
        if tail > 0:
            body += key_bytes * tail

    if len(body) != w * h * 3:
        raise RuntimeError("texture panel bytes %d != %d" % (len(body), w * h * 3))
    return _photo_from_ppm(master, w, h, bytes(body)), bytes(body)


def make_morph_frame(master, w: int, h: int, base_w: int, base_h: int, base_rows,
                     margin: int = 3, zoom: bool = True,
                     rim_hex: str = None, deep_hex: str = None):
    """用预采样好的照片行 + 胶囊遮罩拼一帧：中间段整块拷贝，只有圆头要逐点算

    base_rows 是 h0 高那种胶囊的**成品像素**，外圈 1~2px 是描边 / 抠色。

    zoom=True（默认）：照片跟着胶囊等比放大 —— 取底图居中 (base_w/z, base_h/z)
    区域铺满 w×h（z = h/base_h），所以展开时画面是「放大」而不是「拉长」，
    取景窗本身就排除了底图外圈的描边/抠色，不用再躲 margin。
    zoom=False：把 [margin, base_h-1-margin] 整段拉伸铺满 h 行（老做法）。
    rim_hex / deep_hex 不传时用主题的描边色；木材质要换成木色，否则一圈黑边。
    """
    key_rgb = _hex_rgb(KEY_COLOR)
    key_bytes = bytes(key_rgb)
    rim_rgb = _hex_rgb(rim_hex or BORDER)
    deep_rgb = _hex_rgb(deep_hex or BORDER_DEEP)
    x0, y0, x1, y1 = 1.5, 1.5, w - 1.5, h - 1.5
    r = (y1 - y0) / 2.0
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    half = max(0.0, (x1 - x0) / 2.0 - r)
    sq = math.sqrt
    lo = max(0, min(base_h - 1, margin))
    hi = max(lo + 1, base_h - margin)
    span = float(hi - lo)
    if zoom:
        z = max(1.0, h / float(base_h))
        bw, bh = base_w / z, base_h / z
        ox, oy = (base_w - bw) / 2.0, (base_h - bh) / 2.0
        xs3 = [min(base_w - 1, max(0, int(ox + (x + 0.5) * bw / w))) * 3 for x in range(w)]
        ys = [min(base_h - 1, max(0, int(oy + (y + 0.5) * bh / h))) for y in range(h)]
    else:
        xs3 = None
        ys = [lo + min(int(span), max(0, int((y + 0.5) * span / h))) for y in range(h)]
    body = bytearray()
    for y in range(h):
        sy = ys[y]
        rstart = sy * base_w * 3
        dy = y + 0.5 - cy
        ady = abs(dy)
        if ady >= r + 1.2:
            body += key_bytes * w
            continue
        arc = sq((r + 1.2) ** 2 - dy * dy)
        o_lo = max(0, int(math.floor(cx - half - arc - 0.5)))
        o_hi = min(w - 1, int(math.ceil(cx + half + arc - 0.5)))
        m_lo = max(0, int(math.ceil(cx - half - 0.5)))
        m_hi = min(w - 1, int(math.floor(cx + half - 0.5)))
        sd_mid = ady - r
        if o_lo > 0:
            body += key_bytes * o_lo

        def arc_px(x):
            """圆头里的像素：够靠内就照抄照片，只有 2.6px 的边带才画描边

            以前这里一律返回描边色、cov 还被夹到 1，等于把两侧圆头整块刷成
            深色 —— 展开时圆头半径变大，看起来就是照片左右各缺一块。
            """
            dxq = abs(x + 0.5 - cx) - half
            if dxq < 0.0:
                dxq = 0.0
            sd = sq(dxq * dxq + dy * dy) - r
            if sd <= -2.6:                        # 圆头内部：照片
                o = xs3[x] if xs3 is not None else x * 3
                return base_rows[rstart + o:rstart + o + 3]
            if sd >= 1.2:
                return key_bytes
            cov = 0.5 - sd
            if cov <= 0.0:
                return key_bytes
            if cov > 1.0:
                cov = 1.0
            return bytes(_lerp(key_rgb, deep_rgb if sd > -1.0 else rim_rgb, cov))

        for x in range(o_lo, m_lo):          # 左圆头
            body += arc_px(x)
        if m_hi >= m_lo:
            if sd_mid <= -2.6:               # 直段整段是照片
                if xs3 is None:
                    body += base_rows[rstart + m_lo * 3:rstart + (m_hi + 1) * 3]
                else:
                    body += b"".join([base_rows[rstart + o:rstart + o + 3]
                                      for o in xs3[m_lo:m_hi + 1]])
            else:                            # 这一行压在上下描边上：整段同色
                cov = 0.5 - sd_mid
                if cov <= 0.0:
                    body += key_bytes * (m_hi - m_lo + 1)
                else:
                    if cov > 1.0:
                        cov = 1.0
                    edge = deep_rgb if sd_mid > -1.0 else rim_rgb
                    body += bytes(_lerp(key_rgb, edge, cov)) * (m_hi - m_lo + 1)
        for x in range(m_hi + 1, o_hi + 1):  # 右圆头
            body += arc_px(x)
        tail = w - (o_hi + 1)
        if tail > 0:
            body += key_bytes * tail

    if len(body) != w * h * 3:
        raise RuntimeError("morph frame bytes %d != %d" % (len(body), w * h * 3))
    return _photo_from_ppm(master, w, h, bytes(body))


def _png_bytes_rgb(w: int, h: int, rows) -> bytes:
    """逐行 RGB 字节编成 PNG（淡入淡出的过渡帧用）"""
    body = b"".join(b"\x00" + bytes(r) for r in rows)
    return _png_pack(w, h, 2, body)


def _png_pack(w: int, h: int, color_type: int, body: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(body, 6)) +
            chunk(b"IEND", b""))


def _blend_rgb(a: bytes, b: bytes, t: float) -> bytes:
    """两张整条底图的线性混合（整数运算，避免每字节浮点乘）"""
    n = len(a)
    ta = max(0, int((1.0 - t) * 1000))
    tb = max(0, int(t * 1000))
    out = bytearray(n)
    for i in range(n):
        out[i] = (a[i] * ta + b[i] * tb) // 1000
    return bytes(out)


def _rgb_photo(master, w: int, h: int, body: bytes):
    """一整帧 RGB 像素 -> PhotoImage（淡入淡出的过渡帧）"""
    rows = [body[i * w * 3:(i + 1) * w * 3] for i in range(h)]
    return tk.PhotoImage(master=master,
                         data=base64.b64encode(_png_bytes_rgb(w, h, rows)).decode("ascii"))


def _scan_photos():
    """扫描 轮换图/ 目录，按文件名排序返回 PNG 路径（Tk 只认 PNG/GIF，用 PNG）

    exe 版优先读「exe 旁边的 轮换图」，这样用户想换图直接往那儿丢就行；
    没有就退回打包进 exe 里的那份（sys._MEIPASS）。
    """
    for base in (APP_DIR, RES_DIR):
        folder = os.path.join(base, PHOTO_DIR)
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        out = [os.path.join(folder, n) for n in names
               if n.lower().endswith(".png") and os.path.isfile(os.path.join(folder, n))]
        if out:
            return out
    return []


AVATAR_B64 = (
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "/tUBDPzQCH7+1RA3AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAP/MAAD80Qla/NEm7/nQEtH/1wklAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAA/dIMB/rSGsL97Zf3+eiK8fnQFM390wI3/9kAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAB"
    "DQ0EAePhLA7Y1yc/z8wiQ+jdJhQ7NQMCAAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAP/XBwX41Ap/8N1K8f794f3//fn/+euW8vTWPPL60hS1/dcSJQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAATgzBwLr3TJC+eosyvjpJvr45iP7++oq1vLsOlRcWxgEAAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAADJwDcC"
    "m5caD/bnLCXv5x420ckfRM7BJEXr3CY38+YnJqCYDBHBwTYDAAAAAQAAAAEAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAD/2QoF+NINhfLbQe38+sn6//36///9/////vn//vvM/PrgTPP6zhKYAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAEAAAAC2MswJvvkK+X+3R7//t4f//7gIP/95CL/+e4t8NfULDsAAAAFAAAAAwAAAAEAAAABAAAAAQAAAADEuhwV"
    "7eQnXvHnLKP37i3W/OMk6vfmKfPz7Tj5+vFN+fzwV/T88Vbq+O9O2fTtV6bt6ERitqwjGkM/DAEAAAACAAAAAQAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP/XBx790Bbf/PGg9f/+8v///f////3////+9f757Iry+tIl0fzTGDAAAAAA"
    "AAAAAAAAAAAAAAABAAAAAgAAAAPt2iSP/t8g//7eIP/+3x///uAf//3jGf/85SD/6uQ3rwQCAAMAAAAGAAAAA1NNEgLj2jIe"
    "6+YiiPrpIuX95Bz8++Av//jkQv/88YH//vjF//396f/7/vD/+//w//7/8v///fD///vr//79zfz495/p7e1zj+Liah9hXA0D"
    "AAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA/9UMBP7WDmf10RbY8dxf7/z3y/r//vv/+u6m9frPE8r/1Aow"
    "+dIEfv7WCkL70xIBAAAAAAAAAAEAAAAEAAAAAuvZG8D83B///tof///bHv//3B7//+Ac//3hI//47TLWMCQFCAAAAAqLhgQL"
    "+O82afnmKeX95Rz/++Ec//feVv/99Kz///zn//7++//+/vz//f/+//z//f/9///////////9/////vz///78//3+/f/+/+b/"
    "9vWy5/X1kHGvtlgOAAAAAwAAAAIAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP7lGQ/4zQ9+9to+6/76t/rx3ELu"
    "+9IDUvvSEG352kDx9dMt5fjWC1j/2gcJAAAAAgAAAAUGAAAG5tomqfbcGv/92R3//9od///aHf//3hr//OEe/+3kLNqQhRoW"
    "rawoG/TnJqH75CP7/t0c//jfKv/67X3//v3j//39+//7//3//v/4///+8/////n//v79//z////+/v7////9////+////vf/"
    "/f7y//vvtv/vz3f/+vXE/PX4r7C8w20WAAAABAAAAAOCchED7eYdJenoG0/t6yJM6uIlGyAgEAIAAAACAAAAAfrvIwX73B18"
    "9do56/PYFrz70g1A89Ms1vvyt/j68a/29Ns57PzVCIwAAAACAAAABgEAAA3BuSlM+OYr/PzXHP/+2Bz//tob//7eGf/84R3/"
    "9eAm/uzaK7fw3ya9+eMk/v3gIv/13y//9u+W///+8f/8//v//P/5//7++v/w15j/8NV2//veqv/89Nv//f3p////+P///v7/"
    "/v7+//z73f/x03H/+Lck//LWc//+++z///3w//HzxcSzvGgdJycHB+zsLYb99SLt/vMf+v3yI/r88yLi/PssXDs7CwQAAAAC"
    "AAAAAezgPQX31x1G9NkSG/zUC5r741/0//zc/v/+5v746Fvv99YFoQAAAAIAAAAHAAAADxsSAxXazjKE+OIs9PzeJv/73yb/"
    "+OYt+PnoJ/v83SP//9oY//vdGv/73Rz//tsf//vul////fv///////z////8/////f/9//rkvP/2ynD/8L5E//a3Iv/ttDP/"
    "8uCt///9/f/8/v3/9/PN//C+T//2sSX/7LdK//PqwP///vr//vz6//Dyu8Ps4C18/PIh/PzvFv//7xz///Ae///xHv/99h/0"
    "4t8mQQAAAAUAAAADAAAAAQAAAAAAAAAA/dUOM/zMFcL82VXu/PGR9frPCMP/1QQTAAAAAgAAAAYAAAoOBQAAGhULAB+mmiZQ"
    "wbg7lb61OpuUiCJktagmdPneKvD/1xX//9kZ//vbIf/35mD///3s///+///+/////f////7////+/////v77//vyyP/11nH/"
    "8rgw//bLcP/88Nn//vv9//3+/v/9/fX//fbZ//3zzf/446v/+/bT//3//f/+/v///v3o//bqQ/z47Bv//O4f//7uH///7yD/"
    "//Ag//3xHP/x7y6rTU4OCAAAAAUAAAADAAAAAQAAAAAAAAAA/9QPDPfQEaTx1yLh/NADSgAAAAAAAAABAAAABAAAAwsBAQAV"
    "AQIAIQABACoBAwAsAAEAMwIDADefmyFh+N0u9//XIP//1CD/+tgx//z40P/9//7///7///z////+///////////////++uv/"
    "6MFa/+/NW//677j//v3x//758P/t36///v3q//zty//31qL//v7+//z////8//3//v7+///+/P///uL/+e05//ntG//86yb/"
    "/uwj///uIv//7iL//fAa/+zsK+SLjh8QAAAACgAAAAQAAAACAAAAAAAAAAAAAAAA/tUHC/zVCyn/0QUDAAAAAAAAAAEAAAAD"
    "AAAACAAAAA8AAAAYBQAAIQMAACgABQAxKywIM+bZL9D82iP//9cg//7TIv/75Wn////5//7//f///////v////7////9////"
    "/f////3++//8+ub//v3t///++v///f3///37/+rSgf/ozWP/6MNn//vktP///v7////////+/////v////7+////5v/z7D//"
    "/ewb//7rHv//7R7//+0f///uIP/+7iH/7est7nNyFhkAAAAPAAAABgAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAQAAAAIAAAAFAAAACQAAAA8BAAYVAgAAHAEBASG7sCJk99wj+/7XIP/92Rj//Nck//70sP///vn////+////////////"
    "/v////7////+/////P/+//3//v/+/vz///78///+/P///f3///7u//fsrv/78Mr///v1///+/////v////7////+/////v//"
    "//72//b1jf/75yL//esf//7tHf//7R7//+0e//7tIv/t6i3ucG0VGwAAABMAAAAIAAAAAwAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAQAAAAIAAAAFAAAACAAACg0AAAESKygEFunWJbP+1Bn//tUb//vaE//52zT//fze///+/v//////"
    "///////////////////////////9//7//v/+/////f////3////8///+/P///v3//v/8//7+/f///f////7////+/////v//"
    "///////////+/////v/n//vva//96ST//+od///rHv//7B///+si/+3oLe5sZRUcAwADFgAAAAoAAAAEAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAIAAAAEAAAABgAAAA2voR4f99so6f/TIP//1R7/+9ga//jbPv/+/eL/"
    "//7+/////////////////////v////7///////v//f/+//z/+/7z//784v/9+cD/+/iv//r3xv///O3///v8///9+////v//"
    "/////////////////v////3////8//////3X//znPP//6Bv//+kf///qH//+6yL/7OY53lFKFhoEAAAXAAAADAAAAAQAAAAB"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAIAAAAEU0wHCdnCKWz82yn9/9Qh///UIf/91h//"
    "+dw////93/////v////////////////////+/////f////3//v/0//370P/68HL/++Y1//niIv/44h3/9+Qi//TsTf/8+r3/"
    "///0///+/////////v////3////9/////P////z//////uX/++hD///nGv//6B///+kf//7vIP/f2SunDgoFGwAAABYAAAAM"
    "AAAABAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAsnBJBns2i2Q+toe+f7XHv//1R//"
    "/9Uf//3WH//53ED///3f////+/////////////////////7////9////+f/8853/9+I9//3lI//85x7/++Yk//vnIv/+5Rr/"
    "++Ya//XnTP/++tP///7+//////////////////7////9/////f/////95f/750L//+cc///nIf//5yH++u8o966rIVUDAAEj"
    "AAIAFQAAAAsAAAAEAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAS0oAgPt2i44+uIuzP3XI/7+0hn/"
    "/9Qe///UH///1R///NUf//bZNf/++9v///39///+/v/////////9////+v///vb/+/Od//zhJ//94x///+Qf///lHf//5CH/"
    "/uUc//7kGf//4x3//eEj//zuhv////n///7//////v////////////7////8//7//f3T//njOv//5B7//uUf//3wIv3b2TGh"
    "GxkGKwAABiEAAAATAAAACgAAAAMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAKBgRUE+e0kYPvgJ+7+0Rr/"
    "/9Ea///SG///0x3//9Me///UH//80yH/9NQj//3ztv///Pr//v7+//////////3///74//r0tv/04Cv//uQd///kHv//5B7/"
    "/+Qe///kHv//4x7//+Mc///iIP//4h7/+uxr////9v///v/////+///////////////9//7/+P/996r/++Ep//znHP/57SH+"
    "4NwztTEuCzECAwQrAAADHAAAABAAAAAIAAAAAwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACmY4JBfvrH2v74CD4"
    "/tAk///RHv//0hv//9Ed///SHv//0x7//9Qf///TIf/80h///ORz///++f///////////////v/++9j/9+ZO//zlGP/94h3/"
    "/uIe///hHv//4R7//+Ee///hHv//4hv//+Eg///fGv/66mj////1///+/////v7///7////+/////v7///7w//7reP/+4hz/"
    "8u4h9cvLMZ0WFQUxAgEEMgAABSQAAAAXAAAADAAAAAUAAAACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACwjAAPu3CFa"
    "/N0e8/7SG///0SP//9Ie///SHP//0h3//9Me///THv//0x7//9If//7SHv/4zzT///rh//3//v/9/////v/2//vsiv/54hv/"
    "/uIc///gHv//4B7//+Ae///gHv//4B7//+Ae///hHf//4CD//90a//zpcf/+//j//v///////v/+/vz//P/+//7+/v//+9H/"
    "+uA7///pHv/CxCCUDQsBNQIBAjQAAgEpAAAAHQAAABEAAAAIAAAABAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "1MQlH/jXKuH/0xz//9Md///THv//0x7//9Me///THv//0x7//9Ie//7QHf/90h3//NUX//zVIv/64X7//v/7//7//f/+/dX/"
    "/N85//3dI///3iX//98f///fH///3x///98f///fH///3x///98g///eIP/+3SP//vGZ//3//f/9/////v/+//3//P/6//b/"
    "/v7u//bpdP/85Rf//O4k+6GhJWoFAAI1BgAFLAIABiAAAAAVAAAACwAAAAUAAAACAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAC7shhh/top/v/UHv//0x3//9Me///THv//0x7//9Ig///SIP//0iD//9Ef//7TG//81Bj//dUW//bRHf/47KD/"
    "//31//71pv/73xf//Nkl//3cI///3B///9wf///cH///3B///9wf///cH//83x3//t0c//feOP/9+c3//P/+//z////9//3/"
    "///+//798v/58ov/9uMn//vhHf/x6SzrYWEXQQEAAC0BAAIhAAACFgAAAA0AAAAGAAAAAwAAAAEAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAL+0HlD83S38/tQd//7UHf/+0h3//9Ig//7RH//+0h3//9Qe//7THv/+0SD//tIc//3TGv/80xz/"
    "/c8j//PPNP/78qT/+epo//vcF//93Bv//t0a///bH///2x///9sf///aH///2h///9sf//3eIP/82xn/+Ohn//z97P/9//v/"
    "/f/8//7//////vn/+/Os//bcKv/+4CD//OQk/9/aL7oODQIrAAABJQAAABgAAAAOAAAABwAAAAMAAAABAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAal8TFeXWM5r63ib3/uAn///dJv/+3Sr//dss/vbTKfTpzCfc9NQg+v3RIf//0R3/"
    "/tIc//7SH//+0SL//tEj//zTLP/92i7//dof//7bH///3B7//toe//7aHv//2R7//9ke///ZHv//2R7//9si//XaJv/998T/"
    "/v31////+f////b///7q//vyk//33Tj//9wk///fI//56yj8p6AjagIAACoAAAAeAAAAEQAAAAkAAAAEAAAAAQAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEAAAUIRgEG4VzEzyjkSprp5UrfJWGJnN6bBhfSDoLSDUmBj7i0TvG"
    "/NYc///RHP/+0h3//9Id//7SHv/+0h3//dEd///XIf//2R///tke//7YHf/+2R3//tke///ZHf//2R7//9ge///YHf/72hL/"
    "9el8///88////Pv//f73//z4wP/25l7/+9wi//7gG//+3yX/+eEb/+feOdEcFwItAQAAJQAAABgAAAAMAAAABQAAAAIAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARIAAAQdAAAAKgABAC8AAwA0AAABOQAAAjwCAAA+"
    "AgABPYh3H1b54R70/tEW///RHP//0Rv//9MZ//7TGv/+0xr//9cd///YHf/+2B3//dcb//7YHf/+2B3//tgd//7YHf/+2B3/"
    "/9cc//3eQf/++83//vrb//vypP/x5GL/8tYp//7aG//+3Br//9sg//3aH//15Sr4oZckWQMCAC0AAQAfAAAAEwAAAAkAAAAD"
    "AAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACDgAABBYAAAAgAAAAJwABACsAAAIu"
    "AAABLwAAADAAAgAzAgEALcrDJof73hz+/88g///RG///0xP//9Ee///THv//1R7//tYc///XHf//1x3//tgd//7YHf//1x3/"
    "/9cd///XHf/+2Bz//uBF//vbUf/41jH/+dUf//vVG//+1hr//dgb//rdGv/83SD//OQo/c3HL5UOCgMtAAMAKAABABoAAAAP"
    "AAAABgAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAJAAAADwAAABUAAAAa"
    "AAAAHgAAAB8AAAAgAAAAIQACACUBAAMrJSEHKtjGKqj73SH//dEk///RHP/+0h///9Mg///UH///1h3//9cc///XHf/+1x3/"
    "/tcd///WHf//1h3//9Yc///WHP/81hr//NUZ//3XGf/91xn//tYb///VG//91xz/+t0d//flLP/g1z62MysLMwQAAy4AAAAh"
    "AAAAFAAAAAsAAAAEAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAUAAAAI"
    "AAAACwAAAA8AAAARAAAAEgAAABIAAAAUAAAAGAAABh4AAAEpJB0HK9nKKqX82ib8/tAd//7SHv//0yD//9Me///UHP//1Rv/"
    "/tYc//7WHf/+1Rz//9Qc///UHP//1Bv//9Qc//7VHP/91Rr//tcZ//3XGP/+1hv//9Ub//7XHP/54Sb+3thAsyojCjUDAAMz"
    "AQACJgAAABkAAAAPAAAABwAAAAMAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAgAAAAMAAAAFAAAABgAAAAcAAAAIAAAACAAAAAoAAAAOAAAAFAAAAB0CAAMpIBsKLM28M4n32Sb2+dYa//7SIP//0R7/"
    "/9Mb//7UHP//1B7//tQc///UHP//0xz//9Qc///UG///1Bz//tQd//3UHv/+1h3//tYc//3WH//72R7/+eIu+NHGNZwdFAU0"
    "AwEDNQAAACkAAAAcAAAAEgAAAAkAAAAEAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAQAAAAIAAAACAAAABAAAAAcAAAAMAAAAFAABAB8AAgIjk24YSsmfFOzpzS7t"
    "/tcp/f7SHP/90xv//dIb///THv/+0xz//tIc//7SHf/+0hz//tMb//7SHP/+0x3//tQe///VHf//1SL/+t0h/+TZLNigmyxp"
    "FwsFNgcAAzUBAAMrAAAAHwAAABQAAAALAAAABQAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAgAAAAYBAAAMXEUJFc2fFnjhrxfu"
    "t5UToE86CjitkSp458ww0vvcJ/j81h/+/tQd//7SHf//0R3//9Ee///RHf//0hv//9Ed///SHf/+0x3//dMb//vgL/q3qhuG"
    "LSYLPQQABTkDAAE0AwAAKgAAAB8AAAAVAAAADAAAAAcAAAADAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAA9GkEyDrvxyt"
    "8b4W48uXFWYSAAAcBwABMAkAADQTDAA2fGkUV9/BJ7f+2R7//9Ic///RHf//0R3//9Ed/v/RHP//0R3//9Ma//7UHP/52yP9"
    "y7ozoA0IAzoHAAQ5AwAEMQAAACgAAAAeAAAAFQAAAA0AAAAHAAAABAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAANq5MgH0yRdC"
    "+MgX1fHNE8TQrSYzCgMAEAUAABoBAAAjAgEBKwAAADRsYxw+7ts53vrUHf/+0hz//9Ib///RHf//0R39/9Ed///RHf//0Rz/"
    "+9kh/+HXNb4zLQo9BAAAOAIAAC4AAAAlAAAAHAAAABMAAAAMAAAABgAAAAMAAAACAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD//0AA"
    "+LoOOfq9B+z0zBqStqMQEwAAAAUAAAAKAAAADwAAABYDAwMTBQUBGdbGM4/93Cb/+9Qg//7SHP//0hz//9Ed///RHf//0R3/"
    "/9Ef//rVJP/p4TnSUEwTOwEBBDYBAAAtAAAAIgAAABkAAAARAAAACgAAAAYAAAADAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA0dGLAQAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAP//AAD10BUT+MIHO/zQIwIAAAABAAAAAgAAAAQOHxYHVdCULWrbpLhhyoOB588px/7TH//80xr//tMb///SG///0hz/"
    "/NIf//7QIf/72CL+5t8w0Tc3CTYDAAI2AAAALAAAACEAAAAWAAAADgAAAAgAAAAFAAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD392wJ//8kAQAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAP//IQH90IQa/KbbYu+36C0AAAABW8uFBFvolltX6ZvkWeed/FvKfYzr0B+//NQX//7RHf//0hz/"
    "/9Ib///SG//90h3/+9kn/dzQLrtBQglABQQANwAAAiwAAAAhAAAAFwAAAA4AAAAIAAAABAAAAAIAAAABAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAIAAgnS8I+akw7b7oc/w5ajCOFD4mg1Q+JWPRuiG91DskPFX55xwHU0yEt3QJmf54R38"
    "/s4j///RHf//0hr//9Ub//rdMffKuy+ULy0LPQMBBTgCAAQtAAAAIgAAABgAAAAOAAAABwAAAAMAAAABAAAAAQAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "//8zAQAAAAAAAAAAAAAAAAAAAAAAAAAA/89+AtKNsD3YjN/S1InZ2seXqD577nA7QO53ukHxf/5U8IjRU+OIPAwnFgcGAwAR"
    "R0MHFdvJIZz90ij//NQj//jbM/TeyzO/i3YiVAcGAjUCAQE2AgEALAAAACEAAAAXAAAADwAAAAcAAAAEAAAAAQAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAPnIfRnujKuD6HrV4sWE3IpmeKgbK6Vvj1Xtcf5D83P6QvN6qGH7nBMAAAAB"
    "AAAAB1lYDxHk0DBx3MMU7eC3Ef7PtSjBaVsYTQYEAjIBAAI5AAAAMgAAACoAAAAgAAAAFgAAAA4AAAAIAAAABAAAAAEAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP/nggH5qo5B63GxxOhoxenWfdBWN06dBjLAmG8/8Ij8PO591FHkeFOL+XAU"
    "xsYAAAAAAAHGuxca7Noppu/MGfvmyBb20K8fji0jBSwBAAAzAAABMwAAAS4AAAAmAAAAHgAAABUAAAAOAAAACAAAAAQAAAAC"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD//wAA6ZeFCuNascHsXbnP9ZyeP2KVbwIOaY8EIqyTQTnoh34yvnob"
    "AGlLAQAAAAD+/jsD7NUVOffYHNLzyBr+8dQm4smyJFQbEgQaBAAAJQMAACYDAAElAgACIAAAABkAAAATAAAADAAAAAcAAAAE"
    "AAAAAgAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD2toID5oF8LfSuexP//4ADRWdUCB5hpQQla58K"
    "AAAAAAAAAAAAAAAAAAAAAO/RKCX9zAzs+sQQ/PXWIberoxwdBAAADQAAAhMAAAAWAAAAGAAAABcAAAATAAAADgAAAAkAAAAG"
    "AAAAAwAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP//dQRljk0D"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAvrJXN/rFCl3zzAdp888SDAAAAAQAAAAHAAAACgAAAAwAAAAMAAAACwAAAAkAAAAG"
    "AAAABAAAAAIAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "//9VAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABSYz4C275BAf/VKgAAAAABAAAAAgAAAAMAAAAEAAAABQAAAAUAAAAE"
    "AAAAAwAAAAMAAAABAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD//wAAAAAAAAAAAAAAAAAAAAAAAQAAAAEAAAAB"
    "AAAAAQAAAAEAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAA=="
)

AVATAR_PX = 96                 # 头像位图边长（与 base64 数据一致）
AVATAR_D = 30                  # 条上显示的逻辑直径
AVATAR_CX = 34                 # 头像圆心的逻辑 x 坐标（胶囊左端加长后右移 16，屏幕上位置不变）

# 收起后显示的小图：用户提供的蛋仔派对横幅，裁到内容 + 圆角遮罩，
# 直接以 PNG base64 内嵌（Tk 8.6+ 原生可读），四周已在生成时压成抠色。
MINI_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAbcAAABwCAYAAACdDT5TAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAA"
    "DsMAAA7DAcdvqGQAAP+lSURBVHhe7P0FgFfV3v2PK13DMN1JDN3dJYp0d8cMEwzd3d1ddly7EWxFQEVUQELEvvcaKHYyrN9a"
    "733OzIDo9T7P8//W/x5c7n32qX0+nzP79Vm7zjX/Wf6z/Gf5z/Kf5f/d5dKlS7iUcwngf1Dox02K+2ncT8FFt+4d/p/lf8ei"
    "L8xkX4oX974k90X9G7Jjc66Qv12n8+Pa72ry9v8j5T/+T89zFeUe490a0/Tw/X675Lb7umy/fGm58h7kq+nK4/LOn+/zMfnr"
    "Ls0/1p0n57Lz5Z43N7/51q9Mv1L+sVfub6H32Wj9d/qjdMo/x2W62v5+Wv7r5I9fLv5P/7n1q16DUrop/2dJXbbNKfdzk66y"
    "XbpsnyuU/zu47Pjf5SVf2hVSYWjx/PvmP8biec9BfuXP22V5+Ve68nqWl3yfuZdm57wizN3nd+Iu+bcrruO8MC//V96Lv35l"
    "mh/Pp9xr5emye7Zs5g//hS47Ni/t8nPmxXMkfz9Pf3XJPY93nJ3Hu0/9PXvF73+W/4nFPljvg86T/0Xkl0v/fZqf7sfz68r9"
    "/f2uXP+jff+FlMff5fN/Xn7Bk1sAmWz18uv/W3nhOezf1bb9ia685pX6V9tNXv7/UH9luxPXvER/258rL4P5DjXlv6aL//k+"
    "V9t+NfnHuPy6+NXktv+1c/4rXT2f/955/fxeqcu3/5Vzun3yH/tX9EfXzL+Pn5an/Pfqy+0nXb5vnq7c58/2d9t+f+4/uqaU"
    "d9zvz5dfV9v+R8f45+P1/p0l33G/l3dugx118eJ/YPfvLJcuer+GLjmouU/V+2D12XvruYsl/oH+ZLna7v9TunK52j6X6cqE"
    "fNEr5Uf8j8GXv1wt7bKE/Dv8qfzIFcn/QrnL1TZK3nK1Tf+W8q3ki16mP13+4s7/YrMt+U+TX/5ytW355S9X25Zf+ZerpedP"
    "y5/uJ1z5zPjKv1xt+7+Sv/xRur9cln6VHfMn+clXpl1NV0u8SpLpz5ar7f9X5C//Ku3P0v9dXW256j5/tPMfLflOYEG+eF6a"
    "BzlPcope8f2f5crFt9P2QeV+aPo0/7P8Z/nP8p/lP8t/d8kPo7+iv7po18uO/Q/o8hza5XXD/ofllPvTgfKjfsQ/xq0rSfu4"
    "/bR4yV6a988/7qr/vH3tXPmO99e9NC15+yvdrfn/9N/lYqrto1Uvnv+Y3Lhb/O22d/64/8/2V4on/s/tlz/04t5efvyyf35a"
    "/m3a3Y5wx7uYdy5GTbZuybnpuXH75+1n6wy9bVosUHp+2R7/ryzujt29+febm2rpbs1Po/g/kxf3l7xt/vnyH28b9J8pX+Ty"
    "eO5+V55Dyb9P/yuy0/7u+CvW9e+KuI6zwE832Yk8+ed1odvf2887R966224L1y2ef3uu8p1Dsn/+7vnSKSVacEW6ky70R9uc"
    "Ltuuf/nPZ+tOSrw8zQ79H1n8a1x2HU+//PwzPvrwQ7xy+DCeePxx3HXXXbj55ptwy803464778Ljjz2GgwdfxnvvncMPP3x/"
    "2bG++D8X5lu85Mvu0cr1/3+EnLvxnFyo/fGS78PKlY5zx17kOb7/6Td88M8LeP3UJzhw9D08/9pZPPPqWTz9ylk8dfgdp0Nn"
    "sF86eBr7qCell532vnwKew9Ip/H4S05PMP7Ey2fwOLc/8fI7pscPvIPHTEynnqD2Sjxe59vHffcxvp/Xe+a1d/HskXzi+nNH"
    "zlIMLa7wLNOZR+b1qcNn8cRLpzydxF7T23jygHQyVzp/bv4PnmH+dX3lxeX5cepJnmv/4Xexn/e//5V3ef538bQ+D13nFX4W"
    "lK1rO/O6j9J96HgXuvt77KUzePTF0wzdZ/LYi6cYpxg++uJJPPrCSTzy/NsM37b0vfyMnjxI8fr7TIzzM1e4j6H7zPlZmd7G"
    "i0dO47Mvv+FzcDH3u/1/Y9F9XMKPP36Pxx65D3upp/c+hOf2P4LnnnoEzz/1KF546jG88PTjTk89zjSFjzGk9j+aqxdMj1AP"
    "cfsd1B7ucxNDar8XWhq1fze1k9dxenbfDjz75HZqG57duw1PPboZ+x/chH33Uw9sNu29fwv23rcZd9y8FTt3UNu3YPu2rdiu"
    "cLvWt2HHjm3YxW27mHbXnk144u6tPMd2Tztw3+3bsMc79vZdd+LePY/i/j2P4/6bnmS49/e6KU8P3vwkHrwln7j+EMOHbtmH"
    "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"
)
# 收起小图的抠色：用户在源图上把背景改成了粉色，这里按粉色洪水填充抠成透明，
# 再用这个源图里不存在的洋红做窗口抠色，避免把图案里的黑描边一起抠掉。
MINI_BG = "#FF00FE"


def make_dot_image(master, diameter: int, color_hex: str, bg_rows):
    """糖果球状态点：抗锯齿圆 + 左上高光"""
    ss = 4
    d = max(6, int(diameter))
    cc = d / 2.0
    fg = _hex_rgb(color_hex)
    white = (255, 255, 255)
    hx, hy = cc - cc * 0.32, cc - cc * 0.36
    hr = cc * 0.30
    rows = []
    for y in range(d):
        bg = _hex_rgb(bg_rows[min(y, len(bg_rows) - 1)])
        row = []
        for x in range(d):
            dist = math.hypot(x + 0.5 - cc, y + 0.5 - cc)
            if dist <= cc - 1.0:
                cov = 1.0
            elif dist >= cc + 0.6:
                cov = 0.0
            else:
                cnt = 0
                for sy in range(ss):
                    for sx in range(ss):
                        if math.hypot(x + (sx + 0.5) / ss - cc, y + (sy + 0.5) / ss - cc) <= cc:
                            cnt += 1
                cov = cnt / float(ss * ss)
            if cov <= 0.0:
                row.append(_rgb_hex(bg))
                continue
            col = _lerp(bg, fg, cov)
            hd = math.hypot(x + 0.5 - hx, y + 0.5 - hy)
            if hd <= hr - 0.8:
                hcov = 1.0
            elif hd <= hr + 0.8:
                cnt = 0
                for sy in range(ss):
                    for sx in range(ss):
                        if math.hypot(x + (sx + 0.5) / ss - hx, y + (sy + 0.5) / ss - hy) <= hr:
                            cnt += 1
                hcov = cnt / float(ss * ss)
            else:
                hcov = 0.0
            if hcov > 0.0:
                col = _lerp(col, white, hcov * 0.9 * cov)
            row.append(_rgb_hex(col))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=d, height=d)
    img.put(" ".join(rows))
    return img


_STICKER_CACHE = {}


def _sticker_data():
    """解码原图贴纸：返回 (RGBA 字节, 边长)"""
    if "raw" not in _STICKER_CACHE:
        raw = base64.b64decode(GEAR_STICKER_B64)
        side = int(round(math.sqrt(len(raw) / 4.0)))
        _STICKER_CACHE["raw"] = raw
        _STICKER_CACHE["side"] = side
    return _STICKER_CACHE["raw"], _STICKER_CACHE["side"]


_AVATAR_CACHE = {}


def _avatar_data():
    """解码蛋仔头像位图：返回 (RGBA 字节, 边长)"""
    if "raw" not in _AVATAR_CACHE:
        raw = base64.b64decode(AVATAR_B64)
        _AVATAR_CACHE["raw"] = raw
        _AVATAR_CACHE["side"] = int(round(math.sqrt(len(raw) / 4.0)))
    return _AVATAR_CACHE["raw"], _AVATAR_CACHE["side"]


def make_avatar_image(master, size: int, bg_rows, tint=(1.0, 1.0, 1.0)):
    """把蛋仔头像贴到胶囊上：逐行用该行渐变底色做 alpha 合成，tint 做负载色偏"""
    raw, side = _avatar_data()
    size = max(8, int(size))
    tr, tg, tb = tint
    rows = []
    for y in range(size):
        bg = _hex_rgb(bg_rows[min(y, len(bg_rows) - 1)])
        row = []
        sy = min(side - 1, max(0, int((y + 0.5) * side / size)))
        for x in range(size):
            sx = min(side - 1, max(0, int((x + 0.5) * side / size)))
            i = (sy * side + sx) * 4
            a = raw[i + 3] / 255.0
            if a <= 0.0:
                row.append(_rgb_hex(bg))
                continue
            fg = (min(255, int(raw[i] * tr)),
                  min(255, int(raw[i + 1] * tg)),
                  min(255, int(raw[i + 2] * tb)))
            if a >= 1.0:
                row.append("#%02X%02X%02X" % fg)
            else:
                row.append(_rgb_hex(_lerp(bg, fg, a)))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows))
    return img


def make_sticker_image(master, size: int, bg_rows, boost: float = 1.0):
    """把原图齿轮贴纸贴到胶囊上：逐行用该行的渐变底色做 alpha 合成，边缘自然过渡"""
    raw, side = _sticker_data()
    size = max(8, int(size))
    rows = []
    for y in range(size):
        bg = _hex_rgb(bg_rows[min(y, len(bg_rows) - 1)])
        row = []
        sy = min(side - 1, max(0, int((y + 0.5) * side / size)))
        for x in range(size):
            sx = min(side - 1, max(0, int((x + 0.5) * side / size)))
            i = (sy * side + sx) * 4
            a = raw[i + 3] / 255.0
            if a <= 0.0 and boost <= 1.0:
                row.append(_rgb_hex(bg))
                continue
            if a >= 1.0 and boost <= 1.0:
                row.append("#%02X%02X%02X" % (raw[i], raw[i + 1], raw[i + 2]))
                continue
            fg = (min(255, int(raw[i] * boost)),
                  min(255, int(raw[i + 1] * boost)),
                  min(255, int(raw[i + 2] * boost)))
            row.append(_rgb_hex(_lerp(bg, fg, a)))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows))
    return img


def _alpha_rows(raw, side: int, size: int, tint=(1.0, 1.0, 1.0)):
    """把原图缩/放到 size×size 的 RGBA 行：缩小用 2×2 盒式平均，放大用双线性，
    两条路径都能把边缘磨平（源图很小，直接最近邻会出硬台阶）"""
    tr, tg, tb = tint
    rows = []
    if size <= side:
        for y in range(size):
            sy0 = int(y * side / size)
            sy1 = max(sy0 + 1, int((y + 1) * side / size))
            if sy1 >= side:
                sy1 = side - 1
            span_y = sy1 - sy0
            row = bytearray()
            for x in range(size):
                sx0 = int(x * side / size)
                sx1 = max(sx0 + 1, int((x + 1) * side / size))
                if sx1 >= side:
                    sx1 = side - 1
                span_x = sx1 - sx0
                r = g = b = a = 0
                for oy in (0.25, 0.75):
                    qy = min(side - 1, sy0 + int(span_y * oy))
                    base = qy * side
                    for ox in (0.25, 0.75):
                        i = (base + min(side - 1, sx0 + int(span_x * ox))) * 4
                        r += raw[i]
                        g += raw[i + 1]
                        b += raw[i + 2]
                        a += raw[i + 3]
                row += bytes((min(255, int(r * 0.25 * tr)),
                              min(255, int(g * 0.25 * tg)),
                              min(255, int(b * 0.25 * tb)),
                              int(a * 0.25 + 0.5)))
            rows.append(row)
        return rows

    k = side / float(size)
    for y in range(size):
        fy = (y + 0.5) * k - 0.5
        iy = int(fy)
        ty = fy - iy
        if iy < 0:
            iy, ty = 0, 0.0
        if ty < 0.0:
            ty = 0.0
        elif ty > 1.0:
            ty = 1.0
        iy2 = min(side - 1, iy + 1)
        row = bytearray()
        for x in range(size):
            fx = (x + 0.5) * k - 0.5
            ix = int(fx)
            tx = fx - ix
            if ix < 0:
                ix, tx = 0, 0.0
            if tx < 0.0:
                tx = 0.0
            elif tx > 1.0:
                tx = 1.0
            ix2 = min(side - 1, ix + 1)
            i00 = (iy * side + ix) * 4
            i10 = (iy * side + ix2) * 4
            i11 = (iy2 * side + ix) * 4
            i12 = (iy2 * side + ix2) * 4
            w00 = (1.0 - tx) * (1.0 - ty)
            w10 = tx * (1.0 - ty)
            w01 = (1.0 - tx) * ty
            w11 = tx * ty
            row += bytes((min(255, int((raw[i00] * w00 + raw[i10] * w10
                                       + raw[i11] * w01 + raw[i12] * w11) * tr)),
                          min(255, int((raw[i00 + 1] * w00 + raw[i10 + 1] * w10
                                       + raw[i11 + 1] * w01 + raw[i12 + 1] * w11) * tg)),
                          min(255, int((raw[i00 + 2] * w00 + raw[i10 + 2] * w10
                                       + raw[i11 + 2] * w01 + raw[i12 + 2] * w11) * tb)),
                          min(255, int(raw[i00 + 3] * w00 + raw[i10 + 3] * w10
                                       + raw[i11 + 3] * w01 + raw[i12 + 3] * w11 + 0.5))))
        rows.append(row)
    return rows


def make_avatar_alpha(master, size: int, tint=(1.0, 1.0, 1.0)):
    """头像贴纸（保留透明通道）：底色交给下层，渐变色 / 照片都能干净叠住"""
    raw, side = _avatar_data()
    size = max(8, int(size))
    return _rgba_photo(master, size, size, _alpha_rows(raw, side, size, tint))


def make_sticker_alpha(master, size: int, boost: float = 1.0):
    """齿轮贴纸（保留透明通道）"""
    raw, side = _sticker_data()
    size = max(8, int(size))
    return _rgba_photo(master, size, size,
                       _alpha_rows(raw, side, size, (boost, boost, boost)))


class RingGauge:
    """抗锯齿环形进度：底色按胶囊渐变逐行取色，边缘按屏幕密度做 4 或 6 倍超采样"""

    SS = 4

    def __init__(self, master, diameter: int, band: float,
                 track_hex: str, accent_hex: str, track_a: int = 255, ss: int = 4,
                 rim_hex: str = "", rim_w: float = 0.0,
                 halo_hex: str = "#06090E", halo_a: int = 118):
        self.master = master
        self.d = max(8, int(diameter))
        self.ss = 4 if ss < 5 else 6
        self._track = _hex_rgb(track_hex)
        self._track_a = max(0, min(255, int(track_a)))
        self._accent = _hex_rgb(accent_hex)
        # 描边：浅色主题下轨道和底色的对比太弱，环整体看着「没有边」，
        # 所以在环外沿再压一圈深色，把圆轮廓勾出来
        self._rim = _hex_rgb(rim_hex) if rim_hex else None
        self._rim_w = max(0.0, float(rim_w))
        # 外圈光晕：压暗一圈让环从照片/深色底上浮出来；浅色底上反而会糊边，可以关掉
        self._halo = _hex_rgb(halo_hex)
        self._halo_a = max(0, min(255, int(halo_a)))
        self.photo = tk.PhotoImage(master=master, width=self.d, height=self.d)
        self._rows = self._prepare(float(band))
        self._extent = None
        self.render(0.0)

    def _prepare(self, band: float):
        """只算几何：方位角 + 环覆盖率 + 外圈光晕覆盖率 + 描边覆盖率，颜色留到 render"""
        d, ss = self.d, self.ss
        cc = d / 2.0
        r_out = cc - 0.6
        r_in = max(1.0, r_out - band)
        edge = 0.9
        pad = 1.3                       # 光晕比环再宽一点，照片上才分得清
        rim_on = self._rim is not None and self._rim_w > 0.0
        r_rim = max(r_in + 0.3, r_out - self._rim_w) if rim_on else r_out
        rows = []
        for y in range(d):
            row = []
            for x in range(d):
                px, py = x + 0.5 - cc, y + 0.5 - cc
                dist = math.hypot(px, py)
                rimc = 0.0
                if rim_on:
                    if abs(dist - r_rim) <= edge or abs(dist - r_out) <= edge:
                        cnt = 0
                        for sy in range(ss):
                            for sx in range(ss):
                                qx = x + (sx + 0.5) / ss - cc
                                qy = y + (sy + 0.5) / ss - cc
                                qd = math.hypot(qx, qy)
                                if r_rim <= qd <= r_out:
                                    cnt += 1
                        rimc = cnt / float(ss * ss)
                    else:
                        rimc = 1.0 if r_rim <= dist <= r_out else 0.0

                if abs(dist - r_in) <= edge or abs(dist - r_out) <= edge:
                    cnt = 0
                    for sy in range(ss):
                        for sx in range(ss):
                            qx = x + (sx + 0.5) / ss - cc
                            qy = y + (sy + 0.5) / ss - cc
                            qd = math.hypot(qx, qy)
                            if r_in <= qd <= r_out:
                                cnt += 1
                    cov = cnt / float(ss * ss)
                else:
                    cov = 1.0 if r_in <= dist <= r_out else 0.0

                if cov > 0.0:
                    halo = 0.0
                else:
                    lo, hi = r_in - pad, r_out + pad
                    if abs(dist - lo) <= edge or abs(dist - hi) <= edge:
                        cnt = 0
                        for sy in range(ss):
                            for sx in range(ss):
                                qx = x + (sx + 0.5) / ss - cc
                                qy = y + (sy + 0.5) / ss - cc
                                qd = math.hypot(qx, qy)
                                if lo <= qd <= hi:
                                    cnt += 1
                        halo = cnt / float(ss * ss)
                    else:
                        halo = 1.0 if lo <= dist <= hi else 0.0

                ang = math.degrees(math.atan2(px, -py)) % 360.0   # 0 = 正上方，顺时针
                row.append((ang, cov, halo, rimc))
            rows.append(row)
        return rows

    def render(self, ratio):
        ratio = max(0.0, min(1.0, ratio))
        extent = min(357.0, max(8.0, 360.0 * ratio))
        if self._extent is not None and abs(extent - self._extent) < 1.0:
            return
        self._extent = extent
        rim = self._rim
        rows = []
        for row in self._rows:
            buf = bytearray()
            for ang, cov, halo, rimc in row:
                if cov > 0.0:
                    col = self._accent if ang <= extent else self._track
                    alpha = 255 if ang <= extent else self._track_a
                    a = alpha * cov
                    if rim is not None and rimc > 0.0:
                        col = (int(col[0] + (rim[0] - col[0]) * rimc),
                               int(col[1] + (rim[1] - col[1]) * rimc),
                               int(col[2] + (rim[2] - col[2]) * rimc))
                        a = max(a, 255.0 * rimc)
                    buf += bytes((col[0], col[1], col[2], int(a + 0.5)))
                elif halo > 0.0 and self._halo_a > 0:
                    buf += bytes((self._halo[0], self._halo[1], self._halo[2],
                                  int(self._halo_a * halo + 0.5)))
                else:
                    buf += b"\x00\x00\x00\x00"
            rows.append(buf)
        self.photo = _rgba_photo(self.master, self.d, self.d, rows, into=self.photo)


# ================================================================ 主界面
_ROUND_CACHE = {}
_SWITCH_CACHE = {}


def make_round_image(master, w: int, h: int, radius: float, fill_hex: str,
                     stroke_hex: str, bg_hex: str, stroke_w: float = 1.2):
    """抗锯齿圆角矩形：逐行解出水平跨度，只在边缘带算覆盖率，结果带缓存（开面板不卡）"""
    w, h = max(2, int(w)), max(2, int(h))
    radius = max(0.0, min(float(radius), min(w, h) / 2.0))
    key = (w, h, round(radius, 1), fill_hex, stroke_hex or "-", bg_hex, round(stroke_w, 2))
    hit = _ROUND_CACHE.get(key)
    if hit is not None:
        return hit

    bg = _hex_rgb(bg_hex)
    fill = _hex_rgb(fill_hex)
    stroke = _hex_rgb(stroke_hex) if stroke_hex else fill
    cx, cy = w / 2.0, h / 2.0
    bx, by = max(0.0, cx - radius), max(0.0, cy - radius)

    rows = []
    for y in range(h):
        qy = abs(y + 0.5 - cy) - by
        if qy <= 0.0 or radius <= 0.0:
            half = cx
        else:
            half = bx + math.sqrt(max(0.0, radius * radius - qy * qy))
        row = [bg_hex] * w
        if half > 0.0:
            fx0 = int(math.floor(cx - half + stroke_w + 0.5))
            fx1 = int(math.floor(cx + half - stroke_w + 0.5)) + 1
            if fx1 > fx0:
                a0, a1 = max(0, fx0), min(w, fx1)
                if a1 > a0:
                    row[a0:a1] = [fill_hex] * (a1 - a0)
            lo = max(0, int(math.floor(cx - half)) - 1)
            hi = min(w - 1, int(math.ceil(cx + half)) + 1)
            cut0 = min(max(fx0, lo), hi + 1)
            cut1 = min(max(fx1, lo), hi + 1)
            band = list(range(lo, cut0)) + list(range(cut1, hi + 1))
            for x in band:
                dist = abs(x + 0.5 - cx)
                o = half - dist + 0.5
                if o <= 0.0:
                    continue
                o = 1.0 if o > 1.0 else o
                f = half - stroke_w - dist + 0.5
                f = 0.0 if f <= 0.0 else (1.0 if f > 1.0 else f)
                col = _lerp(bg, stroke, o)
                if f > 0.0:
                    col = _lerp(col, fill, f)
                row[x] = _rgb_hex(col)
        rows.append("{" + " ".join(row) + "}")

    img = tk.PhotoImage(master=master, width=w, height=h)
    img.put(" ".join(rows))
    _ROUND_CACHE[key] = img
    return img


def make_switch_image(master, w: int, h: int, on: bool, bg_hex: str,
                      track_off: str = "#2B3547", track_on: str = "#4E9BFF",
                      knob_off: str = "#8C97AC", knob_on: str = "#FFFFFF"):
    """开关：跑道形轨道 + 圆钮，4x 超采样，带缓存"""
    w, h = max(8, int(w)), max(8, int(h))
    key = (w, h, bool(on), bg_hex, track_off, track_on, knob_off, knob_on)
    hit = _SWITCH_CACHE.get(key)
    if hit is not None:
        return hit

    ss = 4
    bg = _hex_rgb(bg_hex)
    track = _hex_rgb(track_on if on else track_off)
    knob = _hex_rgb(knob_on if on else knob_off)
    r = h / 2.0
    kd = h - 4.0
    kx = (2.0 + kd / 2.0) if not on else (w - 2.0 - kd / 2.0)
    ky = h / 2.0

    def in_track(px, py):
        qx = min(max(px, r), w - r)
        return math.hypot(px - qx, py - h / 2.0) <= r

    def in_knob(px, py):
        return math.hypot(px - kx, py - ky) <= kd / 2.0

    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            rs = gs = bs = 0
            for j in range(ss):
                for i in range(ss):
                    px = x + (i + 0.5) / ss
                    py = y + (j + 0.5) / ss
                    if in_knob(px, py):
                        col = knob
                    elif in_track(px, py):
                        col = track
                    else:
                        col = bg
                    rs += col[0]
                    gs += col[1]
                    bs += col[2]
            n = ss * ss
            row.append(_rgb_hex((rs // n, gs // n, bs // n)))
        rows.append("{" + " ".join(row) + "}")

    img = tk.PhotoImage(master=master, width=w, height=h)
    img.put(" ".join(rows))
    _SWITCH_CACHE[key] = img
    return img


# ================================================================ 快捷操控后端（v3.7.0）
# 音量 / 静音：Core Audio（IAudioEndpointVolume，ctypes 直调 COM，每次约 3ms）
# 亮度：WMI（root\WMI 的 WmiMonitorBrightness / WmiMonitorBrightnessMethods）
# 蓝牙 / Wi-Fi 开关：WinRT Windows.Devices.Radios.Radio
# 亮度与无线电没有便宜的 Win32 接口，靠一个常驻的 Windows PowerShell 子进程
# （脚本落在 %LOCALAPPDATA%\LINDONG-EGGY\ps\ctl_worker.ps1）干活：冷启动约 3 秒，
# 之后每次查询 20ms 左右、设置 30~1000ms。所有调用都在后台线程，主线程只读缓存。
ole32 = ctypes.WinDLL("ole32")


class _CGUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, s):
        s = s.strip("{}").replace("-", "")
        super().__init__()
        self.Data1 = int(s[0:8], 16)
        self.Data2 = int(s[8:12], 16)
        self.Data3 = int(s[12:16], 16)
        for i in range(8):
            self.Data4[i] = int(s[16 + i * 2:18 + i * 2], 16)


def _com_call(obj, idx, restype, *argdefs):
    """按虚表下标调 COM 方法（obj 是 c_void_p；argdefs = [(ctype, value), ...]）"""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[a for a, _ in argdefs])
    return proto(vtbl[idx])(obj, *[v for _, v in argdefs])


_CLSID_MMDE = _CGUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")   # MMDeviceEnumerator
_IID_IMMDE = _CGUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_IID_EPV = _CGUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")     # IAudioEndpointVolume

_CTL_WORKER_PS = r'''[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$wrt = $false
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
  }
  [Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
  [Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
  [Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
  $wrt = $true
} catch { $wrt = $false }

while ($true) {
  $line = [Console]::In.ReadLine()
  if ($null -eq $line) { break }
  $p = $line.Trim().Split(' ')
  $out = $null
  try {
    if ($p[0] -eq 'bri') {
      if ($p[1] -eq 'get') {
        $b = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1
        if ($null -eq $b) { $out = 'BRI|ERR|none' } else { $out = 'BRI|OK|' + $b.CurrentBrightness }
      } else {
        $m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | Select-Object -First 1
        if ($null -eq $m) { $out = 'BRI|ERR|none' } else {
          $r = Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{ Timeout = [uint32]1; Brightness = [byte][int]$p[2] } -ErrorAction Stop
          $out = 'BRI|OK|' + $r.ReturnValue
        }
      }
    } elseif ($p[0] -eq 'radio') {
      if (-not $wrt) {
        $out = 'RADIO|ERR|nowinrt'
      } else {
        $radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
        if ($p[1] -eq 'list') {
          foreach ($r in $radios) { [Console]::Out.WriteLine('R|' + [string]$r.Kind + '|' + [string]$r.Name + '|' + [string]$r.State) }
          $out = 'RADIO|END'
        } elseif ($p[1] -eq 'set' -and $p.Count -ge 4) {
          $kind = $p[2]
          $want = $p[3]
          $t = $null
          foreach ($r in $radios) { if ([string]$r.Kind -eq $kind) { $t = $r; break } }
          if ($null -eq $t) { $out = 'RADIO|ERR|notfound' } else {
            $st = if ($want -eq 'On') { [Windows.Devices.Radios.RadioState]::On } else { [Windows.Devices.Radios.RadioState]::Off }
            $res = Await ($t.SetStateAsync($st)) ([Windows.Devices.Radios.RadioAccessStatus])
            $out = 'RADIO|SET|' + [string]$res + '|' + [string]$t.State
          }
        } else { $out = 'RADIO|ERR|badcmd' }
      }
    } elseif ($p[0] -eq 'quit') {
      break
    } else {
      $out = 'ERR|unknown'
    }
  } catch {
    if ($p[0] -eq 'bri') { $out = 'BRI|ERR|' + $_.Exception.Message } else { $out = 'ERR|' + $_.Exception.Message }
  }
  if ($null -ne $out) { [Console]::Out.WriteLine($out) }
  [Console]::Out.Flush()
}
'''


class _PSWorker:
    """常驻 PowerShell 子进程：stdin 一行命令 → stdout 若干行结果，用队列收避免卡死。"""

    def __init__(self, name, script):
        self.name = name
        self.script = script
        self.path = None
        self.proc = None
        self._q = None
        self._io = threading.Lock()

    def _write_script(self):
        d = os.path.join(_cfg_dir(), "ps")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, self.name + ".ps1")
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write(self.script)
        self.path = p

    def _ensure(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        self._write_script()
        ps = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
        self.proc = subprocess.Popen(
            [ps, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-File", self.path],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=0x08000000,          # CREATE_NO_WINDOW：不闪黑框
            text=True, encoding="utf-8", errors="replace", bufsize=1)
        q = queue.Queue()
        self._q = q
        threading.Thread(target=self._reader, args=(self.proc, q), daemon=True).start()

    @staticmethod
    def _reader(proc, q):
        try:
            for line in proc.stdout:
                q.put(line.rstrip("\r\n"))
        except Exception:
            pass
        q.put(None)                             # EOF：告诉 talk 进程没了

    def talk(self, cmd, until, timeout=15.0):
        """发一行命令，收结果行直到 until(line) 为真；返回这段时间收到的所有行"""
        with self._io:
            try:
                self._ensure()
            except Exception as e:
                raise RuntimeError("worker start fail: %s" % e)
            try:
                self.proc.stdin.write(cmd + "\n")
                self.proc.stdin.flush()
            except Exception as e:
                try:
                    self.proc.kill()
                except Exception:
                    pass
                self.proc = None
                raise RuntimeError("worker write fail: %s" % e)
            out = []
            deadline = time.time() + timeout
            while True:
                left = deadline - time.time()
                if left <= 0:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
                    self.proc = None
                    raise TimeoutError("worker timeout: " + cmd)
                try:
                    line = self._q.get(timeout=min(left, 0.5))
                except queue.Empty:
                    continue
                if line is None:
                    self.proc = None
                    raise RuntimeError("worker exited")
                if line.startswith("ERR|"):
                    raise RuntimeError(line[4:])
                out.append(line)
                if until(line):
                    return out

    def stop(self):
        p = self.proc
        self.proc = None
        if p is None:
            return
        try:
            if p.poll() is None:
                try:
                    p.stdin.write("quit\n")
                    p.stdin.flush()
                except Exception:
                    pass
                try:
                    p.wait(timeout=1.5)
                except Exception:
                    p.kill()
        except Exception:
            pass


class QuickCtl:
    """快捷操控后端：缓存当前值 + 后台线程干慢活，主线程（Tk）只读写缓存。"""

    def __init__(self):
        self._lock = threading.RLock()
        self.vol = None                 # 0..1；None = 没有可用的音频输出设备
        self.mute = False
        self.bri = None                 # 0..100；None = 还不知道
        self.bri_state = "idle"         # idle / loading / ok / none / error
        self.radios = {}                # "Bluetooth"/"WiFi" -> {"name":..., "state": "On"/"Off"/...}
        self.radios_state = "idle"      # idle / loading / ok / none / error
        self.radio_busy = set()         # 正在切换中的无线电 kind
        self._bri_pending = None
        self._bri_thread = None
        self._refreshing = False
        self._want_bri = False          # 刷新线程跑着时新加进来的请求，跑完接下一轮
        self._want_radio = False
        self._worker = None

    # ---- Core Audio：音量 / 静音 ----
    def _coreaudio(self):
        """打开默认播放设备的 IAudioEndpointVolume；没有设备返回 None"""
        try:
            ole32.CoInitializeEx(None, 0x2)
        except Exception:
            pass
        try:
            enum = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(_CLSID_MMDE), None, 23,
                                        ctypes.byref(_IID_IMMDE), ctypes.byref(enum))
            if hr < 0:
                return None
            dev = ctypes.c_void_p()
            hr = _com_call(enum, 4, ctypes.c_long, (ctypes.c_int, 0), (ctypes.c_int, 0),
                           (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(dev)))
            _com_call(enum, 2, ctypes.c_ulong)
            if hr < 0:
                return None
            epv = ctypes.c_void_p()
            hr = _com_call(dev, 3, ctypes.c_long,
                           (ctypes.POINTER(_CGUID), ctypes.byref(_IID_EPV)),
                           (wt.DWORD, 23), (ctypes.c_void_p, None),
                           (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(epv)))
            _com_call(dev, 2, ctypes.c_ulong)
            return epv if hr >= 0 else None
        except Exception:
            return None

    @staticmethod
    def _epv_release(epv):
        try:
            _com_call(epv, 2, ctypes.c_ulong)
        except Exception:
            pass

    def refresh_volume(self):
        """读默认播放设备的音量和静音（主线程调用，约 3ms）"""
        epv = self._coreaudio()
        if epv is None:
            with self._lock:
                self.vol = None
            return
        try:
            v = ctypes.c_float()
            hr = _com_call(epv, 9, ctypes.c_long, (ctypes.POINTER(ctypes.c_float), ctypes.byref(v)))
            m = ctypes.c_int()
            hr2 = _com_call(epv, 15, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(m)))
            with self._lock:
                if hr >= 0:
                    self.vol = max(0.0, min(1.0, float(v.value)))
                if hr2 >= 0:
                    self.mute = bool(m.value)
        finally:
            self._epv_release(epv)

    def set_volume(self, frac):
        frac = max(0.0, min(1.0, float(frac)))
        epv = self._coreaudio()
        if epv is None:
            return
        try:
            hr = _com_call(epv, 7, ctypes.c_long, (ctypes.c_float, frac), (ctypes.c_void_p, None))
            if hr >= 0:
                with self._lock:
                    self.vol = frac
        finally:
            self._epv_release(epv)

    def set_mute(self, on):
        epv = self._coreaudio()
        if epv is None:
            return
        try:
            hr = _com_call(epv, 14, ctypes.c_long, (ctypes.c_int, 1 if on else 0), (ctypes.c_void_p, None))
            if hr >= 0:
                with self._lock:
                    self.mute = bool(on)
        finally:
            self._epv_release(epv)

    def toggle_mute(self):
        with self._lock:
            cur = self.mute
        self.set_mute(not cur)

    # ---- PowerShell worker：亮度 / 无线电 ----
    def _ps(self, cmd, until, timeout=15.0):
        with self._lock:
            if self._worker is None:
                self._worker = _PSWorker("ctl_worker", _CTL_WORKER_PS)
            w = self._worker
        return w.talk(cmd, until, timeout)

    def start_refresh(self, want_bri=True, want_radio=True):
        """在条内显示操控项 / 需要读数时调：后台刷新亮度当前值与无线电状态；首次要等 PowerShell 冷启动（约 3~4 秒）。
        刷新线程正跑着时又把别的项打开（比如先只显示蓝牙、随后打开亮度），请求会排队到下一轮，不会丢。"""
        with self._lock:
            need_bri = bool(want_bri) and self.bri_state in ("idle", "error")
            need_radio = bool(want_radio) and self.radios_state in ("idle", "error")
            if need_bri:
                self.bri_state = "loading"
                self._want_bri = True
            if need_radio:
                self.radios_state = "loading"
                self._want_radio = True
            if self._refreshing or not (self._want_bri or self._want_radio):
                return
            self._refreshing = True
            wb, wr = self._want_bri, self._want_radio
            self._want_bri = self._want_radio = False
        threading.Thread(target=self._refresh_loop, args=(wb, wr), daemon=True).start()

    def _refresh_loop(self, want_bri, want_radio):
        while True:
            try:
                if want_radio:
                    self._load_radios()
                if want_bri:
                    self._load_brightness()
            finally:
                with self._lock:
                    if not (self._want_bri or self._want_radio):
                        self._refreshing = False
                        return
                    want_bri, want_radio = self._want_bri, self._want_radio
                    self._want_bri = self._want_radio = False

    def _load_brightness(self):
        ok = False
        none = False
        try:
            lines = self._ps("bri get", lambda s: s.startswith("BRI|"), timeout=25.0)
            parts = lines[-1].split("|")
            if len(parts) >= 3 and parts[1] == "OK":
                with self._lock:
                    self.bri = max(0, min(100, int(parts[2])))
                    self.bri_state = "ok"
                ok = True
            elif len(parts) >= 3 and parts[2] == "none":
                none = True
        except Exception:
            pass
        if not ok:
            with self._lock:
                if none:
                    self.bri_state = "none"
                elif self.bri is None:
                    self.bri_state = "error"

    def _load_radios(self):
        try:
            lines = self._ps("radio list",
                             lambda s: s == "RADIO|END" or s.startswith("RADIO|ERR|"),
                             timeout=25.0)
            if lines[-1] != "RADIO|END":
                raise RuntimeError(lines[-1])
            found = {}
            for ln in lines:
                if ln.startswith("R|"):
                    parts = ln.split("|")
                    if len(parts) >= 4:
                        found[parts[1]] = {"name": "|".join(parts[2:-1]), "state": parts[-1]}
            with self._lock:
                self.radios = found
                self.radios_state = "ok" if found else "none"
        except Exception:
            with self._lock:
                if self.radios_state in ("idle", "loading"):
                    self.radios_state = "error"

    def set_radio(self, kind, on):
        with self._lock:
            if kind in self.radio_busy:
                return
            st = self.radios.get(kind)
            if st is None or st.get("state") in ("Unavailable", "Disabled"):
                return
            self.radio_busy.add(kind)
            st["state"] = "On" if on else "Off"     # 乐观更新，完成后以真实结果为准
        threading.Thread(target=self._set_radio_loop, args=(kind, on), daemon=True).start()

    def _set_radio_loop(self, kind, on):
        try:
            self._ps("radio set %s %s" % (kind, "On" if on else "Off"),
                     lambda s: s.startswith("RADIO|"), timeout=30.0)
        except Exception:
            pass
        try:
            self._load_radios()                     # 拉一遍真实状态（成功/失败都以此为准）
        finally:
            with self._lock:
                self.radio_busy.discard(kind)

    def set_brightness(self, v):
        v = int(max(BRI_MIN, min(100, int(v))))
        with self._lock:
            self.bri = v
            self._bri_pending = v
            if self.bri_state in ("idle", "error"):
                self.bri_state = "loading"
            if self._bri_thread is None:
                self._bri_thread = threading.Thread(target=self._bri_loop, daemon=True)
                self._bri_thread.start()

    def _bri_loop(self):
        """拖动时合并中间值：只把最新目标发给 worker，不排队刷屏"""
        while True:
            with self._lock:
                v = self._bri_pending
                self._bri_pending = None
            if v is None:
                with self._lock:
                    if self._bri_pending is None:
                        self._bri_thread = None
                        return
                continue
            try:
                self._ps("bri set %d" % v, lambda s: s.startswith("BRI|"), timeout=25.0)
            except Exception:
                pass

    def snapshot(self):
        with self._lock:
            return {
                "vol": self.vol, "mute": self.mute,
                "bri": self.bri, "bri_state": self.bri_state,
                "radios": {k: dict(v) for k, v in self.radios.items()},
                "radios_state": self.radios_state,
                "radio_busy": set(self.radio_busy),
            }

    def shutdown(self):
        with self._lock:
            w = self._worker
            self._worker = None
        if w is not None:
            w.stop()


class SettingsPanel:
    """设置面板：从右端齿轮点开。控件全部画布自绘，点击由自己做命中测试，
    不走 canvas tag 绑定（底图会盖住控件导致点不动）。"""

    CARD_BG = "#141A24"
    CARD_STROKE = "#2A3445"
    ITEM_BG = "#242D3C"
    ITEM_STROKE = "#303B4E"
    ACTIVE_BG = "#4E9BFF"
    DANGER_BG = "#3A2027"
    DANGER_STROKE = "#5A2A33"
    DANGER_TEXT = "#FF8A8A"
    # 上面这些由 apply_theme() 按主题改写；面板逻辑尺寸放这里，预热位图时也用同一份
    W_LOG = 384
    H_LOG = 400
    PAGES = (("look", "外观"), ("display", "显示"), ("general", "通用"))

    def __init__(self, app):
        self.app = app
        S = app.S
        self.w = S(self.W_LOG)
        self.h = S(self.H_LOG)
        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.configure(bg=KEY_COLOR)
        try:
            self.top.wm_attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass
        self.top.wm_attributes("-topmost", True)

        x = app.anchor_cx - self.w // 2
        x = max(S(8), min(x, app.root.winfo_screenwidth() - self.w - S(8)))
        y = app.anchor_y + app.h0 + S(9)
        # 小屏（768 高）上别把面板顶出屏幕底边：贴底留 8px
        y = max(S(4), min(y, app.root.winfo_screenheight() - self.h - S(8)))
        self.top.geometry(f"{self.w}x{self.h}+{x}+{y}")

        fam = app.f_label.cget("family")
        fs = app.fit
        self.f_title = tkfont.Font(family=fam, size=max(9, int(round(11 * fs))),
                                   weight="bold")
        self.f_row = tkfont.Font(family=fam, size=max(7, int(round(8 * fs))))
        self.f_small = tkfont.Font(family=fam, size=max(6, int(round(7 * fs))))

        self.canvas = tk.Canvas(self.top, bg=KEY_COLOR, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self._imgs = []
        self._hits = []
        self._cursor = ""
        self.page = getattr(app, "_settings_page", "look")
        if self.page not in (p[0] for p in self.PAGES):
            self.page = "look"
        app._settings_page = self.page
        self._build()
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.top.bind("<Escape>", lambda _e: self.close())
        self.top.lift()

        # v3.6.4：去掉从 alpha=0 开始的淡入。分层窗口在 alpha 很低的那段时间里
        # Windows 的命中测试会把鼠标漏给后面的窗口（本地实测 alpha=36/255 时
        # WindowFromPoint 返回的是背后的 Chrome），面板刚弹出的零点几秒里点
        # 什么都点空、点穿 —— 开关点不动就是这么来的。直接以完全不透明出现。
        try:
            self.top.wm_attributes("-alpha", 1.0)
        except tk.TclError:
            pass

    # ------------------------------------------------------------ 绘制
    def _keep(self, img):
        self._imgs.append(img)
        return img

    def _pill(self, bw, bh, fill, stroke=""):
        return self._keep(make_round_image(self.app.root, bw, bh, bh / 2.0, fill,
                                           stroke, self.CARD_BG, stroke_w=EDGE_W))

    def _hit(self, x0, y0, x1, y1, kind, payload=None):
        self._hits.append((x0, y0, x1, y1, kind, payload))

    def _build(self):
        c = self.canvas
        c.delete("all")
        self._imgs = []
        self._hits = []
        S = self.app.S
        w, h, pad = self.w, self.h, S(18)

        c.create_image(0, 0, anchor="nw", image=self._keep(
            make_round_image(self.app.root, w, h, S(16), self.CARD_BG,
                             self.CARD_STROKE, KEY_COLOR, stroke_w=EDGE_W)))

        c.create_text(pad, S(22), text="设置", anchor="w", font=self.f_title, fill=TEXT)

        cxx = w - pad - S(11)
        c.create_image(cxx, S(22), image=self._keep(
            make_round_image(self.app.root, S(22), S(22), S(11), self.ITEM_BG, "", self.CARD_BG)))
        c.create_text(cxx, S(21), text="×", font=self.f_title, fill=MUTED)
        self._hit(cxx - S(13), S(9), cxx + S(13), S(35), "close")

        # v3.9.0：分页标签（外观 / 显示 / 通用）
        self._tab_bar(S(54))
        c.create_line(pad, S(80), w - pad, S(80), fill=DIVIDER)

        if self.page == "look":
            self._page_look()
        elif self.page == "display":
            self._page_display()
        else:
            self._page_general()

    def _tab_bar(self, y):
        """顶部分页标签：三枚等宽胶囊，选中用主题主色底白字。"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        gap = S(6)
        n = len(self.PAGES)
        tab_w = (self.w - pad * 2 - gap * (n - 1)) // n
        tab_h = S(28)
        for i, (key, label) in enumerate(self.PAGES):
            x0 = pad + i * (tab_w + gap)
            cx = x0 + tab_w // 2
            active = (key == self.page)
            img = self._pill(tab_w, tab_h,
                             self.ACTIVE_BG if active else self.ITEM_BG,
                             "" if active else self.ITEM_STROKE)
            c.create_image(cx, y, image=img)
            c.create_text(cx, y, text=label, font=self.f_row,
                          fill=(PILL_ON_TEXT if active else PILL_OFF_TEXT))
            self._hit(x0, y - tab_h // 2, x0 + tab_w, y + tab_h // 2, "page", key)

    def _page_look(self):
        """外观页：主题 / 材质 / 图片轮换 / 轮换间隔"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        w = self.w
        c.create_text(pad, S(104), text="主题", anchor="w", font=self.f_row, fill=MUTED)
        self._seg_row(S(138), [(k, THEMES[k]["label"]) for k in THEME_ORDER],
                      self.app.theme, "theme", disabled=self.app._photo_on)
        if self.app._photo_on:
            c.create_text(w - pad, S(104), text="轮换模式固定深色", anchor="e",
                          font=self.f_small, fill=MUTED)

        c.create_text(pad, S(178), text="材质", anchor="w", font=self.f_row, fill=MUTED)
        self._seg_row(S(212), [(k, MATERIALS[k]["label"]) for k in MATERIAL_ORDER],
                      self.app.material, "material", disabled=self.app._photo_on)
        if self.app._photo_on:
            c.create_text(w - pad, S(178), text="照片模式下不生效", anchor="e",
                          font=self.f_small, fill=MUTED)

        self._switch_row(S(254), "图片轮换", self.app._photo_on, "photo")
        c.create_text(pad, S(288), text="轮换间隔", anchor="w", font=self.f_row, fill=MUTED)
        self._seg_row(S(322), [(10, "10 秒"), (25, "25 秒"), (60, "60 秒")],
                      int(self.app._photo_interval), "photo_gap")

    def _page_display(self):
        """显示页：上限开关 / 显示项 / 操控显示"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        w = self.w
        self._switch_row(S(104), "上限 6 项（硬件+操控）", self.app._cap6, "cap6")

        c.create_text(pad, S(142), text="显示项", anchor="w", font=self.f_row, fill=MUTED)
        self._col_grid(S(176))

        c.create_text(pad, S(260), text="操控显示", anchor="w", font=self.f_row, fill=MUTED)
        used = len(self.app._columns()) + len(self.app._ctrl_cols())
        full = self.app._cap6 and used >= MAX_VISIBLE_ITEMS
        hint = (f"已选 {used}/{MAX_VISIBLE_ITEMS}" if (self.app._cap6 and full)
                else (f"上限 {MAX_VISIBLE_ITEMS} 项" if self.app._cap6 else "点岛上的项直接改"))
        c.create_text(w - pad, S(260), text=hint, anchor="e",
                      font=self.f_small, fill=(self.ACTIVE_BG if full else MUTED))
        self._ctrl_grid(S(294))

        c.create_text(w // 2, S(336),
                      text="点岛上的操控列可直接改音量 / 亮度 / 蓝牙 / Wi-Fi",
                      anchor="center", font=self.f_small, fill=MUTED)

    def _page_general(self):
        """通用页：刷新频率 / 系统开关 / 动作按钮 / 运行时间 / 开发者信息"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        w = self.w
        c.create_text(pad, S(102), text="刷新频率", anchor="w", font=self.f_row, fill=MUTED)
        cur = int(round(self.app.refresh_interval))
        self._seg_row(S(136), [(1, "1 秒"), (2, "2 秒"), (5, "5 秒")], cur, "rate")

        self._switch_row(S(182), "开机自启动", self.app._autostart_enabled(), "auto")
        self._switch_row(S(220), "全屏/遮挡时隐藏", self.app._fs_hide, "fs")

        self._action(S(272), "收起为图标", "collapse")
        self._action(S(314), "退出灵动岛", "quit", danger=True)

        with self.app.sampler.lock:
            up = self.app.sampler.data.get("uptime")
        if up:
            c.create_text(w // 2, S(350), text=fmt_uptime(up), font=self.f_small, fill=MUTED)
        c.create_text(w // 2, S(372), text=f"{DEV_NAME} · {DEV_URL}", anchor="center",
                      font=self.f_small, fill=MUTED)
        c.create_text(w // 2, S(388), text=DEV_URL2, anchor="center",
                      font=self.f_small, fill=MUTED)

    def _col_grid(self, y0):
        """六列开关：实心圆点=显示，空心=隐藏；只剩一列时不让再关"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        gap = S(8)
        ncol = 3
        cell_w = (self.w - pad * 2 - gap * (ncol - 1)) // ncol
        cell_h = S(32)
        on = set(self.app._cols_on)
        last = len(on) <= 1
        full = (self.app._cap6 and
                len(self.app._columns()) + len(self.app._ctrl_cols()) >= MAX_VISIBLE_ITEMS)
        for i, (key, label, _cw) in enumerate(ALL_COLUMNS):
            row, col = divmod(i, ncol)
            y = y0 + row * (cell_h + gap)
            x0 = pad + col * (cell_w + gap)
            active = key in on
            blocked = (not active) and full
            img = self._pill(cell_w, cell_h,
                             self.ACTIVE_BG if active else self.ITEM_BG,
                             "" if active else self.ITEM_STROKE)
            c.create_image(x0 + cell_w // 2, y, image=img)
            dot_x = x0 + S(17)
            dot_r = S(3)
            if active:
                c.create_oval(dot_x - dot_r, y - dot_r, dot_x + dot_r, y + dot_r,
                              fill=PILL_ON_TEXT, outline="")
            else:
                c.create_oval(dot_x - dot_r, y - dot_r, dot_x + dot_r, y + dot_r,
                              outline=(MUTED if blocked else PILL_OFF_TEXT), width=max(1, S(1)))
            c.create_text(dot_x + S(9), y, text=label, anchor="w", font=self.f_row,
                          fill=(PILL_ON_TEXT if active else (MUTED if blocked else PILL_OFF_TEXT)))
            if active and last:
                continue
            self._hit(x0, y - cell_h // 2, x0 + cell_w, y + cell_h // 2, "col", key)

    def _ctrl_grid(self, y0):
        """条内显示的操控项（v3.7.1）：四枚胶囊一行排开，实心点=显示；只剩一项时不让再关"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        gap = S(8)
        n = len(ALL_CONTROLS)
        cell_w = (self.w - pad * 2 - gap * (n - 1)) // n
        cell_h = S(32)
        on = set(self.app._ctrls_on)
        full = (self.app._cap6 and
                len(self.app._columns()) + len(self.app._ctrl_cols()) >= MAX_VISIBLE_ITEMS)
        for i, (key, label) in enumerate(ALL_CONTROLS):
            x0 = pad + i * (cell_w + gap)
            y = y0
            active = key in on
            blocked = (not active) and full
            img = self._pill(cell_w, cell_h,
                             self.ACTIVE_BG if active else self.ITEM_BG,
                             "" if active else self.ITEM_STROKE)
            c.create_image(x0 + cell_w // 2, y, image=img)
            dot_x = x0 + S(15)
            dot_r = S(3)
            if active:
                c.create_oval(dot_x - dot_r, y - dot_r, dot_x + dot_r, y + dot_r,
                              fill=PILL_ON_TEXT, outline="")
            else:
                c.create_oval(dot_x - dot_r, y - dot_r, dot_x + dot_r, y + dot_r,
                              outline=(MUTED if blocked else PILL_OFF_TEXT), width=max(1, S(1)))
            c.create_text(dot_x + S(8), y, text=label, anchor="w", font=self.f_row,
                          fill=(PILL_ON_TEXT if active else (MUTED if blocked else PILL_OFF_TEXT)))
            self._hit(x0, y - cell_h // 2, x0 + cell_w, y + cell_h // 2, "ctrl", key)

    def _seg_row(self, y, items, current, kind, disabled=False):
        """一排等宽胶囊分段：既是主题选择也是刷新频率选择
        disabled=True 时整排变灰、不响应点击（轮换模式锁深色用）"""
        c = self.canvas
        S = self.app.S
        pad = S(18)
        gap = S(8)
        n = max(1, len(items))
        seg_w = (self.w - pad * 2 - gap * (n - 1)) // n
        seg_h = S(30)
        for i, (val, label) in enumerate(items):
            bx = pad + i * (seg_w + gap) + seg_w // 2
            on = (val == current)
            if disabled:
                img = self._pill(seg_w, seg_h, self.ITEM_BG, self.ITEM_STROKE)
                txt_col = TEXT if on else MUTED      # 当前主题亮一点，让人看得出锁在哪个
            else:
                img = self._pill(seg_w, seg_h, self.ACTIVE_BG if on else self.ITEM_BG,
                                 "" if on else self.ITEM_STROKE)
                txt_col = PILL_ON_TEXT if on else PILL_OFF_TEXT
            c.create_image(bx, y, image=img)
            c.create_text(bx, y, text=label, font=self.f_row, fill=txt_col)
            if not disabled:
                self._hit(bx - seg_w // 2, y - seg_h // 2,
                          bx + seg_w // 2, y + seg_h // 2, kind, val)

    def _switch_row(self, y, label, on, kind):
        c = self.canvas
        S = self.app.S
        c.create_text(S(18), y, text=label, anchor="w", font=self.f_row, fill=TEXT)
        sw_w, sw_h = S(46), S(26)
        sw_x = self.w - S(18) - sw_w // 2
        c.create_image(sw_x, y, image=self._keep(
            make_switch_image(self.app.root, sw_w, sw_h, on, self.CARD_BG,
                              track_off=SW_TRACK, track_on=self.ACTIVE_BG,
                              knob_off=SW_KNOB, knob_on="#FFFFFF")))
        self._hit(sw_x - sw_w // 2, y - sw_h // 2, sw_x + sw_w // 2, y + sw_h // 2,
                  kind)
        # v3.6.4：整行都能点。以前只有右边那枚 46x26 的开关本体算命中，手指/
        # 触控板稍偏一两个像素就点空；现在点文字或行内任意位置都算这一行。
        self._hit(S(10), y - S(16), self.w - S(10), y + S(16), kind, "row")

    def _action(self, y, label, kind, danger=False):
        c = self.canvas
        S = self.app.S
        bw = self.w - S(36)
        bh = S(34)
        c.create_image(self.w // 2, y, image=self._pill(
            bw, bh, self.DANGER_BG if danger else self.ITEM_BG,
            self.DANGER_STROKE if danger else self.ITEM_STROKE))
        c.create_text(self.w // 2, y, text=label, font=self.f_row,
                      fill=self.DANGER_TEXT if danger else TEXT)
        self._hit(self.w // 2 - bw // 2, y - bh // 2,
                  self.w // 2 + bw // 2, y + bh // 2, kind)

    # ------------------------------------------------------------ 交互
    def _pick(self, x, y):
        for (x0, y0, x1, y1, kind, payload) in self._hits:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return kind, payload
        return None, None

    def _set_cursor(self, name):
        if name != self._cursor:
            self._cursor = name
            try:
                self.canvas.configure(cursor=name)
            except tk.TclError:
                pass

    def _on_motion(self, e):
        kind, _ = self._pick(e.x, e.y)
        self._set_cursor("hand2" if kind else "")

    def _on_click(self, e):
        kind, payload = self._pick(e.x, e.y)
        # v3.6.4 取证：面板上的每次点击记一行到 fs.log，万一「点了没反应」
        # 再出现，一眼能看出是点击根本没送到 Tk，还是送到了但没命中。
        try:
            self.app._fs_trace("click %s @%d,%d" % (kind, e.x, e.y))
        except Exception:
            pass
        if kind == "close":
            self.close()
        elif kind == "page":
            self.page = payload
            self.app._settings_page = payload
            self._build()
            return
        elif kind == "theme":
            self.set_theme(payload)
            return
        elif kind == "material":
            self.set_material(payload)
            return
        elif kind == "col":
            self.toggle_col(payload)
            return
        elif kind == "ctrl":
            self.toggle_ctrl(payload)
            return
        elif kind == "rate":
            self.set_rate(payload)
        elif kind == "photo":
            self.toggle_photo()
        elif kind == "photo_gap":
            self.set_photo_gap(payload)
        elif kind == "auto":
            self.toggle_autostart()
        elif kind == "fs":
            self.toggle_fullscreen()
        elif kind == "cap6":
            self.toggle_cap6()
        elif kind == "collapse":
            self.close()
            self.app._collapse()
        elif kind == "quit":
            self.quit_app()

    def set_rate(self, val):
        self.app.set_rate_value(val)
        self._build()

    def set_theme(self, name):
        # 换主题要整块重建（面板底色、位图缓存都变了），app.set_theme 会把本面板换成新的
        self.app.set_theme(name)

    def set_material(self, name):
        # 材质只用重画胶囊底图，面板和窗口都不用重建，直接原地刷新
        self.app.set_material(name)
        self._build()

    def toggle_col(self, key):
        on = set(self.app._cols_on)
        if key in on and len(on) <= 1:
            return                       # 最后一列留住，不许全部关掉
        self.app.toggle_column(key)
        self._build()

    def toggle_ctrl(self, key):
        self.app.toggle_ctrl(key)
        self._build()

    def toggle_autostart(self):
        self.app._auto_var = tk.BooleanVar(value=self.app._autostart_enabled())
        self.app._toggle_autostart()
        self._build()

    def toggle_fullscreen(self):
        self.app.set_fs_hide(not self.app._fs_hide)
        self._build()

    def toggle_cap6(self):
        self.app.set_cap6(not self.app._cap6)
        self._build()

    def toggle_photo(self):
        self.app.set_photo_mode(not self.app._photo_on)
        self._build()

    def set_photo_gap(self, sec):
        self.app.set_photo_interval(sec)
        self._build()

    def quit_app(self):
        self.close()
        self.app._quit()

    def close(self):
        try:
            self.top.destroy()
        except Exception:
            pass
        self.app._settings = None


class IslandApp:
    def __init__(self):
        self.dpi = self._init_dpi()
        self.scale = self.dpi / 96.0
        self._scene_cache = {}        # {主题: 位图组}
        self._panel_cache = {}        # {主题: 渐变底图}
        self._photo_src = {}          # {路径: (宽, 高, RGB)}
        self._photo_panel_cache = {}  # {(路径, 宽, 高, 主题): 底图}
        self._photo_idx = 0           # 当前轮到第几张
        self._photo_job = None        # 轮换定时器
        self._photo_interval = PHOTO_INTERVAL
        self._panel_raw = None        # 当前底图的原始 RGB（算过渡帧要用）
        self._fade_frames = []        # 下一张图的过渡位图（提前算好的）
        self._fade_ready_for = None   # 这些过渡帧对应的图片路径
        self._fade_target = None
        self._fade_next_raw = None
        self._fade_step = 0
        self._fade_anim = 0
        self._fade_job = None
        self._prep_job = None

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=KEY_COLOR)
        self.root.overrideredirect(True)
        try:
            self.root.wm_attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass
        self.root.wm_attributes("-topmost", True)
        try:
            self.root.tk.call("tk", "scaling", self.dpi / 72.0)
        except Exception:
            pass

        # 按屏幕大小算出整体缩放系数（窄屏缩、宽屏适度放大）
        self.fit = self._fit_scale()
        self._morph_cache = {}        # 动画各高度底图 {键: 位图}
        self._morph_x = 0.0           # 悬停展开度 0..1
        self._morph_v = 0.0
        self._press_x = 0.0           # 按下压入量 0..1
        self._press_v = 0.0
        self._morph_job = None
        self._body_dy = 0             # 内容当前位移（相对静止位）
        self._hover = False
        self._pressed = False
        self._pw_steps = []           # 预渲染队列
        self._raw_path = None         # 当前 _panel_raw 属于哪张照片

        self._pick_fonts()
        # 材质和显示项必须在算宽度之前定下来：胶囊宽度取决于启用了哪几列
        cfg = _load_cfg()
        self.material = cfg.get("material") if cfg.get("material") in MATERIALS else "plain"
        self._cap6 = bool(cfg.get("cap6", True))                # 总项数上限 6（可关）
        self._cols_on = _sanitize_cols(cfg.get("columns"))
        self._ctrls_on = _sanitize_ctrls(cfg.get("controls"))   # 快捷操控显示哪几项
        self._cols_on, self._ctrls_on = _apply_cap(
            self._cols_on, self._ctrls_on, self._cap6)
        self.w = self.S(self._strip_w())
        self.h = self.S(STRIP_H)
        self.h0 = self.h
        self.grow = self.S(MORPH_GROW)
        self.win_h = self.h + self.grow + self.S(MORPH_WIN_PAD)
        self.anchor_cx = self.root.winfo_screenwidth() // 2
        self.anchor_y = self.S(TOP_OFFSET)

        self.canvas = tk.Canvas(self.root, bg=KEY_COLOR, highlightthickness=0,
                                borderwidth=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self._cols = {}
        self.gtop = None             # 玻璃材质用的半透明底层窗口
        self.gcanvas = None
        self._gitem = None
        self._settings = None
        self._collapsed = False
        self._mini = None
        self._drag_off = None
        self._hidden_for_fullscreen = False
        self._fs_hide = False
        self._fs_streak = 0          # 全屏判断的连续计数，用来消抖
        self._z_bottom = False       # 当前是不是被压到最底层
        self.refresh_interval = 1.0
        self._cpu_name, self._mhz = _cpu_info()

        self.sampler = Sampler()
        self.sampler.start()
        self.ctl = QuickCtl()        # 快捷操控后端（构造很轻：不启进程、不调 COM，用时才连）

        cfg = _load_cfg()
        self.theme = cfg.get("theme") if cfg.get("theme") in THEMES else THEME_ORDER[0]
        self._photos = _scan_photos()
        self._photo_on = bool(cfg.get("photos", True)) and bool(self._photos)
        # 轮换模式固定深色：配置里如果存着浅色 + 开着轮换，启动时就纠回来，
        # 但把原来喜欢的主题记到 theme_pref，退掉轮换时还给他
        self._theme_keep = None
        if self._photo_on:
            pref = cfg.get("theme_pref") or cfg.get("theme")
            if pref in THEMES and pref != "dark":
                self._theme_keep = pref
            if self.theme != "dark":
                self.theme = "dark"
                _cfg_patch({"theme": "dark", "theme_pref": self._theme_keep or ""})
        apply_theme(self.theme)
        # 全屏/遮挡自动隐藏：新配置默认关（配置里存过就以存的为准）。
        # 以前默认开着，装好一启动、只要桌面上有个窗口压在岛顶（最大化浏览器、
        # 聊天窗口……），3 秒后胶囊就被收走，窗口不动就再也不出来 —— 看着像「没了」
        self._fs_hide = bool(cfg.get("fs_hide", False))

        try:
            self._photo_interval = max(2, min(600, int(cfg.get("photo_interval",
                                                                  PHOTO_INTERVAL))))
        except (TypeError, ValueError):
            self._photo_interval = PHOTO_INTERVAL

        self._bind()
        self._apply_geometry()
        self._build()
        self._update()

        self.root.after(500, self._ui_tick)
        self.root.after(2000, self._fullscreen_tick)
        self.root.after(250, self._ensure_ctl_refresh)   # 条内有亮度/蓝牙/Wi-Fi 就把读数拉起来
        self._photo_start()

    # ------------------------------------------------------------ 初始化
    @staticmethod
    def _init_dpi() -> int:
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            return int(user32.GetDpiForSystem())
        except Exception:
            return 96

    def S(self, v):
        return int(round(v * self.scale * self.fit))

    def _fit_scale(self):
        """按屏幕逻辑宽度决定整体缩放：目标宽度 ≈ 屏宽的 45%，夹在 0.75~1.4 之间"""
        try:
            sw_log = self.root.winfo_screenwidth() / max(1.0, self.scale)
        except Exception:
            return 1.0
        if sw_log <= 0:
            return 1.0
        fit = (sw_log * FIT_RATIO) / float(STRIP_W)
        fit = max(FIT_MIN, min(FIT_MAX, fit))
        fit = min(fit, (sw_log * FIT_MAX_PCT) / float(STRIP_W))
        return round(fit, 3)

    def _pick_fonts(self):
        fams = set(tkfont.families(self.root))
        ui = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI")
                   if f in fams), "TkDefaultFont")
        num = next((f for f in ("Bahnschrift", "DIN Alternate", "Segoe UI")
                    if f in fams), ui)
        self._num_family, self._ui_family = num, ui
        fs = self.fit                                  # 字号跟着整体缩放
        self.f_val = tkfont.Font(family=num, size=max(8, int(round(11 * fs))),
                                 weight="bold")        # 主数值
        self.f_val_s = tkfont.Font(family=num, size=max(7, int(round(10 * fs))),
                                   weight="bold")      # 网络列降级字号（数值太宽时用）
        self.f_label = tkfont.Font(family=ui, size=max(6, int(round(7 * fs))))
        self.f_menu = tkfont.Font(family=ui, size=max(7, int(round(9 * fs))))

    def _bind(self):
        # 位置固定：左键拖动已禁用，只保留右键菜单
        self.root.bind("<Button-3>", self._on_menu)

    # ------------------------------------------------------------ 窗口几何
    # ------------------------------------------------------------ 玻璃层
    # 亚克力 / 液体玻璃 / 毛玻璃要真的「透」：胶囊底图单独放一个半透明窗口，
    # 文字、圆环、图标留在主窗口（不透明），看起来就是一块真玻璃压着桌面。
    GLASS_ALPHA = {"acrylic": 0.60, "liquid": 0.56, "frosted": 0.72}

    def _glass_mode(self):
        return (not self._photo_on) and self.material in self.GLASS_ALPHA

    def _hwnd_of(self, win):
        try:
            h = win.winfo_id()
            return user32.GetAncestor(h, 2) or h
        except Exception:
            return 0

    def _glass_init(self):
        if self.gtop is not None:
            return
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.configure(bg=KEY_COLOR)
        try:
            top.wm_attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass
        top.wm_attributes("-topmost", True)
        cv = tk.Canvas(top, bg=KEY_COLOR, highlightthickness=0, bd=0)
        cv.pack(fill="both", expand=True)
        self.gtop, self.gcanvas = top, cv
        # 玻璃层永远只当「底」，绝不能激活：否则鼠标点到胶囊的透明像素上时，
        # 系统会把玻璃层提到主窗上面，字被它压灰、齿轮也点不动。
        try:
            hwnd = self._hwnd_of(top)
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            st = user32.GetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
            user32.SetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE,
                                  st | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass
        # 玻璃层盖着胶囊中心，鼠标事件要接过来，不然悬停展开会失灵
        cv.bind("<Enter>", self._morph_enter)
        cv.bind("<Leave>", self._morph_leave)
        cv.bind("<ButtonPress-1>", self._morph_press)
        cv.bind("<ButtonRelease-1>", self._morph_release)
        cv.bind("<Button-1>", self._on_body_click)
        cv.bind("<Button-3>", self._on_menu)
        cv.bind("<Motion>", self._on_body_motion)      # 悬停在操控列上显示手型
        cv.bind("<MouseWheel>", self._on_wheel)        # 滚轮调音量 / 亮度

    def _glass_close(self):
        if self.gtop is None:
            return
        try:
            self.gtop.destroy()
        except Exception:
            pass
        self.gtop = None
        self.gcanvas = None
        self._gitem = None

    def _glass_place(self):
        if self.gtop is None:
            return
        x = self.anchor_cx - self.w // 2
        try:
            self.gtop.geometry(f"{self.w}x{self.win_h}+{x}+{self.anchor_y}")
        except tk.TclError:
            pass

    def _glass_under(self):
        """把玻璃层插到主窗口正下方，免得盖住自己的文字"""
        if self.gtop is None:
            return
        try:
            self.gtop.wm_attributes("-topmost", True)
            gh, rh = self._hwnd_of(self.gtop), self._hwnd_of(self.root)
            if gh and rh:
                user32.SetWindowPos(gh, ctypes.c_void_p(rh), 0, 0, 0, 0,
                                    0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass

    def _panel_show(self, img):
        """底图换到当前该用的那一层：玻璃模式在透明窗口，其它在主窗口"""
        self._panel = img
        if self._gitem is not None:
            try:
                self.gcanvas.itemconfigure(self._gitem, image=img)
            except tk.TclError:
                pass
        elif self._panel_item is not None:
            try:
                self.canvas.itemconfigure(self._panel_item, image=img)
            except tk.TclError:
                pass

    def _apply_geometry(self):
        x = self.anchor_cx - self.w // 2
        self.root.geometry(f"{self.w}x{self.win_h}+{x}+{self.anchor_y}")
        self._glass_place()
        if self.gtop is not None:
            try:
                self.gtop.wm_attributes("-alpha", self.GLASS_ALPHA[self.material])
            except tk.TclError:
                pass

    def _panel_row(self, y):
        return panel_row_color(y, self.h, _hex_rgb(BG_TOP), _hex_rgb(BG_BOTTOM))

    # ------------------------------------------------------------ 底图：渐变 / 轮换图片
    def _panel_image(self):
        """当前该用的胶囊底图：开了图片轮换就取轮到的那张，否则按材质渲一张"""
        if self._photo_on and self._photos:
            path = self._photos[self._photo_idx % len(self._photos)]
            img, self._panel_raw = self._photo_panel(path)
            self._raw_path = path
            return img
        self._raw_path = None
        key = ("m", self.theme, self.material, self.w, self.h0)
        item = self._panel_cache.get(key)
        if item is None:
            tex = wood_texture() if self.material == "wood" else None
            if tex is not None:
                item = make_texture_panel_image(self.root, self.w, self.h0,
                                                tex[0], tex[1], tex[2],
                                                material_spec("wood"))
            else:
                item = make_panel_image(self.root, self.w, self.h0, self.material, True)
            self._panel_cache[key] = item
        self._panel_raw = item[1]        # 展开动画拿它裁行，材质才不会每帧重算
        return item[0]

    def _columns(self):
        """当前启用的硬件监控列（配置里可能只勾了几项）"""
        on = set(self._cols_on)
        return [c for c in ALL_COLUMNS if c[0] in on]

    def _ctrl_cols(self):
        """当前启用的操控列（v3.7.1）：和硬件列同款 (key, label, width)，排在硬件列后面"""
        labels = dict(ALL_CONTROLS)
        on = set(self._ctrls_on)
        return [(k, labels[k], CTRL_WIDTH[k]) for k in CTRL_KEYS if k in on]

    def _strip_w(self):
        return strip_width(self._columns() + self._ctrl_cols())

    def _acc(self, key):
        """某列的强调色：木材质上套深色主题的六色，浅色的糖果色压不住木纹"""
        if self.material == "wood" and key in THEMES["dark"]["ACC"]:
            return THEMES["dark"]["ACC"][key]
        return ACC.get(key, "#FFFFFF")

    def _photo_panel(self, path):
        """返回 (位图, 原始 RGB 像素)；后者留着做淡入淡出的两端"""
        key = (path, self.w, self.h0, self.theme)
        item = self._photo_panel_cache.get(key)
        if item is not None:
            return item
        sw, sh, rows = self._photo_source(path)
        img, raw = make_photo_panel_image(self.root, self.w, self.h0, sw, sh, rows,
                                          PHOTO_SCRIM_TOP, PHOTO_SCRIM_BOTTOM)
        item = (img, raw)
        self._photo_panel_cache[key] = item
        while len(self._photo_panel_cache) > 6:       # 只留最近几张，别把内存吃满
            self._photo_panel_cache.pop(next(iter(self._photo_panel_cache)))
        return item

    def _photo_source(self, path):
        src = self._photo_src.get(path)
        if src is None:
            with open(path, "rb") as fp:
                src = _png_decode(fp.read())
            self._photo_src[path] = src
        return src

    def _apply_panel(self):
        """只换底图，不重建整条胶囊（轮换时用它，几乎不闪）

        展开态也必须保持「底图高度 == self.h == 内容位移」，否则会出现
        底图还是 91 高、内容却已经下移 7px 的错位（内容探出胶囊底边）。
        """
        if self._panel_item is None and self._gitem is None:
            return
        self._invalidate_fade()          # 底图变了，之前算的过渡帧就作废
        new = self._panel_image()
        self._morph_purge_photo()        # 新照片的动画帧全部重算，别混着旧图
        if self.h != self.h0:
            img = self._morph_panel(self.h)
            if img is None:              # 取不到就干净地退回静止态
                self.h = self.h0
                self._body_to(0)
                self._panel_show(new)
            else:
                self._panel_show(img)
        else:
            self._panel_show(new)
        # 新图的动画帧在空闲时补一遍，下一次悬停就是现成的
        try:
            self.root.after(200, self._morph_prewarm)
        except Exception:
            pass

    def _body_to(self, dy):
        """把 content 移到指定位移（内部只发一次 move，避免重复叠加）"""
        delta = dy - self._body_dy
        if delta:
            try:
                self.canvas.move("body", 0, delta)
            except tk.TclError:
                return
            self._body_dy = dy

    def _invalidate_fade(self):
        self._fade_frames = []
        self._fade_ready_for = None
        self._fade_target = None
        self._fade_next_raw = None

    def _apply_theme_quiet(self, name):
        """只换配色 + 存配置，不重画（调用方自己会重建界面）"""
        apply_theme(name)
        self.theme = name
        _cfg_patch({"theme": name})
        self._scene_cache.clear()

    def set_photo_mode(self, on):
        """开关图片轮换：底图和图标配色都要换，所以整条重画

        轮换模式固定用深色主题：照片上文字是白的，浅色主题的描边、分隔线、面板
        都会露馅（浅描边压在照片上看不见），所以进轮换就切回深色，退出再还回去。
        """
        want = bool(on) and bool(self._photos)
        if want:
            if self.theme != "dark":
                self._theme_keep = self.theme
                self._apply_theme_quiet("dark")
                _cfg_patch({"theme_pref": self._theme_keep})
        else:
            keep = getattr(self, "_theme_keep", None)
            self._theme_keep = None
            if keep and keep != "dark":
                self._apply_theme_quiet(keep)
            _cfg_patch({"theme_pref": ""})
        self._photo_on = want
        _cfg_patch({"photos": self._photo_on})
        if getattr(self, "_panel_item", None) is None:
            return
        self._fade_abort()
        self.canvas.delete("all")
        self._cols = {}
        self._build()
        self._update()
        self._photo_start()

    def set_photo_interval(self, sec):
        """改轮换间隔：存进配置，并把定时器按新间隔重排"""
        try:
            sec = int(sec)
        except (TypeError, ValueError):
            return
        self._photo_interval = max(2, min(600, sec))
        _cfg_patch({"photo_interval": self._photo_interval})
        self._photo_start()

    def advance_photo(self, step=1):
        """切到下一张：过渡帧要是提前算好了，就走一段淡入淡出，否则直接换"""
        if not self._photos:
            return
        new_idx = (self._photo_idx + step) % len(self._photos)
        self._fade_abort()
        self._photo_idx = new_idx
        # 过渡帧只有静止高度那一档，展开态直接换图，否则底图会比胶囊矮一截
        if (self._photo_on and self.h == self.h0 and self._fade_frames
                and self._fade_ready_for == self._photos[new_idx]
                and getattr(self, "_panel_item", None) is not None):
            self._fade_anim = 0
            self._fade_anim_tick()
            return
        self._apply_panel()
        self._prepare_next()

    def _fade_anim_tick(self):
        """每帧只是把算好的位图换上，不做任何像素运算，所以不会卡"""
        frames = self._fade_frames
        i = self._fade_anim
        if self.h != self.h0:            # 中途展开了：过渡帧是 h0 高的，立刻收尾
            self._fade_job = None
            self._apply_panel()
            self._prepare_next()
            return
        if i >= len(frames):
            self._fade_job = None
            self._apply_panel()          # 收尾换回清晰的原图
            self._prepare_next()
            return
        try:
            self.canvas.itemconfigure(self._panel_item, image=frames[i])
        except tk.TclError:
            self._fade_job = None
            return
        self._fade_anim += 1
        self._fade_job = self.root.after(max(12, PHOTO_FADE_MS // (len(frames) + 1)),
                                         self._fade_anim_tick)

    def _prepare_next(self):
        """趁两次轮换之间的空档，把下一张的过渡帧一帧一帧先算好"""
        self._prepare_abort()
        if not (self._photo_on and self._photos and self._panel_raw is not None):
            return
        if self._fade_job is not None:       # 动画还在放，等它放完再算
            self._prep_job = self.root.after(200, self._prepare_next)
            return
        self._prep_job = self.root.after(400, self._prepare_panel)

    def _prepare_panel(self):
        """第一步：把下一张的底图渲出来（没缓存过的话这是最贵的一步）"""
        self._prep_job = None
        if not (self._photo_on and self._photos and self._panel_raw is not None):
            return
        path = self._photos[(self._photo_idx + 1) % len(self._photos)]
        if self._fade_ready_for == path and self._fade_frames:
            return
        try:
            _img, raw = self._photo_panel(path)
        except Exception:
            return
        self._fade_frames = []
        self._fade_target = path
        self._fade_next_raw = raw
        self._fade_step = 1
        self._prep_job = self.root.after(60, self._prepare_frame)

    def _prepare_frame(self):
        """第二步：一帧算一张过渡位图，算完就排下一帧，不占用连续时间"""
        self._prep_job = None
        if self._fade_next_raw is None or self._panel_raw is None:
            return
        i = self._fade_step
        if i >= PHOTO_FADE_STEPS:
            self._fade_ready_for = self._fade_target
            self._fade_next_raw = None
            return
        t = i / float(PHOTO_FADE_STEPS)
        try:
            body = _blend_rgb(self._panel_raw, self._fade_next_raw, t)
            img = _rgb_photo(self.root, self.w, self.h0, body)
        except Exception:
            self._fade_next_raw = None
            return
        self._fade_frames.append(img)
        self._fade_step += 1
        self._prep_job = self.root.after(60, self._prepare_frame)

    def _prepare_abort(self):
        if self._prep_job is not None:
            try:
                self.root.after_cancel(self._prep_job)
            except Exception:
                pass
            self._prep_job = None

    def _fade_abort(self):
        if self._fade_job is not None:
            try:
                self.root.after_cancel(self._fade_job)
            except Exception:
                pass
            self._fade_job = None
        self._fade_anim = 0

    def _photo_start(self):
        self._photo_stop()
        if self._photo_on and self._photos:
            self._photo_job = self.root.after(self._photo_interval * 1000, self._photo_tick)
            self._prepare_next()

    def _photo_stop(self):
        if self._photo_job is not None:
            try:
                self.root.after_cancel(self._photo_job)
            except Exception:
                pass
            self._photo_job = None

    def _photo_tick(self):
        self._photo_job = None
        if not self._collapsed:
            self.advance_photo()
        self._photo_start()

    # ------------------------------------------------------------ 绘制
    def _build(self):
        c = self.canvas
        c.delete("all")
        self._morph_reset()
        self.w = self.S(self._strip_w())
        self.h = self.h0 = self.S(STRIP_H)
        self.grow = self.S(MORPH_GROW)
        self.win_h = self.h + self.grow + self.S(MORPH_WIN_PAD)
        w, h = self.w, self.h
        sc = self._scene()
        self._avatar_imgs = sc["avatars"]
        self._gear_imgs = sc["gears"]

        # 胶囊本体：默认渐变底，开了图片轮换就用当前那张图
        self._fade_abort()
        self._prepare_abort()
        self._invalidate_fade()
        self._panel = self._panel_image()
        self._panel_item = None
        self._gitem = None
        if self._glass_mode():
            self._glass_init()
            self._glass_place()
            self.gcanvas.delete("all")
            self._gitem = self.gcanvas.create_image(0, 0, image=self._panel,
                                                    anchor="nw")
            try:
                self.gtop.wm_attributes("-alpha", self.GLASS_ALPHA[self.material])
            except tk.TclError:
                pass
            self.gtop.deiconify()
            self._glass_under()
        else:
            self._glass_close()
            self._panel_item = c.create_image(0, 0, image=self._panel, anchor="nw")

        # 左侧蛋仔头像（原图，按负载轻度变色）
        self._avatar = c.create_image(self.S(AVATAR_CX), h // 2,
                                      image=self._avatar_imgs[COL_DOT_OK], anchor="center")

        # 各列：左侧小圆环 + 右侧名称 / 数值
        # 照片或深色材质底下：文字转白、分隔线用半透明白，才压得住画面
        spec = material_spec(self.material)
        if self._photo_on:
            txt_col, div_col, div_stipple = "#FFFFFF", "#FFFFFF", "gray50"
        else:
            txt_col = spec.get("text") or TEXT
            div_col = spec.get("divider") or DIVIDER
            div_stipple = ""
        self._txt_fill = txt_col          # 断网时数值会临时变红，恢复时用这个
        self._cols = {}
        x = self.S(PAD_L)
        # v3.7.1：硬件监控列 + 操控列（音量/亮度/蓝牙/Wi-Fi）同款排开，操控列点击可改
        ctrl_set = set(CTRL_KEYS)
        for idx, (key, label, cw) in enumerate(self._columns() + self._ctrl_cols()):
            cw_px = self.S(cw)
            if idx:
                gx = x - self.S(COL_GAP) // 2
                c.create_line(gx, self.S(11), gx, h - self.S(11), fill=div_col,
                              width=self.S(1), stipple=div_stipple)
            ring = sc["rings"][key]
            c.create_image(x + self.S(9), h // 2, image=ring.photo, anchor="center")
            tx = x + self.S(23)
            lab = c.create_text(tx, self.S(13), text=label, anchor="w",
                                font=self.f_label, fill=self._acc(key))
            # 网络那列放「↓速率 ↑速率」，列宽 132，放不下时自动降字号
            val = c.create_text(tx, self.S(28), text="--", anchor="w",
                                font=self.f_val,
                                fill=txt_col)
            self._cols[key] = {"lab": lab, "val": val, "ring": ring, "cw": cw,
                               "x0": x, "x1": x + cw_px, "ctrl": key in ctrl_set}
            x += cw_px + self.S(COL_GAP)

        # 右侧齿轮：单击直接打开设置面板（位置固定，只响应单击）
        gear_cx = w - self.S(PAD_R) - self.S(GEAR_W) // 2
        gx = gear_cx - self.S(GEAR_W) // 2 - self.S(COL_GAP) // 2
        c.create_line(gx, self.S(11), gx, h - self.S(11), fill=div_col,
                      width=self.S(1), stipple=div_stipple)
        self._gear = c.create_image(gear_cx, h // 2, image=self._gear_imgs[False],
                                    anchor="center")
        c.tag_bind(self._gear, "<Enter>", self._gear_hover_on)
        c.tag_bind(self._gear, "<Leave>", self._gear_hover_off)
        c.tag_bind(self._gear, "<Button-1>", self._on_gear_click)

        # 交互动画：除底图外所有内容统一打 body 标签，动画时只平移这一组
        for it in c.find_all():
            if it != self._panel_item:
                c.addtag_withtag("body", it)
        c.bind("<Enter>", self._morph_enter)
        c.bind("<Leave>", self._morph_leave)
        c.bind("<ButtonPress-1>", self._morph_press)
        c.bind("<ButtonRelease-1>", self._morph_release)
        c.bind("<Button-1>", self._on_body_click)
        c.bind("<Motion>", self._on_body_motion)      # 悬停在操控列上显示手型
        c.bind("<MouseWheel>", self._on_wheel)        # 滚轮调音量 / 亮度
        self.root.after(1400, self._morph_prewarm)

    # ------------------------------------------------------------ 交互动画（苹果式弹簧）
    def _morph_reset(self):
        """停掉动画并归位：重建 / 收起前都要回到静止态"""
        if self._morph_job is not None:
            try:
                self.root.after_cancel(self._morph_job)
            except Exception:
                pass
            self._morph_job = None
        self._morph_x = self._morph_v = 0.0
        self._press_x = self._press_v = 0.0
        self._hover = self._pressed = False
        self._body_to(0)
        if getattr(self, "h0", None):
            self.h = self.h0

    def _morph_kick(self):
        if self._morph_job is None and not self._collapsed:
            self._morph_job = self.root.after(16, self._morph_tick)

    def _glass_reassert(self):
        """把玻璃层重新压回主窗下面（鼠标事件、系统激活都可能把它顶上来）"""
        if self.gtop is None or getattr(self, "_z_bottom", False):
            return
        if getattr(self, "_hidden_for_fullscreen", False):
            return
        self._glass_under()

    def _morph_enter(self, _e=None):
        if self._collapsed:
            return
        self._glass_reassert()
        self._hover = True
        self._morph_kick()

    def _morph_leave(self, _e=None):
        # 玻璃材质是「主窗 + 半透明底层」两层窗口，指针在两层之间挪动会互相
        # 触发 Leave/Enter；用真实指针位置兜一层，确实出了胶囊矩形才收起
        try:
            px, py = self.root.winfo_pointerxy()
            x0, y0 = self.root.winfo_rootx(), self.root.winfo_rooty()
            if (x0 <= px <= x0 + self.root.winfo_width()
                    and y0 <= py <= y0 + self.root.winfo_height()):
                return
        except Exception:
            pass
        self._hover = False
        self._pressed = False
        self._glass_reassert()
        self._morph_kick()

    def _morph_press(self, _e=None):
        if self._collapsed:
            return
        self._glass_reassert()
        self._hover = True
        self._pressed = True
        self._morph_kick()

    def _morph_release(self, _e=None):
        self._pressed = False
        self._glass_reassert()
        self._morph_kick()

    def _morph_tick(self):
        """两个弹簧：悬停展开量 + 按下压入量，到点了就停，不空转"""
        self._morph_job = None
        dt = 0.016
        tx = 1.0 if self._hover else 0.0
        px = 1.0 if self._pressed else 0.0
        busy = False
        for name, target in (("_morph", tx), ("_press", px)):
            x = getattr(self, name + "_x")
            v = getattr(self, name + "_v")
            v += ((target - x) * SPRING_K - v * SPRING_D) * dt
            x += v * dt
            if abs(x - target) < 0.004 and abs(v) < 0.04:
                x, v = target, 0.0
            else:
                busy = True
            setattr(self, name + "_x", x)
            setattr(self, name + "_v", v)
        self._apply_morph()
        if busy:
            self._morph_job = self.root.after(16, self._morph_tick)

    def _apply_morph(self):
        if self._collapsed:
            return
        # 玻璃模式下底图在玻璃层，_panel_item 是 None；用 _gitem 判断
        if getattr(self, "_panel_item", None) is None and getattr(self, "_gitem", None) is None:
            return
        k = max(0.0, min(1.12, self._morph_x))
        h = int(round(self.h0 + self.grow * k))
        h = max(self.h0, min(self.h0 + self.grow + 1, h))
        if h != self.h:
            try:
                img = self._panel_image() if h == self.h0 else self._morph_panel(h)
            except Exception:
                img = None
            if img is not None:          # 底图没就绪就保持原样，绝不让内容漂出胶囊
                self.h = h
                self._panel_show(img)
        dip = int(round(self.S(PRESS_DIP) * self._press_x))
        dy = (self.h - self.h0) // 2 + dip
        self._body_to(dy)

    def _morph_panel(self, h):
        """按高度取一帧胶囊底图；照片模式下直接拿当前底图的像素逐帧裁行套遮罩"""
        if self._photo_on and self._photos:
            base = self._photo_morph_base()
            if base is None:
                return None
            path = self._photos[self._photo_idx % len(self._photos)]
            key = ("p", path, self.theme, self.w, h)
            img = self._morph_cache.get(key)
            if img is None:
                bw, bh, rows = base
                img = make_morph_frame(self.root, self.w, h, bw, bh, rows,
                                       margin=max(3, self.S(1) + 1))
                self._morph_store(key, img)
            return img
        key = ("g", self.theme, self.material, self.w, h)
        img = self._morph_cache.get(key)
        if img is None:
            if self.material != "plain" and self._panel_raw is not None:
                # 材质：拿静止态的成品像素裁行套遮罩，别每个高度重算一遍木纹
                spec = material_spec(self.material)
                img = make_morph_frame(self.root, self.w, h, self.w, self.h0,
                                       self._panel_raw, margin=3,
                                       rim_hex=spec.get("border"),
                                       deep_hex=spec.get("border_deep"))
            else:
                img = make_panel_image(self.root, self.w, h, self.material)
            self._morph_store(key, img)
        return img

    def _photo_morph_base(self):
        """照片动画素材：直接用当前已渲好的这张底图（h0 高的原始像素），零额外开销"""
        if not (self._photo_on and self._panel_raw is not None):
            return None
        cur = self._photos[self._photo_idx % len(self._photos)]
        if self._raw_path != cur:
            return None                  # 底图还停在上一张（淡入淡出中），不能当素材
        return (self.w, self.h0, self._panel_raw)

    def _morph_purge_photo(self):
        """照片换了就把照片类缓存全清掉，避免有的高度还是旧图"""
        for k in [k for k in self._morph_cache if k[0] == "p"]:
            self._morph_cache.pop(k, None)

    def _morph_store(self, key, img):
        self._morph_cache[key] = img
        while len(self._morph_cache) > 48:          # 只留最近若干帧，别把内存吃满
            self._morph_cache.pop(next(iter(self._morph_cache)))

    def _morph_prewarm(self):
        """空闲时逐帧预渲染，第一次悬停就不会卡在渲染上"""
        self._pw_steps = ["base"] + list(range(self.h0 + 1, self.h0 + self.grow + 2))
        self._pw_kick()

    def _pw_kick(self):
        if not self._pw_steps:
            return
        step = self._pw_steps.pop(0)
        try:
            if step == "base":
                self._photo_morph_base()
            else:
                self._morph_panel(step)
        except Exception:
            return
        self.root.after(80, self._pw_kick)

    def _scene(self):
        """生成 / 复用整条胶囊的位图组（图标都是带透明通道的，底色交给下层）"""
        cache_key = (self.theme, self._photo_on, self.material,
                     tuple(self._cols_on), tuple(self._ctrls_on))
        sc = self._scene_cache.get(cache_key)
        if sc is not None:
            return sc

        old = (self.w, self.h)
        try:
            self.w = self.S(self._strip_w())
            self.h = self.S(STRIP_H)

            av_d = self.S(AVATAR_D)
            avatars = {col: make_avatar_alpha(self.root, av_d,
                                              AVATAR_TINTS.get(col, (1.0, 1.0, 1.0)))
                       for col in (COL_DOT_OK, COL_DOT_WARN, COL_DOT_HOT)}

            gear_d = self.S(GEAR_D)
            gears = {False: make_sticker_alpha(self.root, gear_d),
                     True: make_sticker_alpha(self.root, gear_d, boost=1.12)}

            rd = self.S(16)
            # 高密度屏上圆环采样提到 6×，低密度保持 4×（6 个环一次算完，别拖启动）
            rss = 6 if self.scale * self.fit >= 1.75 else 4
            # 浅色主题的轨道色和胶囊底色太接近，整圈看着「没有边」——
            # 把轨道往正文色压深一点（不动描边，避免在 16px 环上出现锯齿）
            spec = material_spec(self.material)
            rim_w = 0.0
            light_rim = (self.theme != "dark" and not self._photo_on
                         and spec["kind"] != "wood")
            track_hex = spec.get("ring_track") or TRACK
            if light_rim:
                track_hex = _rgb_hex(_lerp(_hex_rgb(TRACK), _hex_rgb(TEXT), 0.30))
            cols = self._columns() + self._ctrl_cols()
            if self._photo_on:      # 照片上：轨道用半透明白，才不会糊成一团
                rings = {key: RingGauge(self.root, rd, self.S(2), "#FFFFFF",
                                        self._acc(key), track_a=96, ss=rss)
                         for key, _label, _cw in cols}
            else:
                rings = {key: RingGauge(self.root, rd, self.S(2), track_hex,
                                        self._acc(key),
                                        ss=rss, rim_hex="", rim_w=0.0,
                                        halo_a=(0 if light_rim
                                                else spec.get("halo", 118)))
                         for key, _label, _cw in cols}

            sc = {"avatars": avatars, "gears": gears, "rings": rings}
        finally:
            self.w, self.h = old

        self._scene_cache[cache_key] = sc
        return sc

    def _prewarm_images(self):
        """预热设置面板用到的位图，第一次点齿轮就不卡了"""
        try:
            S, R, P = self.S, self.root, SettingsPanel
            make_round_image(R, S(P.W_LOG), S(P.H_LOG), S(16), P.CARD_BG,
                             P.CARD_STROKE, KEY_COLOR, stroke_w=EDGE_W)
            make_round_image(R, S(22), S(22), S(11), P.ITEM_BG, "", P.CARD_BG)
            make_round_image(R, S(P.W_LOG) - S(36), S(34), S(34) / 2.0,
                             P.ITEM_BG, P.ITEM_STROKE, P.CARD_BG, stroke_w=EDGE_W)
            make_round_image(R, S(P.W_LOG) - S(36), S(34), S(34) / 2.0,
                             P.DANGER_BG, P.DANGER_STROKE, P.CARD_BG, stroke_w=EDGE_W)
            for n in (3, 4, 5):
                seg_w = (S(P.W_LOG) - S(18) * 2 - S(8) * (n - 1)) // n
                make_round_image(R, seg_w, S(30), S(30) / 2.0, P.ACTIVE_BG, "",
                                 P.CARD_BG, stroke_w=EDGE_W)
                make_round_image(R, seg_w, S(30), S(30) / 2.0, P.ITEM_BG,
                                 P.ITEM_STROKE, P.CARD_BG, stroke_w=EDGE_W)
            for on in (True, False):
                make_switch_image(R, S(46), S(26), on, P.CARD_BG,
                                  track_off=SW_TRACK, track_on=P.ACTIVE_BG,
                                  knob_off=SW_KNOB, knob_on="#FFFFFF")
        except Exception:
            pass

    def _set_cursor(self, want):
        """主画布和玻璃层画布一起设光标（玻璃模式下事件可能落在玻璃层上）"""
        for cv in (self.canvas, self.gcanvas):
            if cv is None:
                continue
            try:
                if cv.cget("cursor") != want:
                    cv.configure(cursor=want)
            except Exception:
                pass

    def _gear_hover_on(self, _e=None):
        self.canvas.itemconfigure(self._gear, image=self._gear_imgs[True])
        self._set_cursor("hand2")

    def _gear_hover_off(self, _e=None):
        self.canvas.itemconfigure(self._gear, image=self._gear_imgs[False])
        self._set_cursor("")

    def _on_gear_click(self, e):
        self._toggle_settings()

    def _ctrl_at(self, x, y):
        """坐标落在哪一列操控项上（兼容悬停展开时内容下移）；不在操控列返回 None"""
        try:
            yy = y - self._body_dy
            if yy < 0 or yy > self.h0:
                return None
            for key in CTRL_KEYS:
                col = self._cols.get(key)
                if col and col["x0"] <= x <= col["x1"]:
                    return key
        except Exception:
            pass
        return None

    def _gear_at(self, x, y):
        try:
            gx = self.w - self.S(PAD_R) - self.S(GEAR_W) // 2
            gy = self.h0 // 2 + self._body_dy
            r = self.S(GEAR_D) // 2 + self.S(6)
            return abs(x - gx) <= r and abs(y - gy) <= r
        except Exception:
            return False

    def _on_body_click(self, e):
        """v3.7.1：左键点操控列 = 直接改（音量/亮度 +10%，蓝牙/Wi-Fi 开关）；点别处无动作"""
        if self._collapsed:
            return
        key = self._ctrl_at(e.x, e.y)
        if key:
            self._click_control(key)

    def _on_body_motion(self, e):
        try:
            hit = bool(self._ctrl_at(e.x, e.y)) or self._gear_at(e.x, e.y)
            self._set_cursor("hand2" if hit else "")
        except Exception:
            pass

    def _click_control(self, key):
        """点一下操控列：音量/亮度 +10%，静音时点音量先取消静音；蓝牙/Wi-Fi 直接开关"""
        ctl = self.ctl
        try:
            if key == "vol":
                ctl.refresh_volume()
                snap = ctl.snapshot()
                if snap["vol"] is None:
                    return
                if snap["mute"]:
                    ctl.set_mute(False)             # 静音中点一下：先放开声音
                else:
                    pct = int(round(snap["vol"] * 100))
                    nxt = (pct // VOL_STEP + 1) * VOL_STEP
                    if nxt > 100:
                        nxt = 0
                    ctl.set_volume(nxt / 100.0)
            elif key == "bri":
                snap = ctl.snapshot()
                if snap["bri_state"] != "ok" or snap["bri"] is None:
                    return
                nxt = int(snap["bri"]) + BRI_STEP
                if nxt > 100:
                    nxt = BRI_MIN                 # 到顶再点回 5%
                ctl.set_brightness(nxt)
            elif key in ("bt", "wifi"):
                kind = RADIO_KIND[key]
                snap = ctl.snapshot()
                st = snap["radios"].get(kind)
                if (st is None or kind in snap["radio_busy"]
                        or st.get("state") in ("Unavailable", "Disabled")):
                    return
                ctl.set_radio(kind, st.get("state") != "On")
            else:
                return
        except Exception:
            return
        self._update_controls()

    def _on_wheel(self, e):
        """滚轮停在音量/亮度列上：每格 ±5%"""
        key = self._ctrl_at(e.x, e.y)
        if key not in ("vol", "bri"):
            return
        step = WHEEL_STEP if getattr(e, "delta", 0) > 0 else -WHEEL_STEP
        ctl = self.ctl
        try:
            if key == "vol":
                ctl.refresh_volume()
                snap = ctl.snapshot()
                if snap["vol"] is None:
                    return
                cur = int(round(snap["vol"] * 100))
                nv = max(0, min(100, cur + step))
                if snap["mute"] and nv > 0:
                    ctl.set_mute(False)
                ctl.set_volume(nv / 100.0)
            else:
                snap = ctl.snapshot()
                if snap["bri_state"] != "ok" or snap["bri"] is None:
                    return
                nv = max(BRI_MIN, min(100, int(snap["bri"]) + step))
                ctl.set_brightness(nv)
        except Exception:
            return
        self._update_controls()

    def _toggle_settings(self):
        """齿轮 = 打开 / 收起设置面板"""
        if self._settings is not None:
            self._settings.close()
            return
        self._settings = SettingsPanel(self)

    # ------------------------------------------------------------ 收起 / 展开
    def _collapse(self):
        """收起：长条缩成一枚可以随便拖的小图，右键恢复"""
        if self._collapsed:
            return
        if self._settings is not None:
            self._settings.close()

        self._morph_reset()
        img = tk.PhotoImage(master=self.root, data=MINI_B64)
        mw, mh = img.width(), img.height()
        mini = tk.Toplevel(self.root)
        mini.overrideredirect(True)
        mini.configure(bg=MINI_BG)
        try:
            mini.wm_attributes("-transparentcolor", MINI_BG)
        except tk.TclError:
            pass
        mini.wm_attributes("-topmost", True)
        cv = tk.Canvas(mini, width=mw, height=mh, bg=MINI_BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        cv.create_image(0, 0, image=img, anchor="nw")
        self._mini_img = img
        mini.geometry(f"{mw}x{mh}+{self.anchor_cx - mw // 2}+{self.anchor_y}")
        cv.bind("<Button-1>", self._mini_press)
        cv.bind("<B1-Motion>", self._mini_drag)
        cv.bind("<Button-3>", lambda _e: self._expand())
        self._mini = mini
        mini.deiconify()
        mini.lift()
        self._collapsed = True
        self.root.update_idletasks()
        self.root.withdraw()
        if self.gtop is not None:
            self.gtop.withdraw()

    def _mini_press(self, e):
        if self._mini is None:
            return
        self._drag_off = (e.x_root - self._mini.winfo_rootx(),
                          e.y_root - self._mini.winfo_rooty())

    def _mini_drag(self, e):
        if self._drag_off is None or self._mini is None:
            return
        self._mini.geometry("+%d+%d" % (e.x_root - self._drag_off[0],
                                        e.y_root - self._drag_off[1]))

    def _expand(self):
        """右键小图标：恢复成原来的长条，并回到屏幕顶部中央原位"""
        if not self._collapsed:
            return
        self._collapsed = False
        if self._mini is not None:
            try:
                self._mini.destroy()
            except Exception:
                pass
            self._mini = None
        self._drag_off = None
        self.anchor_cx = self.root.winfo_screenwidth() // 2
        self.anchor_y = self.S(TOP_OFFSET)
        self._morph_reset()
        self.root.deiconify()
        if self.gtop is not None:
            self.gtop.deiconify()
        self._apply_geometry()
        try:
            self.root.wm_attributes("-topmost", True)
            self.root.lift()
            self._glass_under()
        except tk.TclError:
            pass
        self._update()

    def _set_ring(self, key, ratio):
        """占用比例画成环形进度（圆圈），而不是横条"""
        col = self._cols.get(key)
        if col:
            col["ring"].render(ratio)

    # ------------------------------------------------------------ 数值刷新
    def _update(self):
        if self._collapsed:
            return
        with self.sampler.lock:
            d = dict(self.sampler.data)
        if not d or not self._cols:
            return
        c = self.canvas
        if "vol" in self._cols:
            try:
                self.ctl.refresh_volume()     # 约 3ms：外面用多媒体键改音量也能跟上
            except Exception:
                pass
        cpu = d.get("cpu", 0.0)
        mem_total = d.get("mem_total", 0) or 1
        mem_used = d.get("mem_used", 0)
        mem_ratio = mem_used / mem_total
        disk_total = d.get("disk_total", 0) or 1
        disk_free = d.get("disk_free", 0)
        disk_used = 1.0 - disk_free / disk_total
        gpu_util = d.get("gpu_util")
        gpu_temp = d.get("gpu_temp")
        battery = d.get("battery")

        cols = self._cols

        # 每列都可能是关掉的：统一走 get，缺了这列就跳过
        col = cols.get("cpu")
        if col:
            c.itemconfigure(col["val"], text=f"{cpu * 100:.0f}%")
            self._set_ring("cpu", cpu)

        col = cols.get("mem")
        if col:
            c.itemconfigure(col["val"], text=f"{mem_ratio * 100:.0f}%")
            self._set_ring("mem", mem_ratio)

        col = cols.get("gpu")
        if col:
            if gpu_util is None:
                c.itemconfigure(col["val"], text="—")
            else:
                pct = gpu_util * 100.0
                c.itemconfigure(col["val"],
                                text=(f"{pct:.1f}%" if pct < 9.95 else f"{pct:.0f}%"))
                self._set_ring("gpu", gpu_util)
            if gpu_temp:
                c.itemconfigure(col["lab"], text=f"GPU {gpu_temp}°")

        col = cols.get("disk")
        if col:
            c.itemconfigure(col["val"], text=f"{disk_used * 100:.0f}%")
            self._set_ring("disk", disk_used)

        col = cols.get("bat")
        if col:
            if battery is None:
                c.itemconfigure(col["lab"], text="电池")
                c.itemconfigure(col["val"], text="AC")
                self._set_ring("bat", 0.0)
            else:
                pct, plugged = battery
                c.itemconfigure(col["lab"], text="电池·充" if plugged else "电池")
                c.itemconfigure(col["val"], text=f"{pct}%")
                self._set_ring("bat", pct / 100.0)

        # 网络：两个箭头 + 实时速率；网卡全掉线时整列转红提示「断网」
        net_on = d.get("net_on")
        col = cols.get("net")
        if col:
            if net_on is False:
                c.itemconfigure(col["lab"], text="网络 · 断", fill=COL_DOT_HOT)
                c.itemconfigure(col["val"], text="断网", font=self.f_val,
                                fill=COL_DOT_HOT)
                self._set_ring("net", 0.0)
            else:
                rx = d.get("net_rx", 0.0)
                tx = d.get("net_tx", 0.0)
                c.itemconfigure(col["lab"], text="网络", fill=self._acc("net"))
                txt = f"↓{fmt_speed(rx)} ↑{fmt_speed(tx)}"
                # 列宽放不下时自动降一号字，保证不压到齿轮/分隔线
                avail = self.S(col.get("cw", 132) - 23 - 4)
                fnt = self.f_val if self.f_val.measure(txt) <= avail else self.f_val_s
                c.itemconfigure(col["val"], text=txt, font=fnt, fill=self._txt_fill)
                # 环按 2 MB/s 满格算，日常百来 K 也能看见一小段弧
                self._set_ring("net", min(1.0, (rx + tx) / (2.0 * 1024.0 * 1024.0)))

        imgs = self._avatar_imgs
        want = imgs[load_color(cpu)]
        if c.itemcget(self._avatar, "image") != str(want):
            c.itemconfigure(self._avatar, image=want)

        self._update_controls(c)

    def _ensure_ctl_refresh(self):
        """条内显示着亮度/蓝牙/Wi-Fi 就把读数拉起来（后台线程里等 PowerShell 冷启动）"""
        if self._collapsed:
            return
        try:
            keys = set(self._ctrls_on)
            if "vol" in keys:
                self.ctl.refresh_volume()
            want_bri = "bri" in keys
            want_radio = "bt" in keys or "wifi" in keys
            if want_bri or want_radio:
                self.ctl.start_refresh(want_bri=want_bri, want_radio=want_radio)
        except Exception:
            pass

    def _update_controls(self, c=None):
        """把条内操控列（音量/亮度/蓝牙/Wi-Fi）的文字和圆环刷成 QuickCtl 缓存里的最新值"""
        if self._collapsed or not self._cols:
            return
        c = c or self.canvas
        try:
            snap = self.ctl.snapshot()
        except Exception:
            return
        base = getattr(self, "_txt_fill", TEXT)
        accent = self._acc
        try:
            col = self._cols.get("vol")
            if col:
                vol, muted = snap["vol"], bool(snap["mute"])
                if vol is None:
                    c.itemconfigure(col["val"], text="--", font=self.f_val, fill=MUTED)
                    self._set_ring("vol", 0.0)
                elif muted:
                    c.itemconfigure(col["val"], text="静音", font=self.f_val, fill=accent("vol"))
                    self._set_ring("vol", 0.0)
                else:
                    c.itemconfigure(col["val"], text="%d%%" % int(round(vol * 100)),
                                    font=self.f_val, fill=base)
                    self._set_ring("vol", vol)

            col = self._cols.get("bri")
            if col:
                st, bri = snap["bri_state"], snap["bri"]
                if st == "ok" and bri is not None:
                    c.itemconfigure(col["val"], text="%d%%" % int(bri),
                                    font=self.f_val, fill=base)
                    self._set_ring("bri", (bri - BRI_MIN) / float(100 - BRI_MIN))
                elif st == "none":
                    c.itemconfigure(col["val"], text="不支持", font=self.f_val_s, fill=MUTED)
                    self._set_ring("bri", 0.0)
                elif st == "error":
                    c.itemconfigure(col["val"], text="不可用", font=self.f_val_s, fill=MUTED)
                    self._set_ring("bri", 0.0)
                else:
                    c.itemconfigure(col["val"], text="…", font=self.f_val, fill=MUTED)
                    self._set_ring("bri", 0.0)

            for key in ("bt", "wifi"):
                col = self._cols.get(key)
                if not col:
                    continue
                kind = RADIO_KIND[key]
                st = snap["radios"].get(kind)
                busy = kind in snap["radio_busy"]
                if st is None:
                    rst = snap["radios_state"]
                    if rst in ("idle", "loading"):
                        txt = "…"
                    elif rst == "none":
                        txt = "无"
                    else:
                        txt = "!"
                    c.itemconfigure(col["val"], text=txt, font=self.f_val_s, fill=MUTED)
                    self._set_ring(key, 0.0)
                    continue
                rs = st.get("state")
                on = (rs == "On")
                fill = accent(key) if on else base
                if busy:
                    txt = "…"
                elif rs == "On":
                    txt = "开"
                elif rs == "Off":
                    txt = "关"
                elif rs == "Unavailable":
                    txt, fill = "无", MUTED
                elif rs == "Disabled":
                    txt, fill = "禁", MUTED
                else:
                    txt, fill = "?", MUTED
                c.itemconfigure(col["val"], text=txt, font=self.f_val, fill=fill)
                self._set_ring(key, 1.0 if on else 0.0)
        except Exception:
            pass

    # ------------------------------------------------------------ 定时刷新
    def _ui_tick(self):
        try:
            if not self._hidden_for_fullscreen and not self._collapsed:
                self._update()
        finally:
            self.root.after(int(self.refresh_interval * 1000) // 2 or 500, self._ui_tick)

    # ------------------------------------------------------------ 打开任务管理器
    def _open_taskmgr(self):
        """调起 Windows 自带的任务管理器（右键菜单入口）"""
        try:
            os.startfile(os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                                      "System32", "taskmgr.exe"))
            return
        except Exception:
            pass
        try:
            ctypes.windll.shell32.ShellExecuteW(None, "open", "taskmgr.exe",
                                                None, None, 1)
        except Exception:
            pass

    # ------------------------------------------------------------ 右键菜单
    def _on_menu(self, e):
        self._open_menu(e.x_root, e.y_root)

    def _open_menu(self, x_root, y_root):
        m = tk.Menu(self.root, tearoff=0, bg=MENU_BG, fg=TEXT,
                    activebackground=MENU_ACTIVE, activeforeground=TEXT,
                    bd=0, font=self.f_menu)
        with self.sampler.lock:
            up = self.sampler.data.get("uptime")
        if up:
            m.add_command(label=fmt_uptime(up), state="disabled")
            m.add_separator()

        sub = tk.Menu(m, tearoff=0, bg=MENU_BG, fg=TEXT,
                      activebackground=MENU_ACTIVE, activeforeground=TEXT, bd=0,
                      font=self.f_menu)
        self._rate_var = tk.IntVar(value=int(self.refresh_interval))
        for txt, val in (("1 秒（流畅）", 1), ("2 秒（省电）", 2), ("5 秒（极省电）", 5)):
            sub.add_radiobutton(label=txt, variable=self._rate_var, value=val,
                                command=self._set_rate)
        m.add_cascade(label="刷新频率", menu=sub)

        tsub = tk.Menu(m, tearoff=0, bg=MENU_BG, fg=TEXT,
                       activebackground=MENU_ACTIVE, activeforeground=TEXT, bd=0,
                       font=self.f_menu)
        self._theme_var = tk.StringVar(value=self.theme)
        for key in THEME_ORDER:
            tsub.add_radiobutton(label=THEMES[key]["label"], variable=self._theme_var,
                                 value=key,
                                 # 轮换模式锁死深色：其它三档直接灰掉
                                 state=("normal" if (not self._photo_on or key == "dark")
                                        else "disabled"),
                                 command=lambda k=key: self.set_theme(k))
        m.add_cascade(label="主题", menu=tsub)

        msub = tk.Menu(m, tearoff=0, bg=MENU_BG, fg=TEXT,
                       activebackground=MENU_ACTIVE, activeforeground=TEXT, bd=0,
                       font=self.f_menu)
        self._mat_var = tk.StringVar(value=self.material)
        for key in MATERIAL_ORDER:
            msub.add_radiobutton(label=MATERIALS[key]["label"], variable=self._mat_var,
                                 value=key,
                                 # 照片轮换时底图是照片，材质不生效
                                 state=("disabled" if self._photo_on else "normal"),
                                 command=lambda k=key: self.set_material(k))
        m.add_cascade(label="材质", menu=msub)

        csub = tk.Menu(m, tearoff=0, bg=MENU_BG, fg=TEXT,
                       activebackground=MENU_ACTIVE, activeforeground=TEXT, bd=0,
                       font=self.f_menu)
        self._col_vars = {}
        for key, label, _cw in ALL_COLUMNS:
            v = tk.BooleanVar(value=(key in self._cols_on))
            self._col_vars[key] = v
            csub.add_checkbutton(label=label, variable=v,
                                 command=lambda k=key: self.toggle_column(k))
        m.add_cascade(label="显示项", menu=csub)

        # v3.7.1：条内显示哪几项操控（不是必选项，可以全部取消；点岛上的列就能直接改）
        qsub = tk.Menu(m, tearoff=0, bg=MENU_BG, fg=TEXT,
                       activebackground=MENU_ACTIVE, activeforeground=TEXT, bd=0,
                       font=self.f_menu)
        self._ctrl_vars = {}
        for key, label in ALL_CONTROLS:
            v = tk.BooleanVar(value=(key in self._ctrls_on))
            self._ctrl_vars[key] = v
            qsub.add_checkbutton(label=label, variable=v,
                                 command=lambda k=key: self.toggle_ctrl(k))
        m.add_cascade(label="操控显示", menu=qsub)

        self._auto_var = tk.BooleanVar(value=self._autostart_enabled())
        m.add_checkbutton(label="开机自启动", variable=self._auto_var,
                          command=self._toggle_autostart)
        self._fs_var = tk.BooleanVar(value=self._fs_hide)
        m.add_checkbutton(label="全屏/遮挡时隐藏", variable=self._fs_var,
                          command=self._set_fs_hide)
        self._cap_var = tk.BooleanVar(value=self._cap6)
        m.add_checkbutton(label="上限 6 项（硬件+操控）", variable=self._cap_var,
                          command=lambda: self.set_cap6(self._cap_var.get()))

        self._photo_var = tk.BooleanVar(value=self._photo_on)
        m.add_separator()
        m.add_checkbutton(label="图片轮换", variable=self._photo_var,
                          command=lambda: self.set_photo_mode(self._photo_var.get()))
        m.add_command(label="下一张图片", state=("normal" if self._photos else "disabled"),
                      command=lambda: self.advance_photo())

        m.add_separator()
        m.add_command(label="打开任务管理器", command=self._open_taskmgr)
        m.add_command(label="收起为图标", command=self._collapse)
        m.add_separator()
        m.add_command(label=f"开发者：{DEV_NAME}", state="disabled")
        m.add_command(label=f"{DEV_URL}  /  {DEV_URL2}", state="disabled")
        m.add_command(label="退出", command=self._quit)
        try:
            m.tk_popup(x_root, y_root)
        finally:
            m.grab_release()

    def set_rate_value(self, val):
        self.sampler.interval = float(val)
        self.refresh_interval = float(val)

    def set_theme(self, name):
        """切主题：换配色 -> 存配置 -> 长条和面板一起重画

        轮换模式下只允许深色：照片当底图时，浅色主题的白描边、浅分隔线全都会
        糊在画面里，所以这里直接把其它主题的请求挡掉。
        """
        if name not in THEMES:
            return
        if self._photo_on and name != "dark":
            return                      # 面板里那一排本来就是灰的，这里再兜一层
        apply_theme(name)
        self.theme = name
        if self._photo_on:
            _cfg_patch({"theme": name})
        else:
            # 平稳模式下选的主题就是「轮换关掉后该回到的那套」，一起存下来
            _cfg_patch({"theme": name, "theme_pref": name})
        self._scene_cache.clear()
        self.canvas.delete("all")
        self._cols = {}
        self._build()
        self._update()
        if self._settings is not None:
            try:
                self._settings.close()
            except Exception:
                pass
            self._settings = SettingsPanel(self)

    def set_material(self, name):
        """换材质：只换底图和文字色，宽度不变，所以原地重画即可"""
        if name not in MATERIALS or name == self.material:
            return
        self.material = name
        _cfg_patch({"material": name})
        self._morph_reset()
        self._scene_cache.clear()      # 圆环轨道色、描边色都跟着材质走
        self._morph_cache.clear()
        self._panel_cache.clear()      # 老材质的底图留着没用，还占内存
        self.canvas.delete("all")
        self._cols = {}
        self._build()
        self._update()

    def toggle_column(self, key):
        if key not in COLUMN_KEYS:
            return
        on = set(self._cols_on)
        if key in on:
            if len(on) <= 1:
                return                 # 至少留一列
            on.discard(key)
        else:
            if self._cap6 and len(self._columns()) + len(self._ctrl_cols()) >= MAX_VISIBLE_ITEMS:
                return                 # 已达 6 项上限：先取消一项，或把上限开关关掉
            on.add(key)
        self.set_columns([k for k in COLUMN_KEYS if k in on])

    def toggle_ctrl(self, key):
        """条内操控显示项开关（不是必选项，可以全部取消）；开启上限时与硬件项合计不超过 6 项"""
        if key not in CTRL_KEYS:
            return
        on = set(self._ctrls_on)
        if key in on:
            on.discard(key)
        else:
            if self._cap6 and len(self._columns()) + len(self._ctrl_cols()) >= MAX_VISIBLE_ITEMS:
                return
            on.add(key)
        self.set_controls([k for k in CTRL_KEYS if k in on])

    def set_cap6(self, on):
        """开关「总项数上限 6」：开启时把超出的已选项收敛到 6 项并记住。"""
        on = bool(on)
        if on == self._cap6:
            return
        self._cap6 = on
        upd = {"cap6": on}
        if on:
            cols, ctrls = _apply_cap(self._cols_on, self._ctrls_on, True)
            if cols != self._cols_on:
                self._cols_on = cols
                upd["columns"] = cols
            if ctrls != self._ctrls_on:
                self._ctrls_on = ctrls
                upd["controls"] = ctrls
        _cfg_patch(upd)
        self._rebuild_strip()
        self._ensure_ctl_refresh()

    def set_controls(self, keys):
        """改条内显示的操控项：存配置；条宽跟着变，整条重建并拉起新项的读数"""
        keys = _sanitize_ctrls(keys)
        cols = self._cols_on
        if self._cap6:
            cols, keys = _apply_cap(cols, keys, True)
        if keys == self._ctrls_on and cols == self._cols_on:
            return
        if cols != self._cols_on:
            self._cols_on = cols
            _cfg_patch({"columns": cols})
        if keys != self._ctrls_on:
            self._ctrls_on = keys
            _cfg_patch({"controls": keys})
        self._rebuild_strip()
        self._ensure_ctl_refresh()

    def set_columns(self, keys):
        """改显示项：胶囊宽度会变，窗口尺寸、内容、底图全部按新宽度重建"""
        keys = _sanitize_cols(keys)
        ctrls = self._ctrls_on
        if self._cap6:
            keys, ctrls = _apply_cap(keys, ctrls, True)
        if keys == self._cols_on and ctrls == self._ctrls_on:
            return
        if ctrls != self._ctrls_on:
            self._ctrls_on = ctrls
            _cfg_patch({"controls": ctrls})
        if keys != self._cols_on:
            self._cols_on = keys
            _cfg_patch({"columns": keys})
        self._rebuild_strip()
        self._ensure_ctl_refresh()

    def _rebuild_strip(self):
        """列清单变了（宽度跟着变）：窗口尺寸、内容、底图全部按新宽度重建"""
        self._morph_reset()
        self._scene_cache.clear()
        self._morph_cache.clear()
        self._panel_cache.clear()
        self.canvas.delete("all")
        self._cols = {}
        self.w = self.S(self._strip_w())
        self.h = self.h0 = self.S(STRIP_H)
        self.grow = self.S(MORPH_GROW)
        self.win_h = self.h + self.grow + self.S(MORPH_WIN_PAD)
        self._apply_geometry()
        self._build()
        self._update()

    def _set_rate(self):
        self.set_rate_value(self._rate_var.get())

    def _quit(self):
        if self._settings is not None:
            try:
                self._settings.top.destroy()
            except Exception:
                pass
            self._settings = None
        try:
            self.ctl.shutdown()          # 让常驻 PowerShell worker 安静退出
        except Exception:
            pass
        try:
            self.sampler.stop()
        finally:
            self.root.destroy()

    # ------------------------------------------------------------ 开机自启
    @staticmethod
    def _startup_dir():
        return os.path.join(os.environ.get("APPDATA", ""),
                            r"Microsoft\Windows\Start Menu\Programs\Startup")

    def _autostart_path(self):
        return os.path.join(self._startup_dir(), "动态岛硬件状态.vbs")

    def _autostart_enabled(self):
        try:
            return os.path.exists(self._autostart_path())
        except Exception:
            return False

    def _toggle_autostart(self):
        path = self._autostart_path()
        try:
            if self._autostart_enabled():
                os.remove(path)
            elif FROZEN:
                content = (
                    'Set sh = CreateObject("WScript.Shell")\r\n'
                    f'sh.Run Chr(34) & "{sys.executable}" & Chr(34), 0, False\r\n'
                )
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            else:
                pyw = sys.executable.replace("python.exe", "pythonw.exe")
                if not os.path.exists(pyw):
                    pyw = sys.executable
                content = (
                    'Set sh = CreateObject("WScript.Shell")\r\n'
                    f'sh.Run Chr(34) & "{pyw}" & Chr(34) & " " & Chr(34) & '
                    f'"{SCRIPT_PATH}" & Chr(34), 0, False\r\n'
                )
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
        except Exception:
            pass

    # ------------------------------------------------------------ 全屏自动隐藏
    def set_fs_hide(self, on):
        """开关全屏自动隐藏，顺便记住选择（下次启动还是这个状态）"""
        on = bool(on)
        if on != self._fs_hide:
            self._fs_trace("switch -> %s" % ("on" if on else "off"))
        self._fs_hide = on
        _cfg_patch({"fs_hide": self._fs_hide})
        if not self._fs_hide:
            self._fs_streak = 0
            if self._hidden_for_fullscreen:
                self._show_island()
            else:
                # v3.6.5：关掉开关立刻回到最上层（哪怕之前被旧逻辑置底过），不等下一拍
                self._apply_z(True)
                self._glass_reassert()

    def _set_fs_hide(self):
        self.set_fs_hide(bool(self._fs_var.get()))

    def _fullscreen_tick(self):
        try:
            fs, fdet = self._fullscreen_probe()
            cov, cdet = self._covered_by_window()
            # v3.6.6：开关语义回到「全屏/遮挡时隐藏」（用户确认：窗口最大化盖住岛也算）
            #   covered = 真全屏(fs：F11/全屏视频/游戏) 或被别的顶层窗口压住岛顶(cov)
            #   开关关着 -> 什么都不做：不隐藏，永远置顶
            #   开关开着 -> covered 连续两拍（约 3 秒）确认后隐藏（withdraw，
            #               不是置底）；窗口让开/退出全屏后下一拍（约 1.5 秒）回来
            #   设置面板开着时不算 covered：面板是关开关的唯一入口，开着时就得留着，
            #   不然一开开关面板就连岛一起消失、再也没处关（v3.6.2 的老毛病）
            covered = fs or cov
            detail = fdet if fs else cdet
            panel_open = self._settings is not None
            let_way = covered and not panel_open
            prev = self._fs_streak
            if let_way:
                self._fs_streak = min(3, self._fs_streak + 1)
            else:
                self._fs_streak = 0
            if self._fs_streak != prev:
                self._fs_trace("streak=%+d %s%s" % (self._fs_streak, detail,
                                                   "" if self._fs_hide else " [switch off]"))
            if self._fs_hide and let_way and self._fs_streak >= 2:
                if not self._hidden_for_fullscreen:
                    self._hidden_for_fullscreen = True
                    # 面板开着时不会走到这里（let_way 已排除）；防御一下
                    if self._settings is not None:
                        try:
                            self._settings.close()
                        except Exception:
                            pass
                        self._settings = None
                    self._fs_trace("hide " + detail)
                    self.root.withdraw()
                    if self.gtop is not None:
                        self.gtop.withdraw()
            elif self._hidden_for_fullscreen and (not let_way or not self._fs_hide):
                self._fs_trace("show " + detail)
                self._show_island()
            # 没被藏起来就一直置顶：不再有「置底」这条路径（置底照样会被窗口盖住看不见）
            if not self._hidden_for_fullscreen:
                self._apply_z(True)
                self._glass_reassert()
        finally:
            self.root.after(1500, self._fullscreen_tick)

    def _win_hwnd(self):
        try:
            h = self.root.winfo_id()
            return user32.GetAncestor(h, 2) or h
        except Exception:
            return 0

    def _apply_z(self, on_top):
        """on_top=True 顶在最上层；False 直接压到所有窗口下面（HWND_BOTTOM）"""
        if getattr(self, "_z_bottom", False) == (not on_top):
            return
        self._z_bottom = not on_top
        try:
            self.root.wm_attributes("-topmost", on_top)
            hwnd = self._win_hwnd()
            if on_top:
                self.root.lift()
                if hwnd:
                    user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0,
                                        0x0001 | 0x0002 | 0x0010)
            elif hwnd:
                user32.SetWindowPos(hwnd, ctypes.c_void_p(1), 0, 0, 0, 0,
                                    0x0001 | 0x0002 | 0x0010)
            if self.gtop is not None:
                self.gtop.wm_attributes("-topmost", on_top)
                gh = self._hwnd_of(self.gtop)
                if gh:
                    if on_top:
                        # 玻璃层紧贴在主窗口下面，文字才不会被自己的底图盖住
                        user32.SetWindowPos(gh, ctypes.c_void_p(hwnd), 0, 0, 0, 0,
                                            0x0001 | 0x0002 | 0x0010)
                    else:
                        user32.SetWindowPos(gh, ctypes.c_void_p(1), 0, 0, 0, 0,
                                            0x0001 | 0x0002 | 0x0010)
            self._fs_trace("z -> %s  %s" % ("top" if on_top else "bottom",
                                            "置顶保持可见" if on_top else "被压到最底层"))
        except Exception:
            pass

    def _covered_by_window(self):
        """岛顶那块面积现在被别的顶层窗口压着吗。
        从 z 序最上面往下扫，第一个与岛窗口矩形相交 ≥6% 的（跳过桌面、任务栏、
        开始菜单、cloaked UWP、最小化窗口和自己的窗口）就是压在上面那个。"""
        rect = wt.RECT()
        hwnd = self._win_hwnd()
        if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False, "norect"
        area = max(1, (rect.right - rect.left) * (rect.bottom - rect.top))
        mine = os.getpid()
        hit = []

        def _cb(h, _lp):
            try:
                if not user32.IsWindowVisible(h) or user32.IsIconic(h):
                    return True
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if pid.value == mine:
                    return True
                buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(h, buf, 256)
                cls = buf.value
                if cls in _SHELL_CLASSES:
                    return True
                if dwmapi is not None:
                    cl = ctypes.c_int(0)
                    dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cl), ctypes.sizeof(cl))
                    if cl.value:
                        return True
                r = wt.RECT()
                if not user32.GetWindowRect(h, ctypes.byref(r)):
                    return True
                ix = min(rect.right, r.right) - max(rect.left, r.left)
                iy = min(rect.bottom, r.bottom) - max(rect.top, r.top)
                if ix > 0 and iy > 0 and ix * iy >= area * 0.06:
                    hit.append("%s rect=%d,%d %dx%d" % (cls, r.left, r.top,
                                                        r.right - r.left, r.bottom - r.top))
                    return False          # 找到 z 序最上面那个就够
            except Exception:
                pass
            return True

        try:
            user32.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.c_void_p)(_cb),
                               None)
        except Exception:
            pass
        return (True, "covered " + hit[0]) if hit else (False, "free")

    def _fs_trace(self, msg):
        """全屏隐藏的取证日志：%LOCALAPPDATA%\\LINDONG-EGGY\\fs.log，超过 400KB 自动截半。
        只在「藏起来 / 放出来」这种状态翻转时写，平时不产生任何 IO。"""
        try:
            os.makedirs(_cfg_dir(), exist_ok=True)   # 新装机没有配置目录，不建的话日志永远写不出来
            path = os.path.join(_cfg_dir(), "fs.log")
            if os.path.exists(path) and os.path.getsize(path) > 400 * 1024:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-1000:]
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(tail)
            with open(path, "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (time.strftime("%m-%d %H:%M:%S"), msg))
        except Exception:
            pass

    def _show_island(self):
        self._hidden_for_fullscreen = False
        try:
            self.root.deiconify()
            if self.gtop is not None:
                self.gtop.deiconify()
            self._z_bottom = True          # 让下面的 _apply_z 真的把它顶回最上层
            self._apply_z(True)
            self._apply_geometry()
        except Exception:
            pass

    def _fullscreen_probe(self):
        """判断前台是不是真全屏，顺手返回一句人话描述（写日志用）。
        三路判断，任一命中就算全屏：
        1) SHQueryUserNotificationState 报「有全屏程序」—— 独占全屏游戏、F11 浏览器、
           播放器全屏都会走这条，是 Windows 自己给系统的信号，最可信；
        2) 前台顶层窗口（先 GetAncestor 拉到顶层）矩形覆盖所在显示器 ≥95% 且左上角贴边；
        3) 以上都先排除：自己的窗口、桌面/任务栏、最大化窗口、cloaked UWP、最小化/隐藏。
        """
        st = quns_state()
        if st in (2, 3, 4, 7):
            return True, "quns=%d" % st
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False, "no-fg quns=%d" % st
        # 前台经常是子窗口（游戏渲染窗、浏览器渲染层），拉到顶层再量
        try:
            root_hwnd = user32.GetAncestor(hwnd, 2) or hwnd          # GA_ROOT
        except Exception:
            root_hwnd = hwnd
        own = self.root.winfo_id()
        try:
            own_root = user32.GetAncestor(own, 2) or own
        except Exception:
            own_root = own
        if hwnd == own or root_hwnd in (own, own_root):
            return False, "self quns=%d" % st
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(root_hwnd, buf, 256)
        cls = buf.value
        if cls in _SHELL_CLASSES:
            return False, "shell:%s quns=%d" % (cls, st)
        # 最小化 / 不可见的窗口不算（切到桌面时前台窗口可能就是这种）
        if not user32.IsWindowVisible(root_hwnd) or user32.IsIconic(root_hwnd):
            return False, "hidden:%s quns=%d" % (cls, st)
        # UWP 会被 DWM「隐身」（切走但还占着前台），这种不是真的在全屏
        if dwmapi is not None:
            try:
                cloaked = ctypes.c_int(0)
                dwmapi.DwmGetWindowAttribute(root_hwnd, 14, ctypes.byref(cloaked),
                                             ctypes.sizeof(cloaked))
                if cloaked.value:
                    return False, "cloaked:%s quns=%d" % (cls, st)
            except Exception:
                pass
        rect = wt.RECT()
        if not user32.GetWindowRect(root_hwnd, ctypes.byref(rect)):
            return False, "norect:%s quns=%d" % (cls, st)
        # 最大化窗口的矩形比屏幕还大一圈，且 IsZoomed 为真 —— 先排掉
        if user32.IsZoomed(root_hwnd):
            return False, "zoomed:%s quns=%d" % (cls, st)
        hmon = user32.MonitorFromWindow(root_hwnd, 2)      # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not hmon or not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return False, "nomon:%s quns=%d" % (cls, st)
        r = mi.rcMonitor
        mw = max(1, r.right - r.left)
        mh = max(1, r.bottom - r.top)
        w = max(0, rect.right - rect.left)
        h = max(0, rect.bottom - rect.top)
        cover = (w * h) / float(mw * mh)
        detail = ("%s rect=%d,%d %dx%d mon=%dx%d cover=%.2f quns=%d"
                  % (cls, rect.left, rect.top, w, h, mw, mh, cover, st))
        if cover >= 0.95 and abs(rect.left - r.left) <= 12 and abs(rect.top - r.top) <= 12:
            return True, "rect " + detail
        return False, detail

    # ------------------------------------------------------------ 启动
    def run(self):
        self.root.mainloop()


# 单实例：两个灵动岛叠在一起时，「全屏自动隐藏」只藏了其中一个，
# 另一个照样悬在全屏画面上 —— 看起来就像「根本没修好」
_SINGLETON_HANDLE = None


def acquire_single_instance() -> bool:
    """拿到进程级互斥体才算第一份；已有一份在跑就返回 False"""
    global _SINGLETON_HANDLE
    try:
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        h = kernel32.CreateMutexW(None, True, "Local\\LingDongEGGY.SingleInstance")
        if not h:
            return True                      # 建不出来就照常跑，别把程序锁死
        if ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
            return False
        _SINGLETON_HANDLE = h
        return True
    except Exception:
        return True


def main():
    if not acquire_single_instance():
        try:
            ctypes.windll.user32.MessageBoxW(
                0, "灵动岛已经在运行了。\n\n如果是旧版本还挂在屏幕上，"
                   "先在托盘/屏幕上右键旧的选「退出灵动岛」，再启动这个。",
                APP_NAME, 0x40)
        except Exception:
            pass
        return
    try:
        IslandApp().run()
    except Exception as exc:                     # GUI 程序没有控制台，弹窗告知
        try:
            ctypes.windll.user32.MessageBoxW(0, f"启动失败：\n{exc}", APP_NAME, 0x10)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
