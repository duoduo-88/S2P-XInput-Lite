"""Detect running programs that may also open the physical controller.

Steam Input, controller remappers and emulators with SDL HIDAPI support can
open the same Switch 2 Pro Controller HID interface and send their own output
reports. When that happens the controller may stop accepting this program's
rumble reports. HidHide is intentionally absent: this program uses it to hide
the physical controller from those tools.
"""

import os


# Lower-case executable name -> display name.
KNOWN_CONFLICTING_PROGRAMS = {
    # Platforms with their own controller layer.
    "steam.exe": "Steam",
    "glossitarget.exe": "GlosSI",
    # Controller remappers and drivers.
    "betterjoy.exe": "BetterJoy",
    "betterjoyforcemu.exe": "BetterJoy",
    "ds4windows.exe": "DS4Windows",
    "rewasd.exe": "reWASD",
    "rewasdengine.exe": "reWASD",
    "rewasdtray.exe": "reWASD",
    "rewasdservice.exe": "reWASD",
    "x360ce.exe": "x360ce",
    "x360ce_x64.exe": "x360ce",
    "joytokey.exe": "JoyToKey",
    "antimicrox.exe": "AntiMicroX",
    "antimicro.exe": "AntiMicro",
    "dsx.exe": "DSX",
    "xpadder.exe": "Xpadder",
    "inputmapper.exe": "InputMapper",
    "xoutput.exe": "XOutput",
    "gopher.exe": "Gopher360",
    "gopher360.exe": "Gopher360",
    "controllercompanion.exe": "Controller Companion",
    "padforge.exe": "PadForge",
    # Emulators that can open Switch controllers directly through SDL.
    "ryujinx.exe": "Ryujinx",
    "yuzu.exe": "yuzu",
    "suyu.exe": "suyu",
    "sudachi.exe": "Sudachi",
    "citron.exe": "Citron",
    "eden.exe": "Eden",
    "torzu.exe": "torzu",
    "cemu.exe": "Cemu",
    "dolphin.exe": "Dolphin",
    "retroarch.exe": "RetroArch",
    "pcsx2.exe": "PCSX2",
    "pcsx2-qt.exe": "PCSX2",
    "rpcs3.exe": "RPCS3",
    "ppssppwindows.exe": "PPSSPP",
    "ppssppwindows64.exe": "PPSSPP",
    "xenia.exe": "Xenia",
    "xenia_canary.exe": "Xenia",
    "shadps4.exe": "shadPS4",
}

# Executables whose release builds carry a variant suffix.
KNOWN_CONFLICTING_PREFIXES = (
    ("duckstation", "DuckStation"),
)


def _running_process_names():
    """Return lower-case executable names of running processes (Windows)."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)
    ]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)
    ]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return []
    names = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            names.append(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return names


def match_conflicting_programs(process_names):
    """Map executable names to unique display names, in first-seen order."""
    found = []
    for raw in process_names:
        name = str(raw).strip().lower()
        display = KNOWN_CONFLICTING_PROGRAMS.get(name)
        if display is None:
            for prefix, prefix_display in KNOWN_CONFLICTING_PREFIXES:
                if name.startswith(prefix) and name.endswith(".exe"):
                    display = prefix_display
                    break
        if display is not None and display not in found:
            found.append(display)
    return found


def conflict_warning(programs, language="zh"):
    """Return a one-line warning naming the detected programs, or None."""
    if not programs:
        return None
    names = ", ".join(programs) if language == "en" else "、".join(programs)
    if language == "en":
        return (
            f"Programs that may also control the controller are running: {names}. "
            "If rumble stalls or the controller reconnects, turn off Steam Input "
            "(Switch controller support) for it, or fully exit these programs "
            "and reconnect the controller.\n"
        )
    return (
        f"偵測到可能同時控制手把的程式：{names}。"
        "若出現震動壅塞或斷線重連，請關閉其 Steam 輸入（Switch 手把支援），"
        "或完全結束這些程式後重新插拔手把。\n"
    )


def hidhide_warning(language="zh"):
    """Explain why an unhidden physical controller can stall rumble."""
    if language == "en":
        return (
            "HidHide is not hiding the physical controller, so games can see "
            "both it and the virtual XInput controller and send rumble to both. "
            "Click the HidHide status at the bottom of the window to finish setup."
        )
    return (
        "HidHide 沒有隱藏實體手把：遊戲會同時看到實體手把與虛擬 XInput 手把，"
        "並可能同時對兩者送出震動。請點擊視窗下方的 HidHide 狀態完成設定。"
    )


def detect_conflicting_programs():
    """Return display names of running programs that may grab the controller.

    Never raises: detection is advisory and must not affect the connection.
    """
    try:
        return match_conflicting_programs(_running_process_names())
    except Exception:
        return []
