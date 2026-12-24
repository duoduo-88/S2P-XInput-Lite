import os
import sys

from support_log import (
    STARTUP_LOG_PATH_ENV,
    attach_gui_startup_capture,
    write_startup_field,
)


_STARTUP_LOG_STREAM = None
if (
    STARTUP_LOG_PATH_ENV in os.environ
    or getattr(sys, "stderr", None) is None
):
    _STARTUP_LOG_STREAM = attach_gui_startup_capture(__file__)


import configparser
import ctypes
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import logging
import math
import queue
import subprocess
import signal
import threading
import time
import tkinter as tk
import _tkinter
import uuid
import webbrowser
from collections import deque
from tkinter import ttk, messagebox, simpledialog, filedialog, font as tkfont
from ctypes import wintypes
from pathlib import Path
import serial.tools.list_ports
import winreg
from version import APP_TITLE, VERSION
from application_paths import installation_directory
from esp32_detection import (
    S2P_FIRMWARE_PRODUCT,
    S2P_FIRMWARE_VERSION,
    stable_usb_serial,
    verified_firmware_status,
    find_esp32_firmware,
    find_esp32_port,
)
from dialog_layout import (
    StartupBannerText,
    centered_message_box,
    focus_new_window,
    has_grab,
    install_centered_dialogs,
    install_focus_new_windows,
    release_grab,
    startup_banner_geometry,
)
from direction_deadzones import CUSTOM_DEADZONE_KEY
from firmware_flash_guard import FlashProbeError, probe_esp32_flash_size
from custom_firmware import (
    CustomFirmwareError,
    file_sha256,
    inspect_custom_firmware,
)
from gamepad_aim_display import DISPLAY_RESTORE_RETRY_MS
from restore_hook import RestoreHook
from standalone_profile import (
    StandaloneTransferError,
    compile_standalone_profile,
    set_esp32_mode,
    write_standalone_profile,
)
from stick_curve import apply_stick_curve
from switch2_input import battery_level, SWITCH_BUTTONS
from config_utils import (
    CONFIG_PATH,
    DEFAULT_CONFIG_PATH,
    PROFILE_DIR,
    PROFILE_SECTIONS,
    SettingsFileChanges,
    apply_profile,
    atomic_write_config,
    atomic_write_bytes,
    build_profile,
    ensure_bundled_profiles,
    is_protected_profile,
    list_profiles,
    load_config,
    load_accelerometer_calibration,
    load_gyro_bias,
    load_magnetometer_bias,
    load_magnetometer_matrix,
    load_magnetometer_scale,
    load_stick_calibration,
    parse_output_shape_steps,
    profile_path,
    read_profile,
    rename_profile,
    save_profile,
    select_standalone_calibration_id,
    set_config_text,
    validate_profile_name,
    config_file_lock,
)
from command_queue import enqueue_controller_command
from profile_history import (
    archive_before_save,
    delete_history,
    discard_version,
    finish_restored_version,
    history_dir_for,
    is_newer,
    list_versions,
    profile_bytes,
    rename_history,
    undo_restored_version,
    write_restored_version,
)
from idle_disconnect import (
    IDLE_DISCONNECT_OPTIONS,
    load_idle_disconnect_minutes,
)
from localization import translate_text
from tooltip_layout import wrap_tooltip_text
from readable_combobox import MappingCombobox, bind_popdown_tooltip, mapping_target_label
from console_i18n import localized_print as print, set_current_language
from mapping_layers import (
    LAYER_DIR,
    import_layers_file,
    load_layers,
    save_layers,
    store_layer_state,
    validate_layer_name,
)
from settings_import import (
    SettingsImportError,
    apply_settings_import,
    scan_settings_import,
)
from mapping_targets import (
    COMBO_MAX_MEMBERS,
    COMBO_MEMBER_ORDER,
    COMBO_MIN_MEMBERS,
    COMBO_PENDING_TARGET,
    button_source_error,
    combo_members,
    format_combo_target,
    button_target_error,
    direction_target_error,
    stick_analog_direction_error,
    stick_direction_mode_error,
    stick_setting_key_error,
    validate_profile_mapping_targets,
)
from settings_schema import SECTION_SCHEMAS, SettingValidationError, normalize_config_in_place, validate_config_sections
from audio_sources import format_source_list
from gyro_compensation import COMPENSATION_FIELDS, profile_compensation
from gyro_compensation_window import GyroCompensationSettings
from runtime_status import settings_reload_result
from parameter_controls import (
    bind_drag_adjust,
    show_restore_menu,
    widget_is_disabled,
)
from single_instance import (
    GYRO_SETTINGS_ACTION,
    SETTINGS_INSTANCE_NAME,
    SingleInstance,
    activate_tk_window,
    keep_tk_root_until_exit,
)
from system_tray import SystemTrayIcon
from gui_settings import (
    apply_gui_settings_to_config,
    canonical_settings_snapshot,
    collect_gui_settings,
    config_settings_bundle,
)
from unsaved_changes import describe_layer_changes, describe_settings_changes
from gui_sections.direction_deadzone import DirectionDeadzonePreview
from gui_sections.language_rows import apply_language_sized_rows
from gui_sections.extensions import open_extensions_window as _open_extensions_window
from gui_sections.extensions import open_extension_tool as _open_extension_tool
from gui_sections.extensions import tray_items as _extension_tray_items
from gui_sections.extensions import check_permission_requests as _check_extension_permissions
from gui_sections import (
    build_main_layout,
    build_stick_section,
    build_rumble_section,
    build_mapping_buttons_section,
    build_stick_mapping_section,
    build_mapping_layers_section,
    build_audio_haptics_section,
    build_gyro_section,
    build_status_and_footer,
)
from hidhide_manager import (
    configure_hidhide,
    inspect_hidhide,
    remove_hidhide_configuration,
)
from update_manager import (
    UpdateCheckError,
    automatic_update_checks_enabled,
    check_latest_release,
    ignored_update_version,
    is_newer_version,
    save_update_preferences,
)


_GUI_LANGUAGE = "zh"
_GUI_ROOT = None
_MESSAGEBOX_FUNCTIONS = {}
HIDHIDE_DOWNLOAD_URL = "https://github.com/nefarius/HidHide/releases/latest"
LOGGER = logging.getLogger(__name__)


GYRO_DEFAULT_KEYS = (
    "activation_mode", "activation_buttons", "activation_match", "target",
    "motion_mode", "tilt_axis", "tilt_recenter_button", "tilt_max_angle",
    "tilt_deadzone", "tilt_smoothing_ms", "stick_sensitivity",
    "mouse_sensitivity", "deadzone", "stick_anti_deadzone",
    "response_curve", "curve_strength", "smoothing_ms", "invert_x",
    "invert_y", "x_ratio", "y_ratio", "accel_suppression",
    "x_compensation", "y_compensation", "compensation_keep_limit",
    "adaptive_deadzone", "button_stabilization_mode", "button_freeze_ms",
    "stabilization_buttons",
    "player_space",
)


def _parse_gyro_button_setting(raw_value, valid_buttons, fallback=()):
    """Parse a stable, de-duplicated controller-button list."""
    valid = set(valid_buttons)
    result = []
    for item in str(raw_value or "").split(","):
        name = item.strip().upper()
        if name and name != "NONE" and name in valid and name not in result:
            result.append(name)
    if result:
        return result
    return [name for name in fallback if name in valid]


class _SuppressedKeyboardCapture:
    """Capture global key transitions without activating Windows hotkeys."""

    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_SYSKEYDOWN = 0x0104
    WM_SYSKEYUP = 0x0105
    WM_QUIT = 0x0012

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = (
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        )

    def __init__(self, output_queue):
        self.output_queue = output_queue
        self._ready = threading.Event()
        self._running = False
        self._thread = None
        self._thread_id = 0
        self._hook = None
        self._callback = None

    def start(self):
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="KeyboardMappingCapture",
        )
        self._thread.start()
        self._ready.wait(timeout=1.0)
        return self._running

    def stop(self):
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(
                self._thread_id, self.WM_QUIT, 0, 0
            )
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and threading.current_thread() is not thread
        ):
            thread.join(timeout=1.0)
        self._thread = None

    def _run(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hook_proc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.SetWindowsHookExW.argtypes = (
            ctypes.c_int,
            hook_proc_type,
            wintypes.HINSTANCE,
            wintypes.DWORD,
        )
        user32.UnhookWindowsHookEx.argtypes = (ctypes.c_void_p,)
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)

        def low_level_keyboard_proc(code, message, data_pointer):
            if code >= 0 and message in (
                self.WM_KEYDOWN,
                self.WM_KEYUP,
                self.WM_SYSKEYDOWN,
                self.WM_SYSKEYUP,
            ):
                data = ctypes.cast(
                    data_pointer,
                    ctypes.POINTER(self.KBDLLHOOKSTRUCT),
                ).contents
                self.output_queue.put((
                    message in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN),
                    int(data.vkCode),
                ))
                # Do not pass the event to Explorer: Win+D, Win+E, etc. are
                # capture values here, not commands to execute immediately.
                return 1
            return user32.CallNextHookEx(None, code, message, data_pointer)

        self._callback = hook_proc_type(low_level_keyboard_proc)
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook = user32.SetWindowsHookExW(
            self.WH_KEYBOARD_LL,
            self._callback,
            kernel32.GetModuleHandleW(None),
            0,
        )
        self._running = bool(self._hook)
        self._ready.set()
        if not self._running:
            return
        try:
            message = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        finally:
            if self._hook:
                user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
            self._callback = None
            self._running = False
            self._thread_id = 0


def _capture_name_from_vk(vk_code):
    """Return the keyboard-mapping token for a Windows virtual-key code."""
    if 0x30 <= vk_code <= 0x39 or 0x41 <= vk_code <= 0x5A:
        return chr(vk_code)
    if 0x70 <= vk_code <= 0x7B:
        return f"F{vk_code - 0x6F}"
    return {
        0x08: "BACKSPACE", 0x09: "TAB", 0x0D: "ENTER",
        0x10: "SHIFT", 0x11: "CTRL", 0x12: "ALT",
        0x1B: "ESC", 0x20: "SPACE", 0x21: "PAGEUP",
        0x22: "PAGEDOWN", 0x23: "END", 0x24: "HOME",
        0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN",
        0x2D: "INSERT", 0x2E: "DELETE",
        0x5B: "WIN", 0x5C: "WIN",
        0xA0: "SHIFT", 0xA1: "SHIFT",
        0xA2: "CTRL", 0xA3: "CTRL",
        0xA4: "ALT", 0xA5: "ALT",
        0xAD: "VOLUME_MUTE", 0xAE: "VOLUME_DOWN", 0xAF: "VOLUME_UP",
        0xB0: "MEDIA_NEXT_TRACK", 0xB1: "MEDIA_PREV_TRACK",
        0xB2: "MEDIA_STOP", 0xB3: "MEDIA_PLAY_PAUSE",
    }.get(int(vk_code))


def _install_localized_messageboxes():
    """讓既有對話框自動套用目前語言，不必重複兩套流程。"""
    for name in (
        "showinfo", "showwarning", "showerror",
        "askquestion", "askokcancel", "askretrycancel",
        "askyesno", "askyesnocancel",
    ):
        original = getattr(messagebox, name)
        _MESSAGEBOX_FUNCTIONS[name] = original

        def localized(title, message, *args, _original=original, **kwargs):
            parent = kwargs.get("parent")
            if parent is None and _GUI_ROOT is not None:
                try:
                    focused = _GUI_ROOT.focus_get()
                    parent = (
                        focused.winfo_toplevel()
                        if focused is not None else _GUI_ROOT
                    )
                    if not parent.winfo_exists():
                        parent = _GUI_ROOT
                except (tk.TclError, AttributeError):
                    parent = _GUI_ROOT
                kwargs["parent"] = parent

            if parent is not None:
                try:
                    # 指定 parent 已足以讓系統對話框隸屬於本程式。
                    # 不呼叫 lift()，避免把整個 Tk 視窗群組拉到其他應用程式前面。
                    parent.update_idletasks()
                except (tk.TclError, AttributeError):
                    kwargs.pop("parent", None)
                    parent = None

            # Windows centers MessageBox on the screen; keep it over the window.
            # A hidden focused dialog falls back to the main window.
            with centered_message_box(parent, _GUI_ROOT):
                return _original(
                    translate_text(title, _GUI_LANGUAGE),
                    translate_text(message, _GUI_LANGUAGE),
                    *args,
                    **kwargs
                )

        setattr(messagebox, name, localized)


_install_localized_messageboxes()
# Message boxes are centered by the localized wrapper above.
install_centered_dialogs(lambda: _GUI_ROOT, messageboxes=False)

# 優先使用 Per-Monitor V2，讓 4K 與多螢幕環境取得正確 DPI。
# 舊版 Windows 不支援時再逐級退回。
try:
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(
        ctypes.c_void_p(-4)
    ):
        raise OSError("Per-Monitor V2 DPI awareness unavailable")
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def configure_tk_dpi(root):
    """依目前視窗所在螢幕的實際 DPI 設定 Tk，回傳 UI 比例。"""
    root.update_idletasks()

    dpi = 0.0
    try:
        get_dpi_for_window = ctypes.windll.user32.GetDpiForWindow
        get_dpi_for_window.argtypes = [ctypes.c_void_p]
        get_dpi_for_window.restype = ctypes.c_uint
        dpi = float(
            get_dpi_for_window(
                ctypes.c_void_p(root.winfo_id())
            )
        )
    except Exception:
        pass

    if dpi <= 0.0:
        try:
            dpi = float(root.winfo_fpixels("1i"))
        except Exception:
            dpi = 96.0

    dpi = max(72.0, min(288.0, dpi))
    root.tk.call("tk", "scaling", dpi / 72.0)
    return dpi / 96.0

STATUS_PATH = Path(__file__).with_name("controller_status.json")
# Sensor calibration started without a controller waits this long for one.
GYRO_CALIBRATION_CONNECT_TIMEOUT_SECONDS = 120
GYRO_CALIBRATION_CONNECT_POLL_MS = 500

PYTHON_EXE = Path(sys.executable)

if PYTHON_EXE.name.lower() == "pythonw.exe":
    PYTHON_EXE = PYTHON_EXE.with_name(
        "python.exe"
    )

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INSTALLATION_ROOT = installation_directory(PROJECT_ROOT)
HIDHIDE_APPLICATION_PATHS = (
    PYTHON_EXE,
    PROJECT_ROOT / "src" / "raw_hid_probe.exe",
)
STARTUP_IMAGE_PATH = (
    PROJECT_ROOT
    / "image"
    / "S2P-XInput-Lite-600x340.png"
)

ESPTOOL_PATH = (
    PROJECT_ROOT
    / "esp32s3"
    / "tools"
    / "esptool.exe"
)

FIRMWARE_DIR = (
    PROJECT_ROOT
    / "esp32s3"
    / "firmware"
)

BOOTLOADER_PATH = (
    FIRMWARE_DIR
    / "bootloader.bin"
)

PARTITION_PATH = (
    FIRMWARE_DIR
    / "partition-table.bin"
)

APP_FIRMWARE_PATH = (
    FIRMWARE_DIR
    / "esp32s3_bluedroid_bridge.bin"
)

ESPRESSIF_USB_VID = 0x303A
ESP32S3_USB_SERIAL_JTAG_PID = 0x1001

def estimate_shape_circularity_error(shape_steps):
    """Estimate a 32-sector RMS circularity error."""
    try:
        steps = max(0, min(10, int(round(float(shape_steps)))))
    except (TypeError, ValueError, tk.TclError):
        steps = 0
    blend = steps / 10.0
    squared_errors = []
    for index in range(32):
        angle = index * math.pi / 16.0
        square_scale = 1.0 / max(
            abs(math.cos(angle)), abs(math.sin(angle)), 1e-9
        )
        radial_error = blend * (square_scale - 1.0)
        squared_errors.append(radial_error * radial_error)
    return 100.0 * math.sqrt(sum(squared_errors) / len(squared_errors))


def format_shape_circularity_error(shape_steps):
    return f"{estimate_shape_circularity_error(shape_steps):.1f}%"


def normalize_slider_input(value, minimum, maximum, step=None, allowed_values=None):
    """Clamp a typed slider value and apply its normal or discrete step."""
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("slider value must be finite")
    numeric = max(float(minimum), min(float(maximum), numeric))
    if allowed_values:
        choices = tuple(float(item) for item in allowed_values)
        if not choices:
            raise ValueError("allowed_values must not be empty")
        numeric = min(choices, key=lambda item: (abs(item - numeric), item))
    elif step:
        step = float(step)
        if step <= 0:
            raise ValueError("step must be positive")
        numeric = float(minimum) + round(
            (numeric - float(minimum)) / step
        ) * step
        numeric = max(float(minimum), min(float(maximum), numeric))
    return numeric


def draw_output_shape_preview(canvas, shape_steps):
    """在提示框中畫出目前圓形到方形的輸出邊界。"""
    try:
        steps = max(0, min(10, int(round(float(shape_steps)))))
    except (TypeError, ValueError, tk.TclError):
        steps = 0
    blend = steps / 10.0
    width = int(float(canvas.cget("width")))
    center_x = width / 2.0
    center_y = 52.0
    radius = 39.0

    canvas.delete("all")
    canvas.create_rectangle(
        center_x - radius,
        center_y - radius,
        center_x + radius,
        center_y + radius,
        outline="#b8b8b8",
        dash=(3, 2),
    )
    canvas.create_oval(
        center_x - radius,
        center_y - radius,
        center_x + radius,
        center_y + radius,
        outline="#b8b8b8",
    )
    canvas.create_line(
        center_x - radius, center_y, center_x + radius, center_y,
        fill="#d0d0d0",
    )
    canvas.create_line(
        center_x, center_y - radius, center_x, center_y + radius,
        fill="#d0d0d0",
    )

    points = []
    for angle_index in range(121):
        angle = math.tau * angle_index / 120.0
        circle_x = math.cos(angle)
        circle_y = math.sin(angle)
        square_scale = 1.0 / max(abs(circle_x), abs(circle_y), 1e-9)
        output_x = circle_x * (1.0 - blend) + circle_x * square_scale * blend
        output_y = circle_y * (1.0 - blend) + circle_y * square_scale * blend
        points.extend((
            center_x + radius * output_x,
            center_y - radius * output_y,
        ))
    canvas.create_line(*points, fill="#2878c8", width=2)

    diagonal = (1.0 - blend) / math.sqrt(2.0) + blend
    point_x = center_x + radius * diagonal
    point_y = center_y - radius * diagonal
    canvas.create_line(
        center_x, center_y, point_x, point_y,
        fill="#e28a2b", dash=(3, 2),
    )
    canvas.create_oval(
        point_x - 3, point_y - 3, point_x + 3, point_y + 3,
        fill="#e28a2b", outline="",
    )
    canvas.create_text(
        center_x,
        104,
        text=(
            f"{steps}/10   Error≈"
            f"{estimate_shape_circularity_error(steps):.1f}%   "
            f"X=Y≈{diagonal:.3f}"
        ),
        fill="#333333",
    )


def _get_widget_work_area(widget):
    """取得元件所在螢幕排除工作列後的可用座標範圍。"""
    try:
        class Rect(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long),
                ("top", ctypes.c_long),
                ("right", ctypes.c_long),
                ("bottom", ctypes.c_long),
            ]

        class MonitorInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong),
                ("rcMonitor", Rect),
                ("rcWork", Rect),
                ("dwFlags", ctypes.c_ulong),
            ]

        user32 = ctypes.windll.user32
        monitor_from_window = user32.MonitorFromWindow
        monitor_from_window.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        monitor_from_window.restype = ctypes.c_void_p

        get_monitor_info = user32.GetMonitorInfoW
        get_monitor_info.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(MonitorInfo),
        ]
        get_monitor_info.restype = ctypes.c_int

        owner = widget.winfo_toplevel()
        monitor = monitor_from_window(
            ctypes.c_void_p(owner.winfo_id()),
            2,  # MONITOR_DEFAULTTONEAREST
        )

        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(MonitorInfo)
        if monitor and get_monitor_info(monitor, ctypes.byref(info)):
            work = info.rcWork
            return (
                int(work.left),
                int(work.top),
                int(work.right),
                int(work.bottom),
            )
    except Exception:
        pass

    return (
        0,
        0,
        int(widget.winfo_screenwidth()),
        int(widget.winfo_screenheight()),
    )


class ToolTip:
    """滑鼠移到元件上時顯示說明。"""

    def __init__(
        self,
        widget,
        text,
        translator=None,
        illustration=None,
        wraplength=None,
        show_condition=None,
    ):
        self.widget = widget
        self.text = text
        self.translator = translator or (lambda value: value)
        self.illustration = illustration
        self.show_condition = show_condition
        self.wraplength = (
            None if wraplength is None
            else max(160, int(wraplength))
        )
        self.window = None

        self.widget.bind("<Enter>", self.show, add="+")
        self.widget.bind("<Leave>", self.hide, add="+")
        self.widget.bind("<Destroy>", self._on_widget_destroyed, add="+")

    def _on_widget_destroyed(self, event):
        if event.widget is self.widget:
            self.hide()

    def show(self, event=None):
        if self.window is not None:
            return
        try:
            if self.show_condition is not None and not self.show_condition():
                return
            tooltip_text = self.text() if callable(self.text) else self.text
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return
        if not str(tooltip_text).strip():
            return

        # 讓提示框只隸屬於問號所在的 Tk 視窗。
        # 先隱藏並完成定位，再顯示；不使用 topmost 或 lift。
        owner = self.widget.winfo_toplevel()
        self.window = tk.Toplevel(owner)
        self.window.withdraw()
        self.window.wm_overrideredirect(True)
        try:
            self.window.transient(owner)
        except tk.TclError:
            pass

        content_parent = self.window
        if self.illustration is not None:
            content_parent = tk.Frame(
                self.window,
                relief="solid",
                borderwidth=1,
            )
            content_parent.pack()

        # Keep the project-wide 320 px tooltip width, but lay out Chinese text
        # ourselves so Tk cannot strand punctuation, numeric units or orphans.
        work_left, work_top, work_right, work_bottom = (
            _get_widget_work_area(self.widget)
        )
        work_width = max(1, work_right - work_left)
        requested_wrap = (
            320 if self.wraplength is None else self.wraplength
        )
        effective_wrap = min(
            requested_wrap,
            max(160, work_width - 32),
        )
        label = tk.Label(
            content_parent,
            text="",
            justify="left",
            relief="solid" if self.illustration is None else "flat",
            borderwidth=1 if self.illustration is None else 0,
            padx=8,
            pady=6,
            wraplength=0,
        )
        label_font = tkfont.Font(font=label.cget("font"))
        label.configure(text=wrap_tooltip_text(
            self.translator(str(tooltip_text)),
            effective_wrap,
            label_font.measure,
        ))

        label.pack(fill="x")
        if self.illustration is not None:
            # The preview drawing scales from the canvas centre, so it does not
            # need to force every illustrated tooltip to a fixed 300 px width.
            # Match the canvas to the text block while retaining enough room
            # for the graph and its one-line status caption.
            content_parent.update_idletasks()
            illustration_width = max(
                220,
                min(300, label.winfo_reqwidth() - 16),
            )
            canvas = tk.Canvas(
                content_parent,
                width=illustration_width,
                height=116,
                bg=label.cget("background"),
                highlightthickness=0,
            )
            canvas.pack(padx=8, pady=(0, 7))
            self.illustration(canvas)

        # 先計算泡泡視窗的實際大小
        self.window.update_idletasks()

        tooltip_width = (
            self.window.winfo_reqwidth()
        )

        tooltip_height = (
            self.window.winfo_reqheight()
        )

        # 預設顯示在問號右下方
        x = (
            self.widget.winfo_rootx()
            + 25
        )

        y = (
            self.widget.winfo_rooty()
            + max(25, self.widget.winfo_height() + 5)
        )

        # 使用 Windows 工作區，而不是整個螢幕範圍。
        # 工作區會排除底部、上方或側邊工作列，也支援多螢幕。
        edge_margin = 5
        widget_x = self.widget.winfo_rootx()
        widget_y = self.widget.winfo_rooty()

        # 右側超出可用工作區時，改到問號左側。
        if x + tooltip_width > work_right - edge_margin:
            x = widget_x - tooltip_width - edge_margin

        # 下方會碰到工作列或超出工作區時，改到問號上方。
        if y + tooltip_height > work_bottom - edge_margin:
            y = widget_y - tooltip_height - edge_margin

        # 最後限制在目前螢幕的工作區內。
        max_x = max(
            work_left + edge_margin,
            work_right - tooltip_width - edge_margin,
        )
        max_y = max(
            work_top + edge_margin,
            work_bottom - tooltip_height - edge_margin,
        )
        x = max(work_left + edge_margin, min(x, max_x))
        y = max(work_top + edge_margin, min(y, max_y))

        self.window.wm_geometry(
            f"+{x}+{y}"
        )

        # 定位完成後才顯示。transient 會讓提示框維持在它所屬的
        # 主視窗／編輯視窗前方，但不會提升整個程式的 Windows 層級。
        self.window.deiconify()

    def hide(self, event=None):
        window, self.window = self.window, None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                # An owning editor may already have destroyed the popup.
                pass

def is_vigembus_installed():
    """檢查 Windows 是否已安裝 ViGEmBus。"""

    registry_paths = [
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\ViGEmBus"
        ),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Nefarius Software Solutions e.U.\ViGEm Bus Driver"
        ),
    ]

    for root, path in registry_paths:
        try:
            with winreg.OpenKey(
                root,
                path,
                0,
                winreg.KEY_READ
            ):
                return True

        except OSError:
            continue

    return False


def _curve_point_x_bounds(x_values, index, minimum_gap=0.01):
    """Return the legal X interval while preserving control-point order."""
    values = tuple(float(value) for value in x_values)
    if not 0 <= int(index) < len(values):
        raise IndexError(index)
    index = int(index)
    gap = max(0.0, float(minimum_gap))
    minimum = 0.0 if index == 0 else values[index - 1] + gap
    maximum = 1.0 if index == len(values) - 1 else values[index + 1] - gap
    return max(0.0, minimum), min(1.0, maximum)


class StickCurveEditor(ttk.Frame):
    """支援線性與單調平滑顯示的 5 點搖桿曲線編輯器。"""

    def __init__(
        self,
        parent,
        curve_vars,
        deadzone_var,
        outer_deadzone_var,
        deadzone_compress_var,
        outer_deadzone_compress_var,
        interpolation_var,
        label_color="#EA0000",
        width=280,
        height=220,
        zoom_command=None,
        ui_scale=1.0,
        default_curve=None,
    ):

        self.deadzone_var = deadzone_var
        self.outer_deadzone_var = (
            outer_deadzone_var
        )

        self.deadzone_compress_var = (
            deadzone_compress_var
        )

        self.outer_deadzone_compress_var = (
            outer_deadzone_compress_var
        )
        self.interpolation_var = interpolation_var

        super().__init__(parent)

        self.curve_vars = curve_vars
        self.label_color = "#555555"
        self.curve_color = label_color
        self.grid_color = "#E2E2E2"
        # Match the muted red used by the stick-direction deadzone sectors.
        self.deadzone_color = "#F3CACA"
        self.canvas_width = width
        self.canvas_height = height
        self.zoom_command = zoom_command
        self.zoomed = False
        self.ui_scale = max(0.75, float(ui_scale))
        self.default_curve = tuple(default_curve or (
            (variable["x"].get(), variable["y"].get())
            for variable in curve_vars
        ))

        # 圖表四周留白，避免點貼在邊界
        self.margin_left = round(48 * self.ui_scale)
        self.margin_right = round(20 * self.ui_scale)
        self.margin_top = round(10 * self.ui_scale)
        self.margin_bottom = round(25 * self.ui_scale)

        self.point_radius = max(6, round(6 * self.ui_scale))
        self.dragging_index = None

        self.canvas = tk.Canvas(
            self,
            width=width,
            height=height,
            background="#FFFFFF",
            highlightthickness=1,
            highlightbackground="#A0A0A0",
            cursor="hand2",
        )

        self.canvas.pack()

        self.canvas.bind(
            "<Button-1>",
            self.on_mouse_down
        )

        self.canvas.bind(
            "<Double-Button-1>",
            self.on_mouse_double_click
        )

        self.canvas.bind(
            "<Button-3>",
            self.on_mouse_right_click
        )

        self.canvas.bind(
            "<B1-Motion>",
            self.on_mouse_drag
        )

        self.canvas.bind(
            "<ButtonRelease-1>",
            self.on_mouse_up
        )

        self.draw()


    def toggle_zoom(self):
        """切換整個搖桿設定區域的放大 / 還原模式。"""

        if self.zoom_command is not None:
            self.zoom_command()


    def set_zoomed(self, zoomed):
        """同步曲線編輯器的放大狀態。"""

        self.zoomed = zoomed


    def set_canvas_size(self, width, height):
        """調整曲線 Canvas 尺寸並重新繪製。"""

        self.canvas_width = width
        self.canvas_height = height

        self.canvas.configure(
            width=width,
            height=height
        )

        self.draw()

    def get_curve_x_range(self):
        """取得曲線目前實際顯示的 X 軸範圍。"""

        try:
            deadzone = max(
                0.0,
                min(
                    1.0,
                    float(
                        self.deadzone_var.get()
                    )
                )
            )

            outer_deadzone = max(
                0.0,
                min(
                    1.0,
                    float(
                        self.outer_deadzone_var.get()
                    )
                )
            )

        except (
            ValueError,
            TypeError
        ):
            deadzone = 0.0
            outer_deadzone = 0.0

        curve_start = 0.0
        curve_end = 1.0

        if self.deadzone_compress_var.get():
            curve_start = deadzone

        if self.outer_deadzone_compress_var.get():
            curve_end = (
                1.0
                - outer_deadzone
            )

        # 避免死區設定異常，
        # 導致曲線有效範圍為 0 或反轉。
        #
        # 發生異常時暫時取消壓縮，
        # 回到完整 0.0 ～ 1.0 範圍。
        if curve_end <= curve_start:
            curve_start = 0.0
            curve_end = 1.0

        return (
            curve_start,
            curve_end
        )


    def curve_x_to_display_x(
        self,
        x_value
    ):
        """將曲線內部 X 座標映射到實際顯示位置。"""

        curve_start, curve_end = (
            self.get_curve_x_range()
        )

        return (
            curve_start
            + x_value
            * (
                curve_end
                - curve_start
            )
        )


    def display_x_to_curve_x(
        self,
        display_x
    ):
        """將實際顯示位置還原成曲線內部 X 座標。"""

        curve_start, curve_end = (
            self.get_curve_x_range()
        )

        curve_width = (
            curve_end
            - curve_start
        )

        if curve_width <= 0.0:
            return 0.0

        x_value = (
            (
                display_x
                - curve_start
            )
            / curve_width
        )

        return max(
            0.0,
            min(
                1.0,
                x_value
            )
        )


    def value_to_canvas(self, x_value, y_value):
        """將 0.0～1.0 的曲線數值轉換成 Canvas 座標。"""

        graph_width = (
            self.canvas_width
            - self.margin_left
            - self.margin_right
        )

        graph_height = (
            self.canvas_height
            - self.margin_top
            - self.margin_bottom
        )

        x = (
            self.margin_left
            + x_value * graph_width
        )

        y = (
            self.margin_top
            + (1.0 - y_value) * graph_height
        )

        return x, y


    def canvas_to_value(self, y):
        """將滑鼠 Y 座標轉換成 0.0～1.0 的輸出值。"""

        graph_height = (
            self.canvas_height
            - self.margin_top
            - self.margin_bottom
        )

        value = 1.0 - (
            (y - self.margin_top)
            / graph_height
        )

        return max(
            0.0,
            min(1.0, value)
        )

    def canvas_to_x_value(self, x):
        """將滑鼠 X 座標轉換成 0.0～1.0 的輸入值。"""

        graph_width = (
            self.canvas_width
            - self.margin_left
            - self.margin_right
        )

        value = (
            (x - self.margin_left)
            / graph_width
        )

        return max(
            0.0,
            min(1.0, value)
        )


    def draw(self):
        """重新繪製格線、曲線與控制點。"""

        self.canvas.delete("all")

        x_values = [
            0.00,
            0.25,
            0.50,
            0.75,
            1.00
        ]

        # =========================
        # 顯示中心死區與外圍死區
        # =========================

        try:
            deadzone = max(
                0.0,
                min(
                    1.0,
                    float(
                        self.deadzone_var.get()
                    )
                )
            )

            outer_deadzone = max(
                0.0,
                min(
                    1.0,
                    float(
                        self.outer_deadzone_var.get()
                    )
                )
            )

        except (ValueError, TypeError):
            deadzone = 0.0
            outer_deadzone = 0.0

        graph_left = self.margin_left
        graph_right = (
            self.canvas_width
            - self.margin_right
        )
        graph_top = self.margin_top
        graph_bottom = (
            self.canvas_height
            - self.margin_bottom
        )

        # 中心死區結束位置
        deadzone_x, _ = self.value_to_canvas(
            deadzone,
            0.0
        )

        # 外圍死區開始位置
        outer_start = max(
            0.0,
            1.0 - outer_deadzone
        )

        outer_x, _ = self.value_to_canvas(
            outer_start,
            0.0
        )

        # 左側：中心死區
        if deadzone > 0.0:
            self.canvas.create_rectangle(
                graph_left,
                graph_top,
                deadzone_x,
                graph_bottom,
                fill=self.deadzone_color,
                outline=""
            )

        # 右側：外圍死區
        if outer_deadzone > 0.0:
            self.canvas.create_rectangle(
                outer_x,
                graph_top,
                graph_right,
                graph_bottom,
                fill=self.deadzone_color,
                outline=""
            )

        # 畫 25% 間隔的格線
        for value in x_values:
            x, _ = self.value_to_canvas(
                value,
                0.0
            )

            _, y = self.value_to_canvas(
                0.0,
                value
            )

            self.canvas.create_line(
                x,
                self.margin_top,
                x,
                self.canvas_height
                - self.margin_bottom,
                fill=self.grid_color
            )

            self.canvas.create_line(
                self.margin_left,
                y,
                self.canvas_width
                - self.margin_right,
                y,
                fill=self.grid_color
            )


        # X 軸標示
        for index, value in enumerate(x_values):
            x, _ = self.value_to_canvas(
                value,
                0.0
            )

            self.canvas.create_text(
                x,
                self.canvas_height - 15,
                text=f"{int(value * 100)}%",
                fill="#555555",
                font=("Segoe UI", 8),
            )

        # Y 軸標示
        for value in x_values:
            _, y = self.value_to_canvas(
                0.0,
                value
            )

            self.canvas.create_text(
                self.margin_left - 12,
                y,
                text=f"{int(value * 100)}%",
                anchor="e",
                fill="#555555",
                font=("Segoe UI", 8),
            )

        # 取得目前 5 個控制點
        points = []

        for index in range(5):
            x_value = self.curve_vars[
                index
            ]["x"].get()

            y_value = self.curve_vars[
                index
            ]["y"].get()

            display_x_value = (
                self.curve_x_to_display_x(
                    x_value
                )
            )

            x, y = self.value_to_canvas(
                display_x_value,
                y_value
            )

            points.append(
                (
                    x,
                    y,
                    x_value,
                    y_value
                )
            )

        # =========================
        # 繪製實際完整曲線
        # =========================
        #
        # 固定起點 (0, 0)
        #     ↓
        # 5 個可調整控制點
        #     ↓
        # 固定終點 (1, 1)
        #
        # 固定起點與終點只用來畫線，
        # 不會變成可拖曳控制點。

        curve_start, curve_end = (
            self.get_curve_x_range()
        )

        start_x, start_y = self.value_to_canvas(
            curve_start,
            0.0
        )

        end_x, end_y = self.value_to_canvas(
            curve_end,
            1.0
        )

        curve_points = [
            (point[2], point[3]) for point in points
        ]
        if self.interpolation_var.get().strip().upper() == "SMOOTH":
            line_coordinates = []
            for sample in range(121):
                curve_x = sample / 120.0
                curve_y = apply_stick_curve(
                    curve_x, curve_points, "SMOOTH"
                )
                display_x = self.curve_x_to_display_x(curve_x)
                canvas_x, canvas_y = self.value_to_canvas(
                    display_x, curve_y
                )
                line_coordinates.extend((canvas_x, canvas_y))
            self.canvas.create_line(
                *line_coordinates,
                fill=self.curve_color,
                width=3,
                smooth=False,
            )
        else:
            line_coordinates = [start_x, start_y]
            for point in points:
                line_coordinates.extend((point[0], point[1]))
            line_coordinates.extend((end_x, end_y))
            self.canvas.create_line(
                *line_coordinates, fill=self.curve_color, width=3
            )

        # 畫 5 個控制點與目前 XY 座標
        for index, (
            x,
            y,
            x_value,
            y_value
        ) in enumerate(points):
            radius = self.point_radius

            self.canvas.create_oval(
                x - radius,
                y - radius,
                x + radius,
                y + radius,
                fill=self.curve_color,
                outline="#FFFFFF",
                width=2,
                tags=(
                    "curve_point",
                    f"point_{index}"
                )
            )

            # 在控制點上方顯示目前座標
            label_y = y - round(16 * self.ui_scale)

            # 避免最上方的文字超出 Canvas
            if label_y < round(10 * self.ui_scale):
                label_y = y + round(18 * self.ui_scale)

            coordinate_label = self.canvas.create_text(
                x,
                label_y,
                text=(
                    f"({x_value:.2f}, "
                    f"{y_value:.2f})"
                ),
                fill="#333333",
                font=("Segoe UI", 8, "bold"),
            )
            label_bounds = self.canvas.bbox(coordinate_label)
            if label_bounds is not None:
                label_background = self.canvas.create_rectangle(
                    label_bounds[0] - 3,
                    label_bounds[1] - 1,
                    label_bounds[2] + 3,
                    label_bounds[3] + 1,
                    fill="#FFFFFF",
                    outline="#D0D0D0",
                    width=1,
                )
                self.canvas.tag_lower(
                    label_background, coordinate_label
                )


    def find_nearest_point(self, mouse_x, mouse_y):
        """尋找滑鼠附近的控制點。"""

        nearest_index = None
        nearest_distance = round(15 * self.ui_scale)

        for index in range(5):
            x_value = self.curve_vars[
                index
            ]["x"].get()

            y_value = self.curve_vars[
                index
            ]["y"].get()

            display_x_value = (
                self.curve_x_to_display_x(
                    x_value
                )
            )

            x, y = self.value_to_canvas(
                display_x_value,
                y_value
            )

            distance = (
                (mouse_x - x) ** 2
                + (mouse_y - y) ** 2
            ) ** 0.5

            if distance < nearest_distance:
                nearest_distance = distance
                nearest_index = index

        return nearest_index


    def on_mouse_down(self, event):
        self.dragging_index = (
            self.find_nearest_point(
                event.x,
                event.y
            )
        )

    def on_mouse_double_click(
        self,
        event
    ):
        """雙擊單一控制點，恢復該點的預設位置。"""

        index = self.find_nearest_point(
            event.x,
            event.y
        )

        if index is None:
            return

        default_x, default_y = self.default_curve[index]
        # A moved neighbor may lie past the default; keep the points in order.
        min_x, max_x = self.point_x_bounds(index)
        default_x = round(max(min_x, min(max_x, default_x)), 3)

        self.curve_vars[
            index
        ][
            "x"
        ].set(
            default_x
        )

        self.curve_vars[
            index
        ][
            "y"
        ].set(
            default_y
        )

        self.dragging_index = None

        self.draw()

    def point_x_bounds(self, index):
        return _curve_point_x_bounds(
            [variable["x"].get() for variable in self.curve_vars],
            index,
        )

    def on_mouse_right_click(self, event):
        """Open the coordinate editor for the point under the cursor."""
        index = self.find_nearest_point(event.x, event.y)
        if index is None:
            return "break"
        self.open_point_coordinate_editor(index)
        return "break"

    def open_point_coordinate_editor(self, index):
        """Edit one control point in a compact, fixed-width modal."""
        owner = self.winfo_toplevel()
        tr = lambda text: translate_text(text, _GUI_LANGUAGE)
        min_x, max_x = self.point_x_bounds(index)
        current_x = float(self.curve_vars[index]["x"].get())
        current_y = float(self.curve_vars[index]["y"].get())

        window = tk.Toplevel(owner)
        window.withdraw()
        window.title(f"{tr('輸入曲線控制點')} - {index + 1}")
        window.resizable(False, False)
        window.transient(owner)
        window.columnconfigure(0, weight=1)

        content = ttk.Frame(window, padding=12)
        content.grid(row=0, column=0, sticky="nsew")
        content.columnconfigure(1, weight=1)

        ttk.Label(
            content,
            text=f"{tr('控制點')} {index + 1}",
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        x_var = tk.StringVar(value=f"{current_x:.3f}")
        y_var = tk.StringVar(value=f"{current_y:.3f}")
        ttk.Label(content, text=tr("X 座標")).grid(
            row=1, column=0, sticky="e", padx=(0, 8), pady=3
        )
        x_entry = ttk.Entry(content, textvariable=x_var, width=16)
        x_entry.grid(row=1, column=1, sticky="ew", pady=3)
        ttk.Label(
            content,
            text=(
                f"{tr('允許範圍')}{tr('：')}"
                f"{min_x:.3f}{tr(' ～ ')}{max_x:.3f}"
            ),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 6))

        ttk.Label(content, text=tr("Y 座標")).grid(
            row=3, column=0, sticky="e", padx=(0, 8), pady=3
        )
        y_entry = ttk.Entry(content, textvariable=y_var, width=16)
        y_entry.grid(row=3, column=1, sticky="ew", pady=3)
        ttk.Label(
            content,
            text=f"{tr('允許範圍')}{tr('：')}0.000{tr(' ～ ')}1.000",
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 8))

        help_frame = ttk.LabelFrame(
            content, text=tr("說明"), padding=8
        )
        help_frame.grid(row=5, column=0, columnspan=2, sticky="ew")
        ttk.Label(
            help_frame,
            text=tr(
                "X 決定輸入位置，並須與相鄰控制點保持順序。\n"
                "Y 決定該位置的輸出強度。輸入精度為 0.001。"
            ),
            justify="left",
            wraplength=380,
        ).grid(row=0, column=0, sticky="w")

        actions = ttk.Frame(content)
        actions.grid(row=6, column=0, columnspan=2, pady=(12, 0))

        def apply_coordinates(_event=None):
            try:
                x_value = float(x_var.get().strip())
                y_value = float(y_var.get().strip())
            except (TypeError, ValueError):
                messagebox.showerror(
                    tr("輸入錯誤"),
                    tr("X 與 Y 必須是有效數字。"),
                    parent=window,
                )
                return
            if not math.isfinite(x_value) or not math.isfinite(y_value):
                messagebox.showerror(
                    tr("輸入錯誤"),
                    tr("X 與 Y 必須是有效數字。"),
                    parent=window,
                )
                return
            if not min_x <= x_value <= max_x:
                message = (
                    f"X 必須介於 {min_x:.3f} ～ {max_x:.3f}。"
                    if _GUI_LANGUAGE != "en"
                    else f"X must be between {min_x:.3f} and {max_x:.3f}."
                )
                messagebox.showerror(tr("輸入錯誤"), message, parent=window)
                return
            if not 0.0 <= y_value <= 1.0:
                messagebox.showerror(
                    tr("輸入錯誤"),
                    tr("Y 必須介於 0.000 ～ 1.000。"),
                    parent=window,
                )
                return

            self.curve_vars[index]["x"].set(round(x_value, 3))
            self.curve_vars[index]["y"].set(round(y_value, 3))
            self.dragging_index = None
            self.draw()
            window.destroy()

        ttk.Button(
            actions, text=tr("確定"), command=apply_coordinates, width=9
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            actions, text=tr("取消"), command=window.destroy, width=9
        ).pack(side="left")

        window.bind("<Return>", apply_coordinates)
        window.bind("<Escape>", lambda _event: window.destroy())
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        window.update_idletasks()

        width = 440
        height = window.winfo_reqheight()
        owner.update_idletasks()
        left, top, right, bottom = _get_widget_work_area(owner)
        x = owner.winfo_rootx() + (owner.winfo_width() - width) // 2
        y = owner.winfo_rooty() + (owner.winfo_height() - height) // 2
        x = max(left + 10, min(x, right - width - 10))
        y = max(top + 10, min(y, bottom - height - 45))
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        x_entry.focus_set()
        x_entry.selection_range(0, "end")
        window.grab_set()


    def on_mouse_drag(self, event):
        if self.dragging_index is None:
            return

        index = self.dragging_index

        # 將滑鼠位置轉換成實際顯示座標
        display_x_value = (
            self.canvas_to_x_value(
                event.x
            )
        )

        # 將壓縮後的顯示座標，
        # 還原成曲線內部的 0.0 ～ 1.0 座標
        x_value = (
            self.display_x_to_curve_x(
                display_x_value
            )
        )

        y_value = self.canvas_to_value(
            event.y
        )

        # 控制點之間保留最小距離，避免互相穿過或重疊。
        min_x, max_x = self.point_x_bounds(index)

        x_value = max(
            min_x,
            min(
                max_x,
                x_value
            )
        )

        # 更新目前控制點的 X、Y
        self.curve_vars[
            index
        ]["x"].set(
            round(x_value, 3)
        )

        self.curve_vars[
            index
        ]["y"].set(
            round(y_value, 3)
        )

        self.draw()


    def on_mouse_up(self, event):
        self.dragging_index = None


class StartupOverlay:
    """Borderless startup artwork shared by launch and taskbar restore."""

    DOT_INTERVAL_MS = 320

    def __init__(
        self,
        root,
        language="zh",
        paint_now=False,
    ):
        self.root = root
        self.language = language if language in ("zh", "en") else "zh"
        self._dot_count = 3
        self._animation_job = None
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)

        self.image = tk.PhotoImage(
            master=self.window,
            file=str(STARTUP_IMAGE_PATH),
        )
        width = int(self.image.width())
        height = int(self.image.height())
        self.canvas = tk.Canvas(
            self.window,
            width=width,
            height=height,
            borderwidth=0,
            highlightthickness=0,
        )
        self.canvas.pack()
        self.canvas.create_image(
            0,
            0,
            anchor="nw",
            image=self.image,
        )
        self.text = StartupBannerText(
            self.canvas, width, height, self._loading_text, dots=self._dot_count,
        )

        self.window.geometry(startup_banner_geometry(root, width, height))
        self.window.update_idletasks()
        self.window.deiconify()
        self.window.lift()
        self._schedule_animation()
        if paint_now:
            # The first frame must reach the desktop before ConfigGUI starts
            # its synchronous widget construction.
            root.update()

    def _loading_text(self, dots):
        label = translate_text("啟動中", self.language)
        return f"v{VERSION} {label}{'.' * dots}"

    def _schedule_animation(self):
        try:
            self._animation_job = self.window.after(
                self.DOT_INTERVAL_MS,
                self._animate,
            )
        except (tk.TclError, AttributeError):
            self._animation_job = None

    def _animate(self):
        self._animation_job = None
        self.pulse()
        self._schedule_animation()

    def pulse(self):
        """Advance dots and flush this overlay's pending drawing work."""
        try:
            if not self.window.winfo_exists():
                return
            self._dot_count = (self._dot_count % 3) + 1
            self.text.show(self._dot_count)
            self.window.update_idletasks()
        except (tk.TclError, AttributeError):
            pass

    def destroy(self):
        job = self._animation_job
        self._animation_job = None
        if job is not None:
            try:
                self.window.after_cancel(job)
            except (tk.TclError, AttributeError):
                pass
        try:
            self.window.destroy()
        except (tk.TclError, AttributeError):
            pass


def pulse_startup_overlay(root):
    """Let long startup phases visibly advance the loading ellipsis."""
    overlay = getattr(root, "_s2p_startup_overlay", None)
    if overlay is not None:
        overlay.pulse()


class ConfigGUI:
    def __init__(self, root):
        global _GUI_ROOT
        _GUI_ROOT = root
        self.root = root
        # New dialogs take the keyboard focus from the window that opened them.
        install_focus_new_windows(root)
        self.ui_scale = configure_tk_dpi(root)
        
        self.vigembus_installed = (
            is_vigembus_installed()
        )        
        
        # 記錄由 GUI 啟動的子程序
        self.main_process = None
        self.calibration_process = None
        self.flash_process = None
        self._main_start_job = None
        self._calibration_start_job = None
        self._flash_detection_job = None
        self._flash_operation_active = False
        self._flash_operation_generation = 0
        self._flash_preflight_poll_job = None
        self._flash_preflight_verified_port = None
        self._flash_preflight_verified_generation = None
        self._esp32_operation_active = False
        self._esp32_operation_generation = 0
        self._esp32_transfer_started = False
        self._esp32_start_job = None
        self._esp32_poll_job = None
        self._esp32_restart_pending = False
        self.vigembus_install_process = None
        self.vigembus_prompt_shown = False
        self.hidhide_prompt_shown = False
        self.hidhide_status = None

        # 標準 transient 模態視窗堆疊。所有視窗樣式都在第一次顯示前
        # 設定完成，避免 Windows 在映射後重建標題列而壓住頂部控制項。
        self._modal_windows = []
        self._close_in_progress = False
        self._close_warning_window = None
        self._update_check_in_progress = False
        self._update_prompt_window = None
        self._adaptive_layout_job = None
        self._root_restore_pending = False
        self._root_restore_repaint_job = None
        self._root_restore_repaint_retry_job = None
        self._root_restore_show_job = None
        self._root_restore_generation = 0
        self._root_restore_cloaked = False
        self._root_restore_animation_off = False
        self._restore_hook = None
        self._restore_splash = None
        self._restore_splash_generation = None
        self._main_window_positioned = False
        self._hidden_to_system_tray = False
        self._system_tray = None
        self._system_tray_poll_job = None
        self.root.bind("<Unmap>", self._on_root_unmap, add="+")
        self.root.bind("<Map>", self._on_root_map, add="+")

        # X 只把設定視窗收到系統匣；從系統匣選「結束程式」才會真正關閉。
        # 最小化（-）維持一般的縮到工作列。
        self.root.protocol(
            "WM_DELETE_WINDOW",
            self.close_to_system_tray
        )
        self.root.title(
            f"{APP_TITLE} Setting UI"
        )
        # This application never uses application-wide always-on-top mode.
        self.root.attributes("-topmost", False)
        
         # 設定程式視窗圖示
        icon_path = (
            Path(__file__).resolve().parent.parent
            / "image"
            / "icon.png"
        )

        if icon_path.exists():
            try:
                self.app_icon = tk.PhotoImage(
                    file=str(icon_path)
                )
                self.root.iconphoto(
                    True,
                    self.app_icon
                )
            except tk.TclError as exc:
                print(
                    f"無法載入程式圖示：{exc}"
                )

        
        self.root.resizable(False, False)

        # =========================
        # 搖桿設定放大模式尺寸
        # =========================
        #
        # 這幾個數值可以直接獨立修改：
        #
        # ZOOM_CANVAS_WIDTH / HEIGHT
        #     放大後「整個 Canvas」的寬高。
        #
        # ZOOM_MARGIN_*
        #     放大後「裡面座標圖」距離 Canvas 邊框的距離。
        #
        # 例如想讓座標圖更靠近左邊：
        #     ZOOM_MARGIN_LEFT = 55
        #
        # 想讓座標圖離右邊更遠：
        #     ZOOM_MARGIN_RIGHT = 60
        #
        self.ZOOM_CANVAS_WIDTH = round(840 * self.ui_scale)
        self.ZOOM_CANVAS_HEIGHT = round(660 * self.ui_scale)

        self.ZOOM_MARGIN_LEFT = round(50 * self.ui_scale)
        self.ZOOM_MARGIN_RIGHT = round(30 * self.ui_scale)
        self.ZOOM_MARGIN_TOP = round(20 * self.ui_scale)
        self.ZOOM_MARGIN_BOTTOM = round(35 * self.ui_scale)

        # 原始曲線尺寸與邊距
        self.NORMAL_CANVAS_WIDTH = round(280 * self.ui_scale)
        self.NORMAL_CANVAS_HEIGHT = round(220 * self.ui_scale)

        self.NORMAL_MARGIN_LEFT = round(48 * self.ui_scale)
        self.NORMAL_MARGIN_RIGHT = round(20 * self.ui_scale)
        self.NORMAL_MARGIN_TOP = round(10 * self.ui_scale)
        self.NORMAL_MARGIN_BOTTOM = round(25 * self.ui_scale)

        # 獨立的搖桿曲線放大視窗。主視窗內容不再被取代或隱藏。
        self.stick_settings_zoomed = False
        self.stick_zoom_window = None
        self.stick_zoom_notebook = None
        self.stick_zoom_editors = {}
        self._stick_zoom_layout_updaters = {}
        # The tester owns a high-frequency Canvas redraw loop. Keep it in a
        # separate GUI process so it cannot delay this settings window.
        self.gamepad_test_process = None
        self._gamepad_test_startup_job = None
        self._gamepad_test_exit_job = None
        self._gamepad_test_language_restart_job = None
        self._gamepad_test_closing_event = None
        self._gamepad_test_ready_event = None
        self._gamepad_test_stderr_lines = deque(maxlen=100)
        self._gamepad_test_stderr_thread = None
        self._gamepad_test_reopen_requested = False
        self._gamepad_test_loading_window = None
        self._stick_zoom_trace_bindings = []
        self._stick_curve_redraw_jobs = {"LEFT": None, "RIGHT": None}

        self.config = load_config(CONFIG_PATH)

        self.language = self._configured_language()
        self.idle_disconnect_minutes = load_idle_disconnect_minutes(
            self.config
        )
        global _GUI_LANGUAGE
        _GUI_LANGUAGE = self.language
        set_current_language(self.language)

        self.initialize_profiles()
        pulse_startup_overlay(self.root)

        self.create_variables()
        pulse_startup_overlay(self.root)
        self.build_parameter_default_registry()
        self.create_widgets()
        pulse_startup_overlay(self.root)
        self.bind_parameter_reset_context_menus()
        self.apply_language()
        pulse_startup_overlay(self.root)
        if self._unusable_startup_profile:
            self.root.after_idle(self._report_unusable_startup_profile)
        if self._mapping_layer_load_error:
            error_text = self._mapping_layer_load_error
            self.root.after_idle(
                lambda text=error_text: messagebox.showerror(
                    self.tr("映射層載入失敗"),
                    self.tr(
                        "映射層檔案包含無法使用的設定。介面仍可開啟，"
                        "但修正檔案前將禁止儲存/套用。"
                    )
                    + "\n\n"
                    + self.tr(text),
                    parent=self.root,
                )
            )
        self._profile_folder_snapshot = self._capture_profile_folder_snapshot()
        self._profile_apply_job = None
        self._profile_switch_in_progress = False
        self._profile_context_target = None
        self._external_active_profile_changed = False
        self._profile_folder_watch_job = self.root.after(
            400, self.poll_profile_directory
        )
        self._layer_folder_snapshot = self._capture_layer_folder_snapshot()
        self._layer_disk_baseline = json.loads(json.dumps(self.mapping_layers))
        self._layer_managed_paths = getattr(
            self, "_layer_managed_paths", set()
        )
        self._external_layers_pending_apply = False
        self._layer_folder_watch_job = self.root.after(
            400, self.poll_mapping_layer_directory
        )
        self._work_area_watch_job = self.root.after(1000, self.poll_work_area)
        # 主動啟動連接程序，使 ESP32/Windows BLE 模式在尚未連上
        # 手把時也能刷新到狀態列，而不是顯示上次留下的狀態。
        self.root.after(250, self.start_connection_on_launch)
        self.root.after(1400, self.start_automatic_update_check)
        self._start_system_tray()
        self._focus_save_job = None
        self._focus_save_prompt_open = False
        self._focus_save_armed = True
        self.root.bind("<FocusIn>", self._arm_focus_save_prompt, add="+")
        self.root.bind("<FocusOut>", self._schedule_focus_save_prompt, add="+")

    def _arm_focus_save_prompt(self, _event=None):
        if not self._focus_save_prompt_open and not self._another_app_has_focus():
            self._focus_save_armed = True

    def _schedule_focus_save_prompt(self, _event=None):
        if self._focus_save_armed and self._focus_save_job is None and not self._focus_save_prompt_open:
            self._focus_save_job = self.root.after(150, self._check_focus_save_prompt)

    @staticmethod
    def _another_app_has_focus():
        user32 = ctypes.windll.user32
        foreground_window = user32.GetForegroundWindow
        foreground_window.restype = wintypes.HWND
        window_pid = user32.GetWindowThreadProcessId
        window_pid.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        window_pid.restype = wintypes.DWORD
        hwnd = foreground_window()
        pid = wintypes.DWORD()
        return bool(hwnd and window_pid(hwnd, ctypes.byref(pid)) and pid.value != os.getpid())

    def _check_focus_save_prompt(self):
        self._focus_save_job = None
        if (self._focus_save_prompt_open or getattr(self, "_close_in_progress", False)
                or self.root.state() not in ("normal", "zoomed")
                or has_grab(self.root) or not self._another_app_has_focus()):
            return
        self._sync_saved_gyro_compensation()
        if not self.has_unsaved_changes():
            return
        self._focus_save_armed = False
        self._focus_save_prompt_open = True
        try:
            protected = is_protected_profile(self.active_profile)
            choice = self.prompt_unsaved_changes(
                "目前使用唯讀的系統預設，有尚未儲存的變更。"
                if protected else "目前方案有尚未儲存的變更。"
            )
            if choice == "save":
                self._save_after_unsaved_prompt()
            elif choice == "revert":
                self.revert_unsaved_changes()
        finally:
            self._focus_save_prompt_open = False
            self._arm_focus_save_prompt()

    def get_serial_ports(self):
        """取得目前所有可用的 COM Port。"""

        return {
            port.device
            for port in self.get_serial_port_infos()
        }

    def get_serial_port_infos(self):
        """Return current COM-port metadata for firmware flash detection."""

        return tuple(serial.tools.list_ports.comports())

    def find_firmware_flash_port(self, ports_before_flash):
        """Find an ESP32-S3 ROM port, including one already present."""

        port_infos = self.get_serial_port_infos()
        bootloader_ports = sorted(
            port.device
            for port in port_infos
            if (
                getattr(port, "vid", None) == ESPRESSIF_USB_VID
                and getattr(port, "pid", None)
                == ESP32S3_USB_SERIAL_JTAG_PID
            )
        )
        if bootloader_ports:
            return bootloader_ports[0]

        current_ports = {port.device for port in port_infos}
        new_ports = sorted(current_ports - set(ports_before_flash))
        return new_ports[0] if new_ports else None

    def _show_esp32_mode_migration(self, firmware):
        """Show the durable migration explanation once for each device/session."""
        status_identity = dict(firmware or {}, cmd="status")
        serial_number = stable_usb_serial(status_identity)
        if (not serial_number or not verified_firmware_status(status_identity)
                or firmware.get("mode_migration") not in (
                    "standalone", "standalone_auto")):
            return
        seen = getattr(self, "_esp32_mode_migration_seen", set())
        if serial_number in seen:
            return
        seen.add(serial_number)
        self._esp32_mode_migration_seen = seen
        messagebox.showinfo(
            self.tr("ESP32 模式已更新"),
            self.tr("獨立 PC XInput／Auto 已取消，已改為 Android USB HID；桌面 XInput 請切回 Bridge。"),
        )

    def _cached_esp32_firmware_info(self):
        """Read a fresh firmware identity already published by the connector."""

        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            age = time.time() - float(status.get("updated_at", 0.0))
            diagnostics = status.get("firmware_diagnostics") or {}
            identity = diagnostics.get("identity") or diagnostics.get("capabilities") or {}
            if (
                age <= 3.0
                and status.get("mode") == "esp32"
                and verified_firmware_status(dict(identity, cmd="status"))
            ):
                return dict(identity)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        return None

    def inspect_esp32_firmware(self):
        """Return firmware identity and whether a stopped connector needs resume."""

        cached = self._cached_esp32_firmware_info()
        if cached is not None:
            self._show_esp32_mode_migration(cached)
            return cached, False

        connector_was_running = (
            self.main_process is not None
            and self.main_process.poll() is None
        )
        self._set_flash_progress(
            self.tr("正在讀取 ESP32-S3 目前的韌體版本…"),
            self.tr("約需數秒，請稍候。"),
        )
        try:
            if connector_was_running:
                self.stop_main_process()
            try:
                firmware = self._run_while_flash_progress_animates(find_esp32_firmware)
            except Exception as exc:
                LOGGER.warning("Could not inspect ESP32 firmware: %s", exc)
                return None, connector_was_running
        finally:
            self._close_flash_progress()
        if firmware:
            self._show_esp32_mode_migration(firmware)
        return firmware, connector_was_running

    def _resume_connector_after_firmware_check(self):
        main_path = Path(__file__).with_name("main.py")
        if main_path.exists():
            self._schedule_main_start(main_path, 500)

    def confirm_firmware_flash(self, firmware_info):
        """Show detected and bundled versions, then return the user's choice."""

        custom = getattr(self, "_flash_custom_firmware", None)
        if custom is not None:
            return self._confirm_custom_firmware_flash(firmware_info, custom)
        target = f"{S2P_FIRMWARE_PRODUCT} v{S2P_FIRMWARE_VERSION}"
        if firmware_info:
            product = str(
                firmware_info.get("product") or S2P_FIRMWARE_PRODUCT
            )
            version = firmware_info.get("version")
            current = (
                f"{product} v{version}"
                if version
                else f"{product} ({self.tr('版本未知')})"
            )
            message = (
                self.tr("目前韌體：") + current + "\n"
                + self.tr("內建韌體：") + target + "\n\n"
            )
            if version == S2P_FIRMWARE_VERSION:
                message += self.tr(
                    "目前已是相同版本。是否仍要重新刷入？"
                )
            else:
                message += self.tr("是否刷入內建韌體？")
        else:
            message = (
                self.tr("未偵測到可讀取版本的相容韌體。") + "\n"
                + self.tr("內建韌體：") + target + "\n\n"
                + self.tr("是否仍要進入刷機流程？")
            )
        return messagebox.askyesno(
            self.tr("確認韌體版本"),
            message,
        )

    def _confirm_custom_firmware_flash(self, firmware_info, custom):
        """Confirm the selected image, naming exactly which file is written."""
        if firmware_info:
            product = str(firmware_info.get("product") or S2P_FIRMWARE_PRODUCT)
            version = firmware_info.get("version")
            current = (
                f"{product} v{version}" if version
                else f"{product} ({self.tr('版本未知')})"
            )
        else:
            current = self.tr("未偵測到可讀取版本的相容韌體。")
        details = [
            self.tr("目前韌體：") + current,
            self.tr("自訂韌體：") + custom.path.name,
        ]
        if custom.version:
            details.append(self.tr("韌體版本：") + custom.version)
        details.append(self.tr("檔案大小：") + f"{custom.size:,} bytes")
        details.append("SHA-256: " + custom.sha256)
        message = (
            "\n".join(details) + "\n\n"
            + self.tr("只會替換韌體本體，bootloader 與分割表使用內建版本。")
            + "\n\n" + self.tr("是否刷入自訂韌體？")
        )
        return messagebox.askyesno(self.tr("確認自訂韌體"), message)

    def flash_custom_firmware(self):
        """Ask for an ESP32-S3 application image, then run the normal flash flow."""
        return self.flash_firmware(custom=True)

    def _select_custom_firmware(self):
        """Return validated image details, or None when the user cancels."""
        selected_path = filedialog.askopenfilename(
            parent=self.root,
            title=self.tr("選擇自訂韌體"),
            filetypes=(
                (self.tr("ESP32 韌體"), "*.bin"),
                (self.tr("所有檔案"), "*.*"),
            ),
        )
        if not selected_path:
            return None
        try:
            info = inspect_custom_firmware(selected_path, PARTITION_PATH)
        except CustomFirmwareError as exc:
            messagebox.showerror(
                self.tr("無法使用這個韌體"),
                exc.message(getattr(self, "language", "zh")),
            )
            return None
        if not info.s2p_identity and not messagebox.askyesno(
            self.tr("確認自訂韌體"),
            self.tr(
                "這個韌體沒有 S2P 韌體識別資訊。刷入後 S2P 可能無法連線或寫入設定，"
                "之後可以用「刷入內建韌體」還原。\n\n是否仍要使用？"
            ),
            icon="warning",
        ):
            return None
        return info

    def _firmware_operation_is_active(self):
        process = getattr(self, "flash_process", None)
        return bool(
            getattr(self, "_flash_operation_active", False)
            or (process is not None and process.poll() is None)
        )

    def flash_firmware(self, custom=False):
        """自動偵測 ESP32-S3 刷機連接埠並刷入內建或自訂韌體。"""

        if getattr(self, "_close_in_progress", False):
            return
        if getattr(self, "_esp32_operation_active", False):
            self._show_esp32_operation_busy()
            return
        if self._firmware_operation_is_active():
            messagebox.showinfo(
                self.tr("韌體刷寫中"),
                self.tr("ESP32-S3 韌體偵測或刷寫仍在進行，請等待完成。"),
            )
            return

        calibration = getattr(self, "calibration_process", None)
        if (
            getattr(self, "_calibration_start_job", None) is not None
            or (calibration is not None and calibration.poll() is None)
        ):
            messagebox.showinfo(
                self.tr("校正已啟動"),
                self.tr("搖桿校正程式正在啟動或已經在執行。"),
            )
            return

        required_files = [
            ESPTOOL_PATH,
            BOOTLOADER_PATH,
            PARTITION_PATH,
        ]
        if not custom:
            required_files.append(APP_FIRMWARE_PATH)

        missing_files = [
            path.name
            for path in required_files
            if not path.exists()
        ]

        if missing_files:
            messagebox.showerror(
                self.tr("缺少刷機檔案"),
                self.tr("找不到以下檔案：\n\n")
                + "\n".join(missing_files)
            )
            return

        custom_firmware = None
        if custom:
            custom_firmware = self._select_custom_firmware()
            if custom_firmware is None:
                return
        self._flash_custom_firmware = custom_firmware

        restart_pending = self._cancel_scheduled_job("_main_start_job")
        self._flash_operation_active = True
        self._flash_operation_generation = getattr(
            self, "_flash_operation_generation", 0
        ) + 1
        operation_generation = self._flash_operation_generation
        try:
            firmware_info, resume_connector = self.inspect_esp32_firmware()
            if operation_generation != self._flash_operation_generation:
                return
            if getattr(self, "_close_in_progress", False):
                self._finish_flash_operation()
                return
            confirmed = self.confirm_firmware_flash(firmware_info)
            if operation_generation != self._flash_operation_generation:
                return
            if getattr(self, "_close_in_progress", False):
                self._finish_flash_operation()
                return
            if not confirmed:
                self._finish_flash_operation()
                if resume_connector or restart_pending:
                    self._resume_connector_after_firmware_check()
                return

            # 查詢版本時可能已關閉主連接程式；若使用快取則在此釋放 COM Port。
            connector_alive = (
                self.main_process is not None
                and self.main_process.poll() is None
            )
            self._flash_resume_connector_on_cancel = bool(
                resume_connector or restart_pending or connector_alive
            )
            self.stop_main_process()

            # 記錄目前存在的 COM Port
            self.ports_before_flash = self.get_serial_ports()

            messagebox.showinfo(
                "進入刷機模式",
                "請讓 ESP32-S3 進入刷機模式：\n\n"
                "1. 連接 ESP32-S3 的 OTG 連接埠\n"
                "2. 按住 BOOT 按鈕\n"
                "3. 按一下 RESET / EN 按鈕\n"
                "4. 放開 RESET / EN\n"
                "5. 再放開 BOOT\n\n"
                "按「確定」後程式才開始偵測刷機連接埠（最多 30 秒），\n"
                "可以先按「確定」再操作。"
            )

            self.flash_detect_attempts = 0
            self.detect_flash_port()
        except Exception:
            self._finish_flash_operation()
            raise

    def _cancel_scheduled_job(self, attribute):
        """Cancel one tracked Tk job and clear its ownership token."""
        job = getattr(self, attribute, None)
        setattr(self, attribute, None)
        if job is None:
            return False
        try:
            self.root.after_cancel(job)
        except (tk.TclError, AttributeError):
            pass
        return True

    def _finish_flash_operation(self):
        self._flash_operation_generation = getattr(
            self, "_flash_operation_generation", 0
        ) + 1
        self._cancel_scheduled_job("_flash_detection_job")
        self._cancel_scheduled_job("_flash_preflight_poll_job")
        self._flash_preflight_verified_port = None
        self._flash_preflight_verified_generation = None
        self._flash_operation_active = False
        self._flash_custom_firmware = None
        self._flash_resume_connector_on_cancel = False
        self._close_flash_progress()

    def _set_flash_progress(self, message, detail="", cancel=None):
        """Show which firmware step is running so silent waits do not look hung.

        Pass cancel only for a step that can stop safely (waiting for the
        flash port); it then backs the Cancel button and the close button.
        Without it, closing does nothing: esptool would not stop with the
        window, so those steps end on their own.
        """
        window = getattr(self, "_flash_progress_window", None)
        try:
            if window is None or not window.winfo_exists():
                window = tk.Toplevel(self.root)
                window.withdraw()
                window.title(self.tr("ESP32-S3 韌體刷寫"))
                window.resizable(False, False)
                window.transient(self.root)
                content = ttk.Frame(window, padding=(18, 16))
                content.pack(fill="both", expand=True)
                wrap = window.winfo_pixels("240p")
                self._flash_progress_message = ttk.Label(
                    content, anchor="center", justify="center", wraplength=wrap,
                )
                self._flash_progress_message.pack(fill="x")
                progress = ttk.Progressbar(content, mode="indeterminate", length=260)
                progress.pack(fill="x", pady=(12, 8))
                progress.start(12)
                self._flash_progress_bar = progress
                self._flash_progress_detail = ttk.Label(
                    content, anchor="w", justify="left", wraplength=wrap,
                )
                self._flash_progress_detail.pack(fill="x")
                self._flash_progress_cancel_button = ttk.Button(
                    content, text=self.tr("取消"),
                )
                self._flash_progress_window = window
                self._flash_progress_message.configure(text=message)
                self._flash_progress_detail.configure(text=detail)
                self._configure_flash_progress_cancel(window, cancel)
                self._center_child_window(window)
                window.deiconify()
            else:
                self._flash_progress_message.configure(text=message)
                self._flash_progress_detail.configure(text=detail)
                self._configure_flash_progress_cancel(window, cancel)
                # Drop the fixed size so a longer step message is not clipped.
                window.geometry("")
            # Paint now: the version check runs on the Tk thread right after.
            window.update_idletasks()
        except tk.TclError:
            self._flash_progress_window = None

    def _configure_flash_progress_cancel(self, window, cancel):
        button = self._flash_progress_cancel_button
        if cancel is None:
            window.protocol("WM_DELETE_WINDOW", lambda: None)
            button.pack_forget()
            return
        window.protocol("WM_DELETE_WINDOW", cancel)
        button.configure(command=cancel)
        if not button.winfo_manager():
            button.pack(anchor="e", pady=(10, 0))

    def _cancel_flash_port_wait(self):
        """Stop waiting for flash mode; nothing has been written yet."""
        if getattr(self, "_flash_detection_job", None) is None:
            return  # Detection already moved on to a step that cannot stop.
        self._resume_connector_after_abandoned_flash(
            self._finish_flash_operation_before_resume()
        )

    def _finish_flash_operation_before_resume(self):
        """End a flash that wrote nothing; return whether it stopped the connector."""
        resume = getattr(self, "_flash_resume_connector_on_cancel", False)
        self._finish_flash_operation()
        return resume

    def _resume_connector_after_abandoned_flash(self, resume):
        # Like declining the flash, bring back a connector this flash stopped.
        if resume and not getattr(self, "_close_in_progress", False):
            self._resume_connector_after_firmware_check()

    def _abandon_flash_with_error(self, title, message):
        """End a flash that wrote nothing, say why, then resume the connector."""
        resume = self._finish_flash_operation_before_resume()
        messagebox.showerror(title, message)
        # Resume after the message, so the connector window does not cover it.
        self._resume_connector_after_abandoned_flash(resume)

    def _run_while_flash_progress_animates(self, work):
        """Run blocking serial work off the Tk thread and keep the progress window live.

        The caller still gets the result synchronously. The progress window takes the
        input grab meanwhile, as the window stayed frozen before this probe moved off
        the Tk thread.
        """
        result = queue.Queue(maxsize=1)

        def run():
            try:
                result.put((work(), None))
            except Exception as exc:
                result.put((None, exc))

        threading.Thread(target=run, daemon=True, name="ESP32FirmwareVersionProbe").start()
        window = getattr(self, "_flash_progress_window", None)
        if window is not None:
            try:
                window.grab_set()
            except tk.TclError:
                pass
        while result.empty():
            try:
                self.root.update()
            except tk.TclError:
                break  # The app closed; wait for the probe to release the port.
            time.sleep(0.015)
        value, error = result.get()
        if error is not None:
            raise error
        return value

    def _close_flash_progress(self):
        window = getattr(self, "_flash_progress_window", None)
        self._flash_progress_window = None
        if window is None:
            return
        try:
            if window.winfo_exists():
                # Stop the bar's own Tcl timer; destroy() leaves it queued.
                self._flash_progress_bar.stop()
                window.destroy()
        except tk.TclError:
            pass

    def _flash_port_identity(self, port):
        """Return the current enumerated identity for a port, if it exists."""
        for info in self.get_serial_port_infos():
            if getattr(info, "device", None) == port:
                return tuple(
                    str(getattr(info, name, "") or "")
                    for name in (
                        "device", "vid", "pid", "serial_number", "location", "hwid",
                    )
                )
        return None

    def detect_flash_port(self):
        """等待 ESP32-S3 刷機模式的新 COM Port。"""

        if not getattr(self, "_flash_operation_active", False):
            return

        flash_port = self.find_firmware_flash_port(
            self.ports_before_flash
        )

        if flash_port is not None:

            self._close_flash_progress()
            messagebox.showinfo(
                self.tr("偵測到刷機連接埠"),
                self.tr("已偵測到刷機連接埠：")
                + str(flash_port)
                + (
                    "\n\nThe program will verify the chip and flash capacity before flashing."
                    if getattr(self, "language", "zh") == "en"
                    else "\n\n程式將先確認晶片與 Flash 容量，符合 16 MB 規格後才會刷寫。"
                )
            )

            self.preflight_firmware_flash(flash_port)
            return

        self.flash_detect_attempts += 1

        if self.flash_detect_attempts >= 60:
            self._abandon_flash_with_error(
                self.tr("未偵測到刷機連接埠"),
                self.tr(
                    "30 秒內未偵測到新的 COM Port。\n\n"
                    "請確認 ESP32-S3 已正確進入刷機模式，"
                    "然後重新嘗試。"
                ),
            )
            return

        seconds_left = max(1, (60 - self.flash_detect_attempts + 1) // 2)
        self._set_flash_progress(
            self.tr("正在等待 ESP32-S3 進入刷機模式…"),
            self.tr("按住 BOOT 再按一下 RESET / EN。剩餘約 {seconds} 秒。").format(
                seconds=seconds_left
            ),
            cancel=self._cancel_flash_port_wait,
        )

        def poll_again():
            self._flash_detection_job = None
            self.detect_flash_port()

        self._flash_detection_job = self.root.after(500, poll_again)

    def preflight_firmware_flash(self, port):
        """Verify actual 16 MB flash in a worker, without blocking the Tk UI."""
        if not getattr(self, "_flash_operation_active", False):
            return
        if getattr(self, "_flash_preflight_poll_job", None) is not None:
            return
        operation_generation = getattr(self, "_flash_operation_generation", 0)
        port_identity = self._flash_port_identity(port)
        if port_identity is None:
            self._abandon_flash_with_error(
                self.tr("韌體刷寫已取消"),
                "The flash port is no longer available; flashing canceled."
                if getattr(self, "language", "zh") == "en"
                else "刷機連接埠已中斷，已取消刷寫。",
            )
            return
        result_queue = queue.Queue(maxsize=1)
        self._flash_preflight_queue = result_queue
        self._flash_preflight_port_identity = port_identity
        self._set_flash_progress(
            self.tr("正在確認晶片與 Flash 容量（{port}）…").format(port=port),
            self.tr("約需 5 到 20 秒，完成後會自動開始刷寫。請勿拔除 ESP32-S3。"),
        )

        def probe():
            try:
                size_bytes = probe_esp32_flash_size(ESPTOOL_PATH, port)
                result_queue.put((size_bytes, None))
            except (FlashProbeError, OSError, subprocess.SubprocessError) as exc:
                result_queue.put((None, str(exc)))

        threading.Thread(
            target=probe,
            daemon=True,
            name="ESP32FlashCapacityProbe",
        ).start()
        self._poll_firmware_flash_preflight(port, operation_generation)

    def _poll_firmware_flash_preflight(self, port, operation_generation=None):
        if operation_generation is None:
            operation_generation = getattr(self, "_flash_operation_generation", 0)
        if (
            not getattr(self, "_flash_operation_active", False)
            or operation_generation
            != getattr(self, "_flash_operation_generation", 0)
        ):
            return
        self._flash_preflight_poll_job = None
        try:
            size_bytes, error = self._flash_preflight_queue.get_nowait()
        except queue.Empty:
            self._flash_preflight_poll_job = self.root.after(
                100,
                lambda: self._poll_firmware_flash_preflight(
                    port, operation_generation
                ),
            )
            return

        if (
            error
            or size_bytes != 16 * 1024 * 1024
            or self._flash_port_identity(port)
            != getattr(self, "_flash_preflight_port_identity", None)
        ):
            if error:
                zh = "無法驗證 ESP32-S3 的 Flash 容量，已取消刷寫：\n" + error
                en = "Cannot verify ESP32-S3 flash capacity. Flashing canceled:\n" + error
            elif size_bytes == 16 * 1024 * 1024:
                zh = "刷機連接埠已變更或中斷，已取消刷寫。"
                en = "The flash port changed or disconnected; flashing canceled."
            else:
                size_mb = size_bytes / (1024 * 1024)
                zh = f"偵測到 {size_mb:g} MB Flash，僅支援 16 MB，已取消刷寫。"
                en = f"Detected {size_mb:g} MB flash. Only 16 MB is supported; flashing canceled."
            self._abandon_flash_with_error(
                self.tr("韌體刷寫已取消"),
                en if getattr(self, "language", "zh") == "en" else zh,
            )
            return
        self._flash_preflight_verified_port = port
        self._flash_preflight_verified_generation = operation_generation
        self.start_firmware_flash(port)

    def start_firmware_flash(self, port):
        operation_generation = getattr(self, "_flash_operation_generation", 0)
        if (
            getattr(self, "_flash_preflight_verified_port", None) != port
            or getattr(self, "_flash_preflight_verified_generation", None)
            != operation_generation
            or self._flash_port_identity(port)
            != getattr(self, "_flash_preflight_port_identity", None)
        ):
            self._abandon_flash_with_error(
                self.tr("韌體刷寫已取消"),
                "Chip/flash validation is required before flashing."
                if getattr(self, "language", "zh") == "en"
                else "未通過晶片與 Flash 容量驗證，不允許刷寫。",
            )
            return
        self._flash_preflight_verified_port = None
        self._flash_preflight_verified_generation = None
        custom = getattr(self, "_flash_custom_firmware", None)
        app_firmware_path = APP_FIRMWARE_PATH
        if custom is not None:
            app_firmware_path = custom.path
            try:
                unchanged = file_sha256(custom.path) == custom.sha256
            except OSError:
                unchanged = False
            if not unchanged:
                self._abandon_flash_with_error(
                    self.tr("韌體刷寫已取消"),
                    self.tr("選擇的自訂韌體檔案在確認後已變更或無法讀取，已取消刷寫。"),
                )
                return
        try:
            command = [
                str(ESPTOOL_PATH),

                "--chip",
                "esp32s3",

                "--port",
                port,

                "--baud",
                "921600",

                "write_flash",

                "--flash_mode",
                "dio",

                "--flash_freq",
                "80m",

                "--flash_size",
                "16MB",

                "0x0",
                str(BOOTLOADER_PATH),

                "0x8000",
                str(PARTITION_PATH),

                "0x10000",
                str(app_firmware_path),
            ]

            self.flash_process = subprocess.Popen(
                command,
                cwd=str(PROJECT_ROOT),
                creationflags=getattr(
                    subprocess,
                    "CREATE_NEW_CONSOLE",
                    0
                )
            )
            self._set_flash_progress(
                self.tr("正在刷寫韌體…"),
                self.tr("刷寫進度顯示在 esptool 視窗。完成前請勿拔除 ESP32-S3。"),
            )

            self.root.after(
                250,
                lambda: self.poll_firmware_flash(self.flash_process),
            )

        except Exception as exc:
            self.flash_process = None
            self._abandon_flash_with_error(
                self.tr("刷機失敗"),
                self.tr("無法啟動韌體刷入程序：\n") + str(exc)
            )

    def poll_firmware_flash(self, process):
        """由 Tk 事件循環監控 esptool，完成後顯示結果。"""
        return_code = process.poll()
        if return_code is None:
            self.root.after(
                250,
                lambda: self.poll_firmware_flash(process),
            )
            return

        self.finish_firmware_flash(process, return_code)

    def finish_firmware_flash(self, process, return_code):
        if self.flash_process is process:
            self.flash_process = None
        self._finish_flash_operation()

        if return_code == 0:
            messagebox.showinfo(
                self.tr("韌體刷寫完成"),
                self.tr(
                    "ESP32-S3 韌體已刷寫完成並切回橋接模式。\n\n"
                    "程式將自動啟動連接並重新搜尋手把。"
                    "若數秒後橋接裝置仍未出現，請按一下 RESET / EN，"
                    "或拔除後重新插入 ESP32-S3。"
                ),
            )
            main_path = Path(__file__).with_name("main.py")
            if main_path.exists():
                self._schedule_main_start(main_path, 1800)
        else:
            messagebox.showerror(
                self.tr("韌體刷寫失敗"),
                self.tr("esptool 刷寫失敗，結束代碼：")
                + str(return_code),
            )


    def create_variables(self):
        # =========================
        # 左右搖桿死區設定
        # =========================
        #
        # 左右搖桿設定分別儲存在：
        #
        # [stick_curve_left]
        # [stick_curve_right]
        # =========================
        # 左搖桿
        # =========================

        self.left_deadzone_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_left",
                "deadzone",
                fallback="0.00"
            )
        )

        self.left_outer_deadzone_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_left",
                "outer_deadzone",
                fallback="0.00"
            )
        )
        self.left_output_shape_var = tk.IntVar(
            value=parse_output_shape_steps(
                self.config.get(
                    "stick_curve_left",
                    "output_shape",
                    fallback="CIRCLE",
                )
            )
        )
        self.left_interpolation_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_left", "interpolation", fallback="LINEAR"
            ).strip().upper()
        )
        if self.left_interpolation_var.get() not in ("LINEAR", "SMOOTH"):
            self.left_interpolation_var.set("LINEAR")

        self.left_deadzone_compress_var = (
            tk.BooleanVar(
                value=self.config.getboolean(
                    "stick_curve_left",
                    "deadzone_compress",
                    fallback=False
                )
            )
        )

        self.left_outer_deadzone_compress_var = (
            tk.BooleanVar(
                value=self.config.getboolean(
                    "stick_curve_left",
                    "outer_deadzone_compress",
                    fallback=False
                )
            )
        )
        # =========================
        # 右搖桿
        # =========================

        self.right_deadzone_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_right",
                "deadzone",
                fallback="0.00"
            )
        )

        self.right_outer_deadzone_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_right",
                "outer_deadzone",
                fallback="0.00"
            )
        )
        self.right_output_shape_var = tk.IntVar(
            value=parse_output_shape_steps(
                self.config.get(
                    "stick_curve_right",
                    "output_shape",
                    fallback="CIRCLE",
                )
            )
        )
        self.right_interpolation_var = tk.StringVar(
            value=self.config.get(
                "stick_curve_right", "interpolation", fallback="LINEAR"
            ).strip().upper()
        )
        if self.right_interpolation_var.get() not in ("LINEAR", "SMOOTH"):
            self.right_interpolation_var.set("LINEAR")

        self.right_deadzone_compress_var = (
            tk.BooleanVar(
                value=self.config.getboolean(
                    "stick_curve_right",
                    "deadzone_compress",
                    fallback=False
                )
            )
        )

        self.right_outer_deadzone_compress_var = (
            tk.BooleanVar(
                value=self.config.getboolean(
                    "stick_curve_right",
                    "outer_deadzone_compress",
                    fallback=False
                )
            )
        )
 
        # 左右搖桿的 5 點 XY 曲線
        self.left_curve_vars = [
            {
                "x": tk.DoubleVar(
                    value=self.config.getfloat(
                        "stick_curve_left",
                        f"point_{i}_x",
                        fallback=i * 0.25
                    )
                ),
                "y": tk.DoubleVar(
                    value=self.config.getfloat(
                        "stick_curve_left",
                        f"point_{i}_y",
                        fallback=self.config.getfloat(
                            "stick_curve_left",
                            f"point_{i}",
                            fallback=i * 0.25
                        )
                    )
                ),
            }
            for i in range(5)
        ]

        self.right_curve_vars = [
            {
                "x": tk.DoubleVar(
                    value=self.config.getfloat(
                        "stick_curve_right",
                        f"point_{i}_x",
                        fallback=i * 0.25
                    )
                ),
                "y": tk.DoubleVar(
                    value=self.config.getfloat(
                        "stick_curve_right",
                        f"point_{i}_y",
                        fallback=self.config.getfloat(
                            "stick_curve_right",
                            f"point_{i}",
                            fallback=i * 0.25
                        )
                    )
                ),
            }
            for i in range(5)
        ] 

        # =========================
        # 左右搖桿防抖
        # =========================

        self.left_stick_smoothing_var = tk.DoubleVar(
            value=self.config.getfloat(
                "stick_curve_left",
                "smoothing",
                fallback=0.0
            )
        )

        self.right_stick_smoothing_var = tk.DoubleVar(
            value=self.config.getfloat(
                "stick_curve_right",
                "smoothing",
                fallback=0.0
            )
        )


        # Rumble
        self.lf_strength_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "lf_strength",
                fallback="0.88"
            )
        )

        self.hf_strength_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "hf_strength",
                fallback="0.65"
            )
        )

        self.lf_curve_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "lf_curve",
                fallback="1.10"
            )
        )

        self.hf_curve_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "hf_curve",
                fallback="1.10"
            )
        )

        self.lf_to_hf_compensation_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "lf_to_hf_compensation",
                fallback="0.05"
            )
        )

        self.hf_to_lf_compensation_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "hf_to_lf_compensation",
                fallback="0.02"
            )
        )

        self.lf_frequency_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "lf_frequency",
                fallback="220"
            )
        )

        self.hf_frequency_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "hf_frequency",
                fallback="325"
            )
        )

        self.max_amplitude_var = tk.StringVar(
            value=self.config.get(
                "rumble",
                "max_amplitude",
                fallback="500"
            )
        )

        # Windows 系統音訊轉震動
        self.audio_haptics_mode_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "mode", fallback="GAME"
            ).strip().upper()
        )
        if self.audio_haptics_mode_var.get() not in ("GAME", "AUDIO", "MIX"):
            self.audio_haptics_mode_var.set("GAME")
        self.audio_haptics_mix_ratio_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "mix_ratio", fallback="0.12"
            )
        )
        self.audio_haptics_strength_var = tk.StringVar(
            value=self.config.get("audio_haptics", "strength", fallback="0.32")
        )
        self.audio_haptics_detail_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "detail_boost", fallback="0.00"
            )
        )
        self.audio_haptics_freq_follow_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "freq_follow", fallback="0.00"
            )
        )
        self.audio_haptics_lf_hf_balance_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "lf_hf_balance", fallback="0.00"
            )
        )
        self.audio_haptics_voice_suppression_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "voice_suppression", fallback="0.00"
            )
        )
        self.audio_haptics_hf_rhythm_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "hf_rhythm", fallback="0.00"
            )
        )
        self.audio_haptics_low_cut_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "low_cut_hz", fallback="50"
            )
        )
        self.audio_haptics_excluded_sources_var = tk.StringVar(
            value=format_source_list(self.config.get(
                "audio_haptics", "excluded_sources", fallback=""
            ))
        )
        try:
            legacy_audio_low_gain = self.config.getfloat(
                "audio_haptics", "low_gain", fallback=1.00
            )
        except (ValueError, TypeError, configparser.Error):
            legacy_audio_low_gain = 1.00
        try:
            legacy_audio_high_gain = self.config.getfloat(
                "audio_haptics", "high_gain", fallback=1.00
            )
        except (ValueError, TypeError, configparser.Error):
            legacy_audio_high_gain = 1.00
        legacy_audio_low_gain = max(0.0, min(2.0, legacy_audio_low_gain))
        legacy_audio_high_gain = max(0.0, min(2.0, legacy_audio_high_gain))
        legacy_audio_band_gains = tuple(
            legacy_audio_low_gain * (1.0 - blend)
            + legacy_audio_high_gain * blend
            for blend in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
        )
        self.audio_haptics_band_gain_fallbacks = tuple(
            round(value, 2) for value in legacy_audio_band_gains
        )
        self.audio_haptics_band_gain_vars = [
            tk.StringVar(
                value=self.config.get(
                    "audio_haptics",
                    f"band_{index}_gain",
                    fallback=f"{fallback:.2f}",
                )
            )
            for index, fallback in enumerate(
                self.audio_haptics_band_gain_fallbacks, start=1
            )
        ]
        self.audio_haptics_noise_gate_var = tk.StringVar(
            value=self.config.get("audio_haptics", "noise_gate", fallback="0.040")
        )
        self.audio_haptics_attack_var = tk.StringVar(
            value=self.config.get("audio_haptics", "attack_ms", fallback="6")
        )
        self.audio_haptics_release_var = tk.StringVar(
            value=self.config.get("audio_haptics", "release_ms", fallback="100")
        )
        self.audio_haptics_final_tail_strength_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "final_tail_strength", fallback="0.00"
            )
        )
        self.audio_haptics_final_tail_decay_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "final_tail_decay_ms", fallback="160"
            )
        )
        self.audio_haptics_motor_emulation_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "motor_emulation", fallback="0.00"
            )
        )
        self.audio_haptics_freq_range_var = tk.StringVar(
            value=self.config.get(
                "audio_haptics", "freq_range", fallback="0.20"
            )
        )

        # =========================
        # 按鍵映射可選目標
        # =========================
        self.button_options = [
            "NONE",

            # Xbox 按鍵
            "A", "B", "X", "Y",
            "LB", "RB",
            "LT", "RT",
            "START", "BACK", "GUIDE",
            "L_STK", "R_STK",
            "UP", "DOWN", "LEFT", "RIGHT",

            # Xbox 左搖桿方向
            "L_STICK_UP",
            "L_STICK_DOWN",
            "L_STICK_LEFT",
            "L_STICK_RIGHT",

            # Xbox 右搖桿方向
            "R_STICK_UP",
            "R_STICK_DOWN",
            "R_STICK_LEFT",
            "R_STICK_RIGHT",

            # 自定義鍵盤
            "CUSTOM_KEYBOARD",

            # 自訂手把組合（同一幀按下多個 Xbox 按鍵）
            COMBO_PENDING_TARGET,
        ]

        # =========================
        # 搖桿方向映射
        # =========================

        # 左右搖桿各自選擇 4 向或 8 向
        self.stick_direction_mode_vars = {
            "LEFT": tk.StringVar(
                value=self.config.get(
                    "stick_direction_left",
                    "mode",
                    fallback="4WAY"
                ).upper()
            ),

            "RIGHT": tk.StringVar(
                value=self.config.get(
                    "stick_direction_right",
                    "mode",
                    fallback="4WAY"
                ).upper()
            ),
        }

        # 搖桿方向可以映射到：
        # Xbox 按鍵 / D-Pad / 鍵盤
        self.stick_direction_options = [
            "NONE",
            "A", "B", "X", "Y",
            "LB", "RB",
            "LT", "RT",
            "START", "BACK", "GUIDE",
            "L_STK", "R_STK",
            "UP", "DOWN", "LEFT", "RIGHT",
            "CUSTOM_KEYBOARD",
            COMBO_PENDING_TARGET,
        ]

        # 8 個可能方向
        direction_names = [
            "UP",
            "UP_RIGHT",
            "RIGHT",
            "DOWN_RIGHT",
            "DOWN",
            "DOWN_LEFT",
            "LEFT",
            "UP_LEFT",
        ]

        # 左右搖桿各自保存方向映射
        self.stick_direction_vars = {}

        for side in (
            "LEFT",
            "RIGHT"
        ):
            section_name = (
                "stick_direction_"
                + side.lower()
            )

            self.stick_direction_vars[
                side
            ] = {}

            for direction in direction_names:
                value = self.config.get(
                    section_name,
                    direction.lower(),
                    fallback="NONE"
                ).upper()

                self.stick_direction_vars[
                    side
                ][
                    direction
                ] = tk.StringVar(
                    value=value
                )

        # 方向映射參數由左右搖桿獨立保存。舊版的共用值僅作為
        # 移植回退，使現有 config.ini 首次開啟時保持原本手感。
        legacy_trigger = self.config.get(
            "stick_direction", "trigger_threshold", fallback="0.60"
        )
        legacy_release = self.config.get(
            "stick_direction", "release_threshold", fallback="0.50"
        )
        legacy_direction_deadzone = self.config.get(
            "stick_direction", "angle_hysteresis", fallback="5.0"
        )
        legacy_mouse_speed = self.config.get(
            "stick_direction", "mouse_speed", fallback="900"
        )
        self.stick_direction_trigger_vars = {}
        self.stick_direction_release_vars = {}
        self.stick_direction_deadzone_vars = {}
        self.stick_direction_custom_deadzone_vars = {}
        self.stick_mouse_speed_vars = {}
        self.stick_mouse_deadzone_vars = {}
        self.stick_analog_direction_vars = {}
        for side in ("LEFT", "RIGHT"):
            section_name = f"stick_direction_{side.lower()}"
            self.stick_direction_trigger_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name, "trigger_threshold", fallback=legacy_trigger
                )
            )
            self.stick_direction_release_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name, "release_threshold", fallback=legacy_release
                )
            )
            self.stick_direction_deadzone_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name,
                    "direction_deadzone",
                    fallback=legacy_direction_deadzone,
                )
            )
            self.stick_direction_custom_deadzone_vars[side] = tk.StringVar(
                value=self.config.get(section_name, CUSTOM_DEADZONE_KEY, fallback=""),
            )
            self.stick_mouse_speed_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name, "mouse_speed", fallback=legacy_mouse_speed
                )
            )
            self.stick_mouse_deadzone_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name, "mouse_deadzone", fallback="0.05"
                )
            )
            self.stick_analog_direction_vars[side] = tk.StringVar(
                value=self.config.get(
                    section_name, "analog_direction", fallback="UP"
                ).strip().upper()
            )

        # 陀螺儀映射
        self.gyro_activation_mode_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "activation_mode", fallback="OFF"
            ).strip().upper()
        )
        if self.gyro_activation_mode_var.get() not in ("OFF", "HOLD", "TOGGLE"):
            self.gyro_activation_mode_var.set("OFF")
        activation_options = [
            name for name in SWITCH_BUTTONS
            if name not in (
                "SR_R", "SL_R", "SR_L", "SL_L", "L", "ZL"
            )
        ]
        shoulder_insert_index = activation_options.index("ZR") + 1
        self.gyro_activation_button_options = (
            activation_options[:shoulder_insert_index]
            + [name for name in ("L", "ZL") if name in SWITCH_BUTTONS]
            + activation_options[shoulder_insert_index:]
        )
        legacy_activation_button = self.config.get(
            "gyro_mapping", "activation_button", fallback="ZL"
        )
        raw_activation_buttons = self.config.get(
            "gyro_mapping",
            "activation_buttons",
            fallback=legacy_activation_button,
        )
        self.gyro_activation_buttons = _parse_gyro_button_setting(
            raw_activation_buttons,
            self.gyro_activation_button_options,
            fallback=("ZL",),
        )
        activation_match = self.config.get(
            "gyro_mapping", "activation_match", fallback="ANY"
        ).strip().upper()
        if activation_match not in ("ANY", "ALL"):
            activation_match = "ANY"
        self.gyro_activation_match_var = tk.StringVar(value=activation_match)
        self.gyro_activation_buttons_summary_var = tk.StringVar(
            value=self._format_gyro_button_summary(
                self.gyro_activation_buttons
            )
        )
        self.gyro_tilt_recenter_button_options = [
            "NONE", *self.gyro_activation_button_options
        ]
        self.gyro_tilt_recenter_button_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "tilt_recenter_button", fallback="NONE"
            ).strip().upper()
        )
        if (
            self.gyro_tilt_recenter_button_var.get()
            not in self.gyro_tilt_recenter_button_options
        ):
            self.gyro_tilt_recenter_button_var.set("NONE")
        self.gyro_target_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "target", fallback="RIGHT_STICK"
            ).strip().upper()
        )
        if self.gyro_target_var.get() not in (
            "LEFT_STICK", "RIGHT_STICK", "MOUSE"
        ):
            self.gyro_target_var.set("RIGHT_STICK")
        self.gyro_motion_mode_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "motion_mode", fallback="CENTER"
            ).strip().upper()
        )
        if self.gyro_motion_mode_var.get() not in ("CENTER", "TILT"):
            self.gyro_motion_mode_var.set("CENTER")
        self.gyro_tilt_axis_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "tilt_axis", fallback="HORIZONTAL"
            ).strip().upper()
        )
        if self.gyro_tilt_axis_var.get() not in ("HORIZONTAL", "DUAL"):
            self.gyro_tilt_axis_var.set("HORIZONTAL")
        self.gyro_tilt_max_angle_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "tilt_max_angle", fallback="35"
            )
        )
        self.gyro_tilt_deadzone_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "tilt_deadzone", fallback="0.80"
            )
        )
        self.gyro_tilt_smoothing_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "tilt_smoothing_ms", fallback="10"
            )
        )
        self.gyro_stick_sensitivity_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "stick_sensitivity", fallback="1.20"
            )
        )
        response_curve = self.config.get(
            "gyro_mapping", "response_curve", fallback="LINEAR"
        ).strip().upper()
        if response_curve == "DYNAMIC":
            response_curve = "LATE"
        if response_curve not in ("LINEAR", "LATE", "EARLY"):
            response_curve = "LINEAR"
        self.gyro_response_curve_var = tk.StringVar(value=response_curve)
        self.gyro_curve_strength_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "curve_strength", fallback="5"
            )
        )
        self.gyro_mouse_sensitivity_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "mouse_sensitivity", fallback="8.00"
            )
        )
        self.gyro_deadzone_var = tk.StringVar(
            value=self.config.get("gyro_mapping", "deadzone", fallback="0.30")
        )
        self.gyro_stick_anti_deadzone_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "stick_anti_deadzone", fallback="0"
            )
        )
        self.gyro_smoothing_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "smoothing_ms", fallback="5"
            )
        )
        self.gyro_player_space_var = tk.BooleanVar(
            value=self.config.getboolean(
                "gyro_mapping", "player_space", fallback=True
            )
        )
        self.gyro_accel_suppression_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "accel_suppression", fallback="70"
            )
        )
        self.gyro_adaptive_deadzone_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "adaptive_deadzone", fallback="85"
            )
        )
        self.gyro_button_stabilization_mode_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "button_stabilization_mode", fallback="FREEZE"
            ).strip().upper()
        )
        self.gyro_button_freeze_var = tk.StringVar(
            value=self.config.get(
                "gyro_mapping", "button_freeze_ms", fallback="5"
            )
        )
        self.gyro_stabilization_button_options = list(
            self.gyro_activation_button_options
        )
        legacy_stabilization_button = self.config.get(
            "gyro_mapping", "stabilization_button", fallback="NONE"
        )
        raw_stabilization_buttons = self.config.get(
            "gyro_mapping",
            "stabilization_buttons",
            fallback=legacy_stabilization_button,
        )
        self.gyro_stabilization_buttons = _parse_gyro_button_setting(
            raw_stabilization_buttons,
            self.gyro_stabilization_button_options,
        )
        self.gyro_stabilization_buttons_summary_var = tk.StringVar(
            value=self._format_gyro_button_summary(
                self.gyro_stabilization_buttons
            )
        )
        self.gyro_x_ratio_var = tk.StringVar(
            value=self.config.get("gyro_mapping", "x_ratio", fallback="1.00")
        )
        self.gyro_y_ratio_var = tk.StringVar(
            value=self.config.get("gyro_mapping", "y_ratio", fallback="1.00")
        )
        self.gyro_compensation_vars = {
            axis: tk.StringVar(value=self.config.get("gyro_mapping", f"{axis.lower()}_compensation", fallback="1.00"))
            for axis in ("X", "Y")
        }
        self.gyro_compensation_keep_limit_var = tk.BooleanVar(
            value=self.config.getboolean(
                "gyro_mapping", "compensation_keep_limit", fallback=False
            )
        )
        self.gyro_invert_x_var = tk.BooleanVar(
            value=self.config.getboolean(
                "gyro_mapping", "invert_x", fallback=False
            )
        )
        self.gyro_invert_y_var = tk.BooleanVar(
            value=self.config.getboolean(
                "gyro_mapping", "invert_y", fallback=False
            )
        )

        self.button_vars = {}
        if self.config.has_section("buttons"):
            for name, value in self.config.items("buttons"):
                self.button_vars[name.upper()] = tk.StringVar(
                    value=value.upper()
                )

        self._mapping_layer_load_error = None
        try:
            (
                self.mapping_layers,
                self._layer_managed_paths,
                _layer_scan_complete,
            ) = load_layers(
                self.config,
                dict(self.config.items("buttons")),
                {
                    side: dict(self.config.items(f"stick_direction_{side}"))
                    for side in ("left", "right")
                },
                SWITCH_BUTTONS,
                config_path=None,
                return_metadata=True,
            )
        except (ValueError, TypeError, configparser.Error) as exc:
            # A manually edited invalid layer must not prevent the settings UI
            # from opening. Keep the files untouched and block Save/Apply until
            # the user corrects the reported file, then the folder watcher can
            # reload it normally.
            self.mapping_layers = []
            self._layer_managed_paths = set()
            _layer_scan_complete = False
            self._mapping_layer_load_error = str(exc)

    @staticmethod
    def system_default_curve(side):
        defaults = read_profile("System Default", PROFILE_DIR)
        section = f"stick_curve_{str(side).lower()}"
        return tuple(
            (
                defaults.getfloat(section, f"point_{index}_x"),
                defaults.getfloat(section, f"point_{index}_y"),
            )
            for index in range(5)
        )

    def create_widgets(self):
        """Build the GUI from independently testable visual sections."""
        main, left_frame, right_frame = build_main_layout(self)
        build_stick_section(
            self,
            left_frame,
            StickCurveEditor,
            format_shape_circularity_error,
            draw_output_shape_preview,
        )
        build_rumble_section(self, left_frame)
        mapping_notebook = build_mapping_buttons_section(self, right_frame)
        build_stick_mapping_section(self, mapping_notebook)
        build_mapping_layers_section(self, mapping_notebook)
        build_audio_haptics_section(self, mapping_notebook)
        build_gyro_section(self, mapping_notebook)
        build_status_and_footer(self, right_frame)

    def _on_main_frame_configure(
        self,
        event=None
    ):
        """主內容尺寸改變時，同步更新捲動範圍。"""

        if not hasattr(
            self,
            "scroll_canvas"
        ):
            return

        self.scroll_canvas.configure(
            scrollregion=(
                self.scroll_canvas.bbox(
                    "all"
                )
            )
        )


    def _bind_mousewheel(
        self,
        event=None
    ):
        """滑鼠位於主內容區時啟用滾輪捲動。"""

        self.root.bind_all(
            "<MouseWheel>",
            self._on_mousewheel
        )


    def _unbind_mousewheel(
        self,
        event=None
    ):
        """滑鼠離開主內容區時取消全域滾輪綁定。"""

        self.root.unbind_all(
            "<MouseWheel>"
        )


    def _on_mousewheel(
        self,
        event
    ):
        """只有內容真的超出可視區時才處理滾輪。"""

        if not self.scrollbar.winfo_ismapped():
            return "break"

        self.scroll_canvas.yview_scroll(
            int(
                -event.delta / 120
            ),
            "units"
        )
        return "break"


    @staticmethod
    def _nearest_scroll_canvas(widget):
        """Return the nearest parent canvas for a parameter control."""
        current = widget
        while current is not None:
            try:
                if current.winfo_class() == "Canvas":
                    return current
            except (AttributeError, tk.TclError):
                return None
            current = getattr(current, "master", None)
        return None


    def _on_parameter_control_mousewheel(self, event):
        """Scroll the containing view without changing a control's value."""
        canvas = self._nearest_scroll_canvas(event.widget)
        delta = int(getattr(event, "delta", 0) or 0)
        units = int(-delta / 120)
        if delta and units == 0:
            units = -1 if delta > 0 else 1
        if canvas is not None and units:
            try:
                canvas.yview_scroll(units, "units")
            except tk.TclError:
                pass
        # Widget bindings run before ttk's Scale, Spinbox, and Combobox class
        # bindings. Stopping propagation here prevents their native wheel
        # handlers from changing the selected parameter.
        return "break"


    def _bind_combobox_popdown_mousewheel_guard(self, widget):
        """Scroll the open list without committing a value or scrolling its parent."""
        try:
            call = widget.tk.call
            popdown = call(
                "ttk::combobox::PopdownWindow",
                str(widget),
            )
            listbox = f"{popdown}.f.l"
            scroll_script = call("bind", "Listbox", "<MouseWheel>")
            if not scroll_script:
                return
            # Reuse Tk's platform-specific list scrolling, then stop propagation
            # so the wheel cannot also scroll the settings page behind the popup.
            # The native Listbox wheel binding never commits a Combobox choice.
            call(
                "bind",
                listbox,
                "<MouseWheel>",
                f"+{scroll_script}\nbreak",
            )
        except (AttributeError, tk.TclError):
            # Some Tk themes use a different native popup implementation.
            pass


    def get_work_area(self):
        """取得目前視窗所在螢幕排除工作列後的可用範圍。"""
        try:
            class Rect(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            class MonitorInfo(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_ulong),
                    ("rcMonitor", Rect),
                    ("rcWork", Rect),
                    ("dwFlags", ctypes.c_ulong),
                ]

            user32 = ctypes.windll.user32
            monitor_from_window = user32.MonitorFromWindow
            monitor_from_window.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint,
            ]
            monitor_from_window.restype = ctypes.c_void_p
            get_monitor_info = user32.GetMonitorInfoW
            get_monitor_info.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(MonitorInfo),
            ]
            get_monitor_info.restype = ctypes.c_int

            monitor = monitor_from_window(
                ctypes.c_void_p(self.root.winfo_id()),
                2  # MONITOR_DEFAULTTONEAREST
            )
            info = MonitorInfo()
            info.cbSize = ctypes.sizeof(MonitorInfo)
            if monitor and get_monitor_info(
                monitor,
                ctypes.byref(info)
            ):
                work = info.rcWork
                return (
                    int(work.left),
                    int(work.top),
                    int(work.right - work.left),
                    int(work.bottom - work.top),
                )
        except Exception:
            pass

        return (
            0,
            0,
            self.root.winfo_screenwidth(),
            self.root.winfo_screenheight(),
        )


    def get_zoom_canvas_size(
        self
    ):
        """依目前螢幕解析度選擇適合的曲線放大尺寸。"""

        _, _, work_width, work_height = self.get_work_area()
        logical_width = work_width / self.ui_scale
        logical_height = work_height / self.ui_scale

        # 以螢幕高度為主要判斷依據，
        # 避免 720p / 768p 的放大曲線超出可視範圍。
        #
        # 寬螢幕解析度同時受到 width 限制，
        # 防止特殊比例螢幕選到過大的版本。
        if (
            logical_height <= 768
            or logical_width <= 1366
        ):
            # 720p / 768p
            base_size = (440, 415)

        elif (
            logical_height <= 1080
            or logical_width <= 1920
        ):
            # 900p / 1080p
            base_size = (620, 580)

        elif (
            logical_height <= 1440
            or logical_width <= 2560
        ):
            # 1440p
            base_size = (800, 750)

        else:
            # 4K 與更高解析度
            base_size = (980, 920)

        return tuple(
            round(value * self.ui_scale)
            for value in base_size
        )


    def update_adaptive_window(
        self,
        allow_unmapped=False,
    ):
        """依螢幕高度限制視窗，低解析度時自動啟用垂直捲動。"""

        self._adaptive_layout_job = None
        if not hasattr(
            self,
            "scroll_canvas"
        ):
            return

        # Windows reports transitional/invalid geometry while a window is
        # minimized or being restored.  Never persist that geometry back into
        # the application window.
        try:
            state = self.root.state()
            if allow_unmapped:
                if state not in ("normal", "withdrawn"):
                    return
            elif state != "normal" or not self.root.winfo_ismapped():
                return
        except tk.TclError:
            return

        self.root.update_idletasks()

        # 主內容實際需要的尺寸
        content_width = (
            self.main_frame.winfo_reqwidth()
        )

        content_height = (
            self.main_frame.winfo_reqheight()
        )

        # 底部固定按鈕列需要的高度
        action_height = 0

        if self.action_frame.winfo_ismapped() or (
            allow_unmapped and self.action_frame.winfo_manager()
        ):
            action_height = (
                self.action_frame.winfo_reqheight()
            )

        work_x, work_y, work_width, work_height = (
            self.get_work_area()
        )

        # geometry() 設定的是客戶區尺寸，仍需替標題列與視窗邊框
        # 保留空間；工作列已由 get_work_area() 排除。
        window_chrome_x = max(16, round(16 * self.ui_scale))
        window_chrome_y = max(40, round(40 * self.ui_scale))

        max_window_width = max(
            640,
            work_width
            - window_chrome_x
        )

        max_window_height = max(
            480,
            work_height
            - window_chrome_y
        )

        # 主內容可使用的最大高度。
        available_content_height = max(
            300,
            max_window_height
            - action_height
        )

        need_vertical_scroll = (
            content_height
            > available_content_height
        )

        if need_vertical_scroll:
            self.scrollbar.grid(
                row=0,
                column=1,
                sticky="ns"
            )

            scrollbar_width = max(
                self.scrollbar.winfo_reqwidth(),
                16
            )

            viewport_height = (
                available_content_height
            )

        else:
            self.scrollbar.grid_remove()

            scrollbar_width = 0
            viewport_height = (
                content_height
            )

            # 不需要捲動時回到最上方。
            self.scroll_canvas.yview_moveto(
                0.0
            )

        # 目前 UI 主要問題是高度超出螢幕。
        # 寬度仍盡量保持原版面，不縮放元件。
        viewport_width = min(
            content_width,
            max_window_width
            - scrollbar_width
        )

        self.scroll_canvas.configure(
            width=viewport_width,
            height=viewport_height
        )

        # 內容寬度至少維持原本需求；
        # 若視窗更寬，則讓內容區跟著填滿。
        canvas_window_width = max(
            content_width,
            viewport_width
        )

        self.scroll_canvas.itemconfigure(
            self.main_canvas_window,
            width=canvas_window_width
        )

        self.scroll_canvas.configure(
            scrollregion=(
                self.scroll_canvas.bbox(
                    "all"
                )
            )
        )

        window_width = min(
            content_width
            + scrollbar_width,
            max_window_width
        )

        window_height = min(
            viewport_height
            + action_height,
            max_window_height
        )

        # 正常模式維持固定視窗；
        # 搖桿放大模式仍允許調整。
        if not self.stick_settings_zoomed:
            self.root.resizable(
                False,
                False
            )

        if self._main_window_positioned:
            # Profile/language changes may alter the required size, but must
            # not drag a window the user already positioned across the desk.
            x = max(
                work_x,
                min(self.root.winfo_x(), work_x + work_width - window_width),
            )
            y = max(
                work_y,
                min(self.root.winfo_y(), work_y + work_height - window_height),
            )
        else:
            # Only the first completed layout chooses the default position.
            x = work_x + max(
                0,
                (work_width - window_width - window_chrome_x) // 2,
            )
            y = work_y + max(
                0,
                (work_height - window_height - window_chrome_y) // 2,
            )

        self.root.geometry(
            f"{window_width}x{window_height}+{x}+{y}"
        )
        self._main_window_positioned = True
        self._adaptive_work_area = (work_x, work_y, work_width, work_height)

    def poll_work_area(self):
        """Lay the window out again when its screen's usable area changes.

        A full-screen game can lower the desktop resolution for a while. A
        layout that ran then turned on the scrollbar and kept it after the
        resolution came back, until something else asked for a new layout.
        """
        try:
            if (
                getattr(self, "_adaptive_work_area", None) is not None
                and self.root.state() == "normal"
                and self.root.winfo_ismapped()
                and self.get_work_area() != self._adaptive_work_area
                and getattr(self, "_adaptive_layout_job", None) is None
            ):
                self.request_adaptive_window_update()
        except tk.TclError:
            pass
        try:
            if self.root.winfo_exists():
                self._work_area_watch_job = self.root.after(
                    1000, self.poll_work_area
                )
        except tk.TclError:
            self._work_area_watch_job = None

    def show_initial_window(self):
        """Position the completed UI before its first visible desktop frame."""
        self.root.update_idletasks()
        self.update_adaptive_window(allow_unmapped=True)
        self.root.deiconify()

    def _system_tray_labels(self):
        """Return native tray-menu labels in the selected GUI language."""
        if self.language == "en":
            return "Show Settings", "Exit"
        return "顯示設定", "結束程式"

    def _start_system_tray(self):
        """Prepare an invisible tray icon for later minimize requests."""
        show_label, exit_label = self._system_tray_labels()
        tray = SystemTrayIcon(
            APP_TITLE,
            executable_path=INSTALLATION_ROOT / "S2P-XInput-Lite.exe",
            show_label=show_label,
            exit_label=exit_label,
            icon_path=PROJECT_ROOT / "image" / "icon.ico",
        )
        if not tray.start():
            tray.stop()
            return False
        self._system_tray = tray
        self.refresh_extension_tray_items()
        self._schedule_system_tray_poll()
        return True

    def refresh_extension_tray_items(self):
        """List openable extension tools in the tray menu."""
        tray = getattr(self, "_system_tray", None)
        if tray is None:
            return
        try:
            # Tools appear as plain items between separators, without a heading.
            tray.set_extra_items("", _extension_tray_items(self))
        except (AttributeError, OSError, ValueError):
            pass

    def _system_tray_available(self):
        tray = getattr(self, "_system_tray", None)
        return bool(tray is not None and tray.available)

    def _schedule_system_tray_poll(self):
        if not self._system_tray_available():
            self._system_tray_poll_job = None
            if getattr(self, "_hidden_to_system_tray", False):
                try:
                    self.root.after_idle(self.restore_from_system_tray)
                except (AttributeError, tk.TclError):
                    pass
            return
        try:
            self._system_tray_poll_job = self.root.after(
                100, self._poll_system_tray_actions
            )
        except (AttributeError, tk.TclError):
            self._system_tray_poll_job = None

    def _poll_system_tray_actions(self):
        """Handle native menu choices exclusively on Tk's GUI thread."""
        self._system_tray_poll_job = None
        tray = getattr(self, "_system_tray", None)
        if tray is None:
            return
        while True:
            action = tray.get_action()
            if action is None:
                break
            if isinstance(action, tuple) and action[0] == "extra":
                _open_extension_tool(self, action[1])
            elif action == "show":
                self.restore_from_system_tray()
            elif action == "exit":
                self.restore_from_system_tray()
                try:
                    self.root.after(50, self.on_close)
                except (AttributeError, tk.TclError):
                    pass
        self._schedule_system_tray_poll()

    def close_to_system_tray(self):
        """X hides the settings window in the notification area.

        S2P keeps running and stays connected; **Exit** in the notification
        area menu runs the normal close flow.  Without a working tray icon the
        hidden window could not be reached again, so X closes as before.
        """
        if not self._hide_to_system_tray():
            self.on_close()

    def _hide_to_system_tray(self):
        """Hide only the settings root after its tray icon is confirmed."""
        if getattr(self, "_hidden_to_system_tray", False):
            return True
        tray = getattr(self, "_system_tray", None)
        if tray is None or not tray.available or not tray.show():
            return False

        self._hidden_to_system_tray = True
        self._remove_restore_hook()
        self._root_restore_pending = True
        self._hide_restore_splash()
        self._begin_root_restore_cycle()
        try:
            release_grab(self.root)
            self.root.withdraw()
            return True
        except (AttributeError, tk.TclError):
            self._hidden_to_system_tray = False
            tray.hide()
            try:
                self.root.deiconify()
            except (AttributeError, tk.TclError):
                pass
            return False

    def restore_from_system_tray(self):
        """Restore and foreground a settings root hidden in the tray."""
        if not getattr(self, "_hidden_to_system_tray", False):
            return False
        self._hidden_to_system_tray = False
        tray = getattr(self, "_system_tray", None)
        if tray is not None:
            tray.hide()
        self._root_restore_pending = True
        # Hide the window before it is shown again.  Windows would otherwise
        # show the picture it had when it was hidden for a moment, before
        # <Map> covers it with the restore artwork.  A hidden window is in
        # neither Alt+Tab nor the taskbar, so nothing is lost here.
        self._hide_root_until_restore_painted()
        try:
            self.root.deiconify()
            self.root.after(75, lambda: activate_tk_window(self.root))
            # <Map> normally reveals the window; never leave it hidden.
            self.root.after(2000, self._reveal_root_if_still_hidden)
            return True
        except (AttributeError, tk.TclError):
            self._reveal_root_if_still_hidden()
            return False

    def _reveal_root_if_still_hidden(self):
        """Show a root still hidden after its restore should have finished."""
        restore_running = any(
            getattr(self, attribute, None) is not None
            for attribute in (
                "_root_restore_repaint_job",
                "_root_restore_repaint_retry_job",
                "_root_restore_show_job",
            )
        )
        if self._root_restore_cloaked and not restore_running:
            self._root_restore_cloaked = False
            self._set_root_cloaked(False)

    def activate_existing_settings(self):
        """Restore the existing root or its active dialog after relaunch."""
        if self.restore_from_system_tray():
            return True
        target = self.root
        try:
            focused = self.root.focus_get()
            if focused is not None:
                target = focused.winfo_toplevel()
        except (AttributeError, tk.TclError):
            pass
        return activate_tk_window(target)

    def _stop_system_tray(self):
        """Cancel Tk polling and synchronously remove the native tray icon."""
        poll_job = getattr(self, "_system_tray_poll_job", None)
        self._system_tray_poll_job = None
        if poll_job is not None:
            try:
                self.root.after_cancel(poll_job)
            except (AttributeError, tk.TclError):
                pass
        tray = getattr(self, "_system_tray", None)
        self._system_tray = None
        self._hidden_to_system_tray = False
        if tray is not None:
            tray.stop()

    def request_adaptive_window_update(self, delay=0):
        """Coalesce profile/language layout changes into one safe resize."""
        job = getattr(self, "_adaptive_layout_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        try:
            self._adaptive_layout_job = self.root.after(
                max(0, int(delay)), self.update_adaptive_window
            )
        except tk.TclError:
            self._adaptive_layout_job = None

    def set_zoom_controls_centered(
        self,
        centered
    ):
        """放大時置中兩個設定群組；一般模式維持原本滿寬排列。"""
        groups = (
            (
                self.left_smoothing_frame,
                self.left_output_group,
                self.left_deadzone_frame,
            ),
            (
                self.right_smoothing_frame,
                self.right_output_group,
                self.right_deadzone_frame,
            ),
        )

        for smoothing_frame, output_group, deadzone_frame in groups:
            smoothing_frame.pack_forget()
            deadzone_frame.pack_forget()

            if centered:
                # 不隨放大的曲線 Canvas 拉滿寬度，讓兩個設定框各自
                # 以實際所需寬度位於頁籤正中央。
                smoothing_frame.pack(
                    pady=(4, 0),
                    anchor="center",
                )
                output_group.grid_configure(sticky="")
                deadzone_frame.pack(
                    pady=(4, 0),
                    anchor="center",
                )
            else:
                smoothing_frame.pack(
                    pady=(4, 0),
                    fill="x",
                )
                output_group.grid_configure(sticky="ew")
                deadzone_frame.pack(
                    pady=(4, 0),
                    fill="x",
                )

    def _schedule_stick_curve_redraw(self, side):
        """Coalesce curve redraws so dragging stays responsive in both windows."""
        side = str(side).upper()
        if side not in self._stick_curve_redraw_jobs:
            return
        if self._stick_curve_redraw_jobs[side] is not None:
            return

        def redraw():
            self._stick_curve_redraw_jobs[side] = None
            self._redraw_stick_curve_editors(side)

        self._stick_curve_redraw_jobs[side] = self.root.after_idle(redraw)

    def _redraw_stick_curve_editors(self, side):
        """Redraw the normal and expanded editor that share one variable set."""
        side = str(side).upper()
        editor_names = (
            ("left_curve_editor", "LEFT")
            if side == "LEFT"
            else ("right_curve_editor", "RIGHT")
        )
        main_editor = getattr(self, editor_names[0], None)
        zoom_editor = self.stick_zoom_editors.get(editor_names[1])
        for editor in (main_editor, zoom_editor):
            if editor is None:
                continue
            try:
                if editor.winfo_exists():
                    editor.draw()
            except (tk.TclError, AttributeError):
                pass

    def _bind_stick_zoom_value_label(self, variable, label, formatter):
        """Keep a derived value label current and remove its trace on close."""
        def update(*_args):
            try:
                if label.winfo_exists():
                    label.configure(text=formatter(variable.get()))
            except (tk.TclError, ValueError, TypeError):
                pass

        trace_id = variable.trace_add("write", update)
        self._stick_zoom_trace_bindings.append((variable, trace_id))
        update()

    def _create_stick_zoom_deadzone_label(
        self,
        parent,
        text,
        variable,
    ):
        """Create an expanded-view deadzone label with numeric scrubbing."""
        label = ttk.Label(
            parent,
            text=text,
            width=7,
            anchor="w",
        )
        label.pack(side="left")
        self.bind_numeric_scrubber(
            label,
            variable,
            0.0,
            0.99,
            step=0.01,
            number_format=".2f",
        )
        return label

    def _build_stick_zoom_tab(self, notebook, side, canvas_width, canvas_height):
        """Build one expanded stick page using the same variables as the main UI."""
        side = str(side).upper()
        is_left = side == "LEFT"
        side_text = "左搖桿" if is_left else "右搖桿"
        side_short = "左" if is_left else "右"

        curve_vars = self.left_curve_vars if is_left else self.right_curve_vars
        deadzone_var = self.left_deadzone_var if is_left else self.right_deadzone_var
        outer_deadzone_var = (
            self.left_outer_deadzone_var
            if is_left
            else self.right_outer_deadzone_var
        )
        deadzone_compress_var = (
            self.left_deadzone_compress_var
            if is_left
            else self.right_deadzone_compress_var
        )
        outer_deadzone_compress_var = (
            self.left_outer_deadzone_compress_var
            if is_left
            else self.right_outer_deadzone_compress_var
        )
        interpolation_var = (
            self.left_interpolation_var
            if is_left
            else self.right_interpolation_var
        )
        smoothing_var = (
            self.left_stick_smoothing_var
            if is_left
            else self.right_stick_smoothing_var
        )
        output_shape_var = (
            self.left_output_shape_var
            if is_left
            else self.right_output_shape_var
        )

        tab = ttk.Frame(notebook, padding=(8, 4))
        notebook.add(tab, text=f" {side_text} ")

        # 曲線與下方設定共用同一個容器，設定區寬度因此等於曲線圖寬度，
        # 拉大視窗時也不會比曲線圖更寬。
        body = ttk.Frame(tab)
        body.pack(anchor="n")
        body.columnconfigure(0, weight=1)

        editor = StickCurveEditor(
            body,
            curve_vars,
            deadzone_var,
            outer_deadzone_var,
            deadzone_compress_var,
            outer_deadzone_compress_var,
            interpolation_var,
            label_color="#1976D2" if is_left else "#D32F2F",
            width=canvas_width,
            height=canvas_height,
            zoom_command=None,
            ui_scale=self.ui_scale,
            default_curve=self.system_default_curve(side),
        )
        editor.margin_left = self.ZOOM_MARGIN_LEFT
        editor.margin_right = self.ZOOM_MARGIN_RIGHT
        editor.margin_top = self.ZOOM_MARGIN_TOP
        editor.margin_bottom = self.ZOOM_MARGIN_BOTTOM
        editor.set_zoomed(True)

        # StickCurveEditor.__init__() 會先用一般視窗的預設邊距畫一次。
        # 放大視窗改完專用邊距後必須立刻重畫，否則第一次操作時
        # 才套用新邊距，曲線圖就會看起來突然縮小。
        editor.draw()
        editor.grid(row=0, column=0)
        self.stick_zoom_editors[side] = editor

        # 下方兩個設定群組由 _arrange_stick_zoom_controls() 排列：
        # 放得下時左右並排、等寬；低解析度放不下時改為上下排列。
        # 兩種排列的總寬度都與曲線圖相同。
        controls = ttk.Frame(body)
        controls.grid(row=1, column=0, sticky="ew", pady=(5, 0))

        output_group = ttk.LabelFrame(
            controls,
            text="輸出與防抖",
            padding=(8, 3),
        )
        # 拉桿吸收多出的寬度，問號維持貼齊群組右側。
        output_group.columnconfigure(1, weight=1)

        ttk.Label(output_group, text="形狀").grid(
            row=0, column=0, sticky="w", padx=(2, 2), pady=2
        )

        def snap_shape(value):
            try:
                output_shape_var.set(
                    max(0, min(10, int(round(float(value)))))
                )
            except (ValueError, TypeError, tk.TclError):
                pass

        ttk.Scale(
            output_group,
            from_=0,
            to=10,
            variable=output_shape_var,
            command=snap_shape,
            orient="horizontal",
            length=163,
        ).grid(row=0, column=1, padx=3, pady=2, sticky="ew")
        shape_value_label = ttk.Label(output_group, width=6, anchor="w")
        shape_value_label.grid(row=0, column=2, sticky="w", pady=2)
        self._bind_stick_zoom_value_label(
            output_shape_var,
            shape_value_label,
            lambda value: format_shape_circularity_error(value),
        )
        shape_help = self.create_help(
            output_group,
            "輸出形狀會在圓形與方形之間分成 10 段。"
            "灰色圓：圓形基準；虛線方框：方形極限；"
            "藍線：目前設定的最大輸出範圍。\n\n"
            "對角方向每軸約為：\n"
            "0 = 0.707　2 = 0.766　5 = 0.854\n"
            "8 = 0.941　10 = 1.000\n\n"
            "數值越高，對角方向可輸出的範圍越大。"
            "拉桿後方百分比是預估圓周誤差；"
            "實際結果會受校正與取樣影響。",
            illustration=lambda canvas, var=output_shape_var: (
                draw_output_shape_preview(canvas, var.get())
            ),
        )
        shape_help.grid(row=0, column=3, padx=(4, 0), pady=2, sticky="e")
        self.bind_slider_value_editor(
            shape_value_label,
            output_shape_var,
            "形狀",
            0,
            10,
            shape_help.parameter_help_text,
            step=1,
            number_format=".0f",
        )

        ttk.Label(output_group, text="防抖").grid(
            row=1, column=0, sticky="w", padx=(2, 2), pady=2
        )

        def snap_smoothing(value):
            try:
                smoothing_var.set(round(float(value), 1))
            except (ValueError, TypeError, tk.TclError):
                pass

        ttk.Scale(
            output_group,
            from_=0,
            to=3.0,
            variable=smoothing_var,
            command=snap_smoothing,
            orient="horizontal",
            length=163,
        ).grid(row=1, column=1, padx=3, pady=2, sticky="ew")
        smoothing_value_label = ttk.Label(output_group, width=6, anchor="w")
        smoothing_value_label.grid(row=1, column=2, sticky="w", pady=2)
        self._bind_stick_zoom_value_label(
            smoothing_var,
            smoothing_value_label,
            lambda value: f"{float(value):.1f}",
        )
        smoothing_help = self.create_help(
            output_group,
            "防抖\n\n"
            "根據位移曲線目前區段的放大倍率，"
            "自動增加防抖強度。\n\n"
            "設定範圍：0.0 ～ 3.0\n\n"
            "0.0：關閉防抖補償。\n"
            "1.0：標準補償，曲線放大幾倍，"
            "就按相同倍率增加防抖。\n"
            "2.0：加強補償。\n"
            "3.0：更強的補償。\n\n"
            "僅在曲線斜率大於 1:1 的區域生效。\n"
            "平滑使用實際時間計算，不會因 BLE 或 ESP32 "
            "更新頻率不同而改變手感。\n"
            "數值越高，輸出越穩定，"
            "但也可能產生較明顯的平滑感。",
        )
        smoothing_help.grid(row=1, column=3, padx=(4, 0), pady=2, sticky="e")
        self.bind_slider_value_editor(
            smoothing_value_label,
            smoothing_var,
            "防抖",
            0.0,
            3.0,
            smoothing_help.parameter_help_text,
            step=0.1,
            number_format=".1f",
        )

        deadzone_group = ttk.LabelFrame(
            controls,
            text="曲線範圍",
            padding=(8, 3),
        )
        deadzone_group.columnconfigure(1, weight=1)

        center_label_frame = ttk.Frame(deadzone_group)
        center_label_frame.grid(row=0, column=0, sticky="e", pady=2)
        ttk.Checkbutton(
            center_label_frame,
            text="壓縮",
            width=5,
            variable=deadzone_compress_var,
        ).pack(side="left", padx=(0, 4))
        self._create_stick_zoom_deadzone_label(
            center_label_frame,
            "中心死區",
            deadzone_var,
        )
        ttk.Entry(
            deadzone_group,
            textvariable=deadzone_var,
            width=8,
        ).grid(row=0, column=1, padx=(15, 0), pady=2)
        self.create_help(
            deadzone_group,
            f"用來消除{side_short}搖桿放開後的輕微飄移。\n\n"
            "設定範圍：0.00 ～ 0.99\n"
            "中心死區與外圍死區總和必須小於 1.00。\n"
            "0.00 = 無死區\n"
            "0.03 = 在 3% 範圍內忽略輸入\n\n"
            "數值越大，搖桿中心附近越不敏感。\n\n"
            "勾選「壓縮」後，曲線的 0% 起點"
            "會移到中心死區邊界，"
            "並將完整曲線重新分布到剩餘行程。\n\n"
            "曲線圖左側的灰色區域代表中心死區範圍。",
        ).grid(row=0, column=2, padx=(8, 0), pady=2)

        outer_label_frame = ttk.Frame(deadzone_group)
        outer_label_frame.grid(row=1, column=0, sticky="e", pady=2)
        ttk.Checkbutton(
            outer_label_frame,
            text="壓縮",
            width=5,
            variable=outer_deadzone_compress_var,
        ).pack(side="left", padx=(0, 4))
        self._create_stick_zoom_deadzone_label(
            outer_label_frame,
            "外圍死區",
            outer_deadzone_var,
        )
        ttk.Entry(
            deadzone_group,
            textvariable=outer_deadzone_var,
            width=8,
        ).grid(row=1, column=1, padx=(15, 0), pady=2)
        self.create_help(
            deadzone_group,
            f"設定{side_short}搖桿接近外圈時，提前輸出最大值。\n\n"
            "設定範圍：0.00 ～ 0.99\n"
            "中心死區與外圍死區總和必須小於 1.00。\n"
            "0.03 = 到達 97% 時輸出 100%\n\n"
            "勾選「壓縮」後，曲線的 100% 終點"
            "會移到外圍死區邊界，"
            "並將完整曲線重新分布到剩餘行程。\n\n"
            "曲線圖右側的灰色區域代表外圍死區範圍。",
        ).grid(row=1, column=2, padx=(8, 0), pady=2)

        ttk.Label(deadzone_group, text="平滑模式").grid(
            row=2, column=0, sticky="w", padx=(2, 2), pady=2
        )
        interpolation_frame = ttk.Frame(deadzone_group)
        interpolation_frame.grid(row=2, column=1, pady=2)
        ttk.Radiobutton(
            interpolation_frame,
            text="線性",
            variable=interpolation_var,
            value="LINEAR",
        ).pack(side="left")
        ttk.Radiobutton(
            interpolation_frame,
            text="平滑",
            variable=interpolation_var,
            value="SMOOTH",
        ).pack(side="left", padx=(8, 0))
        self.create_help(
            deadzone_group,
            "線性：控制點之間使用直線。\n\n"
            "平滑：使用單調三次插值，平滑通過所有控制點，"
            "並避免反向與超調。",
        ).grid(row=2, column=2, padx=(8, 0), pady=2)

        self._stick_zoom_layout_updaters[side] = (
            lambda: self._arrange_stick_zoom_controls(
                controls, editor, output_group, deadzone_group
            )
        )
        self._stick_zoom_layout_updaters[side]()
        return tab

    def _arrange_stick_zoom_controls(
        self, controls, editor, output_group, deadzone_group
    ):
        """Side by side at equal width when both fit under the curve, else stacked."""
        gap = max(4, round(6 * self.ui_scale))
        output_group.grid_forget()
        deadzone_group.grid_forget()
        controls.update_idletasks()
        # Equal-width columns are both as wide as the wider group.
        side_by_side = (
            2 * max(
                output_group.winfo_reqwidth(),
                deadzone_group.winfo_reqwidth(),
            )
            + gap
            <= editor.winfo_reqwidth()
        )
        if side_by_side:
            for column in (0, 1):
                controls.columnconfigure(
                    column, weight=1, uniform="stick_zoom_group"
                )
            output_group.grid(
                row=0, column=0, sticky="nsew", padx=(0, gap // 2)
            )
            deadzone_group.grid(
                row=0, column=1, sticky="nsew", padx=(gap - gap // 2, 0)
            )
        else:
            controls.columnconfigure(0, weight=1, uniform="")
            controls.columnconfigure(1, weight=0, uniform="")
            output_group.grid(row=0, column=0, sticky="ew")
            deadzone_group.grid(
                row=1, column=0, sticky="ew", pady=(5, 0)
            )

    def _resize_stick_zoom_for_language(self):
        """Grow the zoom window when translated text needs additional space."""
        window = self.stick_zoom_window
        if window is None:
            return
        try:
            if not window.winfo_exists():
                return
            for arrange in tuple(self._stick_zoom_layout_updaters.values()):
                arrange()
            window.update_idletasks()
            work_x, work_y, work_width, work_height = self.get_work_area()
            chrome_x = max(16, round(16 * self.ui_scale))
            chrome_y = max(40, round(40 * self.ui_scale))
            max_width = max(400, work_width - chrome_x)
            max_height = max(400, work_height - chrome_y)
            required_width = min(max_width, window.winfo_reqwidth())
            required_height = min(max_height, window.winfo_reqheight())
            current_width = max(window.winfo_width(), required_width)
            current_height = max(window.winfo_height(), required_height)
            current_width = min(current_width, max_width)
            current_height = min(current_height, max_height)
            x = max(
                work_x,
                min(window.winfo_x(), work_x + work_width - current_width),
            )
            y = max(
                work_y,
                min(window.winfo_y(), work_y + work_height - current_height),
            )
            window.minsize(required_width, required_height)
            window.geometry(
                f"{current_width}x{current_height}+{x}+{y}"
            )
        except (tk.TclError, AttributeError):
            pass

    def close_stick_zoom_window(self):
        window = self.stick_zoom_window
        self.stick_zoom_window = None
        self.stick_zoom_notebook = None
        self.stick_zoom_editors = {}
        self._stick_zoom_layout_updaters = {}
        self.stick_settings_zoomed = False

        for variable, trace_id in self._stick_zoom_trace_bindings:
            try:
                variable.trace_remove("write", trace_id)
            except (tk.TclError, AttributeError):
                pass
        self._stick_zoom_trace_bindings = []

        if window is not None:
            try:
                if window.winfo_exists():
                    window.destroy()
            except (tk.TclError, AttributeError):
                pass

    def toggle_stick_settings_zoom(self):
        """Open or restore a separate expanded stick editor window."""
        window = self.stick_zoom_window
        if window is not None:
            try:
                if window.winfo_exists():
                    if window.state() in ("withdrawn", "iconic"):
                        window.deiconify()
                    self._clamp_child_to_work_area(window)
                    window.focus_set()
                    return
            except (tk.TclError, AttributeError):
                pass
            self.close_stick_zoom_window()

        canvas_width, canvas_height = self.get_zoom_canvas_size()
        window = tk.Toplevel(self.root)
        window.withdraw()
        # This is an independent non-modal tool window.  Do not assign a
        # transient owner: an owned window is forced above its owner by
        # Windows and can make the application group appear always-on-top.
        window.attributes("-topmost", False)
        window.title(f"{self.tr('搖桿設定')} - {self.tr('放大')}")
        window.resizable(True, True)
        window.protocol("WM_DELETE_WINDOW", self.close_stick_zoom_window)

        self.stick_zoom_window = window
        # Legacy in-place zoom flag stays False so the main window layout and
        # adaptive sizing continue to use their normal-mode behavior.
        self.stick_settings_zoomed = False

        content = ttk.Frame(window, padding=(10, 8))
        content.pack(fill="both", expand=True)
        notebook = ttk.Notebook(content)
        notebook.pack(fill="both", expand=True)
        self.stick_zoom_notebook = notebook

        self._build_stick_zoom_tab(
            notebook, "LEFT", canvas_width, canvas_height
        )
        self._build_stick_zoom_tab(
            notebook, "RIGHT", canvas_width, canvas_height
        )
        try:
            selected_index = self.curve_notebook.index(
                self.curve_notebook.select()
            )
            notebook.select(selected_index)
        except tk.TclError:
            pass

        def cleanup(event):
            if event.widget is window and self.stick_zoom_window is window:
                self.stick_zoom_window = None
                self.stick_zoom_notebook = None
                self.stick_zoom_editors = {}
                self._stick_zoom_layout_updaters = {}
                self.stick_settings_zoomed = False
                for variable, trace_id in self._stick_zoom_trace_bindings:
                    try:
                        variable.trace_remove("write", trace_id)
                    except (tk.TclError, AttributeError):
                        pass
                self._stick_zoom_trace_bindings = []

        window.bind("<Destroy>", cleanup, add="+")

        # Widgets are created with Traditional Chinese source text. Running the
        # normal language pass now translates the new window when English is active.
        self.apply_language()
        for arrange in tuple(self._stick_zoom_layout_updaters.values()):
            arrange()
        window.update_idletasks()
        self._center_child_window(
            window,
            width=window.winfo_reqwidth(),
            height=window.winfo_reqheight(),
        )
        window.deiconify()
        self._clamp_child_to_work_area(window)
        window.focus_set()

        self.root.after_idle(self._resize_stick_zoom_for_language)

    def refresh_vigembus_status(self):
        """Recheck ViGEmBus and immediately refresh its status label."""
        self.vigembus_installed = is_vigembus_installed()
        self.update_driver_status()
        return self.vigembus_installed

    def prompt_vigembus_install(self):
        """Offer the bundled installer while leaving the settings GUI usable."""
        if self.refresh_vigembus_status():
            return True

        process = self.vigembus_install_process
        if process is not None and process.poll() is None:
            messagebox.showinfo(
                "ViGEmBus 安裝中",
                "ViGEmBus 安裝程式已在執行，請先在安裝視窗完成操作。"
            )
            return False

        self.vigembus_prompt_shown = True
        confirmed = messagebox.askyesno(
            "安裝 ViGEmBus",
            "未偵測到 ViGEmBus 驅動程式。\n\n"
            "XInput 輸出需要此驅動。\n\n"
            "安裝程式會從官方來源下載 ViGEmBus，需要網路連線及"
            "系統管理員權限。\n\n"
            "是否立即執行隨附的安裝程式？"
        )
        if confirmed:
            self.start_vigembus_installer()
        return False

    def start_vigembus_installer(self):
        """Run the fixed bundled batch path in a visible console window."""
        installer_path = PROJECT_ROOT / "driver" / "Install-ViGEmBus.bat"
        if not installer_path.is_file():
            messagebox.showerror(
                "找不到安裝程式",
                "找不到 Install-ViGEmBus.bat。\n\n請確認發佈包內容完整。"
            )
            return

        try:
            comspec = os.environ.get(
                "COMSPEC", r"C:\Windows\System32\cmd.exe"
            )
            self.vigembus_install_process = subprocess.Popen(
                [comspec, "/d", "/c", str(installer_path)],
                cwd=str(PROJECT_ROOT),
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            )
        except OSError as exc:
            self.vigembus_install_process = None
            messagebox.showerror(
                self.tr("無法啟動安裝程式"),
                self.tr("無法啟動 ViGEmBus 安裝程式：") + f"\n{exc}",
            )
            return

        self.root.after(500, self.poll_vigembus_installer)

    def poll_vigembus_installer(self):
        """Wait without blocking Tk, then verify the driver instead of exit code."""
        process = self.vigembus_install_process
        if process is None:
            return
        if process.poll() is None:
            self.root.after(500, self.poll_vigembus_installer)
            return

        exit_code = process.returncode
        self.vigembus_install_process = None
        installed = self.refresh_vigembus_status()
        if exit_code == 3010:
            messagebox.showinfo(
                "ViGEmBus 安裝完成",
                "ViGEmBus 已安裝，但 Windows 必須重新啟動後才能使用。"
            )
            return
        if installed:
            messagebox.showinfo(
                "ViGEmBus 安裝完成",
                "已偵測到 ViGEmBus，現在將啟動手把連接程式。"
            )
            self.root.after(250, self.start_connection_on_launch)
            return

        messagebox.showerror(
            self.tr("ViGEmBus 安裝未完成"),
            self.tr(
                "仍未偵測到 ViGEmBus。安裝可能已取消、失敗，或需要重新啟動 Windows。"
            ) + f"\n\n{self.tr('安裝程式結束代碼：')}{exit_code}",
        )


    def update_hidhide_status(self, status=None):
        """Refresh the compact HidHide indicator without periodic CLI polling."""
        if status is None:
            status = inspect_hidhide(HIDHIDE_APPLICATION_PATHS)
        self.hidhide_status = status
        state = status.get("state", "error")
        display = {
            "ready": ("● HidHide：正常", "#178A38"),
            "disabled": ("● HidHide：關閉", "#D97A00"),
            "setup": ("● HidHide：設定", "#D97A00"),
            "no_device": ("● HidHide：待用", "#777777"),
            "not_installed": ("● HidHide：缺少", "#C62828"),
            "error": ("● HidHide：錯誤", "#C62828"),
        }
        text, color = display.get(state, display["error"])
        self.hidhide_status_label.config(
            text=self.tr(text),
            fg=color,
            cursor=(
                "hand2"
                if state in ("not_installed", "disabled", "setup")
                else "arrow"
            ),
        )
        return status

    def _hidhide_missing_prompt_is_dismissed(self):
        """Return whether the user permanently dismissed the missing prompt."""
        try:
            return self.config.getboolean(
                "gui", "hidhide_missing_prompt_dismissed", fallback=False
            )
        except ValueError:
            return False

    def _set_hidhide_missing_prompt_dismissed(self, dismissed):
        """Persist the missing-driver reminder without overwriting newer data."""
        value = "true" if dismissed else "false"
        if not self.config.has_section("gui"):
            self.config.add_section("gui")
        self.config.set("gui", "hidhide_missing_prompt_dismissed", value)
        try:
            with config_file_lock():
                latest = load_config(CONFIG_PATH)
                if not latest.has_section("gui"):
                    latest.add_section("gui")
                latest.set("gui", "hidhide_missing_prompt_dismissed", value)
                atomic_write_config(latest, CONFIG_PATH)
        except (OSError, configparser.Error) as exc:
            LOGGER.warning("Could not save HidHide reminder preference: %s", exc)

    def _hidhide_setup_prompt_is_dismissed(self):
        """Return whether optional installed-HidHide setup was dismissed."""
        try:
            return self.config.getboolean(
                "gui", "hidhide_setup_prompt_dismissed", fallback=False
            )
        except ValueError:
            return False

    def _set_hidhide_setup_prompt_dismissed(self, dismissed):
        """Persist the optional HidHide setup reminder independently."""
        value = "true" if dismissed else "false"
        if not self.config.has_section("gui"):
            self.config.add_section("gui")
        self.config.set("gui", "hidhide_setup_prompt_dismissed", value)
        try:
            with config_file_lock():
                latest = load_config(CONFIG_PATH)
                if not latest.has_section("gui"):
                    latest.add_section("gui")
                latest.set("gui", "hidhide_setup_prompt_dismissed", value)
                atomic_write_config(latest, CONFIG_PATH)
        except (OSError, configparser.Error) as exc:
            LOGGER.warning("Could not save HidHide setup preference: %s", exc)

    def _close_mode_warning_is_suppressed(self):
        """Return whether the bridge/standalone close reminder is disabled."""
        try:
            return self.config.getboolean(
                "gui",
                "close_mode_warning_suppressed",
                fallback=False,
            )
        except ValueError:
            return False

    def _set_close_mode_warning_suppressed(self, suppressed):
        """Persist the close reminder preference without losing newer data."""
        value = "true" if suppressed else "false"
        if not self.config.has_section("gui"):
            self.config.add_section("gui")
        self.config.set("gui", "close_mode_warning_suppressed", value)
        try:
            with config_file_lock():
                latest = load_config(CONFIG_PATH)
                if not latest.has_section("gui"):
                    latest.add_section("gui")
                latest.set("gui", "close_mode_warning_suppressed", value)
                atomic_write_config(latest, CONFIG_PATH)
        except (OSError, configparser.Error) as exc:
            LOGGER.warning(
                "Could not save close reminder preference: %s",
                exc,
            )

    def start_automatic_update_check(self):
        """Start the quiet startup check only when the shared preference allows."""
        if automatic_update_checks_enabled(CONFIG_PATH):
            self.check_for_updates(manual=False)

    def check_for_updates(self, manual=False):
        """Query GitHub outside Tk's event loop and report on the UI thread."""
        if self._update_check_in_progress:
            if manual:
                messagebox.showinfo(
                    self.tr("檢查更新"),
                    self.tr("正在檢查最新版本，請稍候。"),
                    parent=self.root,
                )
            return False
        self._update_check_in_progress = True

        def worker():
            release = None
            error = None
            try:
                release = check_latest_release(VERSION)
            except (UpdateCheckError, OSError, ValueError) as exc:
                error = exc
            try:
                self.root.after(
                    0,
                    lambda: self._finish_update_check(
                        release,
                        error,
                        bool(manual),
                    ),
                )
            except (AttributeError, tk.TclError):
                self._update_check_in_progress = False

        threading.Thread(
            target=worker,
            daemon=True,
            name="UpdateCheck",
        ).start()
        return True

    def _finish_update_check(self, release, error, manual):
        """Apply a completed network result without prompting on quiet failures."""
        self._update_check_in_progress = False
        try:
            if not self.root.winfo_exists():
                return
        except (AttributeError, tk.TclError):
            return
        if error is not None:
            if manual:
                messagebox.showerror(
                    self.tr("無法檢查更新"),
                    self.tr(
                        "目前無法連線至 GitHub 檢查版本，請稍後再試。"
                    )
                    + f"\n\n{error}",
                    parent=self.root,
                )
            else:
                LOGGER.info("Automatic update check failed: %s", error)
            return
        if release is None:
            return
        try:
            newer = is_newer_version(release.version, VERSION)
        except ValueError as exc:
            if manual:
                messagebox.showerror(
                    self.tr("無法檢查更新"),
                    str(exc),
                    parent=self.root,
                )
            return
        if not newer:
            if manual:
                messagebox.showinfo(
                    self.tr("檢查更新"),
                    self.tr("目前已是最新版本。")
                    + f"\n\nv{VERSION}",
                    parent=self.root,
                )
            return
        if (
            not manual
            and ignored_update_version(CONFIG_PATH) == release.version
        ):
            return
        self._show_update_available_prompt(release)

    def _show_update_available_prompt(self, release):
        """Show one non-blocking release prompt with per-version suppression."""
        current = self._update_prompt_window
        if current is not None:
            try:
                if current.winfo_exists():
                    current.deiconify()
                    current.lift()
                    return
            except (AttributeError, tk.TclError):
                pass

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title(self.tr("發現新版本"))
        window.resizable(False, False)
        window.transient(self.root)
        self._update_prompt_window = window
        suppress_var = tk.BooleanVar(master=window, value=False)
        content = ttk.Frame(window, padding=(18, 16))
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=(
                self.tr("S2P-XInput-Lite 有新版本可用。")
                + f"\n\n{self.tr('目前版本')}{self.tr('：')}v{VERSION}\n"
                + f"{self.tr('最新版本')}{self.tr('：')}v{release.version}\n\n"
                + self.tr(
                    "按下「開啟下載頁」後，請從官方 GitHub Release "
                    "下載並手動解壓縮更新。"
                )
            ),
            justify="left",
            wraplength=430,
        ).pack(fill="x")
        ttk.Checkbutton(
            content,
            text=self.tr("不再提醒此版本"),
            variable=suppress_var,
        ).pack(anchor="w", pady=(14, 0))
        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(16, 0))

        def close_prompt(open_release=False):
            if suppress_var.get():
                try:
                    save_update_preferences(
                        ignored_version=release.version,
                        path=CONFIG_PATH,
                    )
                except (OSError, ValueError, configparser.Error) as exc:
                    LOGGER.warning(
                        "Could not save ignored update version: %s",
                        exc,
                    )
            if self._update_prompt_window is window:
                self._update_prompt_window = None
            try:
                window.destroy()
            except tk.TclError:
                pass
            if open_release:
                try:
                    if webbrowser.open(release.html_url, new=2) is False:
                        raise OSError(
                            "The default browser did not accept the URL."
                        )
                except (OSError, webbrowser.Error) as exc:
                    messagebox.showerror(
                        self.tr("無法開啟下載頁"),
                        f"{release.html_url}\n\n{exc}",
                        parent=self.root,
                    )

        ttk.Button(
            actions,
            text=self.tr("稍後"),
            command=close_prompt,
            width=9,
        ).pack(side="right")
        ttk.Button(
            actions,
            text=self.tr("開啟下載頁"),
            command=lambda: close_prompt(True),
            width=13,
        ).pack(side="right", padx=(0, 8))
        window.protocol("WM_DELETE_WINDOW", close_prompt)
        window.bind("<Escape>", lambda _event: close_prompt())
        window.update_idletasks()
        self._center_child_window(window, width=480)
        window.deiconify()
        window.lift()

    def open_hidhide_download_page(self):
        """Open the official download page when the missing status is clicked."""
        if (
            self.hidhide_status is not None
            and self.hidhide_status.get("state") != "not_installed"
        ):
            return
        try:
            opened = webbrowser.open(HIDHIDE_DOWNLOAD_URL, new=2)
            if opened is False:
                raise OSError("The default browser did not accept the URL.")
        except Exception as exc:
            messagebox.showerror(
                self.tr("無法開啟下載頁面"),
                f"{self.tr('請手動開啟以下網址：')}\n"
                f"{HIDHIDE_DOWNLOAD_URL}\n\n{exc}",
                parent=self.root,
            )

    def handle_hidhide_status_click(self):
        """Expose a manual action for every suppressible HidHide reminder."""
        state = (self.hidhide_status or {}).get("state")
        if state == "not_installed":
            self.open_hidhide_download_page()
            return
        if state in ("disabled", "setup"):
            self._set_hidhide_setup_prompt_dismissed(False)
            self.hidhide_prompt_shown = False
            self.prepare_hidhide_before_start()

    def prepare_hidhide_before_start(self):
        """Offer one conservative setup before launching the USB reader."""
        status = self.update_hidhide_status()
        state = status.get("state")
        if status.get("installed") and self._hidhide_missing_prompt_is_dismissed():
            # If HidHide is later installed, a future uninstall should be able
            # to show the reminder once again.
            self._set_hidhide_missing_prompt_dismissed(False)
        if (
            state in ("not_installed", "ready")
            and self._hidhide_setup_prompt_is_dismissed()
        ):
            # A completed setup or later uninstall ends the old decision.  If
            # setup becomes relevant again, it should be offered once.
            self._set_hidhide_setup_prompt_dismissed(False)
        if state in ("ready", "no_device"):
            return True
        if (
            state == "not_installed"
            and self._hidhide_missing_prompt_is_dismissed()
        ):
            return True
        if (
            state in ("disabled", "setup")
            and self._hidhide_setup_prompt_is_dismissed()
        ):
            return True
        if self.hidhide_prompt_shown:
            return True
        self.hidhide_prompt_shown = True

        if state == "not_installed":
            download = messagebox.askyesno(
                self.tr("尚未安裝 HidHide"),
                self.tr(
                    "未偵測到 HidHide。USB 有線模式仍可使用，但遊戲可能同時收到"
                    "實體手把與虛擬 XInput 手把。\n\n是否前往 HidHide 官方下載頁面？"
                    "\n\n選擇「否」後不再自動提醒；需要時可點擊視窗下方的"
                    "「HidHide：缺少」。"
                ),
            )
            if download:
                self.open_hidhide_download_page()
            else:
                self._set_hidhide_missing_prompt_dismissed(True)
            return True

        if state == "error":
            messagebox.showwarning(
                self.tr("HidHide 狀態錯誤"),
                self.tr(
                    "無法讀取 HidHide 設定。請先關閉 HidHide Configuration Client，"
                    "再重新啟動連接程式。"
                ) + f"\n\n{status.get('error') or ''}",
            )
            return True

        message = self.tr(
            "偵測到 USB 有線手把。為避免遊戲同時收到實體 HID 與虛擬 XInput 手把，"
            "程式可以將實體手把加入 HidHide 隱藏清單，並允許攜帶版 Python "
            "與 Raw HID 量測器繼續讀取。"
        )
        if not status.get("cloak_active"):
            message += "\n\n" + self.tr(
                "HidHide 全域隱藏目前關閉；繼續將會開啟它。"
            )
            if status.get("hidden_count", 0):
                message += "\n" + self.tr(
                    "HidHide 清單內另有其他隱藏裝置；開啟後也會套用到它們。"
                )
        message += "\n\n" + self.tr("是否立即完成 HidHide 設定？")
        message += "\n\n" + self.tr(
            "選擇「否」後不再自動提醒；需要時可點擊視窗下方的 HidHide 狀態。"
        )
        if not messagebox.askyesno(self.tr("設定 HidHide"), message):
            self._set_hidhide_setup_prompt_dismissed(True)
            return True

        configured = configure_hidhide(
            HIDHIDE_APPLICATION_PATHS, enable_cloak=True
        )
        self.update_hidhide_status(configured)
        if configured.get("state") == "ready":
            self._set_hidhide_setup_prompt_dismissed(False)
            messagebox.showinfo(
                self.tr("HidHide 設定完成"),
                self.tr(
                    "實體 USB 手把已加入隱藏清單。若已開啟 Steam 或遊戲，"
                    "請完全關閉後重新開啟；若仍看到原始手把，請重新插拔 USB。"
                ),
            )
        else:
            messagebox.showerror(
                self.tr("HidHide 設定失敗"),
                self.tr(
                    "無法完成 HidHide 設定。請確認 HidHide Configuration Client 已關閉。"
                ) + f"\n\n{configured.get('error') or ''}",
            )
        return True
    def update_driver_status(self):
        if self.vigembus_installed:
            self.driver_status_label.config(
                text=self.tr("● ViGEm：正常"),
                fg="green"
            )
        else:
            self.driver_status_label.config(
                text=self.tr("● ViGEm：缺少"),
                fg="red"
            )        

    def update_controller_status(self, schedule_next=True):
        state_text = {
            "starting": "啟動中",
            "searching": "搜尋中",
            "connected": "已連線",
            "disconnected": "重連中",
            "idle_disconnected": "閒置斷線，按任意鍵喚醒",
            "stopped": "未啟動",
        }
        mode_text = {
            "bluetooth": "BLE",
            "esp32": "ESP32",
            "wired": "USB",
        }
        text = "● 未啟動"
        color = "#777777"

        try:
            data = json.loads(
                STATUS_PATH.read_text(encoding="utf-8")
            )
            age = time.time() - float(data.get("updated_at", 0.0))
            if age <= 3.0 and data.get("mode") == "esp32":
                diagnostics = data.get("firmware_diagnostics") or {}
                self._show_esp32_mode_migration(
                    diagnostics.get("identity") or diagnostics.get("capabilities") or {}
                )
            if age <= 3.0 and data.get("state") != "stopped":
                try:
                    # A tool asked for permissions the user has not decided on.
                    _check_extension_permissions(self, data)
                except Exception:  # never break the status poll
                    pass
            state = data.get("state", "stopped")
            if age > 3.0 and state != "stopped":
                state = "stopped"

            pending_request = getattr(
                self, "_pending_settings_reload_request", None
            )
            reload_result = settings_reload_result(data, pending_request)
            if reload_result is not None:
                self._pending_settings_reload_request = None
                if reload_result["state"] == "failed":
                    messagebox.showerror(
                        self.tr("即時套用設定失敗"),
                        self.tr(
                            "執行中的連線未能套用新設定，目前暫時沿用先前設定。\n"
                            "新設定已儲存至檔案，重新連線後將會生效。"
                        )
                        + "\n\n"
                        + str(reload_result.get("message", "")),
                        parent=self.root,
                    )

            raw_mode = data.get("mode")
            mode = mode_text.get(raw_mode, "")
            detail = state_text.get(state, "狀態未知")
            text = (
                f"● {mode} · {detail}"
                if mode
                else f"● {detail}"
            )

            if state == "connected":
                battery = data.get("battery_percent")
                if raw_mode == "wired":
                    text += " · 供電"
                    if data.get("wired_full_report") is False:
                        text += " · 基本"
                elif battery is not None:
                    battery = int(battery)
                    level_text = {
                        1: "低",
                        2: "中低",
                        3: "中高",
                        4: "高",
                    }[battery_level(battery)]
                    text += f" · 電量{level_text}"
                    voltage = data.get("battery_voltage")
                    if voltage is not None:
                        text += f" ({float(voltage):.2f}V)"
                    if data.get("charging"):
                        text += "（充電中）"
                source_rate = (
                    data.get("wired_polling_rate")
                    if raw_mode == "wired"
                    else data.get("input_report_rate")
                )
                if source_rate is not None and float(source_rate) > 0:
                    text += f" · {float(source_rate):.0f}Hz"
                if not (
                    raw_mode == "wired"
                    and data.get("wired_full_report") is False
                ):
                    if data.get("sensor_mode") == "nine_axis":
                        text += " · 九軸"
                    elif data.get("sensor_mode") == "six_axis":
                        text += " · 六軸"
                color = "#138A36"
            elif state in (
                "starting", "searching", "disconnected", "idle_disconnected"
            ):
                color = "#D97A00"
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            pass  # an unreadable status must not stop the next poll

        self.controller_status_label.config(
            text=self.tr(text), fg=color
        )
        if schedule_next:
            try:
                self.root.after(500, self.update_controller_status)
            except tk.TclError:
                pass

    def pin_controller(self):
        try:
            enqueue_controller_command("pin")

        except Exception as exc:
            messagebox.showerror(
                "Pin 失敗",
                f"無法呼叫手把：\n{exc}"
            )

    @staticmethod
    def _connected_controller_status():
        """Return the connector status while a controller is connected, else None."""
        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            age = time.time() - float(status.get("updated_at", 0.0))
            if age > 3.0 or status.get("state") != "connected":
                return None
        # AttributeError: a valid JSON list or value is not a status object.
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        return status

    @staticmethod
    def _connector_stopped_at():
        """Return when the connector reported it stopped, or None.

        After an error the connector writes ``stopped`` and keeps its window
        open until the user presses a key, so its process is still running.
        """
        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            if status.get("state") != "stopped":
                return None
            return float(status.get("updated_at", 0.0))
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def _connector_running_or_starting(self):
        main_process = getattr(self, "main_process", None)
        return (
            getattr(self, "_main_start_job", None) is not None
            or (main_process is not None and main_process.poll() is None)
        )

    def _connect_then_calibrate_gyro(self):
        """Start the connection, then reopen sensor calibration once connected."""
        if getattr(self, "_gyro_calibration_wait_job", None) is not None:
            return
        # A connector that stopped on an error is restarted like a closed one.
        running = (
            self._connector_running_or_starting()
            and self._connector_stopped_at() is None
        )
        if running:
            message = (
                "感測器校正需要先連線手把。\n\n"
                "連接程式已在執行。請依連接程式視窗的提示喚醒或配對手把，"
                "手把連線後會自動繼續感測器校正。"
            )
        else:
            message = (
                "感測器校正需要先連線手把。\n\n"
                "按下「確定」後會自動啟動連線並開啟連接程式視窗。"
                "請依視窗中的提示喚醒或配對手把，手把連線後會自動繼續感測器校正。"
            )
        if not messagebox.askokcancel("手把尚未連線", message):
            return
        if not running:
            old_process = getattr(self, "main_process", None)
            self.restart_main()
            # A connector stopped on an error stays open, so only a new
            # process or a scheduled start means that the restart went ahead.
            restarted = (
                getattr(self, "_main_start_job", None) is not None
                or self.main_process is not old_process
            )
            if not restarted or not self._connector_running_or_starting():
                return  # restart_main explained why it could not start
        # restart_main() has already let an old connector write its final
        # "stopped"; only a stop reported after this point ends the wait.
        waiting_since = time.time()

        deadline = time.monotonic() + GYRO_CALIBRATION_CONNECT_TIMEOUT_SECONDS
        try:
            self.gyro_calibration_button.state(["disabled"])
            self.gyro_calibration_button.configure(text=self.tr("等待手把連線..."))
        except (AttributeError, tk.TclError):
            pass

        def stop_waiting():
            self._gyro_calibration_wait_job = None
            try:
                self.gyro_calibration_button.state(["!disabled"])
                self.gyro_calibration_button.configure(text=self.tr("校正"))
            except (AttributeError, tk.TclError):
                pass

        def poll():
            self._gyro_calibration_wait_job = None
            if getattr(self, "_close_in_progress", False):
                stop_waiting()
                return
            if self._connected_controller_status() is not None:
                stop_waiting()
                # The connector window is in front; bring the settings back
                # so the first calibration step opens over them. Settings
                # hidden in the notification area are restored the normal
                # way so the tray icon and its state stay in step.
                if not self.restore_from_system_tray():
                    activate_tk_window(self.root)
                self.calibrate_gyro()
                return
            if not self._connector_running_or_starting():
                stop_waiting()
                messagebox.showwarning(
                    "無法校正感測器",
                    "連接程式已結束，手把未連線。請重新開始感測器校正。",
                )
                return
            stopped_at = self._connector_stopped_at()
            if stopped_at is not None and stopped_at >= waiting_since:
                stop_waiting()
                messagebox.showwarning(
                    "無法校正感測器",
                    "連接程式已停止，手把未連線。請查看連接程式視窗中的訊息，"
                    "排除問題後再重新開始感測器校正。",
                )
                return
            if time.monotonic() >= deadline:
                stop_waiting()
                messagebox.showwarning(
                    "無法校正感測器",
                    "等待手把連線逾時。手把連線後請再選擇「感測器校正」。",
                )
                return
            self._gyro_calibration_wait_job = self.root.after(
                GYRO_CALIBRATION_CONNECT_POLL_MS, poll
            )

        self._gyro_calibration_wait_job = self.root.after(
            GYRO_CALIBRATION_CONNECT_POLL_MS, poll
        )

    def calibrate_gyro(self):
        """Run gyro, six-position accelerometer, then 3D magnetic calibration."""
        status = self._connected_controller_status()
        if status is None:
            self._connect_then_calibrate_gyro()
            return

        controller_id = status.get("controller_id")
        connection_id = status.get("connection_id")

        def finish(success, message):
            try:
                self.gyro_calibration_button.state(["!disabled"])
                self.gyro_calibration_button.configure(
                    text=self.tr("校正")
                )
                if success:
                    messagebox.showinfo("感測器校正完成", message)
                else:
                    messagebox.showerror("感測器校正失敗", message)
            except tk.TclError:
                pass

        def check_connection(data):
            if not isinstance(data, dict):
                # A valid JSON list or value cannot describe the connection.
                finish(False, "無法確認手把連線。請確認手把後重新開始感測器校正。")
                return False
            if (
                data.get("state") == "connected"
                and data.get("connection_id") == connection_id
                and data.get("controller_id") == controller_id
            ):
                return True
            finish(False, "校正期間手把連線已變更。請確認手把後重新開始感測器校正。")
            return False

        def check_connection_after_prompt():
            try:
                data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    return check_connection(data)
                if time.time() - float(data.get("updated_at", 0.0)) <= 3.0:
                    return check_connection(data)
            except (OSError, ValueError, TypeError):
                pass
            finish(False, "無法確認手把連線。請確認手把後重新開始感測器校正。")
            return False

        confirmed = messagebox.askokcancel(
            "感測器校正（1/3）",
            "請將手把平放在穩固且不會晃動的平面上。\n\n"
            "按下「確定」後請勿碰觸手把、按鍵或桌面，"
            "直到顯示校正完成。穩定採樣約需 5 秒；"
            "若偵測到移動，計時會重新開始。",
        )
        if not confirmed or not check_connection_after_prompt():
            return

        try:
            enqueue_controller_command("calibrate_gyro", connection_id=connection_id)
        except OSError as exc:
            messagebox.showerror(
                "無法校正感測器",
                f"無法送出校正指令：\n{exc}",
            )
            return

        started_at = time.time()
        gyro_deadline = time.monotonic() + 15.0
        gyro_seen_running = False
        self.gyro_calibration_button.state(["disabled"])
        self.gyro_calibration_button.configure(text=self.tr("靜止校正中..."))

        def start_magnetometer_stage(accel_completed=True):
            completed_text = (
                "陀螺儀與加速度計校正已完成並儲存。"
                if accel_completed
                else "陀螺儀校正已完成；加速度計沿用原有資料。"
            )
            confirmed_mag = messagebox.askokcancel(
                "感測器校正（3/3）",
                completed_text + "\n\n"
                "請先遠離喇叭、磁鐵、大型金屬與通電設備。按下「確定」後，"
                "拿起手把並持續做立體 8 字翻轉：左右、前後及上下三個方向都要轉到。\n請至少讓 CMD 的磁力 3D 覆蓋達到 18/26。\n\n"
                "約需 12～30 秒。若取消，已完成的其他校正仍會保留，"
                "原有磁力計資料不會被修改。",
            )
            if not check_connection_after_prompt():
                return
            if not confirmed_mag:
                finish(
                    True,
                    "陀螺儀與加速度計校正已儲存；磁力計校正已略過，原資料保持不變。"
                    if accel_completed
                    else "陀螺儀校正已完成並儲存。加速度計沿用原有資料，磁力計也沿用原有資料。",
                )
                return
            try:
                enqueue_controller_command("calibrate_magnetometer", connection_id=connection_id)
            except OSError as exc:
                finish(False, f"無法送出磁力計校正指令：\n{exc}")
                return
            self.gyro_calibration_button.configure(
                text=f"{self.tr('立體翻轉')} 0%"
            )
            mag_started_at = time.time()
            mag_deadline = time.monotonic() + 35.0
            mag_seen_running = False

            def poll_magnetometer():
                nonlocal mag_seen_running
                if time.monotonic() >= mag_deadline:
                    finish(
                        False,
                        "磁力計校正逾時。原有磁力計資料未被修改，請遠離磁性物體後重試。",
                    )
                    return
                try:
                    data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
                    if not check_connection(data):
                        return
                    state = data.get("mag_calibration_state", "idle")
                    updated_at = float(data.get("updated_at", 0.0))
                    if state == "running" and updated_at >= mag_started_at:
                        mag_seen_running = True
                        progress = max(
                            0, min(100, int(data.get("mag_calibration_progress", 0)))
                        )
                        self.gyro_calibration_button.configure(
                            text=f"{self.tr('立體翻轉')} {progress}%"
                        )
                    elif state == "success" and mag_seen_running:
                        gyro_quality = data.get("gyro_calibration_quality") or {}
                        accel_quality = data.get("accel_calibration_quality") or {}
                        mag_quality = data.get("mag_calibration_quality") or {}
                        quality_lines = []
                        gyro_stddev = gyro_quality.get("stddev")
                        if isinstance(gyro_stddev, (list, tuple)) and gyro_stddev:
                            quality_lines.append(
                                "陀螺儀噪音："
                                f"{max(float(value) for value in gyro_stddev) / 14.285714:.3f} °/s"
                            )
                        if accel_completed and "rms_residual" in accel_quality:
                            quality_lines.append(
                                "加速度重力 RMS："
                                f"{float(accel_quality['rms_residual']) * 100.0:.2f}%"
                            )
                        if "rms_residual" in mag_quality:
                            quality_lines.append(
                                "磁力橢球殘差："
                                f"{float(mag_quality['rms_residual']) * 100.0:.2f}%"
                            )
                        if "coverage" in mag_quality:
                            quality_lines.append(
                                "磁力三維覆蓋："
                                f"{float(mag_quality['coverage']) * 100.0:.1f}%"
                            )
                        if "octant_count" in mag_quality:
                            quality_lines.append(
                                "磁力方向："
                                f"{int(mag_quality['octant_count'])} / 8"
                            )
                        if "reference_magnitude_lsb" in mag_quality:
                            quality_lines.append(
                                "磁場參考強度："
                                f"{float(mag_quality['reference_magnitude_lsb']):.1f} LSB"
                            )
                        quality_summary = (
                            "\n\n品質結果：\n" + "\n".join(quality_lines)
                            if quality_lines else ""
                        )
                        completion_text = (
                            "陀螺儀、多姿態加速度計與磁力計完整橢球校正已依目前這支手把分開儲存，"
                            if accel_completed
                            else "陀螺儀與磁力計完整橢球校正已儲存；加速度計沿用原有資料，"
                        )
                        finish(
                            True,
                            completion_text
                            + "並已立即重設姿態融合；不需要重新連線。"
                            + quality_summary,
                        )
                        return
                    elif (
                        state == "failed"
                        and updated_at >= mag_started_at
                        and (mag_seen_running or data.get("mag_calibration_message") in ("disconnected", "busy"))
                    ):
                        reason = data.get("mag_calibration_message", "")
                        messages = {
                            "disconnected": "校正期間手把已斷線；原有磁力計資料未被修改。",
                            "busy": "連接程式忙碌中，校正未開始；原有磁力計資料未被修改，請稍後再試。",
                            "save_failed": "校正完成，但無法安全寫入 config.ini。",
                            "apply_failed": "校正已儲存。請重新連線以套用新校正。",
                            "insufficient_3d_coverage": (
                                "磁力方向覆蓋不足（至少 18/26）。請讓手把各面都朝向不同方向，"
                                "完整做立體 8 字翻轉後重試；原有資料未被修改。"
                            ),
                            "non_ellipsoidal_samples": (
                                "樣本無法形成有效的三維磁場橢球。請完整翻轉所有方向後重試。"
                            ),
                            "excessive_soft_iron_distortion": (
                                "偵測到磁場形狀嚴重失真。請遠離喇叭、磁鐵、金屬桌架或"
                                "通電設備後重試；原有資料未被修改。"
                            ),
                            "excessive_magnetic_outliers": "磁場變化不穩定或離群值過多，請更換位置後重試。",
                            "poor_ellipsoid_fit": "磁力計橢球擬合殘差過大，請更換位置並完整翻轉後重試。",
                        }
                        finish(False, messages.get(reason, "磁力計校正未完成。"))
                        return
                except (OSError, ValueError, TypeError, json.JSONDecodeError):
                    pass
                self.root.after(250, poll_magnetometer)

            self.root.after(250, poll_magnetometer)

        def start_accelerometer_stage():
            confirmed_accel = messagebox.askokcancel(
                "感測器校正（2/3）",
                "接下來校正加速度計，約需 18～40 秒。\n\n"
                "請非常緩慢地讓手把朝向所有方向，並每隔一小段角度停住約半秒。"
                "不要快速甩動；程式只會收集低角速度、接近 1g 且方向不重複的樣本。\n\n"
                "務必包含正面、背面、左右側、USB 端及握把端，並加入一些斜向姿勢；至少讓 CMD 的加速 3D 覆蓋達到 14/26。"
                "若取消，會保留原有資料並直接進入磁力計校正。",
            )
            if not check_connection_after_prompt():
                return
            if not confirmed_accel:
                start_magnetometer_stage(False)
                return
            try:
                enqueue_controller_command("calibrate_accelerometer", connection_id=connection_id)
            except OSError as exc:
                finish(False, f"無法送出加速度計校正指令：\n{exc}")
                return
            accel_started_at = time.time()
            accel_deadline = time.monotonic() + 45.0
            accel_seen_running = False
            self.gyro_calibration_button.configure(
                text=f"{self.tr('加速度')} 0%"
            )

            def poll_accelerometer():
                nonlocal accel_seen_running
                if time.monotonic() >= accel_deadline:
                    finish(False, "加速度計多姿態採樣逾時，請更慢地涵蓋所有方向後重試。")
                    return
                try:
                    data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
                    if not check_connection(data):
                        return
                    state = data.get("accel_calibration_state", "idle")
                    message = data.get("accel_calibration_message", "")
                    updated_at = float(data.get("updated_at", 0.0))
                    if state == "running" and updated_at >= accel_started_at:
                        accel_seen_running = True
                        progress = max(0, min(100, int(
                            data.get("accel_calibration_progress", 0)
                        )))
                        self.gyro_calibration_button.configure(
                            text=f"{self.tr('加速度')} {progress}%"
                        )
                    elif state == "success" and accel_seen_running:
                        if message != "saved":
                            self.root.after(100, poll_accelerometer)
                            return
                        start_magnetometer_stage()
                        return
                    elif (
                        state == "failed"
                        and updated_at >= accel_started_at
                        and (accel_seen_running or message in ("disconnected", "busy"))
                    ):
                        messages = {
                            "disconnected": "校正期間手把已斷線。",
                            "busy": "連接程式忙碌中，加速度計校正未開始，請稍後再試。",
                            "save_failed": "加速度計校正完成，但無法安全寫入 config.ini。",
                            "apply_failed": "校正已儲存。請重新連線以套用新校正。",
                            "insufficient_accelerometer_coverage": "加速度計方向覆蓋不足（至少 14/26），請包含六個主要方向及更多斜向姿勢。",
                            "excessive_accelerometer_distortion": "加速度資料失真過大，請避免快速移動並重新校正。",
                            "poor_accelerometer_fit": "重力橢球殘差過大，請放慢動作並在更多方向短暫停住。",
                            "excessive_magnetic_outliers": "有效重力樣本不足或離群值過多，請放慢動作後重試。",
                        }
                        finish(False, messages.get(message, "加速度計校正未完成。"))
                        return
                except (OSError, ValueError, TypeError, json.JSONDecodeError):
                    pass
                self.root.after(250, poll_accelerometer)

            self.root.after(250, poll_accelerometer)

        def poll_gyro():
            nonlocal gyro_seen_running
            if time.monotonic() >= gyro_deadline:
                finish(
                    False,
                    "校正逾時。請確認手把保持連線並放在穩固平面後重試。",
                )
                return
            try:
                data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
                if not check_connection(data):
                    return
                state = data.get("gyro_calibration_state", "idle")
                updated_at = float(data.get("updated_at", 0.0))
                if state == "running" and updated_at >= started_at:
                    gyro_seen_running = True
                elif state == "success" and gyro_seen_running:
                    start_accelerometer_stage()
                    return
                elif (
                    state == "failed"
                    and updated_at >= started_at
                    and (gyro_seen_running or data.get("gyro_calibration_message") in ("disconnected", "busy"))
                ):
                    reason = data.get("gyro_calibration_message", "")
                    messages = {
                        "disconnected": "校正期間手把已斷線，請重新連線後再試。",
                        "busy": "連接程式忙碌中，陀螺儀校正未開始，請稍後再試。",
                        "save_failed": "校正完成，但無法安全寫入 config.ini。",
                        "apply_failed": "校正已儲存。請重新連線以套用新校正。",
                        "unstable": "三軸數值變動過大。請勿碰觸手把或桌面後重試。",
                        "timeout_or_movement": "持續偵測到移動，無法取得五秒穩定資料。",
                    }
                    finish(False, messages.get(reason, "靜止陀螺儀校正未完成。"))
                    return
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pass
            self.root.after(250, poll_gyro)

        self.root.after(250, poll_gyro)

    def reset_tilt_neutral(self):
        """Reset the live Tilt neutral pose without changing gyro calibration."""
        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            age = time.time() - float(status.get("updated_at", 0.0))
            if age > 3.0 or status.get("state") != "connected":
                raise RuntimeError("controller_not_connected")
            requested_at = time.time()
            enqueue_controller_command("reset_tilt_neutral")
        except (OSError, ValueError, TypeError, json.JSONDecodeError, RuntimeError):
            messagebox.showerror(
                "無法重設中立",
                "請先啟動連接程式並確認手把已連線。",
            )
            return

        deadline = time.monotonic() + 3.0
        self.gyro_tilt_recenter_button.state(["disabled"])

        def finish(success, message):
            try:
                if self.gyro_motion_mode_var.get() == "TILT":
                    self.gyro_tilt_recenter_button.state(["!disabled"])
                if success:
                    messagebox.showinfo("中立角度已重設", message)
                else:
                    messagebox.showerror("無法重設中立", message)
            except tk.TclError:
                pass

        def poll_result():
            if time.monotonic() >= deadline:
                finish(False, "連接程式沒有回覆重設指令，請確認程式仍在執行。")
                return
            try:
                data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
                completed_at = float(data.get("tilt_recenter_updated_at", 0.0))
                if completed_at >= requested_at:
                    if data.get("tilt_recenter_state") == "success":
                        finish(
                            True,
                            "已重設；若傾斜映射尚未啟用，將在下次啟用時取得中立角度。",
                        )
                    else:
                        finish(
                            False,
                            "連接程式目前未使用傾斜模式。請先儲存設定並重新啟動連接程式。",
                        )
                    return
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pass
            self.root.after(100, poll_result)

        self.root.after(100, poll_result)

    def add_entry(
        self,
        parent,
        row,
        label,
        variable,
        help_text,
        *,
        minimum=None,
        maximum=None,
        step=None,
        number_format=".2f",
        allowed_values=None,
    ):
        label_widget = ttk.Label(
            parent,
            text=label
        )
        label_widget.grid(
            row=row,
            column=0,
            sticky="e",
            pady=2
        )

        entry = ttk.Entry(
            parent,
            textvariable=variable,
            width=12
        )
        entry.grid(
            row=row,
            column=1,
            padx=12,
            pady=2
        )

        help_label = self.create_help(
            parent,
            help_text
        )
        help_label.grid(
            row=row,
            column=2,
            padx=(8, 0),
            pady=2,
            sticky="w"
        )

        if minimum is not None and maximum is not None:
            self.bind_numeric_scrubber(
                label_widget,
                variable,
                minimum,
                maximum,
                step=step,
                number_format=number_format,
                allowed_values=allowed_values,
            )

        return {
            "label": label_widget,
            "entry": entry,
            "help": help_label,
            "row": row,
        }

    @staticmethod
    def _format_gyro_button_summary(buttons):
        if not buttons:
            return "NONE"
        if len(buttons) <= 2:
            return ", ".join(buttons)
        return f"{buttons[0]}, {buttons[1]} +{len(buttons) - 2}"

    def _refresh_gyro_button_summaries(self):
        self.gyro_activation_buttons_summary_var.set(
            self._format_gyro_button_summary(
                self.gyro_activation_buttons
            )
        )
        self.gyro_stabilization_buttons_summary_var.set(
            self._format_gyro_button_summary(
                self.gyro_stabilization_buttons
            )
        )

    def open_gyro_compensation_window(self):
        self._sync_saved_gyro_compensation()
        if self.gyro_target_var.get().strip().upper() == "MOUSE":
            return
        overlay = getattr(self, "_gyro_compensation_window", None)
        if overlay is None or not overlay.window.winfo_exists():
            def apply_ratios(values):
                for axis, value in values.items():
                    self.gyro_compensation_vars[axis].set(value)

            # The speed cap only changes Center stick output.
            center_mode = self.gyro_motion_mode_var.get().strip().upper() == "CENTER"
            overlay = self._gyro_compensation_window = GyroCompensationSettings(
                self.root, self.tr,
                {axis: variable.get() for axis, variable in self.gyro_compensation_vars.items()},
                apply=apply_ratios, sync_saved=self._sync_saved_gyro_compensation,
                saved=self._saved_gyro_compensation,
                keep_limit=self.gyro_compensation_keep_limit_var.get() if center_mode else None,
                apply_keep_limit=self.gyro_compensation_keep_limit_var.set,
            )
        overlay.window.lift()
        overlay.window.focus_set()

    def _saved_gyro_compensation(self):
        """Return the last saved X/Y multipliers for the dialog's restore menu.

        Read ``self.config`` rather than the saved-value registry: the tester
        can save new multipliers (see ``_sync_saved_gyro_compensation``),
        which updates the config but does not rebuild the registry.
        """
        try:
            saved = profile_compensation(self.config)
        except (ValueError, configparser.Error):
            return {}  # An unreadable value leaves Restore Saved disabled.
        return {axis: f"{value:.2f}" for axis, value in saved.items()}

    def _sync_saved_gyro_compensation(self, *, latest=None):
        """Accept tester changes without overwriting unsaved edits in this window."""
        try:
            if latest is None:
                latest = load_config(CONFIG_PATH, persist=False)
            if latest.get("gui", "active_profile", fallback="") != self.config.get(
                "gui", "active_profile", fallback="",
            ):
                return
            previous = profile_compensation(self.config)
            saved = profile_compensation(latest)
        except (OSError, ValueError, configparser.Error):
            return
        for axis, key in COMPENSATION_FIELDS.items():
            if saved[axis] == previous[axis]:
                continue
            variable = self.gyro_compensation_vars[axis]
            try:
                unchanged = float(variable.get()) == previous[axis]
            except ValueError:
                unchanged = False
            text = f"{saved[axis]:.2f}"
            if unchanged:
                variable.set(text)
                overlay = getattr(self, "_gyro_compensation_window", None)
                if overlay is not None and overlay.window.winfo_exists():
                    draft = overlay.compensation[axis]
                    try:
                        if float(draft.get()) == previous[axis]:
                            draft.set(text)
                    except ValueError:
                        pass  # Keep incomplete input for the dialog's validation.
            if not self.config.has_section("gyro_mapping"):
                self.config.add_section("gyro_mapping")
            self.config.set("gyro_mapping", key, text)

    def open_gyro_settings(self):
        restored = self.restore_from_system_tray()
        activate_tk_window(self.root)
        self.gyro_settings_tab.master.select(self.gyro_settings_tab)
        if restored:
            self.root.after(75, self.open_gyro_compensation_window)
        else:
            self.open_gyro_compensation_window()

    def close_gyro_compensation_window(self):
        overlay = getattr(self, "_gyro_compensation_window", None)
        if overlay is not None and overlay.window.winfo_exists():
            overlay.close()

    def open_gyro_curve_window(self):
        """Edit the Center-stick gyro response curve in a separate window."""
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.transient(self.root)
        window.title(self.tr("陀螺儀感度曲線"))
        window.resizable(False, False)

        content = ttk.Frame(window, padding=12)
        content.pack(fill="both", expand=True)
        canvas = tk.Canvas(
            content,
            width=320,
            height=240,
            background="#FFFFFF",
            highlightthickness=1,
            highlightbackground="#A0A0A0",
        )
        canvas.grid(row=0, column=0, columnspan=4)

        mode_var = tk.StringVar(value=self.gyro_response_curve_var.get())
        try:
            initial_strength = float(self.gyro_curve_strength_var.get())
        except (ValueError, tk.TclError):
            initial_strength = 5.0
        saved_strength = initial_strength
        saved_binding = self.parameter_saved_registry.get(
            str(self.gyro_curve_strength_var)
        )
        if saved_binding is not None:
            try:
                saved_strength = float(saved_binding[1])
            except (TypeError, ValueError, tk.TclError):
                pass
        strength_var = tk.DoubleVar(
            value=max(0.0, min(10.0, initial_strength))
        )
        strength_text = tk.StringVar()

        def curve_value(value):
            if mode_var.get() == "LINEAR":
                return value
            blend = strength_var.get() / 10.0
            smooth = value * value * (3.0 - 2.0 * value)
            delta = smooth - value
            if mode_var.get() == "EARLY":
                delta = -delta
            return value + delta * blend

        def draw_curve(*_args):
            canvas.delete("all")
            left, top, right, bottom = 38, 18, 304, 190
            for step in range(5):
                ratio = step / 4.0
                x = left + (right - left) * ratio
                y = bottom - (bottom - top) * ratio
                canvas.create_line(x, top, x, bottom, fill="#E4E4E4")
                canvas.create_line(left, y, right, y, fill="#E4E4E4")
                canvas.create_text(
                    x, bottom + 13, text=f"{int(ratio * 100)}%",
                    fill="#666666", font=("Segoe UI", 8)
                )
            canvas.create_line(
                left, bottom, right, top,
                fill="#A8A8A8", dash=(4, 3), width=1
            )
            points = []
            for index in range(101):
                value = index / 100.0
                mapped = curve_value(value)
                points.extend((
                    left + (right - left) * value,
                    bottom - (bottom - top) * mapped,
                ))
            canvas.create_line(
                *points, fill="#1976D2", width=3, smooth=True
            )
            canvas.create_text(
                (left + right) / 2, 226,
                text=self.tr("基礎輸出"), fill="#444444"
            )
            canvas.create_text(
                12, (top + bottom) / 2,
                text=self.tr("曲線輸出"), fill="#444444", angle=90
            )
            strength_text.set(f"{strength_var.get():.0f}")

        mode_row = ttk.Frame(content)
        mode_row.grid(
            row=1, column=0, columnspan=4, sticky="ew", pady=(10, 4)
        )
        ttk.Label(mode_row, text=self.tr("模式")).place(
            relx=0.0, rely=0.5, anchor="w"
        )
        mode_controls = ttk.Frame(mode_row)
        mode_controls.pack(anchor="center")
        ttk.Radiobutton(
            mode_controls,
            text=self.tr("線性"),
            value="LINEAR",
            variable=mode_var,
            command=draw_curve,
        ).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(
            mode_controls,
            text=self.tr("後段加速"),
            value="LATE",
            variable=mode_var,
            command=draw_curve,
        ).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(
            mode_controls,
            text=self.tr("前段加速"),
            value="EARLY",
            variable=mode_var,
            command=draw_curve,
        ).pack(side="left")
        self.create_help(
            mode_row,
            "線性：維持原始輸出。\n\n"
            "後段加速：壓低慢速區、提高快速區，適合精細修正後快速轉向。\n\n"
            "前段加速：提高慢速區、壓縮後段，適合覺得中心反應不足時使用。\n\n"
            "僅作用於回中模式的搖桿輸出。"
        ).place(relx=1.0, rely=0.5, anchor="e")

        strength_row = ttk.Frame(content)
        strength_row.grid(
            row=2, column=0, columnspan=4, sticky="ew", pady=4
        )
        ttk.Label(strength_row, text=self.tr("強度")).place(
            relx=0.0, rely=0.5, anchor="w"
        )
        strength_controls = ttk.Frame(strength_row)
        strength_controls.pack(anchor="center")
        strength_scale = ttk.Scale(
            strength_controls,
            from_=0.0,
            to=10.0,
            variable=strength_var,
            orient="horizontal",
            length=210,
            command=draw_curve,
        )
        strength_scale.pack(side="left", padx=(0, 8))
        strength_value_label = ttk.Label(
            strength_controls, textvariable=strength_text, width=3, anchor="w"
        )
        strength_value_label.pack(side="left")
        strength_help = self.create_help(
            strength_row,
            "控制前段／後段曲線偏離線性的程度。\n\n"
            "0：等同線性。\n5：中等效果。\n10：最大效果。\n\n"
            "不會改變 0% 與 100% 終點；線性模式下此設定不生效。"
        )
        strength_help.place(relx=1.0, rely=0.5, anchor="e")
        self.bind_slider_value_editor(
            strength_value_label,
            strength_var,
            "強度",
            0,
            10,
            strength_help.parameter_help_text,
            step=1,
            number_format=".0f",
            setter=lambda numeric: (strength_var.set(numeric), draw_curve()),
        )
        action_row = ttk.Frame(content)
        action_row.grid(
            row=3, column=0, columnspan=4, sticky="ew", pady=(10, 0)
        )

        def reset_curve():
            defaults = read_profile("System Default", PROFILE_DIR)
            mode_var.set(defaults.get("gyro_mapping", "response_curve"))
            strength_var.set(
                defaults.getfloat("gyro_mapping", "curve_strength")
            )
            draw_curve()

        def reset_strength(value):
            strength_var.set(value)
            draw_curve()

        def show_strength_reset_menu(event):
            defaults = read_profile("System Default", PROFILE_DIR)
            system_default = defaults.getfloat(
                "gyro_mapping", "curve_strength"
            )
            return show_restore_menu(
                event, self.tr, reset_strength, saved_strength, system_default,
            )

        strength_scale.bind("<Button-3>", show_strength_reset_menu)
        strength_value_label.bind(
            "<Button-3>", show_strength_reset_menu, add="+"
        )

        def accept_curve():
            self.gyro_response_curve_var.set(mode_var.get())
            self.gyro_curve_strength_var.set(
                f"{max(0.0, min(10.0, strength_var.get())):.0f}"
            )
            window.destroy()

        ttk.Button(
            action_row,
            text=self.tr("還原曲線"),
            command=reset_curve,
        ).pack(side="left")
        ttk.Button(
            action_row, text=self.tr("取消"), command=window.destroy
        ).pack(side="right")
        ttk.Button(
            action_row, text=self.tr("確定"), command=accept_curve
        ).pack(side="right", padx=(0, 6))

        draw_curve()
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        window.update_idletasks()
        self._center_child_window(window)
        self._bring_child_to_front(window)
    def open_gyro_button_selector(self, selector_type):
        """Open a compact checklist for gyro activation or freeze buttons."""
        is_activation = selector_type == "activation"
        selected = set(
            self.gyro_activation_buttons
            if is_activation else self.gyro_stabilization_buttons
        )
        options = (
            self.gyro_activation_button_options
            if is_activation else self.gyro_stabilization_button_options
        )

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.transient(self.root)
        window.title(self.tr(
            "選擇啟動按鍵" if is_activation else "選擇額外按鍵"
        ))
        window.resizable(False, False)

        content = ttk.Frame(window, padding=12)
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=self.tr("Switch 按鍵配置"),
            foreground="#666666",
        ).grid(
            row=0, column=0, columnspan=4,
            sticky="w", padx=7, pady=(0, 6)
        )
        button_vars = {}
        for index, button_name in enumerate(options):
            variable = tk.BooleanVar(value=button_name in selected)
            button_vars[button_name] = variable
            ttk.Checkbutton(
                content, text=button_name, variable=variable
            ).grid(
                row=1 + index // 4,
                column=index % 4,
                sticky="w",
                padx=7,
                pady=3,
            )

        next_row = 1 + (len(options) + 3) // 4
        match_var = tk.StringVar(
            value=self.gyro_activation_match_var.get()
        )
        if is_activation:
            match_frame = ttk.LabelFrame(
                content, text=self.tr("觸發條件"), padding=(8, 5)
            )
            match_frame.grid(
                row=next_row, column=0, columnspan=4,
                sticky="ew", pady=(8, 4)
            )
            ttk.Radiobutton(
                match_frame,
                text=self.tr("任一按鍵"),
                value="ANY",
                variable=match_var,
            ).pack(side="left", padx=(2, 10))
            ttk.Radiobutton(
                match_frame,
                text=self.tr("全部同時按下"),
                value="ALL",
                variable=match_var,
            ).pack(side="left", padx=2)
            next_row += 1

        action_row = ttk.Frame(content)
        action_row.grid(
            row=next_row, column=0, columnspan=4,
            sticky="ew", pady=(8, 0)
        )

        def clear_selection():
            for variable in button_vars.values():
                variable.set(False)

        def accept_selection():
            chosen = [
                name for name in options if button_vars[name].get()
            ]
            if is_activation and not chosen:
                messagebox.showwarning(
                    self.tr("選擇啟動按鍵"),
                    self.tr("至少選擇一個啟動按鍵。"),
                    parent=window,
                )
                return
            if is_activation:
                self.gyro_activation_buttons = chosen
                self.gyro_activation_match_var.set(match_var.get())
            else:
                self.gyro_stabilization_buttons = chosen
            self._refresh_gyro_button_summaries()
            window.destroy()

        ttk.Button(
            action_row, text=self.tr("清除"), command=clear_selection
        ).pack(side="left")
        ttk.Button(
            action_row, text=self.tr("取消"), command=window.destroy
        ).pack(side="right")
        ttk.Button(
            action_row, text=self.tr("確定"), command=accept_selection
        ).pack(side="right", padx=(0, 6))

        window.protocol("WM_DELETE_WINDOW", window.destroy)
        window.update_idletasks()
        self._center_child_window(window)
        self._bring_child_to_front(window)
    def initialize_profiles(self):
        """Create the first full profile and restore the active profile name."""
        with config_file_lock():
            ensure_bundled_profiles(self.config, PROFILE_DIR)
        self.profile_names = list_profiles(PROFILE_DIR)
        if not self.profile_names:
            raise FileNotFoundError(
                "src/profiles/System Default.ini not found"
            )

        configured = self.config.get(
            "gui", "active_profile", fallback=""
        ).strip()
        fallback_profile = (
            "General" if "General" in self.profile_names else self.profile_names[0]
        )
        active = next(
            (
                name for name in self.profile_names
                if name.casefold() == configured.casefold()
            ),
            fallback_profile,
        )
        # The selected profile is authoritative on every GUI startup.  Merge
        # it into the latest disk config while holding the shared writer lock,
        # so a calibration result cannot be overwritten by stale GUI state.
        # An unusable file (edited by hand, or not a profile at all) must not
        # keep S2P from opening: use another profile and say so once it is open.
        # One that another program keeps locked is not broken: config.ini holds
        # the values last applied from it, so stay on it with those.
        self._unusable_startup_profile = None
        candidates = [active]
        for name in (fallback_profile, "System Default", *self.profile_names):
            if name in self.profile_names and name not in candidates:
                candidates.append(name)
        with config_file_lock():
            latest = load_config(CONFIG_PATH)
            failure = None
            for name in candidates:
                try:
                    profile, fingerprint = read_profile(name, PROFILE_DIR, return_fingerprint=True)
                    apply_profile(latest, profile)
                    normalize_config_in_place(latest)
                    break
                except (OSError, ValueError, configparser.Error) as error:
                    LOGGER.warning("Could not load profile %s: %s", name, error)
                    failure = failure or error
                    if isinstance(error, OSError) and name.casefold() == configured.casefold():
                        profile = build_profile(latest)
                        # What the file holds if S2P saved it last.
                        fingerprint = hashlib.sha256(profile_bytes(latest)).hexdigest()
                        break
            else:
                raise failure
            if failure is not None:
                self._unusable_startup_profile = (active, failure)
                active = name
            if not latest.has_section("gui"):
                latest.add_section("gui")
            set_config_text(latest, "gui", "active_profile", active)
            atomic_write_config(latest, CONFIG_PATH)
        self.config = latest
        self.active_profile = active
        self._active_profile_content_baseline = fingerprint
        self._active_profile_settings_baseline = profile
        self.profile_name_var = tk.StringVar(value=active)

    def _report_unusable_startup_profile(self):
        name, error = self._unusable_startup_profile
        if name == self.active_profile:
            message = self.tr(
                "暫時無法讀取方案「{name}」的檔案，已沿用上次套用的設定。"
            )
        else:
            message = self.tr(
                "無法載入方案「{name}」，已改用「{fallback}」。\n\n"
                "原本的檔案已保留，修正後可再次選擇。"
            )
        messagebox.showwarning(
            self.tr("方案無法使用"),
            message.format(name=name, fallback=self.active_profile)
            + "\n\n" + self._settings_error_text(error),
            parent=self.root,
        )

    @staticmethod
    def collect_tk_variables(value, path=(), result=None):
        """Collect nested Tk variables by their stable attribute/container path."""
        if result is None:
            result = {}
        if isinstance(value, tk.Variable):
            result[path] = value
        elif isinstance(value, dict):
            for key, item in value.items():
                ConfigGUI.collect_tk_variables(
                    item, path + (("key", str(key)),), result
                )
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                ConfigGUI.collect_tk_variables(
                    item, path + (("index", index),), result
                )
        return result

    def build_parameter_default_registry(self):
        """Pair live variables with their saved and System Default values."""
        defaults = load_config(DEFAULT_CONFIG_PATH)
        default_shadow = object.__new__(ConfigGUI)
        default_shadow.config = defaults
        ConfigGUI.create_variables(default_shadow)
        saved_shadow = object.__new__(ConfigGUI)
        saved_shadow.config = self.config
        ConfigGUI.create_variables(saved_shadow)

        current_variables = {}
        for name, value in self.__dict__.items():
            if name in {
                "parameter_default_registry",
                "parameter_saved_registry",
            }:
                continue
            self.collect_tk_variables(value, (("attribute", name),), current_variables)
        default_variables = {}
        for name, value in default_shadow.__dict__.items():
            self.collect_tk_variables(value, (("attribute", name),), default_variables)
        saved_variables = {}
        for name, value in saved_shadow.__dict__.items():
            self.collect_tk_variables(value, (("attribute", name),), saved_variables)

        self.parameter_default_registry = {}
        self.parameter_saved_registry = {}
        for path, variable in current_variables.items():
            default_variable = default_variables.get(path)
            if default_variable is not None:
                self.parameter_default_registry[str(variable)] = (
                    variable,
                    default_variable.get(),
                )
            saved_variable = saved_variables.get(path)
            if saved_variable is not None:
                self.parameter_saved_registry[str(variable)] = (
                    variable,
                    saved_variable.get(),
                )

    def bind_parameter_reset_context_menus(self):
        """Bind one-parameter reset directly to every main-window control.

        A widget-level binding is intentional here.  On Windows, several ttk
        themes consume the secondary-click event in the class binding before a
        toplevel or ``bind_all`` callback can see it.  The mapping-layer editor
        already uses direct bindings and therefore did not have that problem.
        """
        self._parameter_reset_bound_widgets = set()
        self._parameter_wheel_bound_widgets = set()
        self._combobox_overflow_bound_widgets = set()
        self._combobox_overflow_tooltips = {}
        self._bind_parameter_reset_widget_tree(self.root)

        # Some controls (for example the enlarged stick-curve editor) are
        # created after the main window.  Map events are not consumed by ttk's
        # mouse bindings, so they are a reliable point at which to attach the
        # same direct right-click handler to newly created controls.
        self.root.bind_all(
            "<Map>",
            self._on_parameter_reset_widget_mapped,
            add="+",
        )

    def _on_parameter_reset_widget_mapped(self, event):
        """Attach the reset menu when a supported control is created later."""
        self._bind_parameter_reset_widget(event.widget)

    def _bind_parameter_reset_widget_tree(self, widget):
        """Attach the direct reset binding to supported descendants."""
        self._bind_parameter_reset_widget(widget)
        try:
            children = widget.winfo_children()
        except (AttributeError, tk.TclError):
            return
        for child in children:
            self._bind_parameter_reset_widget_tree(child)

    def _bind_parameter_reset_widget(self, widget):
        """Bind right-click to one main GUI input when it owns a setting."""
        try:
            widget_class = widget.winfo_class()
        except (AttributeError, tk.TclError):
            return
        if widget_class in {
            "TCombobox", "TScale", "TSpinbox",
            "Scale", "Spinbox",
        }:
            if widget_class == "TCombobox":
                self._bind_combobox_overflow_tooltip(widget)
            widget_name = str(widget)
            if widget_name not in self._parameter_wheel_bound_widgets:
                widget.bind(
                    "<MouseWheel>",
                    self._on_parameter_control_mousewheel,
                    add="+",
                )
                self._parameter_wheel_bound_widgets.add(widget_name)
        if widget_class not in {
            "TEntry", "TCombobox", "TScale", "TSpinbox",
            "TCheckbutton", "TRadiobutton", "TLabel",
            "Entry", "Scale", "Spinbox", "Checkbutton", "Radiobutton",
            "Label",
        }:
            return
        if widget is getattr(self, "profile_combo", None):
            return
        widget_name = str(widget)
        # Checked first: <Map> fires every time a tab is shown, and looking up
        # the binding again for an already bound control is wasted work.
        if widget_name in self._parameter_reset_bound_widgets:
            return
        if self.parameter_binding_for_widget(widget) is None:
            return

        # Widget bindings run before ttk class bindings.  Returning ``break``
        # from show_parameter_reset_context_menu also prevents a right-click on
        # Scale/TScale from moving the slider before the menu appears.
        widget.bind(
            "<Button-3>",
            self.show_parameter_reset_context_menu,
            add="+",
        )
        self._parameter_reset_bound_widgets.add(widget_name)

    @staticmethod
    def combobox_text_is_truncated(widget):
        """Return whether the current Combobox value exceeds its text area."""
        try:
            value = str(widget.get())
            if not value:
                return False
            widget.update_idletasks()
            width = int(widget.winfo_width())
            if width <= 1:
                width = int(widget.winfo_reqwidth())
            height = max(1, int(widget.winfo_height()))
            middle_y = height // 2

            # ttk themes expose the actual editable/display region as the
            # ``textarea`` element. Measuring it avoids guessing the width of
            # the arrow, borders and DPI-scaled theme padding.
            text_pixels = []
            for x in range(max(0, width)):
                element = str(widget.identify(x, middle_y)).casefold()
                if "textarea" in element:
                    text_pixels.append(x)
            if text_pixels:
                available_width = text_pixels[-1] - text_pixels[0] + 1
            else:
                # Safe fallback for third-party themes that do not expose
                # element names through ``identify``.
                available_width = max(0, width - 28)

            font = tkfont.Font(root=widget, font=widget.cget("font"))
            return font.measure(value) > available_width
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return False

    def _bind_combobox_overflow_tooltip(self, widget):
        """Show original mapping tokens or a clipped selector's full text."""
        widget_name = str(widget)
        if widget_name in self._combobox_overflow_bound_widgets:
            return
        bind_popdown_tooltip(widget)
        self._bind_combobox_popdown_mousewheel_guard(widget)
        tooltip = ToolTip(
            widget,
            getattr(widget, "full_text", widget.get),
            wraplength=420,
            show_condition=lambda current=widget: (
                (
                    isinstance(current, MappingCombobox)
                    and current.full_text() != current.get()
                )
                or self.combobox_text_is_truncated(current)
            ),
        )
        self._combobox_overflow_bound_widgets.add(widget_name)
        self._combobox_overflow_tooltips[widget_name] = tooltip

        def forget_destroyed_widget(event):
            if event.widget is not widget:
                return
            tooltip.hide()
            self._combobox_overflow_tooltips.pop(widget_name, None)
            for registry_name in (
                "_combobox_overflow_bound_widgets",
                "_parameter_wheel_bound_widgets",
                "_parameter_reset_bound_widgets",
            ):
                registry = getattr(self, registry_name, None)
                if registry is not None:
                    registry.discard(widget_name)

        widget.bind("<Destroy>", forget_destroyed_widget, add="+")

    def parameter_binding_for_widget(self, widget):
        if widget is self.profile_combo:
            return None
        # Bind settings even while their controls are disabled.  Several
        # sections start disabled (for example audio controls in GAME mode or
        # gyro controls while gyro is off) and are enabled later without being
        # remapped.  Skipping them here meant those sliders never received the
        # requested right-click reset menu after becoming active.
        variable_names = []
        parameter_variable = getattr(widget, "_s2p_parameter_variable", None)
        if parameter_variable is not None:
            variable_names.append(str(parameter_variable))
        for option in ("textvariable", "variable"):
            try:
                variable_name = str(widget.cget(option))
            except tk.TclError:
                continue
            if variable_name:
                variable_names.append(variable_name)
        for variable_name in dict.fromkeys(variable_names):
            system_binding = self.audio_haptics_parameter_default_binding(
                variable_name
            )
            if system_binding is None:
                system_binding = self.gyro_parameter_default_binding(
                    variable_name
                )
            if system_binding is None:
                system_binding = self.parameter_default_registry.get(
                    variable_name
                )
            saved_binding = self.parameter_saved_registry.get(variable_name)
            if system_binding is not None and saved_binding is not None:
                variable, system_default = system_binding
                return variable, saved_binding[1], system_default
        return None

    @staticmethod
    def parameter_widget_is_disabled(widget):
        """Return whether a Tk/ttk parameter control rejects user edits."""
        return widget_is_disabled(widget)

    def show_parameter_reset_context_menu(self, event):
        if self.parameter_widget_is_disabled(event.widget):
            return "break"
        binding = self.parameter_binding_for_widget(event.widget)
        if binding is None:
            return None
        variable, saved_value, system_default = binding
        return self.popup_parameter_reset_menu(event, variable.set, saved_value, system_default)

    def popup_parameter_reset_menu(self, event, setter, saved_value, system_default):
        return show_restore_menu(event, self.tr, setter, saved_value, system_default)

    def _capture_profile_folder_snapshot(self):
        """Return a lightweight snapshot used to detect external file changes."""
        snapshot = {}
        try:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            paths = tuple(PROFILE_DIR.glob("*.ini"))
        except OSError:
            return snapshot
        for path in paths:
            try:
                validate_profile_name(path.stem)
                stat = path.stat()
            except (OSError, ValueError):
                continue
            snapshot[path.name] = (
                int(getattr(stat, "st_ino", 0) or 0),
                int(stat.st_size),
                int(stat.st_mtime_ns),
            )
        return snapshot

    @staticmethod
    def profile_file_fingerprint(profile_name):
        """Return a content fingerprint that detects same-timestamp edits."""
        path = profile_path(profile_name, PROFILE_DIR)
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            return None

    @staticmethod
    def _snapshot_filename_for_profile(snapshot, profile_name):
        target = str(profile_name).casefold()
        for filename in snapshot:
            if Path(filename).stem.casefold() == target:
                return filename
        return None

    def refresh_profile_list(self, selected=None):
        current = selected
        if current is None and hasattr(self, "profile_name_var"):
            current = self.profile_name_var.get().strip()
        self.profile_names = list_profiles(PROFILE_DIR)
        if hasattr(self, "profile_combo"):
            self.profile_combo.configure(values=self.profile_names)
        if current:
            matched = next(
                (
                    name for name in self.profile_names
                    if name.casefold() == current.casefold()
                ),
                current,
            )
            self.profile_name_var.set(matched)
        self._profile_folder_snapshot = self._capture_profile_folder_snapshot()

    def sync_profile_directory(self):
        """Refresh the profile selector after Explorer changes the folder."""
        old_snapshot = getattr(self, "_profile_folder_snapshot", {})
        new_snapshot = self._capture_profile_folder_snapshot()
        if new_snapshot == old_snapshot:
            return

        old_active_filename = self._snapshot_filename_for_profile(
            old_snapshot, self.active_profile
        )
        new_active_filename = self._snapshot_filename_for_profile(
            new_snapshot, self.active_profile
        )
        if (
            old_active_filename
            and new_active_filename
            and old_snapshot.get(old_active_filename)
            != new_snapshot.get(new_active_filename)
            and self.profile_file_fingerprint(self.active_profile)
            != getattr(self, "_active_profile_content_baseline", None)
        ):
            self._external_active_profile_changed = True

        # Explorer renames normally preserve the Windows file identity. When
        # the active profile itself is renamed, follow its new filename so the
        # currently loaded settings remain associated with the renamed file.
        old_filename = self._snapshot_filename_for_profile(
            old_snapshot, self.active_profile
        )
        if old_filename and old_filename not in new_snapshot:
            old_identity = old_snapshot[old_filename][0]
            if old_identity:
                renamed_candidates = [
                    filename for filename, metadata in new_snapshot.items()
                    if metadata[0] == old_identity
                ]
                if len(renamed_candidates) == 1:
                    renamed_name = Path(renamed_candidates[0]).stem
                    try:
                        renamed_name = validate_profile_name(renamed_name)
                        self.active_profile = renamed_name
                        if not self.config.has_section("gui"):
                            self.config.add_section("gui")
                        set_config_text(
                            self.config, "gui", "active_profile", renamed_name
                        )
                        with config_file_lock():
                            latest = load_config(CONFIG_PATH)
                            set_config_text(latest, "gui", "active_profile", renamed_name)
                            atomic_write_config(latest, CONFIG_PATH)
                    except (OSError, ValueError, configparser.Error):
                        pass

        # If the active file was deleted, keep the current in-memory settings
        # and name visible. The refreshed list still removes the missing file;
        # the user may select another profile or save to recreate this one.
        self.refresh_profile_list(self.active_profile)

    def poll_profile_directory(self):
        """Periodically detect profile additions, deletions and renames."""
        try:
            self.sync_profile_directory()
        except (OSError, tk.TclError):
            pass
        try:
            if self.root.winfo_exists():
                self._profile_folder_watch_job = self.root.after(
                    400, self.poll_profile_directory
                )
        except tk.TclError:
            self._profile_folder_watch_job = None

    def open_profile_folder(self):
        """Open the folder where standalone profile INI files are stored."""
        try:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            folder = str(PROFILE_DIR.resolve())
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror(
                self.tr("無法開啟方案資料夾"),
                self.tr("無法開啟存放方案的資料夾：") + f"\n{exc}",
            )

    def import_settings_folder(self):
        """Migrate reviewed user settings from another S2P installation."""
        if self.has_unsaved_changes():
            choice = messagebox.askyesnocancel(
                self.tr("尚未儲存設定"),
                self.tr(
                    "目前畫面有尚未儲存的變更。匯入會以選取安裝的設定"
                    "重新載入畫面。\n\n是：先儲存目前變更\n否：放棄目前變更並匯入\n"
                    "取消：返回設定畫面"
                ),
                parent=self.root,
            )
            if choice is None:
                return
            if choice and not self.save_current_profile(show_message=False):
                return

        selected = filedialog.askdirectory(
            parent=self.root,
            title=self.tr("選擇 S2P-XInput-Lite 程式根目錄"),
        )
        if not selected:
            return
        try:
            plan = scan_settings_import(selected)
            profile_count = len(plan.profiles)
            layer_count = len(plan.layers)
            preview = self.tr(
                "來源：\n{source}\n\n找到：\n應用程式設定\n"
                "手把校正：{calibrations}\n方案：{profiles}\n映射層：{layers}\n\n"
                "略過：\n{system_default}"
            ).format(
                source=plan.source_root.name,
                calibrations=plan.calibration_count,
                profiles=profile_count,
                layers=layer_count,
                system_default=(
                    self.tr("System Default（系統預設）")
                    if plan.ignored_system_default else self.tr("無")
                ),
            )
            profile_policy = layer_policy = "skip"
            if plan.profile_conflicts or plan.layer_conflicts:
                conflicts = []
                if plan.profile_conflicts:
                    conflicts.append(
                        self.tr("同名方案：") + ", ".join(plan.profile_conflicts)
                    )
                if plan.layer_conflicts:
                    conflicts.append(
                        self.tr("同名或同 ID 映射層：") + ", ".join(plan.layer_conflicts)
                    )
                choice = messagebox.askyesnocancel(
                    self.tr("匯入設定衝突"),
                    preview + "\n\n" + "\n".join(conflicts) + "\n\n" + self.tr(
                        "是：覆蓋所有衝突\n否：略過所有衝突\n取消：不匯入"
                    ),
                    parent=self.root,
                )
                if choice is None:
                    return
                if choice:
                    profile_policy = layer_policy = "overwrite"
            if not messagebox.askokcancel(
                self.tr("匯入設定"),
                preview + "\n\n" + self.tr("確認後會以交易方式匯入，失敗時會還原目前設定。"),
                parent=self.root,
            ):
                return

            result = apply_settings_import(
                plan,
                profile_conflict=profile_policy,
                layer_conflict=layer_policy,
            )
            self.config = load_config(CONFIG_PATH)
            self.active_profile = result.active_profile
            self.refresh_profile_list(self.active_profile)
            self.profile_name_var.set(self.active_profile)
            self.reload_profile_variables()
            self.refresh_saved_settings_baseline()
            # The imported layers are on screen and reloaded below.
            self._external_layers_pending_apply = False
            self._active_profile_content_baseline = self.profile_file_fingerprint(
                self.active_profile
            )
            self._active_profile_settings_baseline = build_profile(self.config)
            self._external_active_profile_changed = False
            self.idle_disconnect_minutes = load_idle_disconnect_minutes(self.config)
            if self._configured_language() != self.language:
                self._set_language(self._configured_language())
                self._show_current_language()
            self.request_adaptive_window_update()
            reload_request = self.request_live_settings_reload()
            completed = self.tr(
                "來源：{source}\n\n已匯入：\n應用程式設定\n手把校正：{calibrations}\n"
                "方案：{profiles}\n映射層：{layers}\n\n略過：\nSystem Default：{system_default}"
            ).format(
                source=result.source_root.name,
                calibrations=result.calibration_count,
                profiles=len(result.profiles_imported),
                layers=len(result.layers_imported),
                system_default=(self.tr("是") if result.ignored_system_default else self.tr("否")),
            )
            if result.profiles_skipped or result.layers_skipped:
                completed += "\n" + self.tr("衝突略過：") + ", ".join(
                    (*result.profiles_skipped, *result.layers_skipped)
                )
            completed += "\n\n" + self.tr(
                "已重新整理 GUI、方案與映射層。"
                if reload_request else
                "已重新整理 GUI、方案與映射層；設定將於下次連線時生效。"
            )
            messagebox.showinfo(self.tr("設定匯入完成"), completed, parent=self.root)
        except (OSError, ValueError, configparser.Error, SettingsImportError) as exc:
            messagebox.showerror(
                self.tr("設定匯入失敗"),
                self.tr("無法匯入選取安裝的設定：") + "\n" + self._settings_error_text(exc),
                parent=self.root,
            )

    def _capture_layer_folder_snapshot(self):
        """Return metadata for mapping-layer JSON files managed in Explorer."""
        LAYER_DIR.mkdir(parents=True, exist_ok=True)
        snapshot = {}
        for path in LAYER_DIR.glob("*.json"):
            try:
                stat = path.stat()
            except OSError:
                continue
            identity = getattr(stat, "st_ino", 0) or 0
            snapshot[path.name] = (
                identity,
                stat.st_mtime_ns,
                stat.st_size,
            )
        return snapshot

    def _mapping_layer_file_defaults(self):
        """Use the currently visible main mappings to complete imported files."""
        snapshot = self._snapshot_main_mapping_layer()
        return (
            snapshot["buttons"],
            {
                "left": snapshot["stick_left"],
                "right": snapshot["stick_right"],
            },
        )

    def _unique_mapping_layer_name(self, requested, exclude_index=None):
        """Validate a layer name and reject case-insensitive duplicates."""
        name = validate_layer_name(requested)
        for index, layer in enumerate(self.mapping_layers):
            if index == exclude_index:
                continue
            if str(layer.get("name", "")).casefold() == name.casefold():
                raise ValueError(self.tr("同名映射層已存在，請使用其他名稱。"))
        return name

    def persist_mapping_layer_files(self):
        """Keep layer edits in memory until the user chooses Save/Apply."""
        # has_unsaved_changes() compares this working list with the last disk
        # and profile state. Do not update config.ini, JSON files, baselines,
        # or the running connector from an individual control callback.
        return None

    def sync_mapping_layer_directory(self):
        """Reload layers after files are added, removed, edited, or renamed."""
        old_snapshot = getattr(self, "_layer_folder_snapshot", {})
        new_snapshot = self._capture_layer_folder_snapshot()
        if new_snapshot == old_snapshot:
            return

        baseline = getattr(self, "_layer_disk_baseline", [])
        if self.mapping_layers != baseline:
            reload_files = messagebox.askyesno(
                self.tr("映射層資料夾已變更"),
                self.tr(
                    "映射層資料夾已在外部變更，但目前有尚未儲存的映射層調整。\n\n"
                    "是否重新載入資料夾內容並放棄目前調整？"
                ),
                parent=self.root,
            )
            if not reload_files:
                self._layer_folder_snapshot = new_snapshot
                return

        base_buttons, base_sticks = self._mapping_layer_file_defaults()
        try:
            (
                loaded_layers,
                managed_paths,
                scan_complete,
            ) = load_layers(
                self.config,
                base_buttons,
                base_sticks,
                SWITCH_BUTTONS,
                LAYER_DIR,
                return_metadata=True,
            )
            previous_paths = getattr(self, "_layer_managed_paths", set())
            if not scan_complete and set(previous_paths) - managed_paths:
                raise ValueError("映射層資料夾包含無法驗證的 S2P JSON 檔案。")
        except (ValueError, TypeError, configparser.Error) as exc:
            self._mapping_layer_load_error = str(exc)
            self._layer_folder_snapshot = new_snapshot
            messagebox.showerror(
                self.tr("映射層載入失敗"),
                self.tr(
                    "映射層檔案包含無法使用的設定。介面會保留目前內容，"
                    "修正檔案後將自動重新載入。"
                )
                + "\n\n"
                + self.tr(str(exc)),
                parent=self.root,
            )
            return

        self.mapping_layers = loaded_layers
        self._layer_managed_paths = managed_paths
        self._mapping_layer_load_error = None
        self._layer_disk_baseline = json.loads(json.dumps(self.mapping_layers))
        self._layer_folder_snapshot = new_snapshot
        self._external_layers_pending_apply = True
        self.refresh_mapping_layer_rows()

    def poll_mapping_layer_directory(self):
        """Periodically synchronize mapping-layer files managed in Explorer."""
        try:
            self.sync_mapping_layer_directory()
        except (OSError, ValueError, tk.TclError) as exc:
            LOGGER.warning("Could not synchronize mapping-layer files: %s", exc)
        try:
            if self.root.winfo_exists():
                self._layer_folder_watch_job = self.root.after(
                    400, self.poll_mapping_layer_directory
                )
        except tk.TclError:
            self._layer_folder_watch_job = None

    def open_mapping_layer_folder(self):
        """Open the folder containing standalone mapping-layer JSON files."""
        try:
            LAYER_DIR.mkdir(parents=True, exist_ok=True)
            folder = str(LAYER_DIR.resolve())
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror(
                self.tr("無法開啟映射層資料夾"),
                self.tr("無法開啟存放映射層的資料夾：") + f"\n{exc}",
                parent=self.root,
            )

    def import_mapping_layer_files(self):
        """Import one or more standalone JSON layers or a legacy config INI."""
        paths = filedialog.askopenfilenames(
            parent=self.root,
            title=self.tr("選擇映射層檔案"),
            filetypes=(
                (self.tr("映射層檔案"), "*.json *.ini"),
                (self.tr("所有檔案"), "*.*"),
            ),
        )
        if not paths:
            return

        try:
            base_buttons, base_sticks = self._mapping_layer_file_defaults()
            imported = []
            used_names = {
                str(layer.get("name", "")).casefold()
                for layer in self.mapping_layers
            }
            used_ids = {
                str(layer.get("id", ""))
                for layer in self.mapping_layers
            }
            for path in paths:
                for layer in import_layers_file(
                    path, base_buttons, base_sticks, SWITCH_BUTTONS
                ):
                    base_name = validate_layer_name(layer.get("name", Path(path).stem))
                    name = base_name
                    suffix = 2
                    while name.casefold() in used_names:
                        name = f"{base_name} ({suffix})"
                        suffix += 1
                    layer["name"] = name
                    used_names.add(name.casefold())
                    if not layer.get("id") or layer["id"] in used_ids:
                        layer["id"] = uuid.uuid4().hex
                    used_ids.add(layer["id"])
                    imported.append(layer)

            if not imported:
                raise ValueError(
                    self.tr("選擇的檔案不包含可匯入的映射層設定。")
                )
            self.mapping_layers.extend(imported)
            self.persist_mapping_layer_files()
            self.refresh_mapping_layer_rows()
            messagebox.showinfo(
                self.tr("映射層匯入成功"),
                self.tr("已匯入映射層：")
                + "\n"
                + "\n".join(layer["name"] for layer in imported),
                parent=self.root,
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            messagebox.showerror(
                self.tr("映射層匯入失敗"),
                self.tr("無法匯入映射層檔案：") + f"\n{self.tr(str(exc))}",
                parent=self.root,
            )

    @staticmethod
    def _contains_tk_variable(value):
        if isinstance(value, tk.Variable):
            return True
        if isinstance(value, dict):
            return any(
                ConfigGUI._contains_tk_variable(item)
                for item in value.values()
            )
        if isinstance(value, (list, tuple)):
            return any(ConfigGUI._contains_tk_variable(item) for item in value)
        return False

    @staticmethod
    def _merge_tk_variables(old_value, new_value):
        """Keep widget-bound Tcl variables while copying newly loaded values."""
        if isinstance(old_value, tk.Variable) and isinstance(new_value, tk.Variable):
            old_value.set(new_value.get())
            return old_value
        if isinstance(old_value, dict) and isinstance(new_value, dict):
            return {
                key: ConfigGUI._merge_tk_variables(old_value[key], value)
                if key in old_value else value
                for key, value in new_value.items()
            }
        if isinstance(old_value, list) and isinstance(new_value, list):
            return [
                ConfigGUI._merge_tk_variables(old_value[index], value)
                if index < len(old_value) else value
                for index, value in enumerate(new_value)
            ]
        if isinstance(old_value, tuple) and isinstance(new_value, tuple):
            return tuple(
                ConfigGUI._merge_tk_variables(old_value[index], value)
                if index < len(old_value) else value
                for index, value in enumerate(new_value)
            )
        return new_value

    def reload_profile_variables(self):
        """Reload every GUI setting without rebuilding the window or callbacks."""
        self.close_gyro_compensation_window()
        old_bindings = {
            name: value
            for name, value in self.__dict__.items()
            if self._contains_tk_variable(value)
        }

        # Variable traces are for direct user interaction.  Restore all values
        # first, then update dependent visibility/state once using the final
        # profile values.  This preserves the complete [audio_haptics] section.
        self._loading_profile_values = True
        try:
            self.create_variables()
            for name, old_value in old_bindings.items():
                if hasattr(self, name):
                    setattr(
                        self,
                        name,
                        self._merge_tk_variables(old_value, getattr(self, name)),
                    )
            self.profile_name_var.set(self.active_profile)
        finally:
            self._loading_profile_values = False

        self._refresh_stick_direction_mode_ui()
        audio_state_updater = getattr(
            self, "_update_audio_response_state", None
        )
        if audio_state_updater is not None:
            audio_state_updater()
        self._redraw_stick_curve_editors("LEFT")
        self._redraw_stick_curve_editors("RIGHT")
        self.refresh_mapping_layer_rows()
        self._layer_disk_baseline = json.loads(json.dumps(self.mapping_layers))
        self._layer_folder_snapshot = self._capture_layer_folder_snapshot()
        self._external_layers_pending_apply = False
        self.build_parameter_default_registry()

    def _refresh_stick_direction_mode_ui(self):
        """Refresh each selector and settings pane from its canonical mode."""
        for updater in getattr(
            self, "stick_direction_mode_updaters", {}
        ).values():
            updater()

    def _confirm_profile_transition(self):
        if not self.has_unsaved_changes():
            return True
        choice = self.prompt_unsaved_changes(
            "系統預設有尚未儲存的調整，切換方案前要怎麼處理？"
            if is_protected_profile(self.active_profile)
            else "目前方案有尚未儲存的變更，切換方案前要怎麼處理？"
        )
        if choice == "cancel":
            return False
        if choice == "save":
            return self._save_after_unsaved_prompt()
        # Revert: loading the next profile replaces every setting and reads the
        # layers from disk again. Dropping the edits here already would leave
        # the layer list on screen out of step if that profile cannot be read.
        return True

    def on_profile_selected(self, event=None):
        """Apply the exact selection after the native Combobox closes."""
        selected = self.profile_name_var.get().strip()
        if not selected or selected == self.active_profile:
            return

        # Capture the selected name now.  Reading StringVar later can race with
        # the directory watcher or another Combobox event and occasionally
        # apply a different profile than the one the user clicked.
        pending_job = getattr(self, "_profile_apply_job", None)
        if pending_job is not None:
            try:
                self.root.after_cancel(pending_job)
            except tk.TclError:
                pass
        self._profile_apply_job = self.root.after_idle(
            lambda name=selected: self.apply_selected_profile(name)
        )

    def _restart_connection_after_profile_switch(self, was_running):
        """Restart only an already-running connector so the new profile applies."""
        if not was_running:
            return
        main_path = Path(__file__).with_name("main.py")
        if main_path.exists():
            self._schedule_main_start(main_path, 500)

    def request_live_settings_reload(self):
        """Ask a running connector to apply config.ini without reconnecting."""
        if (
            self.main_process is None
            or self.main_process.poll() is not None
        ):
            return False
        try:
            request_id = enqueue_controller_command("reload_settings")
        except OSError as exc:
            LOGGER.warning("Could not queue live settings reload: %s", exc)
            return False
        self._pending_settings_reload_request = request_id
        return request_id

    def apply_selected_profile(self, selected=None):
        self._profile_apply_job = None
        if self._profile_switch_in_progress:
            return

        selected = (selected or self.profile_name_var.get()).strip()
        if selected == self.active_profile:
            self.profile_name_var.set(self.active_profile)
            return

        self._profile_switch_in_progress = True
        was_running = (
            self.main_process is not None
            and self.main_process.poll() is None
        )
        try:
            selected = validate_profile_name(selected)
            if not self._confirm_profile_transition():
                self.profile_name_var.set(self.active_profile)
                return

            # Read the profile and current config under the same lock used by
            # the tester to update them together.
            with config_file_lock():
                profile, loaded_fingerprint = read_profile(selected, PROFILE_DIR, return_fingerprint=True)
                validate_profile_mapping_targets(profile, SWITCH_BUTTONS)
                updated_config = load_config(CONFIG_PATH, persist=False)
                apply_profile(updated_config, profile)
                if not updated_config.has_section("gui"):
                    updated_config.add_section("gui")
                set_config_text(updated_config, "gui", "active_profile", selected)
                normalize_config_in_place(updated_config)
                atomic_write_config(updated_config, CONFIG_PATH)
            self.config = updated_config
            self.active_profile = selected
            self.reload_profile_variables()
            self._active_profile_content_baseline = loaded_fingerprint
            self._active_profile_settings_baseline = profile
            self._external_active_profile_changed = (
                self.profile_file_fingerprint(selected) != loaded_fingerprint
            )
            self.request_adaptive_window_update()
            if was_running:
                self.request_live_settings_reload()
            messagebox.showinfo(
                self.tr("方案切換成功"),
                self.tr("已切換至方案：") + selected,
            )
        except (OSError, configparser.Error, ValueError) as exc:
            self.profile_name_var.set(self.active_profile)
            messagebox.showerror(
                self.tr("方案切換失敗"),
                self.tr("無法載入所選方案：") + "\n" + self._settings_error_text(exc),
            )
        finally:
            # Variable traces may change the required height.  One coalesced
            # layout pass is sufficient; restoring stale geometry can make the
            # fixed footer cover the scrollable controls.
            self.request_adaptive_window_update()
            self._profile_switch_in_progress = False

    def save_current_profile(self, show_message=True):
        if is_protected_profile(self.active_profile):
            messagebox.showwarning(
                self.tr("系統預設不可修改"),
                self.tr("系統預設是唯讀方案；請使用「另存新方案」。"),
            )
            return False
        expected_profile_fingerprint = self.profile_file_fingerprint(self.active_profile)
        if expected_profile_fingerprint != getattr(self, "_active_profile_content_baseline", None):
            self._external_active_profile_changed = not self._merge_saved_profile_compensation(
                expected_profile_fingerprint,
            )
        conflict_result = self.resolve_external_active_profile_conflict()
        if conflict_result != "overwrite":
            return conflict_result == "reloaded"
        changes = SettingsFileChanges()

        try:
            with config_file_lock():
                if (
                    self.profile_file_fingerprint(self.active_profile)
                    != expected_profile_fingerprint
                ):
                    raise ValueError(
                        self.tr("方案檔案在儲存前再次變更，請重新操作。")
                    )
                previous_config = self.config
                try:
                    if not self.save_config(show_confirmation=False, changes=changes):
                        self._restore_failed_settings_save(changes, previous_config)
                        return False
                    if (
                        self.profile_file_fingerprint(self.active_profile)
                        != expected_profile_fingerprint
                    ):
                        raise ValueError(
                            self.tr("方案檔案在儲存期間再次變更，已取消儲存。")
                        )
                    changes.check_unchanged(CONFIG_PATH)
                    kept_version = self._keep_profile_version_before_save(
                        self.active_profile
                    )
                    try:
                        _path, saved_fingerprint = save_profile(
                            self.config, self.active_profile, PROFILE_DIR, return_fingerprint=True,
                        )
                    except BaseException:
                        discard_version(kept_version)
                        raise
                except (OSError, configparser.Error, ValueError):
                    self._restore_failed_settings_save(changes, previous_config)
                    raise
            self._active_profile_content_baseline = saved_fingerprint
            self._active_profile_settings_baseline = build_profile(self.config)
            self._external_active_profile_changed = (
                self.profile_file_fingerprint(self.active_profile) != saved_fingerprint
            )
            reload_request = self.request_live_settings_reload()
            refreshed = self._refresh_profile_list_after_save(self.active_profile)
            if show_message and refreshed:
                messagebox.showinfo(
                    self.tr("方案已儲存"),
                    self.tr(
                        "完整設定已儲存，正在套用至連線："
                        if reload_request else
                        "完整設定已儲存，將於下次連線時生效："
                    )
                    + self.active_profile,
                )
            return True
        except (OSError, configparser.Error, ValueError) as exc:
            messagebox.showerror(
                self.tr("方案儲存失敗"),
                self.tr("無法儲存目前方案：") + f"\n{exc}",
            )
            return False

    @staticmethod
    def profile_history_dir():
        """Folder beside the profiles folder that keeps earlier saves."""
        return history_dir_for(PROFILE_DIR)

    def _keep_profile_version_before_save(self, name, profile=None):
        """Keep the file a save is about to replace; never block the save."""
        try:
            new_data = profile_bytes(self.config if profile is None else profile)
            return archive_before_save(
                name, new_data, PROFILE_DIR, self.profile_history_dir()
            )
        except (OSError, ValueError, configparser.Error) as exc:
            LOGGER.warning("Could not keep the previous profile version: %s", exc)
            return None

    @staticmethod
    def format_profile_version_time(saved_at):
        return saved_at.strftime("%Y-%m-%d %H:%M:%S")

    def restore_menu_entries(self):
        """Rows of the footer Restore menu: ``(label, command)`` or ``None``.

        A row whose command is ``None`` is shown disabled, as a heading or a
        note.  ``None`` stands for a separator.
        """
        entries = [(self.tr("還原預設值"), self.reset_to_defaults), None]
        name = self.active_profile
        if is_protected_profile(name):
            entries.append((self.tr("系統預設是唯讀方案，沒有儲存紀錄。"), None))
            return entries
        versions = list_versions(name, self.profile_history_dir())
        if not versions:
            entries.append((
                self.tr("「{profile}」還沒有之前儲存的版本。").format(profile=name),
                None,
            ))
            return entries
        entries.append((
            self.tr("「{profile}」之前儲存的版本：").format(profile=name),
            None,
        ))
        try:
            current_saved_at = datetime.fromtimestamp(
                profile_path(name, PROFILE_DIR).stat().st_mtime
            )
        except (OSError, ValueError):
            current_saved_at = None
        for version in versions:
            label = self.tr("還原到 {time} 儲存的版本").format(
                time=self.format_profile_version_time(version.saved_at)
            )
            if current_saved_at is not None and is_newer(
                version.saved_at, current_saved_at
            ):
                label += self.tr("（較新）")
            entries.append(
                (label, lambda version=version: self.restore_profile_version(version))
            )
        return entries

    def fill_restore_menu(self, menu):
        menu.delete(0, "end")
        for entry in self.restore_menu_entries():
            if entry is None:
                menu.add_separator()
                continue
            label, command = entry
            if command is None:
                menu.add_command(label=label, state="disabled")
            else:
                menu.add_command(label=label, command=command)

    def restore_profile_version(self, version):
        """Make an earlier saved version the active profile again."""
        name = self.active_profile
        if is_protected_profile(name):
            messagebox.showwarning(
                self.tr("系統預設不可修改"),
                self.tr("系統預設是唯讀方案，沒有儲存紀錄。"),
            )
            return False
        time_text = self.format_profile_version_time(version.saved_at)
        message = self.tr(
            "要把方案「{profile}」還原到 {time} 儲存的版本並套用嗎？\n\n"
            "目前的版本會留在還原選單中，之後仍可還原回來。"
        ).format(profile=name, time=time_text)
        if self.has_unsaved_changes():
            message += "\n\n" + self.tr("畫面上尚未儲存的變更會被捨棄。")
        if not messagebox.askyesno(
            self.tr("還原之前儲存的版本"), message, parent=self.root
        ):
            return False

        history_dir = self.profile_history_dir()
        try:
            with config_file_lock():
                undo = write_restored_version(
                    name, version, PROFILE_DIR, history_dir
                )
                try:
                    profile, fingerprint = read_profile(
                        name, PROFILE_DIR, return_fingerprint=True
                    )
                    validate_profile_mapping_targets(profile, SWITCH_BUTTONS)
                    latest = load_config(CONFIG_PATH, persist=False)
                    apply_profile(latest, profile)
                    if not latest.has_section("gui"):
                        latest.add_section("gui")
                    set_config_text(latest, "gui", "active_profile", name)
                    normalize_config_in_place(latest)
                    atomic_write_config(latest, CONFIG_PATH)
                except BaseException:
                    undo_restored_version(name, PROFILE_DIR, undo)
                    raise
                finish_restored_version(name, history_dir, undo)
        except (OSError, configparser.Error, ValueError) as exc:
            messagebox.showerror(
                self.tr("無法還原方案"),
                self.tr("無法還原到之前儲存的版本：")
                + "\n" + self._settings_error_text(exc),
            )
            return False

        # Like Revert, drop unsaved layer edits; layers are not part of a
        # profile, so the saved layer files stay as they are.
        pending_external_layers = getattr(
            self, "_external_layers_pending_apply", False
        )
        self.mapping_layers = json.loads(
            json.dumps(getattr(self, "_layer_disk_baseline", []))
        )
        self.config = latest
        self.reload_profile_variables()
        self._external_layers_pending_apply = pending_external_layers
        self._active_profile_content_baseline = fingerprint
        self._active_profile_settings_baseline = profile
        self._external_active_profile_changed = (
            self.profile_file_fingerprint(name) != fingerprint
        )
        self.refresh_profile_list(name)
        self.request_adaptive_window_update()
        reload_request = self.request_live_settings_reload()
        messagebox.showinfo(
            self.tr("方案已還原"),
            self.tr(
                "已還原到 {time} 儲存的版本，正在套用至連線："
                if reload_request else
                "已還原到 {time} 儲存的版本，將於下次連線時生效："
            ).format(time=time_text) + name,
        )
        return True

    def _merge_saved_profile_compensation(self, expected_fingerprint):
        """Accept a matching disk update if only untouched compensation axes changed."""
        baseline = getattr(self, "_active_profile_settings_baseline", None)
        if baseline is None or expected_fingerprint is None:
            return False
        try:
            with config_file_lock():
                profile, fingerprint = read_profile(self.active_profile, PROFILE_DIR, return_fingerprint=True)
                if fingerprint != expected_fingerprint:
                    return False
                latest = load_config(CONFIG_PATH, persist=False)
                if any(
                    config.get("gui", "active_profile", fallback="") != self.active_profile
                    for config in (self.config, latest)
                ):
                    return False
                saved = profile_compensation(profile)
                original = profile_compensation(baseline)
                if saved == original or saved != profile_compensation(latest):
                    return False
                without_edit = deepcopy(profile)
                for key in COMPENSATION_FIELDS.values():
                    without_edit.set("gyro_mapping", key, baseline.get("gyro_mapping", key))
                if without_edit != baseline:
                    return False
                displayed = profile_compensation(self.config)
                for axis in COMPENSATION_FIELDS:
                    if saved[axis] != original[axis]:
                        local = float(self.gyro_compensation_vars[axis].get())
                        if local not in (displayed[axis], saved[axis]):
                            return False
                self._sync_saved_gyro_compensation(latest=latest)
        except (OSError, ValueError, configparser.Error):
            return False
        self._active_profile_content_baseline = fingerprint
        self._active_profile_settings_baseline = profile
        return True

    def _restore_failed_settings_save(self, changes, previous_config):
        # Use the values last shown in the GUI to identify unchanged axes.
        self.config = previous_config
        if not changes:
            return
        snapshot = getattr(self, "_layer_folder_snapshot", {})
        written_layers = {path.name for path in changes.paths if path.parent == LAYER_DIR}
        preserved = changes.restore()
        self.refresh_saved_settings_baseline()
        current = getattr(self, "_layer_folder_snapshot", {})
        external_changes = any(
            snapshot.get(name) != current.get(name)
            for name in (snapshot.keys() | current.keys()) - written_layers
        )
        if external_changes or any(path.parent == LAYER_DIR for path in preserved):
            # Let the watcher reconcile edits we did not roll back.
            self._layer_folder_snapshot = snapshot

    def refresh_saved_settings_baseline(self):
        """Refresh disk comparisons without discarding working GUI values."""
        latest = load_config(CONFIG_PATH, persist=False)
        self._sync_saved_gyro_compensation(latest=latest)
        self.config = latest
        base_buttons, base_sticks = self._mapping_layer_file_defaults()
        (
            self._layer_disk_baseline,
            self._layer_managed_paths,
            _layer_scan_complete,
        ) = load_layers(
            self.config, base_buttons, base_sticks, SWITCH_BUTTONS, LAYER_DIR,
            return_metadata=True,
        )
        self._layer_folder_snapshot = self._capture_layer_folder_snapshot()
        self._external_layers_pending_apply = True
        self.build_parameter_default_registry()

    def resolve_external_active_profile_conflict(self):
        """Resolve an externally edited active profile before overwriting it."""
        if not self._external_active_profile_changed:
            return "overwrite"
        choice = messagebox.askyesnocancel(
            self.tr("目前方案已由外部修改"),
            self.tr(
                "目前方案檔案已由其他程式修改。\n\n"
                "是：重新載入外部版本並套用\n"
                "否：以目前畫面覆蓋外部版本\n"
                "取消：返回設定畫面"
            ),
            parent=self.root,
        )
        if choice is None:
            return "cancel"
        if not choice:
            return "overwrite"
        try:
            with config_file_lock():
                profile, loaded_fingerprint = read_profile(
                    self.active_profile, PROFILE_DIR, return_fingerprint=True,
                )
                validate_profile_mapping_targets(profile, SWITCH_BUTTONS)
                latest = load_config(CONFIG_PATH)
                apply_profile(latest, profile)
                set_config_text(latest, "gui", "active_profile", self.active_profile)
                atomic_write_config(latest, CONFIG_PATH)
            self.config = load_config(CONFIG_PATH)
            self.reload_profile_variables()
            self._active_profile_content_baseline = loaded_fingerprint
            self._active_profile_settings_baseline = profile
            self._external_active_profile_changed = (
                self.profile_file_fingerprint(self.active_profile) != loaded_fingerprint
            )
            self.refresh_profile_list(self.active_profile)
            self.request_live_settings_reload()
            messagebox.showinfo(
                self.tr("外部方案已重新載入"),
                self.tr("已重新載入並套用外部方案：") + self.active_profile,
                parent=self.root,
            )
            return "reloaded"
        except (OSError, ValueError, configparser.Error) as exc:
            messagebox.showerror(
                self.tr("外部方案載入失敗"), self._settings_error_text(exc), parent=self.root
            )
            return "cancel"

    def save_profile_as(self):
        name = simpledialog.askstring(
            self.tr("另存新方案"),
            self.tr("請輸入新方案名稱："),
            parent=self.root,
        )
        if name is None:
            return False
        changes = SettingsFileChanges()
        previous_active = self.active_profile
        try:
            name = validate_profile_name(name)
            existing = next(
                (
                    item for item in self.profile_names
                    if item.casefold() == name.casefold()
                ),
                None,
            )
            name = existing or name
            if is_protected_profile(name):
                raise PermissionError(
                    self.tr("System Default 是保留名稱，不能覆寫。")
                )
            expected_profile_fingerprint = self.profile_file_fingerprint(name)
            if (existing or expected_profile_fingerprint is not None) and not messagebox.askyesno(
                self.tr("覆蓋方案"),
                self.tr("同名方案已存在，確定要覆蓋嗎？")
            ):
                return False
            with config_file_lock():
                if self.profile_file_fingerprint(name) != expected_profile_fingerprint:
                    raise ValueError(self.tr("方案檔案在儲存前再次變更，請重新操作。"))
                previous_config = self.config
                try:
                    if not self.save_config(show_confirmation=False, changes=changes):
                        self._restore_failed_settings_save(changes, previous_config)
                        return False
                    set_config_text(self.config, "gui", "active_profile", name)
                    changes.write_config(self.config, CONFIG_PATH)
                    if self.profile_file_fingerprint(name) != expected_profile_fingerprint:
                        raise ValueError(
                            self.tr("方案檔案在儲存期間再次變更，已取消儲存。")
                        )
                    changes.check_unchanged(CONFIG_PATH)
                    kept_version = self._keep_profile_version_before_save(name)
                    try:
                        _path, saved_fingerprint = save_profile(
                            self.config, name, PROFILE_DIR, return_fingerprint=True,
                        )
                    except BaseException:
                        discard_version(kept_version)
                        raise
                except (OSError, configparser.Error, ValueError):
                    self._restore_failed_settings_save(changes, previous_config)
                    raise
            self.active_profile = name
            self._active_profile_content_baseline = saved_fingerprint
            self._active_profile_settings_baseline = build_profile(self.config)
            self._external_active_profile_changed = (
                self.profile_file_fingerprint(name) != saved_fingerprint
            )
            reload_request = self.request_live_settings_reload()
            if self._refresh_profile_list_after_save(name):
                messagebox.showinfo(
                    self.tr("方案已建立"),
                    self.tr(
                        "已建立並切換方案，正在套用："
                        if reload_request else
                        "已建立並切換方案，將於下次連線時生效："
                    ) + name,
                )
            return True
        except (OSError, configparser.Error, ValueError) as exc:
            self.active_profile = previous_active
            self.profile_name_var.set(previous_active)
            messagebox.showerror(
                self.tr("無法建立方案"),
                str(exc),
            )
            return False

    def _refresh_profile_list_after_save(self, name):
        # The files are already committed. A directory refresh failure must
        # not reset the active identity or turn that commit into a failed save.
        if hasattr(self, "profile_name_var"):
            self.profile_name_var.set(name)
        try:
            self.refresh_profile_list(name)
        except (OSError, configparser.Error, ValueError) as exc:
            LOGGER.warning("Profile saved, but list refresh failed: %s", exc)
            messagebox.showwarning(
                self.tr("方案已儲存"),
                self.tr("設定已儲存，但方案清單暫時無法更新。請稍後重新開啟方案選單。")
                + f"\n\n{exc}",
            )
            return False
        return True

    def import_profile_file(self):
        """Import one INI profile without changing the active profile."""
        selected_path = filedialog.askopenfilename(
            parent=self.root,
            title=self.tr("選擇方案檔"),
            filetypes=(
                (self.tr("方案檔案"), "*.ini"),
                (self.tr("所有檔案"), "*.*"),
            ),
        )
        if not selected_path:
            return

        source_path = Path(selected_path)
        try:
            imported_config = configparser.ConfigParser()
            with source_path.open("r", encoding="utf-8-sig") as handle:
                imported_config.read_file(handle)

            imported_sections = tuple(
                section for section in PROFILE_SECTIONS
                if imported_config.has_section(section)
            )
            if not imported_sections:
                raise ValueError(
                    self.tr("選擇的檔案不包含可匯入的方案設定。")
                )

            # Start from the current defaults so profiles exported by an older
            # version automatically receive newly added sections and options.
            normalized_config = load_config(DEFAULT_CONFIG_PATH, persist=False)
            for section in imported_sections:
                for option, value in imported_config.items(section):
                    normalized_config.set(section, option, value)
            validate_config_sections(
                normalized_config,
                tuple(section for section in PROFILE_SECTIONS if section in SECTION_SCHEMAS),
                strict=True,
            )
            validate_profile_mapping_targets(normalized_config, SWITCH_BUTTONS)
            imported_profile = build_profile(normalized_config)
        except (OSError, UnicodeError, configparser.Error, ValueError) as exc:
            messagebox.showerror(
                self.tr("方案匯入失敗"),
                self.tr("無法匯入方案檔：") + "\n" + self._settings_error_text(exc),
            )
            return

        try:
            proposed_name = validate_profile_name(source_path.stem)
        except ValueError:
            proposed_name = "Imported Profile"

        while True:
            name = simpledialog.askstring(
                self.tr("匯入方案"),
                self.tr("請輸入匯入後的方案名稱："),
                initialvalue=proposed_name,
                parent=self.root,
            )
            if name is None:
                return
            try:
                name = validate_profile_name(name)
            except ValueError as exc:
                messagebox.showerror(
                    self.tr("方案匯入失敗"),
                    str(exc),
                )
                proposed_name = name.strip() or proposed_name
                continue

            existing = next(
                (
                    item for item in self.profile_names
                    if item.casefold() == name.casefold()
                ),
                None,
            )
            if existing and is_protected_profile(existing):
                messagebox.showwarning(
                    self.tr("系統預設不可修改"),
                    self.tr("系統預設是保留名稱，請使用其他方案名稱。"),
                )
                proposed_name = name
                continue
            if existing and existing.casefold() == self.active_profile.casefold():
                messagebox.showwarning(
                    self.tr("無法覆蓋目前方案"),
                    self.tr(
                        "目前使用中的方案不能由匯入功能覆蓋；"
                        "請使用其他方案名稱。"
                    ),
                )
                proposed_name = name
                continue
            if existing and not messagebox.askyesno(
                self.tr("覆蓋方案"),
                self.tr("同名方案已存在，確定要以匯入檔覆蓋嗎？")
                + f"\n\n{existing}",
            ):
                proposed_name = name
                continue
            name = existing or name
            break

        try:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            kept_version = self._keep_profile_version_before_save(
                name, imported_profile
            )
            try:
                atomic_write_config(
                    imported_profile,
                    profile_path(name, PROFILE_DIR),
                )
            except BaseException:
                discard_version(kept_version)
                raise
            self.refresh_profile_list(self.active_profile)
            messagebox.showinfo(
                self.tr("方案匯入成功"),
                self.tr("已匯入方案：") + name,
            )
        except (OSError, configparser.Error, ValueError) as exc:
            messagebox.showerror(
                self.tr("方案匯入失敗"),
                self.tr("無法匯入方案檔：") + f"\n{exc}",
            )

    def delete_selected_profile(self, selected=None):
        selected = (
            selected or self._profile_context_target or self.active_profile
        ).strip()
        self._profile_context_target = None
        if is_protected_profile(selected):
            messagebox.showwarning(
                self.tr("系統預設不可修改"),
                self.tr("系統預設是唯讀方案，不能刪除。"),
            )
            return
        if selected.casefold() == self.active_profile.casefold():
            messagebox.showwarning(
                self.tr("無法刪除方案"),
                self.tr("目前正在使用這個方案；請先切換至其他方案。"),
            )
            return
        if len(self.profile_names) <= 1:
            messagebox.showwarning(
                self.tr("無法刪除方案"),
                self.tr("至少必須保留一個方案。"),
            )
            return
        if not messagebox.askyesno(
            self.tr("刪除方案"),
            self.tr("確定要刪除這個方案嗎？") + f"\n\n{selected}",
        ):
            return
        try:
            profile_path(selected, PROFILE_DIR).unlink()
            delete_history(selected, self.profile_history_dir())
            self.refresh_profile_list(self.active_profile)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                self.tr("無法刪除方案"),
                str(exc),
            )

    def show_profile_context_menu(self, event=None):
        self._profile_context_target = self.active_profile
        if event is not None and hasattr(event, "x_root"):
            x_root, y_root = event.x_root, event.y_root
        else:
            x_root = self.profile_combo.winfo_rootx()
            y_root = (
                self.profile_combo.winfo_rooty()
                + self.profile_combo.winfo_height()
            )
        self.open_profile_context_menu(x_root, y_root)
        return "break"

    def open_profile_context_menu(self, x_root, y_root):
        menu = tk.Menu(self.root, tearoff=False)
        # Capture the right-clicked item in each command. ``tk_popup`` only
        # posts the menu and may return before the user chooses an action, so
        # reading ``_profile_context_target`` later can incorrectly fall back
        # to the active profile after the cleanup below runs.
        selected = (
            self._profile_context_target or self.active_profile
        ).strip()
        protected = is_protected_profile(selected)
        menu.add_command(
            label=self.tr("重新命名方案"),
            command=lambda name=selected: self.rename_selected_profile(name),
            state="disabled" if protected else "normal",
        )
        menu.add_separator()
        menu.add_command(
            label=self.tr("刪除方案"),
            command=lambda name=selected: self.delete_selected_profile(name),
            state="disabled" if protected else "normal",
        )
        try:
            menu.tk_popup(int(x_root), int(y_root))
        finally:
            menu.grab_release()
            self.profile_name_var.set(self.active_profile)
            self._profile_context_target = None

    def bind_profile_popdown_context_menu(self):
        """Add right-click handling to the native ttk Combobox listbox."""
        try:
            popdown = str(self.root.tk.call(
                "ttk::combobox::PopdownWindow", str(self.profile_combo)
            ))
            self._profile_popdown = popdown
            self._profile_popdown_menu = f"{popdown}.profilemenu"
            self._profile_popdown_menu_target = None
            self._profile_popdown_listbox = f"{popdown}.f.l"
            self._profile_popdown_callback = self.root.register(
                self.on_profile_popdown_right_click
            )
            self._profile_popdown_action_callback = self.root.register(
                self.on_profile_popdown_action
            )
            self._profile_popdown_unmap_callback = self.root.register(
                self.on_profile_popdown_unmap
            )
            self.root.tk.call(
                "bind",
                self._profile_popdown_listbox,
                # Open on release, as Windows context menus do.
                "<ButtonRelease-3>",
                f"{self._profile_popdown_callback} %X %Y %y",
            )
            # The menu goes away with the list: a click elsewhere, Escape, a
            # left-click choosing a profile, or switching to another program.
            self.root.tk.call(
                "bind",
                popdown,
                "<Unmap>",
                f"+{self._profile_popdown_unmap_callback} %W",
            )
        except tk.TclError:
            # Some Tk themes use a different native popdown implementation;
            # right-clicking the closed Combobox remains available.
            self._profile_popdown_listbox = None

    def on_profile_popdown_right_click(self, x_root, y_root, list_y):
        try:
            listbox = self._profile_popdown_listbox
            index = self.root.tk.call(listbox, "nearest", int(list_y))
            selected = str(self.root.tk.call(listbox, "get", index)).strip()
            if selected:
                self.show_profile_popdown_menu(
                    selected, int(x_root), int(y_root)
                )
        except (tk.TclError, ValueError):
            pass

    PROFILE_POPDOWN_MENU_ITEMS = (
        ("rename", "重新命名方案"),
        None,
        ("delete", "刪除方案"),
    )

    def show_profile_popdown_menu(self, selected, x_root, y_root):
        """Show the profile actions over the open dropdown list.

        A native menu does not work here: while the list is open it holds a
        global grab and closes as soon as it loses focus, so a native menu
        either closes the list or loses the click.  This small window is a
        child of the list's popdown, so it shares the grab, the list stays
        open with focus, and clicks on it arrive normally.
        """
        call = self.root.tk.call
        self.hide_profile_popdown_menu()
        menu = self._profile_popdown_menu
        self._profile_popdown_menu_target = selected
        disabled = is_protected_profile(selected)
        call(
            "toplevel", menu,
            "-borderwidth", 1, "-relief", "solid",
            "-background", "SystemMenu",
        )
        call("wm", "withdraw", menu)
        call("wm", "overrideredirect", menu, 1)
        call("wm", "attributes", menu, "-topmost", 1)
        for position, entry in enumerate(self.PROFILE_POPDOWN_MENU_ITEMS):
            if entry is None:
                separator = f"{menu}.separator{position}"
                call(
                    "frame", separator,
                    "-height", 1, "-background", "SystemGrayText",
                )
                call("pack", separator, "-fill", "x", "-padx", 4, "-pady", 3)
                continue
            action, label = entry
            item = f"{menu}.{action}"
            call(
                "label", item,
                "-text", self.tr(label), "-anchor", "w",
                "-padx", 20, "-pady", 3, "-font", "TkMenuFont",
                "-background", "SystemMenu",
                "-foreground", "SystemGrayText" if disabled else "SystemMenuText",
            )
            call("pack", item, "-fill", "x")
            if disabled:
                continue
            call(
                "bind", item, "<Enter>",
                f"{item} configure "
                "-background SystemHighlight -foreground SystemHighlightText",
            )
            call(
                "bind", item, "<Leave>",
                f"{item} configure "
                "-background SystemMenu -foreground SystemMenuText",
            )
            call(
                "bind", item, "<ButtonRelease-1>",
                f"{self._profile_popdown_action_callback} {action}",
            )
        call("update", "idletasks")
        width = int(call("winfo", "reqwidth", menu))
        height = int(call("winfo", "reqheight", menu))
        left, top, right, bottom = _get_widget_work_area(self.profile_combo)
        x = max(left, min(x_root, right - width))
        y = y_root if y_root + height <= bottom else y_root - height
        call("wm", "geometry", menu, f"+{x}+{max(top, y)}")
        call("wm", "deiconify", menu)
        call("raise", menu)

    def hide_profile_popdown_menu(self):
        menu = getattr(self, "_profile_popdown_menu", None)
        if menu and int(self.root.tk.call("winfo", "exists", menu)):
            self.root.tk.call("destroy", menu)

    def on_profile_popdown_unmap(self, window):
        if str(window) == getattr(self, "_profile_popdown", None):
            self.hide_profile_popdown_menu()

    def on_profile_popdown_action(self, action):
        selected = self._profile_popdown_menu_target
        self._profile_popdown_menu_target = None
        self.hide_profile_popdown_menu()
        # The choice is made: close the list too, releasing its grab before
        # the confirmation or rename dialog opens.
        try:
            self.root.tk.call("ttk::combobox::Unpost", str(self.profile_combo))
        except tk.TclError:
            pass
        handler = {
            "rename": self.rename_selected_profile,
            "delete": self.delete_selected_profile,
        }.get(str(action))
        if handler is not None and selected:
            self.root.after_idle(lambda: handler(selected))

    def rename_selected_profile(self, selected=None):
        selected = (
            selected or self._profile_context_target or self.active_profile
        ).strip()
        self._profile_context_target = None
        if is_protected_profile(selected):
            messagebox.showwarning(
                self.tr("系統預設不可修改"),
                self.tr("系統預設是唯讀方案，不能重新命名。"),
            )
            return
        name = simpledialog.askstring(
            self.tr("重新命名方案"),
            self.tr("請輸入新的方案名稱："),
            initialvalue=selected,
            parent=self.root,
        )
        if name is None:
            return
        try:
            name = validate_profile_name(name)
            if name == selected:
                return
            collision = next((
                item for item in self.profile_names
                if item.casefold() == name.casefold()
                and item.casefold() != selected.casefold()
            ), None)
            if collision:
                raise FileExistsError(
                    self.tr("同名方案已存在，請使用其他名稱。")
                )
            if selected.casefold() == self.active_profile.casefold():
                self.rename_active_profile_transaction(selected, name)
            else:
                rename_profile(selected, name, PROFILE_DIR)
            try:
                rename_history(selected, name, self.profile_history_dir())
            except OSError as exc:
                LOGGER.warning("Profile renamed, but its saved versions were not moved: %s", exc)
            self.refresh_profile_list(self.active_profile)
        except (OSError, ValueError, configparser.Error) as exc:
            messagebox.showerror(
                self.tr("無法重新命名方案"),
                str(exc),
            )

    def rename_active_profile_transaction(self, selected, name):
        """Rename the active profile and roll back both files on failure."""
        with config_file_lock():
            config_snapshot = CONFIG_PATH.read_bytes()
            rename_profile(selected, name, PROFILE_DIR)
            try:
                latest = load_config(CONFIG_PATH)
                set_config_text(latest, "gui", "active_profile", name)
                atomic_write_config(latest, CONFIG_PATH)
            except (OSError, ValueError, configparser.Error):
                rename_profile(name, selected, PROFILE_DIR)
                atomic_write_bytes(config_snapshot, CONFIG_PATH)
                raise
        self.active_profile = name
        set_config_text(self.config, "gui", "active_profile", name)
        # Renaming does not load the file's contents into the GUI. Retain the
        # loaded-content baseline so edits made during the name dialog cannot
        # silently become the version that a later Save may overwrite.
        if self.profile_file_fingerprint(name) != getattr(
            self, "_active_profile_content_baseline", None
        ):
            self._external_active_profile_changed = True

    def _settings_error_text(self, error):
        if isinstance(error, SettingValidationError):
            return error.localized(self.language)
        if isinstance(error, UnicodeError):
            return self.tr("檔案不是 UTF-8 文字檔，請以 UTF-8 重新儲存。")
        if isinstance(error, configparser.Error):
            return self.tr("檔案內容不是有效的設定格式：") + f"\n{error}"
        return self.tr(str(error))

    def tr(self, text):
        local_translations = {
            "還原所有音訊震動設置": (
                "Reset All Audio Haptics Settings"
            ),
            "還原陀螺儀預設": "Reset Gyro Defaults",
        }
        if self.language == "en" and text in local_translations:
            return local_translations[text]
        return translate_text(text, self.language)

    def stick_mode_label(self, mode):
        labels = {
            "MOUSE_WHEEL_LINEAR": "線性滑鼠滾輪",
            "XINPUT_LT_LINEAR": "線性 XInput LT",
            "XINPUT_RT_LINEAR": "線性 XInput RT",
        }
        return self.tr(labels.get(str(mode), str(mode)))

    def mapping_target_label(self, value):
        return mapping_target_label(value, self.tr)

    def _configured_language(self):
        language = self.config.get("gui", "language", fallback="zh").strip().lower()
        return language if language in ("zh", "en") else "zh"

    def toggle_language(self):
        """切換中英文並立即保存 GUI 語言偏好。"""
        self._set_language("en" if self.language == "zh" else "zh")

        if not self.config.has_section("gui"):
            self.config.add_section("gui")
        self.config.set("gui", "language", self.language)
        try:
            with config_file_lock():
                latest = load_config(CONFIG_PATH)
                latest.set("gui", "language", self.language)
                atomic_write_config(latest, CONFIG_PATH)
        except (OSError, ValueError, configparser.Error) as exc:
            messagebox.showerror(
                "儲存失敗",
                f"無法安全寫入 config.ini。\n\n錯誤資訊：{exc}"
            )

        self._show_current_language()

    def _set_language(self, language):
        """Use ``language`` for text created from now on."""
        self.language = language
        global _GUI_LANGUAGE
        _GUI_LANGUAGE = language
        set_current_language(language)

    def _show_current_language(self):
        """Retranslate the window, tray menu and an open Gamepad Tester."""
        gamepad_test_process = self.gamepad_test_process
        restart_gamepad_test = bool(
            gamepad_test_process is not None
            and gamepad_test_process.poll() is None
        )
        self.apply_language()
        tray = getattr(self, "_system_tray", None)
        if tray is not None:
            tray.update_labels(*self._system_tray_labels())
        if restart_gamepad_test:
            if self._gamepad_test_language_restart_job is not None:
                try:
                    self.root.after_cancel(
                        self._gamepad_test_language_restart_job
                    )
                except tk.TclError:
                    pass
            self._gamepad_test_language_restart_job = self.root.after(
                50,
                lambda target=gamepad_test_process:
                    self._restart_gamepad_test_after_language_change(target),
            )
        self.request_adaptive_window_update()

    def _restart_gamepad_test_after_language_change(self, process):
        """Restart only if the tester is still genuinely open."""
        self._gamepad_test_language_restart_job = None
        if process is not self.gamepad_test_process:
            return
        closing_event = getattr(
            self, "_gamepad_test_closing_event", None
        )
        if (
            process.poll() is not None
            or (
                closing_event is not None
                and closing_event.is_set()
            )
        ):
            return
        if self._gamepad_test_startup_job is not None:
            try:
                self.root.after_cancel(self._gamepad_test_startup_job)
            except tk.TclError:
                pass
            self._gamepad_test_startup_job = None
        self._close_gamepad_test_process()
        self.open_gamepad_test_window()

    def open_extensions_window(self):
        """Open the global Extensions (擴充工具) settings window."""
        return _open_extensions_window(self)

    def show_idle_disconnect_menu(self):
        """Show the global wireless idle timeout choices."""
        menu = tk.Menu(self.root, tearoff=False)
        selected = tk.IntVar(value=self.idle_disconnect_minutes)
        for minutes in IDLE_DISCONNECT_OPTIONS:
            label = (
                self.tr("關閉|off")
                if minutes == 0
                else self.tr("{minutes} 分鐘").format(minutes=minutes)
            )
            menu.add_radiobutton(
                label=label,
                value=minutes,
                variable=selected,
                command=lambda value=minutes: (
                    self.set_idle_disconnect_minutes(value)
                ),
            )
        button = self.idle_disconnect_button
        try:
            menu.tk_popup(
                button.winfo_rootx(),
                button.winfo_rooty() + button.winfo_height(),
            )
        finally:
            menu.grab_release()

    def set_idle_disconnect_minutes(self, minutes):
        """Persist the timeout globally and apply it to a live connection."""
        minutes = int(minutes)
        if minutes not in IDLE_DISCONNECT_OPTIONS:
            raise ValueError("unsupported idle disconnect timeout")
        try:
            with config_file_lock():
                latest = load_config(CONFIG_PATH)
                if not latest.has_section("gui"):
                    latest.add_section("gui")
                latest.set("gui", "idle_disconnect_minutes", str(minutes))
                atomic_write_config(latest, CONFIG_PATH)
            # Keep the loaded gameplay values for merging external edits at save time.
            self.config.set("gui", "idle_disconnect_minutes", str(minutes))
            self.idle_disconnect_minutes = minutes
            enqueue_controller_command("reload_settings")
        except (OSError, ValueError, configparser.Error) as exc:
            messagebox.showerror(
                self.tr("儲存失敗"),
                self.tr("無法安全寫入 config.ini。\n\n錯誤資訊：{error}")
                .format(error=exc),
            )

    def apply_language(self):
        """更新現有元件、頁籤、狀態文字與提示語言。"""
        def update_widget(widget):
            if isinstance(widget, MappingCombobox):
                widget.refresh()
            try:
                if "text" in widget.keys():
                    current = str(widget.cget("text"))
                    source = getattr(widget, "_s2p_zh_text", current)
                    # Text that is no longer what the last pass showed (a
                    # slider's value, for example) replaces the source, unless
                    # that code has also set a new source itself.
                    if (
                        getattr(widget, "_s2p_translated_source", None) == source
                        and current not in (source, translate_text(source, "en"), self.tr(source))
                        and current != widget._s2p_translated_text
                    ):
                        source = current
                    widget._s2p_zh_text = widget._s2p_translated_source = source
                    widget._s2p_translated_text = self.tr(source)
                    widget.configure(text=widget._s2p_translated_text)
            except (tk.TclError, AttributeError, TypeError):
                pass

            if isinstance(widget, ttk.Notebook):
                if not hasattr(widget, "_s2p_zh_tabs"):
                    widget._s2p_zh_tabs = {
                        tab_id: widget.tab(tab_id, "text")
                        for tab_id in widget.tabs()
                    }
                for tab_id, source_text in widget._s2p_zh_tabs.items():
                    widget.tab(tab_id, text=self.tr(source_text))

            for child in widget.winfo_children():
                update_widget(child)

        update_widget(self.root)
        # The language button advertises the language it switches to.
        self.language_button.configure(
            text="En" if self.language == "zh" else "中"
        )
        # This button may have been created while the UI was English. Always
        # translate from its stable Chinese key instead of the lazy text cache.
        self.write_esp32_button.configure(text=self.tr("寫入 ESP32"))
        if hasattr(self, "refresh_write_esp32_menu"):
            self.refresh_write_esp32_menu()
        for button in (
            getattr(self, "import_button", None),
            getattr(self, "calibration_button", None),
            getattr(self, "restore_button", None),
            getattr(self, "flash_firmware_button", None),
        ):
            # A running sensor calibration owns the button text for progress.
            if button is None or button.instate(["disabled"]):
                continue
            button.configure(
                text=self.tr(button._s2p_dropdown_source)
            )
        if hasattr(self, "extensions_button"):
            self.extensions_button.configure(text=self.tr("擴充工具"))
        self.refresh_extension_tray_items()
        for combo, display_var, side, source_values in (
            self.stick_mode_selectors
        ):
            combo.configure(
                values=tuple(self.stick_mode_label(value) for value in source_values)
            )
            display_var.set(
                self.stick_mode_label(self.stick_direction_mode_vars[side].get())
            )
        self._refresh_gyro_button_summaries()
        apply_language_sized_rows(self)
        refresh_sources = getattr(self, "_refresh_audio_source_button", None)
        if refresh_sources is not None:
            refresh_sources()
        self.curve_zoom_button.configure(text=self.tr("放大"))
        if self.stick_zoom_window is not None:
            try:
                if self.stick_zoom_window.winfo_exists():
                    self.stick_zoom_window.title(
                        f"{self.tr('搖桿設定')} - {self.tr('放大')}"
                    )
                    self.root.after_idle(
                        self._resize_stick_zoom_for_language
                    )
            except (tk.TclError, AttributeError):
                pass
        self.update_driver_status()
        if self.hidhide_status is not None:
            self.update_hidhide_status(self.hidhide_status)
        self.update_controller_status(schedule_next=False)
        self.refresh_mapping_layer_rows()


    @staticmethod
    def _is_pending_custom_mapping(value):
        return str(value).strip().upper() in (
            "CUSTOM_KEYBOARD", COMBO_PENDING_TARGET,
        )

    def _track_custom_mapping_variable(self, variable):
        """記住自定義錄製前最後一個有效映射，供取消時還原。"""

        if getattr(
            variable,
            "_s2p_custom_mapping_tracked",
            False,
        ):
            return

        current_value = (
            str(variable.get())
            .strip()
            .upper()
        )
        if self._is_pending_custom_mapping(
            current_value
        ):
            current_value = "NONE"

        variable._s2p_last_valid_mapping = current_value

        def remember_valid_mapping(*_args):
            try:
                new_value = (
                    str(variable.get())
                    .strip()
                    .upper()
                )
            except (tk.TclError, AttributeError):
                return

            if not self._is_pending_custom_mapping(
                new_value
            ):
                variable._s2p_last_valid_mapping = new_value

        variable._s2p_custom_mapping_trace = variable.trace_add(
            "write",
            remember_valid_mapping,
        )
        variable._s2p_custom_mapping_tracked = True

    def _layer_message_name(self, layer, index):
        """Name one mapping layer in a line that ``tr`` translates afterwards.

        English quotes the user's own name, which keeps it untranslated.
        """
        if self.language == "en":
            return '"{}"'.format(layer.get("name", f"Layer {index}"))
        return str(layer.get("name", f"映射層 {index}"))

    def _find_pending_custom_mappings(self):
        """找出仍停在 CUSTOM_KEYBOARD 選項、尚未完成錄製的欄位。"""

        pending = []

        for switch_name, variable in self.button_vars.items():
            if self._is_pending_custom_mapping(variable.get()):
                pending.append(f"主要映射 / {switch_name}")

        for side in ("LEFT", "RIGHT"):
            side_name = "左搖桿" if side == "LEFT" else "右搖桿"
            for direction, variable in self.stick_direction_vars[side].items():
                if self._is_pending_custom_mapping(variable.get()):
                    pending.append(
                        f"主要映射 / {side_name} / {direction}"
                    )

        for layer_index, layer in enumerate(self.mapping_layers, start=1):
            layer_name = self._layer_message_name(layer, layer_index)
            for switch_name, value in layer.get("buttons", {}).items():
                if self._is_pending_custom_mapping(value):
                    pending.append(f"{layer_name} / {switch_name}")

            for side, side_name in (
                ("left", "左搖桿"),
                ("right", "右搖桿"),
            ):
                stick = layer.get(f"stick_{side}", {})
                if not isinstance(stick, dict):
                    continue
                for direction in (
                    "up", "down", "left", "right",
                    "up_left", "up_right", "down_left", "down_right",
                ):
                    if self._is_pending_custom_mapping(
                        stick.get(direction, "NONE")
                    ):
                        pending.append(
                            f"{layer_name} / {side_name} / {direction.upper()}"
                        )

        return pending

    def _find_invalid_mapping_targets(self):
        """找出無法正確連接到執行端輸出的主映射與映射層欄位。"""

        invalid = []

        for switch_name, variable in self.button_vars.items():
            source_error = button_source_error(switch_name, SWITCH_BUTTONS)
            if source_error:
                invalid.append(
                    f"主要映射 / {switch_name}: {source_error}"
                )
                continue
            target_error = button_target_error(variable.get())
            if target_error:
                invalid.append(
                    f"主要映射 / {switch_name}: {target_error}"
                )

        for side in ("LEFT", "RIGHT"):
            side_name = "左搖桿" if side == "LEFT" else "右搖桿"
            section_name = f"stick_direction_{side.lower()}"

            if self.config.has_section(section_name):
                for setting_name, _setting_value in self.config.items(section_name):
                    error = stick_setting_key_error(setting_name)
                    if error:
                        invalid.append(
                            f"主要映射 / {side_name} / {setting_name}: {error}"
                        )

            mode_error = stick_direction_mode_error(
                self.stick_direction_mode_vars[side].get(), side
            )
            if mode_error:
                invalid.append(
                    f"主要映射 / {side_name} / MODE: {mode_error}"
                )

            analog_error = stick_analog_direction_error(
                self.stick_analog_direction_vars[side].get()
            )
            if analog_error:
                invalid.append(
                    f"主要映射 / {side_name} / ANALOG_DIRECTION: {analog_error}"
                )

            for direction, variable in self.stick_direction_vars[side].items():
                error = direction_target_error(variable.get())
                if error:
                    invalid.append(
                        f"主要映射 / {side_name} / {direction}: {error}"
                    )

        for layer_index, layer in enumerate(self.mapping_layers, start=1):
            layer_name = self._layer_message_name(layer, layer_index)
            buttons = layer.get("buttons", {})
            if not isinstance(buttons, dict):
                invalid.append(f"{layer_name} / buttons: 按鍵映射資料類型不正確")
                buttons = {}

            for switch_name, value in buttons.items():
                source_error = button_source_error(switch_name, SWITCH_BUTTONS)
                if source_error:
                    invalid.append(
                        f"{layer_name} / {str(switch_name).upper()}: {source_error}"
                    )
                    continue
                target_error = button_target_error(value)
                if target_error:
                    invalid.append(
                        f"{layer_name} / {str(switch_name).upper()}: {target_error}"
                    )

            for side, side_name in (
                ("left", "左搖桿"),
                ("right", "右搖桿"),
            ):
                stick = layer.get(f"stick_{side}", {})
                if not isinstance(stick, dict):
                    invalid.append(
                        f"{layer_name} / {side_name}: 搖桿設定資料類型不正確"
                    )
                    continue

                mode_error = stick_direction_mode_error(
                    stick.get("mode", "4WAY"), side.upper()
                )
                if mode_error:
                    invalid.append(
                        f"{layer_name} / {side_name} / MODE: {mode_error}"
                    )

                analog_error = stick_analog_direction_error(
                    stick.get("analog_direction", "UP")
                )
                if analog_error:
                    invalid.append(
                        f"{layer_name} / {side_name} / ANALOG_DIRECTION: {analog_error}"
                    )

                for setting_name in stick:
                    error = stick_setting_key_error(setting_name)
                    if error:
                        invalid.append(
                            f"{layer_name} / {side_name} / {setting_name}: {error}"
                        )

                for direction in (
                    "up", "down", "left", "right",
                    "up_left", "up_right", "down_left", "down_right",
                ):
                    error = direction_target_error(
                        stick.get(direction, "NONE")
                    )
                    if error:
                        invalid.append(
                            f"{layer_name} / {side_name} / "
                            f"{direction.upper()}: {error}"
                        )

        return invalid

    def open_keyboard_capture(self, variable, mouse_mode=None):
        """錄製鍵盤組合，並依映射來源接受滑鼠按鍵或滾輪。"""

        self._track_custom_mapping_variable(
            variable
        )
        previous_mapping = getattr(
            variable,
            "_s2p_last_valid_mapping",
            "NONE",
        )
        capture_state = {
            "committed": False,
        }

        capture_window = tk.Toplevel(
            self.root
        )
        capture_window.withdraw()
        capture_window.transient(self.root)

        capture_window.title(
            self.tr("自訂輸入映射")
        )

        capture_window.resizable(
            False,
            False
        )

        if mouse_mode == "buttons":
            prompt = (
                "請按下要映射的鍵盤按鍵、複合按鍵或滑鼠按鍵。\n\n"
                "可使用滑鼠左鍵、右鍵及中鍵（滾輪按下）。"
            )
        elif mouse_mode == "wheel":
            prompt = (
                "請按下要映射的鍵盤按鍵或複合按鍵，\n"
                "也可以向上或向下滾動滑鼠滾輪。"
            )
        else:
            prompt = (
                "請按下要映射的鍵盤按鍵或複合按鍵。\n\n"
                "例如：F12、Ctrl + S、Ctrl + Shift + S"
            )

        ttk.Label(
            capture_window,
            text=self.tr(prompt),
            justify="center"
        ).pack(
            padx=25,
            pady=(20, 12)
        )

        result_var = tk.StringVar(
            value=self.tr("等待按鍵...")
        )

        result_label = ttk.Label(
            capture_window,
            textvariable=result_var,
            font=("", 12, "bold")
        )

        result_label.pack(
            padx=20,
            pady=10
        )

        pressed_keys = set()

        # Tkinter 按鍵名稱轉換成我們底層使用的名稱
        key_name_map = {
            "CONTROL_L": "CTRL",
            "CONTROL_R": "CTRL",
            "SHIFT_L": "SHIFT",
            "SHIFT_R": "SHIFT",
            "ALT_L": "ALT",
            "ALT_R": "ALT",
            "ESCAPE": "ESC",
            "RETURN": "ENTER",
            "PRIOR": "PAGEUP",
            "NEXT": "PAGEDOWN",
        }

        modifier_order = [
            "CTRL",
            "SHIFT",
            "ALT",
            "WIN",
        ]

        def normalize_key(event):
            key = event.keysym.upper()

            return key_name_map.get(
                key,
                key
            )

        def update_display():
            ordered_keys = []

            # 修飾鍵固定排序
            for key in modifier_order:
                if key in pressed_keys:
                    ordered_keys.append(
                        key
                    )

            # 其他按鍵放後面
            for key in pressed_keys:
                if key not in modifier_order:
                    ordered_keys.append(
                        key
                    )

            if ordered_keys:
                result_var.set(
                    " + ".join(
                        ordered_keys
                    )
                )

            return ordered_keys

        def on_key_press(event):
            key = normalize_key(
                event
            )

            pressed_keys.add(
                key
            )

            update_display()

            # 阻止按鍵操作到其他 GUI 元件
            return "break"

        def on_key_release(event):
            commit_keyboard_mapping()

            return "break"

        def commit_keyboard_mapping():
            ordered_keys = update_display()
            if not ordered_keys:
                return False
            commit_mapping(
                "KEYBOARD:" + "+".join(ordered_keys)
            )
            return True

        def commit_mapping(mapping):
            capture_state["committed"] = True
            variable.set(mapping)
            capture_window.destroy()

        def on_mouse_button(event):
            if mouse_mode != "buttons":
                return None
            action = {
                1: "LEFT",
                2: "MIDDLE",
                3: "RIGHT",
            }.get(event.num)
            if action is None:
                return None
            commit_mapping(
                "MOUSE:" + action
            )
            return "break"

        def on_mouse_wheel(event):
            if mouse_mode != "wheel" or event.delta == 0:
                return None
            commit_mapping(
                "MOUSE:WHEEL_UP" if event.delta > 0
                else "MOUSE:WHEEL_DOWN"
            )
            return "break"

        captured_events = queue.SimpleQueue()
        suppressed_capture = _SuppressedKeyboardCapture(captured_events)
        hook_active = suppressed_capture.start()

        def poll_captured_keys():
            if not capture_window.winfo_exists():
                return
            while True:
                try:
                    is_pressed, vk_code = captured_events.get_nowait()
                except queue.Empty:
                    break
                key = _capture_name_from_vk(vk_code)
                if key is None:
                    continue
                if is_pressed:
                    pressed_keys.add(key)
                    update_display()
                elif commit_keyboard_mapping():
                    return
            capture_window.after(10, poll_captured_keys)

        def cleanup_keyboard_capture(event=None):
            if event is not None and event.widget is not capture_window:
                return
            if (
                not capture_state["committed"]
                and self._is_pending_custom_mapping(
                    variable.get()
                )
            ):
                variable.set(
                    previous_mapping
                )
            suppressed_capture.stop()

        capture_window.bind("<Destroy>", cleanup_keyboard_capture, add="+")

        # 錄製頁最小化時停止全域鍵盤攔截，避免 Alt+Tab、Windows 鍵等
        # 系統操作也被吃掉；恢復視窗後再重新啟動攔截。
        capture_hook_state = {
            "active": hook_active,
            "restart_allowed": hook_active,
        }

        def pause_capture_hook(event):
            if event.widget is not capture_window:
                return

            def pause_if_iconic():
                try:
                    if (
                        capture_window.winfo_exists()
                        and capture_window.state() == "iconic"
                        and capture_hook_state["active"]
                    ):
                        suppressed_capture.stop()
                        capture_hook_state["active"] = False
                except (tk.TclError, AttributeError):
                    pass

            capture_window.after(10, pause_if_iconic)

        def resume_capture_hook(event):
            if event.widget is not capture_window:
                return

            def resume_if_visible():
                try:
                    if (
                        capture_window.winfo_exists()
                        and capture_window.state() != "iconic"
                        and not capture_hook_state["active"]
                        and capture_hook_state["restart_allowed"]
                    ):
                        if suppressed_capture.start():
                            capture_hook_state["active"] = True
                            capture_window.after(10, poll_captured_keys)
                except (tk.TclError, AttributeError):
                    pass

            capture_window.after_idle(resume_if_visible)

        capture_window.bind("<Unmap>", pause_capture_hook, add="+")
        capture_window.bind("<Map>", resume_capture_hook, add="+")

        if hook_active:
            capture_window.after(10, poll_captured_keys)
        else:
            # Keep the original local capture as a safe fallback if Windows
            # refuses to install a low-level hook.
            capture_window.bind("<KeyPress>", on_key_press)
            capture_window.bind("<KeyRelease>", on_key_release)
        capture_window.bind("<ButtonPress-1>", on_mouse_button)
        capture_window.bind("<ButtonPress-2>", on_mouse_button)
        capture_window.bind("<ButtonPress-3>", on_mouse_button)
        capture_window.bind("<MouseWheel>", on_mouse_wheel)

        self._center_child_window(capture_window)
        self._bring_child_to_front(capture_window)

    def open_custom_mapping(self, variable, mouse_mode=None):
        """Open the recorder or combo picker for a just-selected custom option."""
        value = str(variable.get()).strip().upper()
        if value == "CUSTOM_KEYBOARD":
            self.open_keyboard_capture(variable, mouse_mode=mouse_mode)
        elif value == COMBO_PENDING_TARGET:
            self.open_gamepad_combo_dialog(variable)

    def open_gamepad_combo_dialog(self, variable):
        """Pick 2-4 XInput buttons that one input presses in the same report."""
        self._track_custom_mapping_variable(variable)
        previous_mapping = getattr(variable, "_s2p_last_valid_mapping", "NONE")
        state = {"committed": False}
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.transient(self.root)
        dialog.title(self.tr("手把組合鍵"))
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        columns = 4
        ttk.Label(
            frame,
            text=self.tr("勾選要同時按下的 XInput 按鍵（{low} 到 {high} 個）。").format(
                low=COMBO_MIN_MEMBERS, high=COMBO_MAX_MEMBERS,
            ),
        ).grid(row=0, column=0, columnspan=columns, sticky="w", pady=(0, 8))

        selected = set(combo_members(previous_mapping))
        variables = {}
        checkbuttons = {}
        # One row per button group: face, shoulders/triggers, system, sticks, D-pad.
        groups = (COMBO_MEMBER_ORDER[0:4], COMBO_MEMBER_ORDER[4:8],
                  COMBO_MEMBER_ORDER[8:11], COMBO_MEMBER_ORDER[11:13],
                  COMBO_MEMBER_ORDER[13:17])
        for group_index, group in enumerate(groups):
            for column, name in enumerate(group):
                variables[name] = tk.BooleanVar(dialog, name in selected)
                checkbuttons[name] = ttk.Checkbutton(
                    frame, text=name, variable=variables[name],
                    command=lambda: refresh(),
                )
                checkbuttons[name].grid(
                    row=1 + group_index, column=column, sticky="w", padx=6, pady=3,
                )
        next_row = 1 + len(groups)

        preview_var = tk.StringVar(dialog)
        ttk.Label(frame, textvariable=preview_var, font=("", 11, "bold")).grid(
            row=next_row, column=0, columnspan=columns, sticky="w", pady=(10, 4),
        )
        ttk.Label(
            frame,
            text=self.tr(
                "組合內的按鍵會在同一幀一起按下、一起放開，不含延遲、順序或連發。\n"
                "部分遊戲或比賽規則禁止一鍵觸發多個動作，使用前請自行確認。"
            ),
            justify="left",
            wraplength=dialog.winfo_pixels("300p"),
        ).grid(row=next_row + 1, column=0, columnspan=columns, sticky="w", pady=(0, 4))

        controls = ttk.Frame(frame)
        controls.grid(row=next_row + 2, column=0, columnspan=columns, sticky="e", pady=(8, 0))
        ttk.Button(controls, text=self.tr("取消"), command=dialog.destroy).pack(
            side="right", padx=(6, 0)
        )
        accept_button = ttk.Button(controls, text=self.tr("確定"))
        accept_button.pack(side="right")

        def chosen():
            return [name for name in COMBO_MEMBER_ORDER if variables[name].get()]

        def refresh():
            members = chosen()
            preview_var.set(
                " + ".join(members) if members else self.tr("尚未選擇按鍵")
            )
            full = len(members) >= COMBO_MAX_MEMBERS
            for name, checkbutton in checkbuttons.items():
                checkbutton.state(
                    ["disabled"] if full and not variables[name].get() else ["!disabled"]
                )
            accept_button.state(
                ["!disabled"]
                if COMBO_MIN_MEMBERS <= len(members) <= COMBO_MAX_MEMBERS
                else ["disabled"]
            )

        def accept(_event=None):
            members = chosen()
            if not COMBO_MIN_MEMBERS <= len(members) <= COMBO_MAX_MEMBERS:
                return
            state["committed"] = True
            variable.set(format_combo_target(members))
            dialog.destroy()

        def restore_on_cancel(event):
            if event.widget is not dialog:
                return
            if not state["committed"] and self._is_pending_custom_mapping(variable.get()):
                variable.set(previous_mapping)

        accept_button.configure(command=accept)
        dialog.bind("<Return>", accept)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.bind("<Destroy>", restore_on_cancel, add="+")
        refresh()
        self._center_child_window(dialog)
        self._bring_child_to_front(dialog)

    def create_help(self, parent, text, illustration=None):
        label = tk.Label(
            parent,
            text="?",
            width=2,
            relief="solid",
            borderwidth=1,
            cursor="question_arrow"
        )
        label.parameter_help_text = text

        ToolTip(
            label,
            text,
            translator=self.tr,
            illustration=illustration,
        )

        return label

    def bind_help_tooltip(self, widget, text):
        """Attach translated help directly to a normal control or region."""
        tooltip = ToolTip(widget, text, translator=self.tr)
        # Keep the helper alive for as long as the Tk widget exists.
        helpers = getattr(widget, "_s2p_help_tooltips", None)
        if helpers is None:
            helpers = []
            widget._s2p_help_tooltips = helpers
        helpers.append(tooltip)
        return tooltip

    def bind_slider_value_editor(
        self,
        label,
        variable,
        title,
        minimum,
        maximum,
        help_text,
        *,
        step=None,
        number_format=".2f",
        allowed_values=None,
        setter=None,
        on_disabled_click=None,
    ):
        """Edit on click, or scrub a value by dragging its text."""

        # The displayed value is a Label rather than an input widget. Attach
        # its real setting so it receives the Scale's right-click reset menu.
        label._s2p_parameter_variable = variable

        def open_editor(_event=None):
            self.open_slider_value_editor(
                variable,
                title,
                minimum,
                maximum,
                help_text,
                step=step,
                number_format=number_format,
                allowed_values=allowed_values,
                setter=setter,
                owner=label.winfo_toplevel(),
            )
        self.bind_numeric_scrubber(
            label,
            variable,
            minimum,
            maximum,
            step=step,
            number_format=number_format,
            allowed_values=allowed_values,
            setter=setter,
            click_command=open_editor,
            on_disabled_click=on_disabled_click,
        )

    def bind_numeric_scrubber(
        self,
        widget,
        variable,
        minimum,
        maximum,
        *,
        step=None,
        number_format=".2f",
        allowed_values=None,
        setter=None,
        click_command=None,
        on_disabled_click=None,
        text_entry=False,
    ):
        """Bind drag adjustment, preserving native clicks and horizontal motion on entries."""
        def apply(numeric):
            if setter is None:
                variable.set(format(numeric, number_format))
            else:
                setter(numeric)

        bind_drag_adjust(
            widget,
            variable,
            minimum,
            maximum,
            apply,
            step=step,
            allowed_values=allowed_values,
            on_disabled_click=on_disabled_click,
            click_command=click_command,
            text_entry=text_entry,
        )

    def open_slider_value_editor(
        self,
        variable,
        title,
        minimum,
        maximum,
        help_text,
        *,
        step=None,
        number_format=".2f",
        allowed_values=None,
        setter=None,
        owner=None,
    ):
        """Show a modal numeric entry together with the parameter help text."""
        owner = owner or self.root
        window = tk.Toplevel(owner)
        window.withdraw()
        window.title(f"{self.tr('輸入參數')} - {self.tr(title)}")
        window.resizable(False, False)
        window.transient(owner)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)

        content = ttk.Frame(window, padding=12)
        content.grid(row=0, column=0, sticky="nsew")
        content.columnconfigure(1, weight=1)
        ttk.Label(content, text=self.tr("目前數值")).grid(
            row=0, column=0, sticky="e", padx=(0, 8), pady=(0, 8)
        )
        try:
            initial = format(float(variable.get()), number_format)
        except (ValueError, TypeError, tk.TclError):
            initial = format(float(minimum), number_format)
        input_var = tk.StringVar(value=initial)
        entry = ttk.Entry(content, textvariable=input_var, width=18)
        entry.grid(row=0, column=1, sticky="ew", pady=(0, 8))

        colon = self.tr("：")
        range_text = (
            f"{self.tr('設定範圍')}{colon}{minimum:g}{self.tr(' ～ ')}{maximum:g}"
        )
        if allowed_values:
            rendered = ", ".join(f"{float(value):g}" for value in allowed_values)
            range_text += f"\n{self.tr('拉桿可選值')}{colon}{rendered}"
        elif step:
            range_text += f"\n{self.tr('步進')}{colon}{float(step):g}"
        ttk.Label(
            content,
            text=range_text,
            justify="left",
            wraplength=470,
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        help_frame = ttk.LabelFrame(content, text=self.tr("說明"), padding=8)
        help_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        help_frame.columnconfigure(0, weight=1)
        ttk.Label(
            help_frame,
            text=self.tr(help_text),
            justify="left",
            wraplength=450,
        ).grid(row=0, column=0, sticky="ew")

        actions = ttk.Frame(content)
        actions.grid(row=3, column=0, columnspan=2, pady=(12, 0))

        def apply_value(_event=None):
            try:
                numeric = normalize_slider_input(
                    input_var.get(),
                    minimum,
                    maximum,
                    step=step,
                    allowed_values=allowed_values,
                )
            except (TypeError, ValueError):
                messagebox.showerror(
                    self.tr("設定錯誤"),
                    self.tr("請輸入有效數字。"),
                    parent=window,
                )
                entry.focus_set()
                entry.selection_range(0, "end")
                return
            if setter is None:
                variable.set(format(numeric, number_format))
            else:
                setter(numeric)
            window.destroy()

        ttk.Button(
            actions, text=self.tr("確定"), command=apply_value, width=9
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            actions, text=self.tr("取消"), command=window.destroy, width=9
        ).pack(side="left")
        window.bind("<Return>", apply_value)
        window.bind("<Escape>", lambda _event: window.destroy())
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        window.update_idletasks()
        self._center_child_window(window, width=520)
        window.deiconify()
        entry.focus_set()
        entry.selection_range(0, "end")
        window.grab_set()

    def open_gamepad_test_window(self):
        """Open the non-modal final-output tester in its own GUI process."""
        if self.gamepad_test_process is not None:
            process = self.gamepad_test_process
            if process.poll() is None:
                closing_event = getattr(
                    self, "_gamepad_test_closing_event", None
                )
                if closing_event is not None and closing_event.is_set():
                    self._gamepad_test_reopen_requested = True
                    self._show_gamepad_test_loading_window()
                    self._schedule_gamepad_test_exit_check(process)
                else:
                    self._allow_gamepad_test_foreground(process)
                    try:
                        process.stdin.write(b"show\n")
                        process.stdin.flush()
                    except (
                        AttributeError,
                        BrokenPipeError,
                        OSError,
                        ValueError,
                    ):
                        pass
                return
            self._close_gamepad_test_process(timeout=0.0)
        try:
            test_app = Path(__file__).with_name("gamepad_test_app.py")
            closing_event = threading.Event()
            ready_event = threading.Event()
            self.gamepad_test_process = subprocess.Popen(
                [
                    str(PYTHON_EXE),
                    str(test_app),
                    "--parent-pipe",
                    "--language",
                    self.language,
                ],
                cwd=str(test_app.parent),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            process = self.gamepad_test_process
            self._gamepad_test_closing_event = closing_event
            self._gamepad_test_ready_event = ready_event
            stderr_lines = getattr(
                self, "_gamepad_test_stderr_lines", None
            )
            if stderr_lines is None:
                stderr_lines = deque(maxlen=100)
                self._gamepad_test_stderr_lines = stderr_lines
            else:
                stderr_lines.clear()
            self._gamepad_test_reopen_requested = False
            self._gamepad_test_stderr_thread = threading.Thread(
                target=self._drain_gamepad_test_stderr,
                args=(process, stderr_lines),
                daemon=True,
                name="GamepadTestStderr",
            )
            self._gamepad_test_stderr_thread.start()
            threading.Thread(
                target=self._watch_gamepad_test_lifecycle,
                args=(process, closing_event, ready_event),
                daemon=True,
                name="GamepadTestLifecycle",
            ).start()
            self._show_gamepad_test_loading_window()
            self._gamepad_test_startup_job = self.root.after(
                25,
                lambda target=process, event=ready_event:
                self._check_gamepad_test_startup(target, event),
            )
        except (OSError, RuntimeError, tk.TclError) as exc:
            self._close_gamepad_test_loading_window()
            messagebox.showerror(
                self.tr("手把測試無法開啟"),
                self.tr("無法讀取 Windows 手把介面。")
                + f"\n\n{exc}",
                parent=self.root,
            )

    @staticmethod
    def _allow_gamepad_test_foreground(process):
        """Transfer this user-initiated foreground request to the tester."""
        try:
            allow_foreground = ctypes.windll.user32.AllowSetForegroundWindow
            allow_foreground.argtypes = (ctypes.c_uint32,)
            allow_foreground.restype = ctypes.c_int
            return bool(allow_foreground(int(process.pid)))
        except (
            AttributeError,
            OSError,
            TypeError,
            ValueError,
        ):
            return False

    @staticmethod
    def _watch_gamepad_test_lifecycle(
        process, closing_event, ready_event=None
    ):
        """Receive lifecycle notifications without blocking Tk's event loop."""
        try:
            while True:
                message = process.stdout.readline()
                if not message:
                    return
                message = message.strip().lower()
                if message == b"ready" and ready_event is not None:
                    ready_event.set()
                elif message == b"closing":
                    closing_event.set()
        except (AttributeError, OSError, ValueError):
            return

    @staticmethod
    def _drain_gamepad_test_stderr(process, lines):
        """Continuously drain tester diagnostics without mixing its stdout IPC."""
        try:
            while True:
                line = process.stderr.readline()
                if not line:
                    return
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="replace")
                elif not isinstance(line, str):
                    return
                lines.append(line.rstrip())
        except (AttributeError, OSError, ValueError):
            return

    def _show_gamepad_test_loading_window(self):
        current = getattr(self, "_gamepad_test_loading_window", None)
        if current is not None:
            try:
                if current.winfo_exists():
                    current.lift()
                    return
            except (AttributeError, tk.TclError):
                pass
        self._close_gamepad_test_loading_window()
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title(self.tr("手把測試程式初始化中"))
        window.resizable(False, False)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", lambda: None)
        content = ttk.Frame(window, padding=(18, 16))
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=self.tr("正在初始化手把測試程式，請稍候…"),
            anchor="center",
        ).pack(fill="x")
        progress = ttk.Progressbar(
            content,
            mode="indeterminate",
            length=260,
        )
        progress.pack(fill="x", pady=(12, 0))
        progress.start(12)
        self._gamepad_test_loading_window = window
        window.update_idletasks()
        self._center_child_window(window, width=330)
        window.deiconify()

    def _close_gamepad_test_loading_window(self):
        window = getattr(self, "_gamepad_test_loading_window", None)
        self._gamepad_test_loading_window = None
        if window is None:
            return
        try:
            if window.winfo_exists():
                window.destroy()
        except (AttributeError, tk.TclError):
            pass

    def _schedule_gamepad_test_exit_check(self, process):
        if getattr(self, "_gamepad_test_exit_job", None) is not None:
            return
        try:
            self._gamepad_test_exit_job = self.root.after(
                25,
                lambda target=process:
                self._check_gamepad_test_exit(target),
            )
        except tk.TclError:
            self._gamepad_test_exit_job = None

    def _check_gamepad_test_exit(self, process):
        """Reopen after a close-time click once the old process has exited."""
        self._gamepad_test_exit_job = None
        if process is not self.gamepad_test_process:
            return
        if process.poll() is None:
            self._schedule_gamepad_test_exit_check(process)
            return
        reopen = bool(self._gamepad_test_reopen_requested)
        self._gamepad_test_reopen_requested = False
        self._close_gamepad_test_process(
            timeout=0.0,
            keep_loading=reopen,
        )
        if reopen:
            self.open_gamepad_test_window()

    def _check_gamepad_test_startup(self, process, ready_event=None):
        """Surface an early child-process traceback instead of failing silently."""
        self._gamepad_test_startup_job = None
        if process is not self.gamepad_test_process:
            return
        if ready_event is None:
            ready_event = getattr(self, "_gamepad_test_ready_event", None)
        if ready_event is not None and ready_event.is_set():
            self._close_gamepad_test_loading_window()
            return
        return_code = process.poll()
        if return_code is None:
            self._gamepad_test_startup_job = self.root.after(
                25,
                lambda target=process, event=ready_event:
                self._check_gamepad_test_startup(target, event),
            )
            return
        self._close_gamepad_test_loading_window()
        stderr_thread = getattr(
            self, "_gamepad_test_stderr_thread", None
        )
        if stderr_thread is not None:
            stderr_thread.join(timeout=0.2)
        detail = "\n".join(
            getattr(self, "_gamepad_test_stderr_lines", ())
        ).strip()
        self._close_gamepad_test_process(timeout=0.0)
        if return_code == 0:
            return
        if len(detail) > 1800:
            detail = detail[-1800:]
        message = self.tr("無法讀取 Windows 手把介面。")
        if detail:
            message += f"\n\n{detail}"
        messagebox.showerror(
            self.tr("手把測試無法開啟"),
            message,
            parent=self.root,
        )

    def _close_gamepad_test_process(
        self,
        timeout=1.5,
        *,
        keep_loading=False,
    ):
        """Ask the tester to stop rumble and exit before forced termination."""
        process = self.gamepad_test_process
        stderr_thread = getattr(
            self, "_gamepad_test_stderr_thread", None
        )
        if not keep_loading:
            self._close_gamepad_test_loading_window()
        if process is None:
            return True
        if process.poll() is None:
            try:
                process.stdin.write(b"close\n")
                process.stdin.flush()
            except (AttributeError, BrokenPipeError, OSError, ValueError):
                pass
            try:
                timeout = max(0.0, float(timeout))
                try:
                    process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    closing_event = getattr(self, "_gamepad_test_closing_event", None)
                    if timeout == 0.0 or closing_event is None or not closing_event.is_set():
                        raise
                    # A responsive child may still be restoring its display mode.
                    process.wait(timeout=sum(DISPLAY_RESTORE_RETRY_MS) / 1000)
            except subprocess.TimeoutExpired:
                try:
                    process.terminate()
                    process.wait(timeout=0.5)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        process.kill()
                        process.wait(timeout=0.5)
                    except (OSError, subprocess.TimeoutExpired):
                        closing_event = getattr(
                            self, "_gamepad_test_closing_event", None
                        )
                        if closing_event is None:
                            closing_event = threading.Event()
                            self._gamepad_test_closing_event = closing_event
                        closing_event.set()
                        # Keep the process and pipe references until a later
                        # poll confirms exit; otherwise a rare native hang
                        # becomes an untracked orphan.
                        self._schedule_gamepad_test_exit_check(process)
                        return False
        if self.gamepad_test_process is process:
            self.gamepad_test_process = None
        self._gamepad_test_closing_event = None
        self._gamepad_test_ready_event = None
        self._gamepad_test_stderr_thread = None
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                stream.close()
            except (AttributeError, OSError, ValueError):
                pass
        if (
            stderr_thread is not None
            and stderr_thread is not threading.current_thread()
        ):
            stderr_thread.join(timeout=0.2)
        return True

    def _center_child_window(self, window, width=None, height=None):
        """Place a modal over the current settings window, clamped on-screen."""
        self.root.update_idletasks()
        window.update_idletasks()
        width = int(width or window.winfo_reqwidth())
        height = int(height or window.winfo_reqheight())
        work_x, work_y, work_width, work_height = self.get_work_area()
        # Keep large editors usable at 1280x720 without covering the taskbar.
        width = min(width, max(200, work_width - 20))
        height = min(height, max(180, work_height - 35))
        # Centre against the visible client area. winfo_req* can be wider than
        # the adaptive window and previously shifted every dialog to one side.
        parent_width = max(1, int(self.root.winfo_width()))
        parent_height = max(1, int(self.root.winfo_height()))
        if parent_width <= 1:
            parent_width = max(1, int(self.root.winfo_reqwidth()))
        if parent_height <= 1:
            parent_height = max(1, int(self.root.winfo_reqheight()))
        x = self.root.winfo_rootx() + (parent_width - width) // 2
        y = self.root.winfo_rooty() + (parent_height - height) // 2
        x = max(work_x, min(x, work_x + work_width - width))
        y = max(work_y, min(y, work_y + work_height - height))
        window.geometry(f"{width}x{height}+{x}+{y}")

    def _mapping_layer_editor_width(self):
        """Match the editor to the visible settings window, not its request."""
        width = max(1, int(self.root.winfo_width()))
        if width <= 1:
            width = max(1, int(self.root.winfo_reqwidth()))
        return width

    def _register_modal_window(self, window):
        """Track a transient dialog without changing Windows window styles."""
        if window in self._modal_windows:
            return
        self._modal_windows.append(window)

        def cleanup(event):
            if event.widget is not window:
                return
            try:
                self._modal_windows.remove(window)
            except ValueError:
                pass
            self.root.after_idle(self._restore_active_modal)

        window.bind("<Destroy>", cleanup, add="+")

    def _restore_active_modal(self):
        """Restore only the newest surviving dialog in the modal stack."""
        while self._modal_windows:
            window = self._modal_windows[-1]
            try:
                if not window.winfo_exists():
                    self._modal_windows.pop()
                    continue
                if self.root.state() == "iconic":
                    return
                if window.state() in ("withdrawn", "iconic"):
                    window.deiconify()
                self._clamp_child_to_work_area(window)
                window.grab_set()
                return
            except (tk.TclError, AttributeError):
                self._modal_windows.pop()

    def _on_root_unmap(self, event=None):
        """Release Tk grab while the complete application is minimized."""
        if event is not None and event.widget is not self.root:
            return

        if getattr(self, "_hidden_to_system_tray", False):
            return
        # Minimize (-) stays a normal taskbar minimize; only X hides the
        # window in the notification area (close_to_system_tray).
        try:
            if self.root.state() == "iconic":
                self._root_restore_pending = True
                self._hide_restore_splash()
                # Invalidate a reveal from the previous restore immediately;
                # the delayed check below handles WMs that report iconic late.
                self._begin_root_restore_cycle()
        except tk.TclError:
            pass

        def release_if_iconic():
            try:
                if self.root.state() != "iconic":
                    return
                self._root_restore_pending = True
                self._hide_restore_splash()
                self._begin_root_restore_cycle()
                # The window is hidden only when it is restored: a window
                # hidden while minimized can drop out of Alt+Tab and the
                # taskbar preview.  A restore cut short by this minimize
                # never shows the window again, so do it here.
                self._reveal_root_if_still_hidden()
                self._install_restore_hook()
                # The restore animation is turned off instead, since it
                # would replay the picture taken at minimize before the
                # restore artwork covers the window.
                self._disable_root_restore_animation()
                release_grab(self.root)
            except (tk.TclError, AttributeError):
                pass

        self.root.after(30, release_if_iconic)

    def _on_root_map(self, event=None):
        """Repaint the root first, then restore owned windows and Z-order."""
        if event is not None and event.widget is not self.root:
            return

        self._remove_restore_hook()
        # A window the restore hook has hidden always needs the reveal below.
        restoring = bool(self._root_restore_pending or self._root_restore_cloaked)
        if restoring:
            # Keep the mapped window out of the desktop picture until its
            # complete Tk child tree has painted.  DWM can otherwise present
            # the black backing surface while the large embedded Canvas/Frame
            # hierarchy draws its first restore paint.
            self._hide_root_until_restore_painted()
            # Register the artwork before scheduling any idle paint. Creating
            # the Toplevel flushes idle layout work, so reversing these two
            # steps can let a fast reveal callback run before the artwork has
            # been stored and leave it orphaned on screen.
            generation = self._begin_root_restore_cycle()
            self._show_restore_splash(generation)
            self._schedule_root_restore_repaint(generation)
            self.root.after(120, self._clear_root_topmost)
        else:
            self._enable_root_restore_animation()
            self.root.after_idle(self._clear_root_topmost)

        # The first size request can run before Tk maps the root.  Retry it
        # exactly once after the initial Map, never on later restore cycles.
        if not self._main_window_positioned:
            self.request_adaptive_window_update()
        self.root.after(80, self._restore_windows_after_root_map)

    def _hide_root_until_restore_painted(self):
        """Hide the unpainted DWM backing surface during taskbar restore."""
        if sys.platform != "win32" or self._root_restore_cloaked:
            return
        # Cloaking keeps the window's styles. Making it transparent instead
        # would add WS_EX_LAYERED, and removing that again at full opacity
        # throws the painted contents away, so the window would still show
        # black and repaint after it appears.
        self._root_restore_cloaked = self._set_root_cloaked(True)

    def _set_root_cloaked(self, cloaked):
        """Leave the root out of DWM composition, or put it back."""
        return self._set_root_dwm_flag(13, cloaked)  # DWMWA_CLOAK

    def _install_restore_hook(self):
        """Hide the minimized root just before Windows shows it again.

        <Map> arrives a few milliseconds after Windows has shown the window
        with its old picture, which is long enough to be seen as a flash.
        """
        if (
            sys.platform != "win32"
            or getattr(self, "_restore_hook", None) is not None
        ):
            return
        try:
            hwnd = self._root_frame_hwnd()

            def hide_before_restore():
                # Runs inside Windows' restore, so it must not call Tk.
                if not self._root_restore_cloaked:
                    self._root_restore_cloaked = self._set_root_dwm_flag(
                        13, True, hwnd  # DWMWA_CLOAK
                    )

            self._restore_hook = RestoreHook(hwnd, hide_before_restore)
        except (tk.TclError, AttributeError, OSError, TypeError, ValueError):
            # Without the hook, <Map> still hides the window, only later.
            self._restore_hook = None
            return
        self._watch_restore_hook(self._restore_hook)

    def _watch_restore_hook(self, hook, was_hidden=False):
        """Show the root again if the hook hid it but <Map> never came.

        Windows can still give up a restore after the hook has run. The hook
        cannot use Tk, so look from here until <Map> removes the hook. Only
        a window found hidden twice in a row is shown, which leaves a restore
        that is just starting alone.
        """
        if getattr(self, "_restore_hook", None) is not hook:
            return
        hidden = self._root_restore_cloaked
        if hidden and was_hidden:
            self._reveal_root_if_still_hidden()
            hidden = False
        try:
            self.root.after(
                1000, lambda: self._watch_restore_hook(hook, hidden)
            )
        except (tk.TclError, AttributeError):
            pass

    def _remove_restore_hook(self):
        hook = getattr(self, "_restore_hook", None)
        self._restore_hook = None
        if hook is not None:
            hook.close()

    def _root_frame_hwnd(self):
        frame_id = str(self.root.frame()).strip()
        return int(frame_id, 0) if frame_id else int(self.root.winfo_id())

    def _disable_root_restore_animation(self):
        """Skip the restore animation of the minimized root."""
        if sys.platform != "win32" or self._root_restore_animation_off:
            return
        # DWMWA_TRANSITIONS_FORCEDISABLED
        self._root_restore_animation_off = self._set_root_dwm_flag(3, True)

    def _enable_root_restore_animation(self):
        """Give the root its minimize animation back."""
        if not self._root_restore_animation_off:
            return
        self._root_restore_animation_off = False
        self._set_root_dwm_flag(3, False)

    def _set_root_dwm_flag(self, attribute, enabled, hwnd=None):
        """Set an on/off DWM window attribute of the root frame."""
        try:
            if hwnd is None:
                hwnd = self._root_frame_hwnd()
            set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
            set_attribute.argtypes = (
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.c_void_p,
                ctypes.c_uint,
            )
            set_attribute.restype = ctypes.c_long
            value = ctypes.c_int(1 if enabled else 0)
            result = set_attribute(
                ctypes.c_void_p(hwnd),
                attribute,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            return result == 0
        except (tk.TclError, AttributeError, OSError, TypeError, ValueError):
            return False

    def _draw_queued_exposes(self):
        """Draw the parts Windows asked Tk to repaint, before returning.

        update_idletasks alone does not handle the queued Expose events, so
        the drawing they cause would otherwise only happen once the window
        is already visible again. Window events and idle drawing take turns
        until both are done, since drawing can queue more window events.
        Timers and file events are left for the main loop.
        """
        flags = (
            _tkinter.WINDOW_EVENTS | _tkinter.IDLE_EVENTS | _tkinter.DONT_WAIT
        )
        try:
            for _ in range(20000):
                if not self.root.tk.dooneevent(flags):
                    break
        except (tk.TclError, AttributeError):
            pass

    def _show_root_after_restore_painted(self, generation=None):
        """Reveal the root only after its restore paint has been drawn."""
        if (
            generation is not None
            and generation != self._root_restore_generation
        ):
            return
        self._root_restore_show_job = None
        self._draw_queued_exposes()
        # An event handled above may have started a newer restore, which
        # then reveals the window itself.
        if (
            generation is not None
            and generation != self._root_restore_generation
        ):
            return
        if self._root_restore_cloaked:
            self._root_restore_cloaked = False
            self._set_root_cloaked(False)
        self._enable_root_restore_animation()
        self._flush_dwm_composition()
        # The completed root is now composed behind the topmost artwork.
        # Only the matching restore generation may remove that artwork.
        self._hide_restore_splash(generation)

    def _show_restore_splash(self, generation):
        """Cover a taskbar restore until the complete root has repainted."""
        self._hide_restore_splash()
        try:
            self._restore_splash = StartupOverlay(
                self.root,
                language=self.language,
            )
            self._restore_splash_generation = generation
        except (tk.TclError, OSError, ValueError):
            self._restore_splash = None
            self._restore_splash_generation = None

    def _hide_restore_splash(self, generation=None):
        """Destroy only the artwork owned by the requested restore cycle."""
        current_generation = getattr(
            self, "_restore_splash_generation", None
        )
        if generation is not None and generation != current_generation:
            return
        splash = getattr(self, "_restore_splash", None)
        self._restore_splash = None
        self._restore_splash_generation = None
        if splash is not None:
            splash.destroy()

    def _begin_root_restore_cycle(self):
        """Invalidate old restore callbacks and return a fresh cycle token."""
        self._root_restore_generation += 1
        for attribute in (
            "_root_restore_repaint_job",
            "_root_restore_repaint_retry_job",
            "_root_restore_show_job",
        ):
            job = getattr(self, attribute, None)
            if job is None:
                continue
            try:
                self.root.after_cancel(job)
            except (tk.TclError, AttributeError):
                pass
            setattr(self, attribute, None)
        return self._root_restore_generation

    def _schedule_root_restore_repaint(self, generation=None):
        """Paint twice at idle, flush DWM, and retain a timed safety reveal."""
        if generation is None:
            generation = self._begin_root_restore_cycle()

        def is_current():
            return generation == self._root_restore_generation

        def reveal_completed_frame():
            if not is_current():
                return
            fallback_job = self._root_restore_show_job
            self._root_restore_show_job = None
            if fallback_job is not None:
                try:
                    self.root.after_cancel(fallback_job)
                except (tk.TclError, AttributeError):
                    pass
            self._show_root_after_restore_painted(generation)

        def safety_reveal():
            if not is_current():
                return
            self._root_restore_show_job = None
            self._show_root_after_restore_painted(generation)

        def first_pass():
            if not is_current():
                return
            self._root_restore_repaint_job = None
            self._repaint_root_after_restore()
            try:
                self._root_restore_repaint_retry_job = self.root.after_idle(
                    second_pass
                )
            except (tk.TclError, AttributeError):
                self._root_restore_repaint_retry_job = None
                reveal_completed_frame()

        def second_pass():
            if not is_current():
                return
            self._root_restore_repaint_retry_job = None
            reveal_completed_frame()

        try:
            # This is only a scheduling/driver fallback.  Normal restores reveal
            # immediately after synchronous repaint plus DwmFlush, without
            # waiting for a guessed number of display frames.
            self._root_restore_show_job = self.root.after(150, safety_reveal)
            self._root_restore_repaint_job = self.root.after_idle(first_pass)
        except (tk.TclError, AttributeError):
            self._root_restore_repaint_job = None
            reveal_completed_frame()
        return generation

    def _repaint_root_after_restore(self):
        """Synchronously repaint the root background and complete child tree."""
        try:
            if self.root.state() != "normal" or not self.root.winfo_ismapped():
                return
            self.root.update_idletasks()
        except tk.TclError:
            return

        if sys.platform != "win32":
            return

        try:
            frame_id = str(self.root.frame()).strip()
            hwnd = int(frame_id, 0) if frame_id else int(self.root.winfo_id())
            user32 = ctypes.windll.user32
            user32.RedrawWindow.argtypes = (
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_uint,
            )
            user32.RedrawWindow.restype = ctypes.c_int
            # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW.
            # The root and Canvas now have an explicit theme background, so an
            # erase pass produces that colour instead of an uninitialised black
            # backing surface.
            user32.RedrawWindow(
                ctypes.c_void_p(hwnd),
                None,
                None,
                0x0001 | 0x0004 | 0x0080 | 0x0100,
            )
        except (tk.TclError, AttributeError, OSError, TypeError, ValueError):
            pass

    def _flush_dwm_composition(self):
        """Wait until DWM has composed the synchronously repainted root."""
        if sys.platform != "win32":
            return
        try:
            dwm_flush = ctypes.windll.dwmapi.DwmFlush
            dwm_flush.argtypes = ()
            dwm_flush.restype = ctypes.c_long
            dwm_flush()
        except (AttributeError, OSError, TypeError, ValueError):
            # RedrawWindow already completed synchronously.  Older systems or
            # unusual desktop sessions can lack a usable DWM API, in which case
            # the safety reveal still guarantees that the window is not hidden.
            pass

    def _clear_root_topmost(self):
        """Explicitly keep the main HWND in the normal, non-topmost band."""
        try:
            if not self.root.winfo_exists():
                return
            # ``frame()`` is the native WM wrapper HWND on Windows; winfo_id()
            # is retained as a fallback for Tk builds that return an empty
            # frame identifier before the first completed map.
            frame_id = str(self.root.frame()).strip()
            hwnd = int(frame_id, 0) if frame_id else int(self.root.winfo_id())
            user32 = ctypes.windll.user32
            get_window_long = getattr(
                user32,
                "GetWindowLongPtrW",
                user32.GetWindowLongW,
            )
            get_window_long.argtypes = (ctypes.c_void_p, ctypes.c_int)
            get_window_long.restype = ctypes.c_ssize_t
            ex_style = int(get_window_long(ctypes.c_void_p(hwnd), -20))
            if not (ex_style & 0x00000008):  # WS_EX_TOPMOST
                return

            user32.SetWindowPos.argtypes = (
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            )
            user32.SetWindowPos.restype = ctypes.c_int
            hwnd_notopmost = ctypes.c_void_p(-2)
            flags = 0x0001 | 0x0002 | 0x0010 | 0x0200
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd), hwnd_notopmost,
                0, 0, 0, 0, flags,
            )
        except (tk.TclError, AttributeError, OSError, TypeError, ValueError):
            pass

    def _clamp_child_to_work_area(self, window):
        """Move a child back on-screen without changing its saved size."""
        try:
            window.update_idletasks()
            width = max(window.winfo_width(), window.winfo_reqwidth(), 1)
            height = max(window.winfo_height(), window.winfo_reqheight(), 1)
            work_x, work_y, work_width, work_height = self.get_work_area()
            x = max(work_x, min(window.winfo_x(), work_x + work_width - width))
            y = max(work_y, min(window.winfo_y(), work_y + work_height - height))
            if x != window.winfo_x() or y != window.winfo_y():
                window.geometry(f"+{x}+{y}")
        except (tk.TclError, AttributeError):
            pass

    def _restore_windows_after_root_map(self):
        """Restore owned windows only after the parent is fully normal again."""
        try:
            if self.root.state() != "normal" or not self.root.winfo_ismapped():
                return
        except tk.TclError:
            return

        if self._root_restore_pending:
            self._root_restore_pending = False
            window = self.stick_zoom_window
            try:
                if window is not None and window.winfo_exists():
                    if window.state() in ("withdrawn", "iconic"):
                        window.deiconify()
                    self._clamp_child_to_work_area(window)
            except (tk.TclError, AttributeError):
                pass
        self._restore_active_modal()

    def _bring_child_to_front(self, window, focus_widget=None):
        """Show a modal above its owner without topmost/toolwindow mutations."""
        self._register_modal_window(window)
        try:
            # transient was assigned before the first map, so Windows does not
            # rebuild the non-client frame after controls have been laid out.
            if window.state() in ("withdrawn", "iconic"):
                window.deiconify()
            if not window.winfo_viewable():
                window.wait_visibility()
            self._clamp_child_to_work_area(window)
            window.grab_set()
            (focus_widget or window).focus_set()
            # focus_set() alone can leave Windows on the window behind it,
            # also when an already open dialog is brought back.
            focus_new_window(window)
        except (tk.TclError, AttributeError):
            pass

    def _ask_mapping_layer_name(self, title, prompt, initial=""):
        """Centered replacement for simpledialog, which can open at (0, 0)."""
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.transient(self.root)
        dialog.title(title)
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=prompt).grid(row=0, column=0, sticky="w")
        value_var = tk.StringVar(value=initial)
        entry = ttk.Entry(frame, textvariable=value_var, width=30)
        entry.grid(row=1, column=0, sticky="ew", pady=(6, 10))
        result = []

        def accept(_event=None):
            result.append(value_var.get())
            dialog.destroy()

        controls = ttk.Frame(frame)
        controls.grid(row=2, column=0, sticky="e")
        ttk.Button(
            controls, text=self.tr("取消"), command=dialog.destroy
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            controls, text=self.tr("確定"), command=accept
        ).pack(side="right")
        dialog.bind("<Return>", accept)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        self._center_child_window(dialog)
        self._bring_child_to_front(dialog, entry)
        entry.selection_range(0, "end")
        self.root.wait_window(dialog)
        return result[0] if result else None

    def _snapshot_main_mapping_layer(self):
        """Copy the currently visible base mappings into one layer payload."""
        sticks = {}
        for side in ("LEFT", "RIGHT"):
            custom = self.stick_direction_custom_deadzone_vars[side].get()
            sticks[side.lower()] = {
                "mode": self.stick_direction_mode_vars[side].get(),
                "direction_deadzone": self.stick_direction_deadzone_vars[side].get(),
                "trigger_threshold": self.stick_direction_trigger_vars[side].get(),
                "release_threshold": self.stick_direction_release_vars[side].get(),
                "mouse_speed": self.stick_mouse_speed_vars[side].get(),
                "mouse_deadzone": self.stick_mouse_deadzone_vars[side].get(),
                "analog_direction": self.stick_analog_direction_vars[side].get(),
                **{
                    direction.lower(): variable.get()
                    for direction, variable in self.stick_direction_vars[side].items()
                },
            }
            if custom:
                sticks[side.lower()][CUSTOM_DEADZONE_KEY] = custom
        return {
            "buttons": {
                name.lower(): variable.get()
                for name, variable in self.button_vars.items()
            },
            "stick_left": sticks["left"],
            "stick_right": sticks["right"],
        }

    def add_mapping_layer(self):
        name = self._ask_mapping_layer_name(
            self.tr("新增映射層"), self.tr("映射層名稱：")
        )
        if not name or not name.strip():
            return
        try:
            name = self._unique_mapping_layer_name(name)
        except ValueError as exc:
            messagebox.showerror(
                self.tr("無法新增映射層"), self.tr(str(exc)), parent=self.root
            )
            return
        snapshot = self._snapshot_main_mapping_layer()
        self.mapping_layers.append({
            "id": uuid.uuid4().hex,
            "name": name,
            "enabled": True,
            "activation_buttons": ["GL"] if "GL" in SWITCH_BUTTONS else [],
            "mode": "HOLD",
            **snapshot,
        })
        self.persist_mapping_layer_files()
        self.refresh_mapping_layer_rows()

    def refresh_mapping_layer_rows(self):
        host = getattr(self, "mapping_layers_list_frame", None)
        if host is None:
            return
        for child in host.winfo_children():
            child.destroy()
        if not self.mapping_layers:
            empty_label = ttk.Label(
                host,
                text=self.tr(
                    "尚未建立映射層。\n\n"
                    "新增後可用單鍵或複合鍵，以「按住／切換」方式套用另一組映射。\n"
                    "映射內容由所有方案共用；啟用狀態與排列順序會隨方案保存。\n"
                    "完成編輯後按「儲存/套用」，才會寫入方案並套用至連線。"
                ),
                anchor="w",
                justify="left",
                wraplength=280,
            )
            empty_label.grid(row=0, column=0, sticky="ew", padx=10, pady=25)
            handler = getattr(self, "_mapping_layers_mousewheel_handler", None)
            if handler is not None:
                empty_label.bind("<MouseWheel>", handler)
            host.columnconfigure(0, weight=1)
            return

        for index, layer in enumerate(self.mapping_layers):
            card = ttk.LabelFrame(host, padding=(5, 4))
            card.grid(row=index, column=0, sticky="ew", padx=2, pady=3)
            host.columnconfigure(0, weight=1)

            # Both rows share one grid so their columns line up:
            #   [✓] [name ........] [activation] [mode]
            #   [↑] [↓] [編輯]      [重新命名]    [刪除]
            # The activation button sits over 重新命名 and the mode box over
            # 刪除, at the same visible edges.
            top_row = bottom_row = ttk.Frame(card)
            top_row.grid(row=0, column=0, sticky="ew")
            for column in range(2, 5):
                top_row.columnconfigure(
                    column, weight=1, uniform="layer_action"
                )
            card.columnconfigure(0, weight=1)

            enabled_var = tk.BooleanVar(value=layer.get("enabled", True))
            # takefocus=False: a text-less checkbox otherwise draws its dotted
            # focus box as a stray mark beside the tick after being clicked.
            enabled = ttk.Checkbutton(top_row, variable=enabled_var, takefocus=False)
            enabled.grid(row=0, column=0, sticky="w", padx=(0, 2))
            mode_labels = (self.tr("按住"), self.tr("切換"))
            mode_width = max(4, max(len(label) for label in mode_labels))
            full_name = layer.get("name", f"Layer {index + 1}")
            # width=1 keeps the name from widening the shared columns; the
            # text is shortened with "…" to whatever width it is given.
            name_label = ttk.Label(
                top_row, text=full_name, anchor="w", width=1
            )
            name_label.grid(
                row=0, column=1, columnspan=2, sticky="ew", padx=(0, 3)
            )

            def fit_layer_name(event, label=name_label, text=full_name):
                font = tkfont.Font(
                    root=label,
                    font=label.cget("font")
                    or ttk.Style(label).lookup("TLabel", "font")
                    or "TkDefaultFont"
                )
                available = max(0, event.width - 2)
                shown = text
                if font.measure(shown) > available:
                    while shown and font.measure(shown + "…") > available:
                        shown = shown[:-1]
                    shown += "…"
                if label.cget("text") != shown:
                    label.configure(text=shown)

            name_label.bind("<Configure>", fit_layer_name, add="+")
            full_activation_text = (
                "+".join(layer.get("activation_buttons", ()))
                or self.tr("未設定")
            )
            activation_text = full_activation_text
            if len(activation_text) > 9:
                activation_text = activation_text[:8] + "…"
            activation_button = ttk.Button(
                top_row,
                text=activation_text,
                width=9,
                command=lambda i=index: self.edit_mapping_layer_activation(i),
            )
            activation_button.grid(row=0, column=3, sticky="ew", padx=1)
            if activation_text != full_activation_text:
                # Shortened with "…": hovering shows every activation key.
                self.bind_help_tooltip(activation_button, full_activation_text)
            mode_display = {
                "HOLD": self.tr("按住"),
                "TOGGLE": self.tr("切換"),
            }
            mode_value = {
                display: value for value, display in mode_display.items()
            }
            mode_var = tk.StringVar(
                value=mode_display.get(layer.get("mode", "HOLD"), self.tr("按住"))
            )
            mode_combo = ttk.Combobox(
                top_row,
                textvariable=mode_var,
                values=mode_labels,
                state="readonly",
                width=mode_width,
            )
            # Buttons draw 1 px inside their box and use padx=1; the combobox
            # draws to its edge, so padx=2 puts it on the same visible edges.
            mode_combo.grid(row=0, column=4, sticky="ew", padx=2)

            def update_enabled(*_args, item=layer, var=enabled_var):
                item["enabled"] = bool(var.get())
                self.persist_mapping_layer_files()

            enabled_trace = enabled_var.trace_add("write", update_enabled)

            def release_enabled_trace(
                event, widget=enabled, var=enabled_var, trace=enabled_trace
            ):
                if event.widget is widget:
                    var.trace_remove("write", trace)

            enabled.bind("<Destroy>", release_enabled_trace, add="+")
            def update_mode(
                _event, item=layer, var=mode_var, reverse=mode_value
            ):
                item["mode"] = reverse.get(var.get(), "HOLD")
                self.persist_mapping_layer_files()

            mode_combo.bind("<<ComboboxSelected>>", update_mode)
            actions = (
                ("↑", 0, 2, lambda i=index: self.move_mapping_layer(i, -1)),
                ("↓", 1, 2, lambda i=index: self.move_mapping_layer(i, 1)),
                (self.tr("編輯"), 2, 5, lambda i=index: self.edit_mapping_layer(i)),
                (self.tr("重新命名"), 3, 5, lambda i=index: self.rename_mapping_layer(i)),
                (self.tr("刪除"), 4, 5, lambda i=index: self.delete_mapping_layer(i)),
            )
            for action_index, (text, column, width, command) in enumerate(actions):
                button = ttk.Button(
                    bottom_row, text=text, width=width, command=command
                )
                button.grid(
                    row=1,
                    column=column,
                    sticky="ew",
                    padx=1,
                    pady=(1, 0),
                )
                if (action_index == 0 and index == 0) or (
                    action_index == 1 and index == len(self.mapping_layers) - 1
                ):
                    button.configure(state="disabled")

        # Tk mouse-wheel events follow bindtags rather than the widget-parent
        # hierarchy. Bind every row child so wheel input over labels/buttons
        # cannot leak to the main-page canvas and move the whole section.
        handler = getattr(self, "_mapping_layers_mousewheel_handler", None)
        if handler is not None:
            pending = list(host.winfo_children())
            while pending:
                widget = pending.pop()
                widget.bind("<MouseWheel>", handler, add="+")
                pending.extend(widget.winfo_children())

    def move_mapping_layer(self, index, delta):
        target = index + delta
        if not 0 <= target < len(self.mapping_layers):
            return
        self.mapping_layers[index], self.mapping_layers[target] = (
            self.mapping_layers[target], self.mapping_layers[index]
        )
        self.persist_mapping_layer_files()
        self.refresh_mapping_layer_rows()

    def rename_mapping_layer(self, index):
        original = json.loads(json.dumps(self.mapping_layers[index]))
        name = self._ask_mapping_layer_name(
            self.tr("重新命名映射層"),
            self.tr("新名稱："),
            initial=original.get("name", ""),
        )
        if name and name.strip():
            target = self._mapping_layer_editor_target(original, self.root)
            if target is None:
                return
            current_index, layer = target
            try:
                layer["name"] = self._unique_mapping_layer_name(
                    name, exclude_index=current_index
                )
            except ValueError as exc:
                messagebox.showerror(
                    self.tr("無法重新命名映射層"),
                    self.tr(str(exc)),
                    parent=self.root,
                )
                return
            self.persist_mapping_layer_files()
            self.refresh_mapping_layer_rows()

    def delete_mapping_layer(self, index):
        original = json.loads(json.dumps(self.mapping_layers[index]))
        if messagebox.askyesno(
            self.tr("刪除映射層"),
            self.tr("確定刪除映射層：")
            + original.get("name", "")
            + self.tr("？"),
            parent=self.root,
        ):
            target = self._mapping_layer_editor_target(original, self.root)
            if target is None:
                return
            current_index, _layer = target
            del self.mapping_layers[current_index]
            self.persist_mapping_layer_files()
            self.refresh_mapping_layer_rows()

    def _mapping_layer_editor_target(self, original, dialog):
        """Find the same unchanged layer after a directory reload or reorder."""
        layer_id = original.get("id")
        matches = [
            (index, layer) for index, layer in enumerate(self.mapping_layers)
            if layer_id and layer.get("id") == layer_id
        ]
        if len(matches) == 1 and matches[0][1] == original:
            return matches[0]
        messagebox.showwarning(
            self.tr("映射層已變更"),
            self.tr("此映射層已被變更或刪除。請重新開啟此操作後再試。"),
            parent=dialog,
        )
        return None

    def edit_mapping_layer_activation(self, index):
        original = json.loads(json.dumps(self.mapping_layers[index]))
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.transient(self.root)
        dialog.title(self.tr("啟用按鍵"))
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame, text=self.tr("可選多個實體按鍵；必須全部按下才會啟用。")
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        # Reuse the gyro activation selector's exact physical-button order so
        # both multi-button dialogs stay visually and behaviorally consistent.
        names = list(self.gyro_activation_button_options)
        selected = set(original.get("activation_buttons", ()))
        variables = {}
        for item_index, name in enumerate(names):
            variable = tk.BooleanVar(value=name in selected)
            variables[name] = variable
            ttk.Checkbutton(frame, text=name, variable=variable).grid(
                row=1 + item_index // 4,
                column=item_index % 4,
                sticky="w",
                padx=6,
                pady=3,
            )

        def accept():
            chosen = [name for name in names if variables[name].get()]
            if not chosen:
                messagebox.showwarning(
                    self.tr("啟用按鍵"),
                    self.tr("請至少選擇一個按鍵。"),
                    parent=dialog,
                )
                return
            target = self._mapping_layer_editor_target(original, dialog)
            if target is None:
                return
            _current_index, layer = target
            layer["activation_buttons"] = chosen
            self.persist_mapping_layer_files()
            dialog.destroy()
            self.refresh_mapping_layer_rows()

        controls = ttk.Frame(frame)
        controls.grid(
            row=2 + (len(names) - 1) // 4,
            column=0,
            columnspan=4,
            sticky="e",
            pady=(10, 0),
        )
        ttk.Button(controls, text=self.tr("取消"), command=dialog.destroy).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(controls, text=self.tr("確定"), command=accept).pack(side="right")
        self._center_child_window(dialog)
        self._bring_child_to_front(dialog)

    def edit_mapping_layer(self, index):
        """Open a complete button/stick-direction editor for one layer."""
        original = json.loads(json.dumps(self.mapping_layers[index]))
        working = json.loads(json.dumps(original))
        layer_defaults = load_config(DEFAULT_CONFIG_PATH)
        default_buttons = dict(layer_defaults.items("buttons"))
        default_sticks = {
            side: dict(layer_defaults.items(f"stick_direction_{side}"))
            for side in ("left", "right")
        }
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.transient(self.root)
        dialog.title(
            f"{self.tr('編輯映射層')} - {working.get('name', '')}"
        )
        dialog.resizable(False, False)
        editor_traces = []

        def release_editor_traces(event):
            if event.widget is not dialog:
                return
            for variable, trace_id in editor_traces:
                try:
                    variable.trace_remove("write", trace_id)
                except tk.TclError:
                    pass
            editor_traces.clear()

        dialog.bind("<Destroy>", release_editor_traces, add="+")
        # Keep this editor owned by the settings window so it cannot fall
        # behind a parent that is blocked by its modal grab.

        def bind_editor_parameter_reset(
            widget, variable, default_value, after_reset=None, setter=None
        ):
            """Give a layer-editor control the same one-value reset menu."""
            apply_value = variable.set if setter is None else setter
            saved_value = variable.get()

            def show_menu(event):
                menu = tk.Menu(dialog, tearoff=False)

                def reset_value(value):
                    apply_value(value)
                    if after_reset is not None:
                        after_reset()

                menu.add_command(
                    label=self.tr("還原上次儲存"),
                    command=lambda: reset_value(saved_value),
                )
                menu.add_separator()
                menu.add_command(
                    label=self.tr("還原系統預設"),
                    command=lambda: reset_value(default_value),
                )
                try:
                    menu.tk_popup(event.x_root, event.y_root)
                finally:
                    menu.grab_release()
                return "break"

            widget.bind("<Button-3>", show_menu)

        # The action row stays outside this canvas. At 1080p the natural body
        # fits without a scrollbar; at 720p only this 1:1 mapping area scrolls.
        content_host = ttk.Frame(dialog)
        content_host.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        content_host.rowconfigure(0, weight=1)
        content_host.columnconfigure(0, weight=1)
        editor_canvas = tk.Canvas(
            content_host,
            width=1,
            height=1,
            highlightthickness=0,
            borderwidth=0,
        )
        editor_scrollbar = ttk.Scrollbar(
            content_host, orient="vertical", command=editor_canvas.yview
        )
        editor_canvas.configure(yscrollcommand=editor_scrollbar.set)
        editor_canvas.grid(row=0, column=0, sticky="nsew")

        # A fixed uniform grid guarantees a true 1:1 split. Panedwindow used
        # each child's requested width and made the stick side visibly wider.
        body = ttk.Frame(editor_canvas)
        body_window = editor_canvas.create_window(
            (0, 0), window=body, anchor="nw"
        )
        body.rowconfigure(0, weight=1)
        # The stick grid needs slightly more minimum width than the simple
        # button list. Do not force a 1:1 split that widens the whole dialog.
        body.columnconfigure(0, weight=44)
        body.columnconfigure(1, weight=56)

        def refresh_editor_scrollregion(_event=None):
            editor_canvas.configure(scrollregion=editor_canvas.bbox("all"))
            needs_scroll = body.winfo_reqheight() > editor_canvas.winfo_height() + 1
            if needs_scroll:
                editor_scrollbar.grid(row=0, column=1, sticky="ns")
            else:
                editor_scrollbar.grid_remove()
                editor_canvas.yview_moveto(0.0)

        def resize_editor_body(event):
            editor_canvas.itemconfigure(body_window, width=event.width)
            dialog.after_idle(refresh_editor_scrollregion)

        body.bind("<Configure>", refresh_editor_scrollregion)
        editor_canvas.bind("<Configure>", resize_editor_body)
        dialog.bind(
            "<MouseWheel>",
            lambda event: editor_canvas.yview_scroll(
                -1 if event.delta > 0 else 1, "units"
            ),
        )
        button_panel = ttk.LabelFrame(body, text=self.tr("按鍵映射"), padding=6)
        stick_panel = ttk.LabelFrame(
            body, text=self.tr("搖桿方向映射"), padding=6
        )
        button_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        stick_panel.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        # At 1080p the complete mapping is visible. Low-height displays use
        # the outer editor canvas instead of a nested left-side scrollbar.
        button_inner = ttk.Frame(button_panel)
        button_inner.pack(fill="both", expand=True)
        ttk.Label(button_inner, text="Switch 2 Pro", anchor="e").grid(
            row=0, column=0, sticky="e", padx=(0, 8), pady=(0, 5)
        )
        ttk.Label(button_inner, text="XInput", anchor="w").grid(
            row=0, column=1, sticky="w", pady=(0, 5)
        )
        button_vars = {}
        for row, name in enumerate(self.button_vars, start=1):
            key = name.lower()
            variable = tk.StringVar(value=working["buttons"].get(key, "NONE"))
            self._track_custom_mapping_variable(
                variable
            )
            editor_traces.append((variable, variable._s2p_custom_mapping_trace))
            button_vars[key] = variable
            ttk.Label(
                button_inner, text=f"{name}  →", width=10, anchor="e"
            ).grid(
                row=row, column=0, padx=(0, 5), pady=3
            )
            combo = MappingCombobox(
                button_inner,
                textvariable=variable,
                values=self.button_options,
                formatter=self.mapping_target_label,
                state="readonly",
                width=22,
            )
            combo.grid(row=row, column=1, sticky="ew", pady=3)
            bind_editor_parameter_reset(
                combo,
                variable,
                default_buttons.get(key, "NONE").upper(),
            )
            combo.bind(
                "<<ComboboxSelected>>",
                lambda _event, var=variable: self.open_custom_mapping(
                    var, mouse_mode="buttons"
                ),
            )
        button_inner.columnconfigure(1, weight=1)

        stick_stack = ttk.Frame(stick_panel)
        stick_stack.pack(fill="both", expand=True)
        stick_stack.columnconfigure(0, weight=1)
        stick_stack.rowconfigure(0, weight=1, uniform="layer_stick_half")
        stick_stack.rowconfigure(1, weight=1, uniform="layer_stick_half")
        stick_vars = {}
        stick_mode_display_vars = {}
        stick_mode_updaters = {}
        stick_value_snappers = {}
        direction_layout = (
            ("UP_LEFT", "↖", 0, 0, True),
            ("UP", "↑", 0, 1, False),
            ("UP_RIGHT", "↗", 0, 2, True),
            ("LEFT", "←", 1, 0, False),
            ("RIGHT", "→", 1, 2, False),
            ("DOWN_LEFT", "↙", 2, 0, True),
            ("DOWN", "↓", 2, 1, False),
            ("DOWN_RIGHT", "↘", 2, 2, True),
        )
        for side_index, side in enumerate(("LEFT", "RIGHT")):
            page = ttk.LabelFrame(
                stick_stack,
                text=self.tr("左搖桿" if side == "LEFT" else "右搖桿"),
                padding=4,
            )
            page.grid(
                row=side_index,
                column=0,
                sticky="nsew",
                pady=(0, 3) if side_index == 0 else (3, 0),
            )
            source = working[f"stick_{side.lower()}"]
            default_source = default_sticks[side.lower()]
            mode_values = ["4WAY", "8WAY"]
            mode_values.append("映射為右搖桿" if side == "LEFT" else "映射為左搖桿")
            mode_values.append("映射為滑鼠")
            mode_values.extend((
                "MOUSE_WHEEL_LINEAR",
                "XINPUT_LT_LINEAR",
                "XINPUT_RT_LINEAR",
            ))
            variables = {
                "mode": tk.StringVar(value=source.get("mode", "4WAY")),
                "direction_deadzone": tk.DoubleVar(
                    value=float(source.get("direction_deadzone", 5))
                ),
                CUSTOM_DEADZONE_KEY: tk.StringVar(dialog, value=source.get(CUSTOM_DEADZONE_KEY, "")),
                "trigger_threshold": tk.DoubleVar(
                    value=float(source.get("trigger_threshold", 0.60))
                ),
                "release_threshold": tk.DoubleVar(
                    value=float(source.get("release_threshold", 0.50))
                ),
                "mouse_speed": tk.DoubleVar(
                    value=float(source.get("mouse_speed", 900))
                ),
                "mouse_deadzone": tk.DoubleVar(
                    value=float(source.get("mouse_deadzone", 0.05))
                ),
                "analog_direction": tk.StringVar(
                    value=source.get("analog_direction", "UP").upper()
                ),
            }
            stick_vars[side] = variables
            direction_combos = []
            diagonal_cells = []
            for direction, symbol, row, column, diagonal in direction_layout:
                cell = ttk.Frame(page)
                cell.grid(row=row, column=column, padx=1, pady=1)
                variable = tk.StringVar(value=source.get(direction.lower(), "NONE"))
                self._track_custom_mapping_variable(
                    variable
                )
                editor_traces.append((variable, variable._s2p_custom_mapping_trace))
                variables[direction.lower()] = variable
                ttk.Label(
                    cell, text=symbol, anchor="center", font=("", 11, "bold")
                ).pack()
                combo = MappingCombobox(
                    cell,
                    textvariable=variable,
                    values=self.stick_direction_options,
                    formatter=self.mapping_target_label,
                    state="readonly",
                    width=9,
                )
                combo.pack()
                bind_editor_parameter_reset(
                    combo,
                    variable,
                    default_source.get(direction.lower(), "NONE").upper(),
                )
                direction_combos.append(combo)
                if diagonal:
                    diagonal_cells.append(cell)
                combo.bind(
                    "<<ComboboxSelected>>",
                    lambda _event, var=variable: self.open_custom_mapping(
                        var, mouse_mode="wheel"
                    ),
                )

            center = ttk.Frame(page)
            center.grid(row=1, column=1)
            ttk.Label(center, text=self.tr("模式")).pack(pady=(0, 3))
            mode_combo_border = tk.Frame(
                center,
                bg="black",
                padx=5,
                pady=5,
            )
            mode_combo_border.pack()
            mode_display = tk.StringVar(
                value=self.stick_mode_label(variables["mode"].get())
            )
            stick_mode_display_vars[side] = mode_display
            mode_combo = ttk.Combobox(
                mode_combo_border,
                textvariable=mode_display,
                values=tuple(self.stick_mode_label(value) for value in mode_values),
                state="readonly",
                width=10,
            )
            mode_combo.pack()

            def snap_layer_value(
                key, value, current_variables=variables
            ):
                numeric = float(value)
                if key == "direction_deadzone":
                    current_variables[key].set(round(numeric))
                elif key == "trigger_threshold":
                    numeric = round(max(0.10, min(1.0, numeric)) * 100) / 100
                    current_variables[key].set(numeric)
                    release = float(current_variables["release_threshold"].get())
                    if release > numeric - 0.03:
                        current_variables["release_threshold"].set(
                            max(0.0, numeric - 0.03)
                        )
                elif key == "release_threshold":
                    trigger = float(current_variables["trigger_threshold"].get())
                    current_variables[key].set(
                        round(max(0.0, min(trigger - 0.03, numeric)) * 100) / 100
                    )
                elif key == "mouse_speed":
                    current_variables[key].set(round(numeric / 50.0) * 50.0)
                elif key == "mouse_deadzone":
                    current_variables[key].set(
                        round(max(0.0, min(0.30, numeric)) * 100) / 100
                    )

            stick_value_snappers[side] = snap_layer_value

            # Match the primary stick-direction layout: a fixed-height host
            # swaps between direction controls and the mouse-only speed row.
            settings_host = ttk.Frame(page, height=96)
            settings_host.grid(
                row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0)
            )
            settings_host.grid_propagate(False)
            direction_settings = ttk.Frame(settings_host)
            mouse_settings = ttk.Frame(settings_host)
            analog_settings = ttk.Frame(settings_host)

            preview = DirectionDeadzonePreview(
                direction_settings, self, side, variables,
                self.left_output_shape_var if side == "LEFT" else self.right_output_shape_var,
                saved_settings=source,
            )
            preview.grid(row=0, column=0, padx=(2, 5))
            direction_controls = ttk.Frame(direction_settings)
            direction_controls.grid(row=0, column=1, sticky="ew", padx=(0, 2))
            direction_controls.columnconfigure(1, weight=1)
            direction_settings.columnconfigure(1, weight=1)
            value_labels = {}
            slider_help = {
                "direction_deadzone": (
                    "方向邊界兩側不觸發按鍵的角度範圍。\n\n"
                    "設定範圍：0 ～ 20°；建議 3 ～ 8°。\n"
                    "提高可減少方向交界處誤觸，但會增加沒有方向輸出的區域。"
                ),
                "trigger_threshold": (
                    "搖桿超過此行程比例後，才會觸發方向按鍵。\n\n"
                    "設定範圍：0.10 ～ 1.00；建議 0.55 ～ 0.70。\n"
                    "觸發值必須至少比放開值高 0.03。"
                ),
                "release_threshold": (
                    "方向按鍵觸發後，搖桿回到此行程比例以下時放開。\n\n"
                    "設定範圍：0.00 ～ 0.97；建議 0.45 ～ 0.60。\n"
                    "必須至少比觸發值低 0.03，避免在邊界反覆切換。"
                ),
            }
            slider_rows = (
                ("direction_deadzone", self.tr("死區"), 0.0, 20.0, 1, ".0f"),
                ("trigger_threshold", self.tr("觸發"), 0.10, 1.0, 0.01, ".2f"),
                ("release_threshold", self.tr("放開"), 0.0, 0.97, 0.01, ".2f"),
            )
            for slider_row, (
                key, label, minimum, maximum, step, number_format
            ) in enumerate(slider_rows):
                ttk.Label(
                    direction_controls, text=label, width=4, anchor="e"
                ).grid(
                    row=slider_row, column=0, sticky="e", padx=(0, 4), pady=2
                )
                scale = ttk.Scale(
                    direction_controls,
                    from_=minimum,
                    to=maximum,
                    variable=variables[key],
                    command=lambda value, current_key=key, snap=snap_layer_value: snap(
                        current_key, value
                    ),
                    orient="horizontal",
                    length=88,
                )
                scale.grid(row=slider_row, column=1, sticky="ew", pady=2)
                default_fallback = (
                    5 if key == "direction_deadzone" else (
                        0.60 if key == "trigger_threshold" else 0.50
                    )
                )

                reset_slider = None
                if key != "direction_deadzone":
                    # Through the snap, so a restored threshold keeps the gap
                    # between trigger and release.
                    def reset_slider(value, current_key=key, snap=snap_layer_value):
                        snap(current_key, value)

                bind_editor_parameter_reset(
                    scale,
                    variables[key],
                    float(default_source.get(key, default_fallback)),
                    setter=reset_slider,
                )
                value_label = ttk.Label(
                    direction_controls, width=5, anchor="w"
                )
                value_label.grid(row=slider_row, column=2, padx=(4, 0), pady=2)
                value_labels[key] = value_label
                if key == "direction_deadzone":
                    preview.attach_slider(scale, value_label)
                self.bind_slider_value_editor(
                    value_label,
                    variables[key],
                    label,
                    minimum,
                    maximum,
                    slider_help[key],
                    step=step,
                    number_format=number_format,
                    setter=lambda numeric, current_key=key, snap=snap_layer_value: snap(
                        current_key, numeric
                    ),
                    on_disabled_click=preview.open_editor if key == "direction_deadzone" else None,
                )
                bind_editor_parameter_reset(
                    value_label,
                    variables[key],
                    float(default_source.get(key, default_fallback)),
                    setter=reset_slider,
                )
            direction_controls.columnconfigure(1, weight=1)

            mouse_settings.columnconfigure(1, weight=1)
            layer_mouse_speed_label = ttk.Label(
                mouse_settings,
                text=self.tr("滑鼠速度"),
                width=8,
                anchor="e",
            )
            layer_mouse_speed_label.grid(row=0, column=0, padx=(0, 4))
            mouse_speed_scale = ttk.Scale(
                mouse_settings,
                from_=100,
                to=3000,
                variable=variables["mouse_speed"],
                command=lambda value, snap=snap_layer_value: snap(
                    "mouse_speed", value
                ),
                orient="horizontal",
                length=150,
            )
            mouse_speed_scale.grid(row=0, column=1, padx=4, sticky="ew")
            bind_editor_parameter_reset(
                mouse_speed_scale,
                variables["mouse_speed"],
                float(default_source.get("mouse_speed", 900)),
            )
            mouse_speed_value = ttk.Label(
                mouse_settings, width=5, anchor="w"
            )
            mouse_speed_value.grid(row=0, column=2, padx=(3, 0))
            mouse_speed_help = (
                "控制搖桿映射為滑鼠或滾輪時的移動速度。\n\n"
                "設定範圍：100 ～ 3000，步進 50。\n"
                "數值越高，游標或滾動速度越快。"
            )
            self.bind_slider_value_editor(
                mouse_speed_value,
                variables["mouse_speed"],
                "滑鼠速度",
                100,
                3000,
                mouse_speed_help,
                step=50,
                number_format=".0f",
                setter=lambda numeric, snap=snap_layer_value: snap("mouse_speed", numeric),
            )
            bind_editor_parameter_reset(
                mouse_speed_value,
                variables["mouse_speed"],
                float(default_source.get("mouse_speed", 900)),
            )

            layer_mouse_deadzone_label = ttk.Label(
                mouse_settings,
                text=self.tr("中心死區"),
                width=8,
                anchor="e",
            )
            layer_mouse_deadzone_label.grid(row=1, column=0, padx=(0, 4), pady=(3, 0))
            mouse_deadzone_scale = ttk.Scale(
                mouse_settings,
                from_=0.0,
                to=0.30,
                variable=variables["mouse_deadzone"],
                command=lambda value, snap=snap_layer_value: snap(
                    "mouse_deadzone", value
                ),
                orient="horizontal",
                length=150,
            )
            mouse_deadzone_scale.grid(row=1, column=1, padx=4, pady=(3, 0), sticky="ew")
            bind_editor_parameter_reset(
                mouse_deadzone_scale,
                variables["mouse_deadzone"],
                float(default_source.get("mouse_deadzone", 0.05)),
            )
            mouse_deadzone_value = ttk.Label(
                mouse_settings, width=5, anchor="w"
            )
            mouse_deadzone_value.grid(row=1, column=2, padx=(3, 0), pady=(3, 0))
            mouse_deadzone_help = (
                "忽略搖桿中心附近的微小輸入，避免游標自行漂移。\n\n"
                "設定範圍：0.00 ～ 0.30，步進 0.01；建議 0.03 ～ 0.08。\n"
                "數值越高，開始移動所需的搖桿行程越大。"
            )
            self.bind_slider_value_editor(
                mouse_deadzone_value,
                variables["mouse_deadzone"],
                "中心死區",
                0.0,
                0.30,
                mouse_deadzone_help,
                step=0.01,
                number_format=".2f",
                setter=lambda numeric, snap=snap_layer_value: snap("mouse_deadzone", numeric),
            )
            bind_editor_parameter_reset(
                mouse_deadzone_value,
                variables["mouse_deadzone"],
                float(default_source.get("mouse_deadzone", 0.05)),
            )

            analog_settings.columnconfigure(0, weight=1)
            analog_settings.columnconfigure(3, weight=1)
            ttk.Label(
                analog_settings,
                text=self.tr("輸入方向"),
                width=8,
                anchor="e",
            ).grid(row=0, column=1, padx=(0, 8))
            analog_display = tk.StringVar(
                value=self.tr(variables["analog_direction"].get())
            )
            analog_combo = ttk.Combobox(
                analog_settings,
                textvariable=analog_display,
                values=tuple(self.tr(value) for value in ("UP", "DOWN", "LEFT", "RIGHT")),
                state="readonly",
                width=12,
            )
            analog_combo.grid(row=0, column=2, sticky="w")

            def update_analog_direction(
                _event=None,
                current_variables=variables,
                current_display=analog_display,
            ):
                reverse = {
                    self.tr(value): value
                    for value in ("UP", "DOWN", "LEFT", "RIGHT")
                }
                current_variables["analog_direction"].set(
                    reverse.get(current_display.get(), current_display.get())
                )

            analog_combo.bind("<<ComboboxSelected>>", update_analog_direction)

            def show_analog_direction(
                *_args, current_variables=variables, current_display=analog_display
            ):
                current_display.set(
                    self.tr(current_variables["analog_direction"].get())
                )

            # Copying or restoring a whole mapping sets the variable directly.
            editor_traces.append((
                variables["analog_direction"],
                variables["analog_direction"].trace_add(
                    "write", show_analog_direction
                ),
            ))
            bind_editor_parameter_reset(
                analog_combo,
                analog_display,
                self.tr(default_source.get("analog_direction", "UP").upper()),
                update_analog_direction,
            )

            def safe_value(variable, fallback):
                try:
                    return float(variable.get())
                except (ValueError, TypeError, tk.TclError):
                    return fallback

            def draw_preview(
                *_args,
                current_variables=variables,
                current_preview=preview,
                current_value_labels=value_labels,
                current_mouse_speed_value=mouse_speed_value,
                current_mouse_deadzone_value=mouse_deadzone_value,
            ):
                variables = current_variables
                preview = current_preview
                value_labels = current_value_labels
                mouse_speed_value = current_mouse_speed_value
                mouse_deadzone_value = current_mouse_deadzone_value
                preview.redraw()
                trigger = max(0.0, min(1.0, safe_value(variables["trigger_threshold"], 0.60)))
                release = max(0.0, min(trigger, safe_value(variables["release_threshold"], 0.50)))
                value_labels["trigger_threshold"].configure(text=f"{trigger * 100:.0f}%")
                value_labels["release_threshold"].configure(text=f"{release * 100:.0f}%")
                mouse_speed_value.configure(
                    text=f"{safe_value(variables['mouse_speed'], 900):.0f}"
                )
                mouse_deadzone_value.configure(
                    text=f"{safe_value(variables['mouse_deadzone'], 0.05) * 100:.0f}%"
                )

            def update_mode(
                _event=None,
                current_mode_values=tuple(mode_values),
                current_mode_display=mode_display,
                current_variables=variables,
                current_combos=tuple(direction_combos),
                current_diagonal_cells=tuple(diagonal_cells),
                current_draw_preview=draw_preview,
                current_direction_settings=direction_settings,
                current_mouse_settings=mouse_settings,
                current_analog_settings=analog_settings,
                current_mouse_speed_label=layer_mouse_speed_label,
                current_mouse_deadzone_widgets=(
                    layer_mouse_deadzone_label,
                    mouse_deadzone_scale,
                    mouse_deadzone_value,
                ),
            ):
                reverse = {
                    self.stick_mode_label(value): value
                    for value in current_mode_values
                }
                selected = reverse.get(
                    current_mode_display.get(), current_mode_display.get()
                )
                current_variables["mode"].set(selected)
                is_direction = selected in ("4WAY", "8WAY")
                for combo in current_combos:
                    combo.configure(state="readonly" if is_direction else "disabled")
                for cell in current_diagonal_cells:
                    if selected == "4WAY" or selected in (
                        "MOUSE_WHEEL_LINEAR",
                        "XINPUT_LT_LINEAR",
                        "XINPUT_RT_LINEAR",
                    ):
                        cell.grid_remove()
                    else:
                        cell.grid()
                current_direction_settings.place_forget()
                current_mouse_settings.place_forget()
                current_analog_settings.place_forget()
                if is_direction:
                    current_direction_settings.place(
                        x=0, rely=0.5, relwidth=1.0, anchor="w"
                    )
                elif selected in ("映射為滑鼠", "MOUSE_WHEEL_LINEAR"):
                    speed_text = (
                        "滾輪速度" if selected == "MOUSE_WHEEL_LINEAR"
                        else "滑鼠速度"
                    )
                    current_mouse_speed_label.configure(text=self.tr(speed_text))
                    # apply_language() translates from this key.
                    current_mouse_speed_label._s2p_zh_text = speed_text
                    current_mouse_settings.place(
                        x=0, rely=0.5, relwidth=1.0, anchor="w"
                    )
                    for widget in current_mouse_deadzone_widgets:
                        widget.grid()
                elif selected in ("XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR"):
                    current_analog_settings.place(
                        x=0, rely=0.5, relwidth=1.0, anchor="w"
                    )
                current_draw_preview()

            mode_combo.bind("<<ComboboxSelected>>", update_mode)
            default_mode = default_source.get("mode", "4WAY").upper()
            bind_editor_parameter_reset(
                mode_combo,
                mode_display,
                self.stick_mode_label(default_mode),
                update_mode,
            )
            stick_mode_updaters[side] = update_mode
            for variable in (
                variables["direction_deadzone"],
                variables[CUSTOM_DEADZONE_KEY],
                variables["trigger_threshold"],
                variables["release_threshold"],
                variables["mouse_speed"],
                variables["mouse_deadzone"],
            ):
                editor_traces.append((variable, variable.trace_add("write", draw_preview)))
            preview.bind("<Configure>", draw_preview, add="+")
            for column in range(3):
                page.columnconfigure(column, weight=1)
            # Any height gained from matching the full button list is spread
            # through the three direction rows, keeping the lower settings
            # aligned instead of leaving a large blank block at the bottom.
            for direction_row in range(3):
                page.rowconfigure(
                    direction_row, weight=1, uniform="layer_direction_row"
                )
            update_mode()

        def snapshot_from_config(source_config):
            return {
                "buttons": dict(source_config.items("buttons")),
                **{
                    f"stick_{side}": dict(
                        source_config.items(f"stick_direction_{side}")
                    )
                    for side in ("left", "right")
                },
            }

        def load_snapshot_into_editor(snapshot):
            for name, variable in button_vars.items():
                variable.set(snapshot["buttons"].get(name, "NONE").upper())
            for side in ("LEFT", "RIGHT"):
                source = snapshot[f"stick_{side.lower()}"]
                variables = stick_vars[side]
                for key, variable in variables.items():
                    if key == "mode":
                        continue
                    if key == CUSTOM_DEADZONE_KEY:
                        variable.set(source.get(key, ""))
                        continue
                    fallback = 900 if key == "mouse_speed" else (
                        0.05 if key == "mouse_deadzone" else (
                        5 if key == "direction_deadzone" else (
                            0.60 if key == "trigger_threshold" else (
                                0.50 if key == "release_threshold" else (
                                    "UP" if key == "analog_direction" else "NONE"
                                )
                            )
                        )
                        )
                    )
                    variable.set(source.get(key, fallback))
                stick_value_snappers[side](
                    "release_threshold", variables["release_threshold"].get()
                )
                mode = source.get("mode", "4WAY").upper()
                variables["mode"].set(mode)
                stick_mode_display_vars[side].set(self.stick_mode_label(mode))
                stick_mode_updaters[side]()

        def copy_base():
            if not messagebox.askyesno(
                self.tr("複製主要映射"),
                self.tr("以目前主要映射覆蓋此層的全部內容？"),
                parent=dialog,
            ):
                return
            load_snapshot_into_editor(self._snapshot_main_mapping_layer())

        def restore_defaults():
            defaults = load_config(DEFAULT_CONFIG_PATH)
            load_snapshot_into_editor(snapshot_from_config(defaults))

        def accept():
            target = self._mapping_layer_editor_target(original, dialog)
            if target is None:
                return
            current_index, _layer = target
            pending_fields = []
            for name, variable in button_vars.items():
                if self._is_pending_custom_mapping(
                    variable.get()
                ):
                    pending_fields.append(
                        name.upper()
                    )
            for side in ("LEFT", "RIGHT"):
                for key, variable in stick_vars[side].items():
                    if (
                        key in {
                            "up",
                            "down",
                            "left",
                            "right",
                            "up_left",
                            "up_right",
                            "down_left",
                            "down_right",
                        }
                        and self._is_pending_custom_mapping(
                            variable.get()
                        )
                    ):
                        pending_fields.append(
                            f"{side} / {key.upper()}"
                        )

            if pending_fields:
                messagebox.showwarning(
                    self.tr("映射未完成"),
                    self.tr(
                        "仍有 CUSTOM_KEYBOARD 尚未完成輸入錄製，"
                        "請重新選擇並完成錄製，或改回其他映射。"
                    )
                    + "\n\n"
                    + "\n".join(
                        pending_fields[:8]
                    ),
                    parent=dialog,
                )
                return

            working["buttons"] = {
                name: variable.get() for name, variable in button_vars.items()
            }

            numeric_stick_keys = {
                "direction_deadzone",
                "trigger_threshold",
                "release_threshold",
                "mouse_speed",
                "mouse_deadzone",
            }

            def editor_stick_value(side, key, variable):
                """Keep unchanged numeric text stable and serialize edits as text."""
                value = variable.get()
                if key not in numeric_stick_keys:
                    return value

                numeric_value = float(value)
                original_value = (
                    working.get(f"stick_{side.lower()}", {}).get(key)
                )
                try:
                    if abs(float(original_value) - numeric_value) <= 1e-9:
                        return str(original_value).strip()
                except (TypeError, ValueError):
                    pass
                return f"{numeric_value:g}"

            for side in ("LEFT", "RIGHT"):
                working[f"stick_{side.lower()}"] = {
                    key: editor_stick_value(side, key, variable)
                    for key, variable in stick_vars[side].items()
                    if key != CUSTOM_DEADZONE_KEY or variable.get()
                }
            self.mapping_layers[current_index] = working
            self.persist_mapping_layer_files()
            dialog.destroy()
            self.refresh_mapping_layer_rows()

        controls = ttk.Frame(dialog, padding=(10, 0, 10, 10))
        controls.pack(fill="x")
        ttk.Button(
            controls, text=self.tr("複製主要映射"), command=copy_base
        ).pack(side="left")
        ttk.Button(controls, text=self.tr("取消"), command=dialog.destroy).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(controls, text=self.tr("確定"), command=accept).pack(side="right")
        ttk.Button(
            controls, text=self.tr("還原"), command=restore_defaults
        ).pack(side="right", padx=(0, 6))
        dialog.update_idletasks()
        editor_width = self._mapping_layer_editor_width()
        natural_height = (
            body.winfo_reqheight()
            + controls.winfo_reqheight()
            + round(35 * self.ui_scale)
        )
        self._center_child_window(
            dialog,
            editor_width,
            natural_height,
        )
        self._bring_child_to_front(dialog)

    def reset_button_mapping(self):
        """只還原 Switch 2 Pro 到 XInput 的按鍵映射。"""
        defaults = read_profile("System Default", PROFILE_DIR)
        default_buttons = {
            name.upper(): value.upper()
            for name, value in defaults.items("buttons")
        }
        for button_name, default_value in default_buttons.items():
            variable = self.button_vars.get(button_name)
            if variable is not None:
                variable.set(default_value)

    def reset_stick_direction_mapping(self, side):
        """還原指定一側的方向映射與模式專用參數。"""
        side = str(side).upper()
        if side not in ("LEFT", "RIGHT"):
            return

        defaults = read_profile("System Default", PROFILE_DIR)
        section = f"stick_direction_{side.lower()}"
        self.stick_direction_mode_vars[side].set(
            defaults.get(section, "mode")
        )
        for direction, variable in self.stick_direction_vars[side].items():
            variable.set(defaults.get(section, direction.lower()))
        self.stick_direction_deadzone_vars[side].set(
            defaults.get(section, "direction_deadzone")
        )
        self.stick_direction_custom_deadzone_vars[side].set(
            defaults.get(section, CUSTOM_DEADZONE_KEY, fallback="")
        )
        self.stick_direction_trigger_vars[side].set(
            defaults.get(section, "trigger_threshold")
        )
        self.stick_direction_release_vars[side].set(
            defaults.get(section, "release_threshold")
        )
        self.stick_mouse_speed_vars[side].set(
            defaults.get(section, "mouse_speed")
        )
        self.stick_mouse_deadzone_vars[side].set(
            defaults.get(section, "mouse_deadzone", fallback="0.05")
        )
        self.stick_analog_direction_vars[side].set(
            defaults.get(section, "analog_direction", fallback="UP")
        )

        updater = self.stick_direction_mode_updaters.get(side)
        if updater is not None:
            updater()

    def _cached_system_default_profile(self):
        """Parsed System Default, re-read only when one of its files changes.

        Right-click reset bindings ask for default values every time a tab is
        shown; reading and validating the INI each time made a tab switch take
        up to half a second.  Callers here only read from the result.
        """
        paths = (profile_path("System Default", PROFILE_DIR), Path(DEFAULT_CONFIG_PATH))
        try:
            key = tuple(
                (str(path), stat.st_mtime_ns, stat.st_size)
                for path, stat in ((path, path.stat()) for path in paths)
            )
        except OSError:
            return read_profile("System Default", PROFILE_DIR)
        cached = getattr(self, "_system_default_cache", None)
        if cached is None or cached[0] != key:
            cached = (key, read_profile("System Default", PROFILE_DIR))
            self._system_default_cache = cached
        return cached[1]

    def audio_haptics_defaults_for_mode(self, mode=None):
        """Return the single canonical audio baseline from System Default."""
        defaults = self._cached_system_default_profile()
        return {
            "mix_ratio": defaults.get("audio_haptics", "mix_ratio"),
            "strength": defaults.get("audio_haptics", "strength"),
            "detail_boost": defaults.get("audio_haptics", "detail_boost"),
            "freq_follow": defaults.get("audio_haptics", "freq_follow"),
            "voice_suppression": defaults.get(
                "audio_haptics", "voice_suppression"
            ),
            "hf_rhythm": defaults.get(
                "audio_haptics", "hf_rhythm", fallback="0.00"
            ),
            "low_cut_hz": defaults.get(
                "audio_haptics", "low_cut_hz", fallback="50"
            ),
            "excluded_sources": defaults.get(
                "audio_haptics", "excluded_sources", fallback=""
            ),
            "lf_hf_balance": defaults.get(
                "audio_haptics", "lf_hf_balance"
            ),
            "band_gains": tuple(
                defaults.get("audio_haptics", f"band_{index}_gain")
                for index in range(1, 7)
            ),
            "noise_gate": defaults.get("audio_haptics", "noise_gate"),
            "attack_ms": defaults.get("audio_haptics", "attack_ms"),
            "release_ms": defaults.get("audio_haptics", "release_ms"),
            "final_tail_strength": defaults.get(
                "audio_haptics", "final_tail_strength"
            ),
            "final_tail_decay_ms": defaults.get(
                "audio_haptics", "final_tail_decay_ms"
            ),
            "motor_emulation": defaults.get(
                "audio_haptics", "motor_emulation"
            ),
            "freq_range": defaults.get("audio_haptics", "freq_range"),
        }

    def apply_audio_haptics_defaults(self, mode=None, set_mode=True):
        """Apply the canonical audio-haptics values from System Default."""
        normalized = str(mode or "GAME").strip().upper()
        if normalized not in ("GAME", "AUDIO", "MIX"):
            normalized = "GAME"
        defaults = self.audio_haptics_defaults_for_mode(normalized)
        self._applying_audio_haptics_defaults = True
        try:
            if set_mode:
                self.audio_haptics_mode_var.set(normalized)
            self.audio_haptics_mix_ratio_var.set(defaults["mix_ratio"])
            self.audio_haptics_strength_var.set(defaults["strength"])
            self.audio_haptics_detail_var.set(defaults["detail_boost"])
            self.audio_haptics_freq_follow_var.set(defaults["freq_follow"])
            self.audio_haptics_voice_suppression_var.set(
                defaults["voice_suppression"]
            )
            self.audio_haptics_hf_rhythm_var.set(defaults["hf_rhythm"])
            self.audio_haptics_low_cut_var.set(defaults["low_cut_hz"])
            self.audio_haptics_excluded_sources_var.set(
                format_source_list(defaults["excluded_sources"])
            )
            self.audio_haptics_lf_hf_balance_var.set(
                defaults["lf_hf_balance"]
            )
            for variable, value in zip(
                self.audio_haptics_band_gain_vars, defaults["band_gains"]
            ):
                variable.set(value)
            self.audio_haptics_noise_gate_var.set(defaults["noise_gate"])
            self.audio_haptics_attack_var.set(defaults["attack_ms"])
            self.audio_haptics_release_var.set(defaults["release_ms"])
            self.audio_haptics_final_tail_strength_var.set(
                defaults["final_tail_strength"]
            )
            self.audio_haptics_final_tail_decay_var.set(
                defaults["final_tail_decay_ms"]
            )
            self.audio_haptics_motor_emulation_var.set(
                defaults["motor_emulation"]
            )
            self.audio_haptics_freq_range_var.set(defaults["freq_range"])
        finally:
            self._applying_audio_haptics_defaults = False
        self._audio_haptics_last_mode = normalized

    def audio_haptics_parameter_default_binding(self, variable_name):
        """Return a mode-aware one-parameter reset binding, when applicable."""
        defaults = self.audio_haptics_defaults_for_mode()
        bindings = {
            str(self.audio_haptics_mix_ratio_var): (
                self.audio_haptics_mix_ratio_var, defaults["mix_ratio"]
            ),
            str(self.audio_haptics_strength_var): (
                self.audio_haptics_strength_var, defaults["strength"]
            ),
            str(self.audio_haptics_detail_var): (
                self.audio_haptics_detail_var, defaults["detail_boost"]
            ),
            str(self.audio_haptics_freq_follow_var): (
                self.audio_haptics_freq_follow_var, defaults["freq_follow"]
            ),
            str(self.audio_haptics_voice_suppression_var): (
                self.audio_haptics_voice_suppression_var,
                defaults["voice_suppression"],
            ),
            str(self.audio_haptics_hf_rhythm_var): (
                self.audio_haptics_hf_rhythm_var,
                defaults["hf_rhythm"],
            ),
            str(self.audio_haptics_low_cut_var): (
                self.audio_haptics_low_cut_var,
                defaults["low_cut_hz"],
            ),
            str(self.audio_haptics_lf_hf_balance_var): (
                self.audio_haptics_lf_hf_balance_var,
                defaults["lf_hf_balance"],
            ),
            str(self.audio_haptics_noise_gate_var): (
                self.audio_haptics_noise_gate_var, defaults["noise_gate"]
            ),
            str(self.audio_haptics_attack_var): (
                self.audio_haptics_attack_var, defaults["attack_ms"]
            ),
            str(self.audio_haptics_release_var): (
                self.audio_haptics_release_var, defaults["release_ms"]
            ),
            str(self.audio_haptics_final_tail_strength_var): (
                self.audio_haptics_final_tail_strength_var,
                defaults["final_tail_strength"],
            ),
            str(self.audio_haptics_final_tail_decay_var): (
                self.audio_haptics_final_tail_decay_var,
                defaults["final_tail_decay_ms"],
            ),
            str(self.audio_haptics_motor_emulation_var): (
                self.audio_haptics_motor_emulation_var,
                defaults["motor_emulation"],
            ),
            str(self.audio_haptics_freq_range_var): (
                self.audio_haptics_freq_range_var, defaults["freq_range"]
            ),
        }
        for index, variable in enumerate(self.audio_haptics_band_gain_vars):
            bindings[str(variable)] = (
                variable, defaults["band_gains"][index]
            )
        return bindings.get(variable_name)

    def reset_audio_haptics(self):
        """還原 System Default.ini 內的進階震動預設值。"""
        mode = self.audio_haptics_mode_var.get().strip().upper()
        self.apply_audio_haptics_defaults(mode)

    def gyro_system_defaults(self):
        """Read the canonical gyro reset values from System Default.ini."""
        profile = self._cached_system_default_profile()
        section = "gyro_mapping"
        defaults = {
            key: profile.get(section, key)
            for key in GYRO_DEFAULT_KEYS
            if key not in ("activation_buttons", "stabilization_buttons")
        }
        defaults["activation_buttons"] = tuple(
            _parse_gyro_button_setting(
                profile.get(section, "activation_buttons"),
                self.gyro_activation_button_options,
                fallback=("ZL",),
            )
        )
        defaults["stabilization_buttons"] = tuple(
            _parse_gyro_button_setting(
                profile.get(section, "stabilization_buttons"),
                self.gyro_stabilization_button_options,
            )
        )
        for key in (
            "invert_x", "invert_y", "player_space", "compensation_keep_limit",
        ):
            defaults[key] = profile.getboolean(section, key)
        return defaults

    def apply_gyro_defaults(self, defaults):
        """Apply one complete gyro preset without touching calibration data."""
        self.close_gyro_compensation_window()
        self.gyro_activation_mode_var.set(defaults["activation_mode"])
        self.gyro_activation_buttons = list(defaults["activation_buttons"])
        self.gyro_activation_match_var.set(defaults["activation_match"])
        self.gyro_target_var.set(defaults["target"])
        self.gyro_motion_mode_var.set(defaults["motion_mode"])
        self.gyro_tilt_axis_var.set(defaults["tilt_axis"])
        self.gyro_tilt_recenter_button_var.set(defaults["tilt_recenter_button"])
        self.gyro_tilt_max_angle_var.set(defaults["tilt_max_angle"])
        self.gyro_tilt_deadzone_var.set(defaults["tilt_deadzone"])
        self.gyro_tilt_smoothing_var.set(defaults["tilt_smoothing_ms"])
        self.gyro_stick_sensitivity_var.set(defaults["stick_sensitivity"])
        self.gyro_mouse_sensitivity_var.set(defaults["mouse_sensitivity"])
        self.gyro_x_ratio_var.set(defaults["x_ratio"])
        self.gyro_y_ratio_var.set(defaults["y_ratio"])
        for axis, variable in self.gyro_compensation_vars.items():
            variable.set(defaults[f"{axis.lower()}_compensation"])
        self.gyro_compensation_keep_limit_var.set(
            defaults["compensation_keep_limit"]
        )
        self.gyro_deadzone_var.set(defaults["deadzone"])
        self.gyro_stick_anti_deadzone_var.set(defaults["stick_anti_deadzone"])
        self.gyro_response_curve_var.set(defaults["response_curve"])
        self.gyro_curve_strength_var.set(defaults["curve_strength"])
        self.gyro_smoothing_var.set(defaults["smoothing_ms"])
        self.gyro_accel_suppression_var.set(defaults["accel_suppression"])
        self.gyro_adaptive_deadzone_var.set(defaults["adaptive_deadzone"])
        self.gyro_button_stabilization_mode_var.set(defaults["button_stabilization_mode"])
        self.gyro_button_freeze_var.set(defaults["button_freeze_ms"])
        self.gyro_stabilization_buttons = list(defaults["stabilization_buttons"])
        self.gyro_invert_x_var.set(defaults["invert_x"])
        self.gyro_invert_y_var.set(defaults["invert_y"])
        self.gyro_player_space_var.set(defaults["player_space"])
        self._refresh_gyro_button_summaries()

    def gyro_parameter_default_binding(self, variable_name):
        """Return the current gyro mode's one-parameter reset value."""
        defaults = self.gyro_system_defaults()
        # Tk Variable objects are not hashable on every supported Python/Tk
        # build, so do not use them as dictionary keys.  Store their Tcl names
        # instead; widget ``textvariable``/``variable`` options use those same
        # names and can therefore be matched directly and reliably.
        pairs = {
            str(self.gyro_activation_mode_var): (
                self.gyro_activation_mode_var, "activation_mode"
            ),
            str(self.gyro_activation_match_var): (
                self.gyro_activation_match_var, "activation_match"
            ),
            str(self.gyro_target_var): (self.gyro_target_var, "target"),
            str(self.gyro_motion_mode_var): (
                self.gyro_motion_mode_var, "motion_mode"
            ),
            str(self.gyro_tilt_axis_var): (
                self.gyro_tilt_axis_var, "tilt_axis"
            ),
            str(self.gyro_tilt_recenter_button_var): (
                self.gyro_tilt_recenter_button_var, "tilt_recenter_button"
            ),
            str(self.gyro_tilt_max_angle_var): (
                self.gyro_tilt_max_angle_var, "tilt_max_angle"
            ),
            str(self.gyro_tilt_deadzone_var): (
                self.gyro_tilt_deadzone_var, "tilt_deadzone"
            ),
            str(self.gyro_tilt_smoothing_var): (
                self.gyro_tilt_smoothing_var, "tilt_smoothing_ms"
            ),
            str(self.gyro_stick_sensitivity_var): (
                self.gyro_stick_sensitivity_var, "stick_sensitivity"
            ),
            str(self.gyro_mouse_sensitivity_var): (
                self.gyro_mouse_sensitivity_var, "mouse_sensitivity"
            ),
            str(self.gyro_x_ratio_var): (self.gyro_x_ratio_var, "x_ratio"),
            str(self.gyro_y_ratio_var): (self.gyro_y_ratio_var, "y_ratio"),
            str(self.gyro_deadzone_var): (
                self.gyro_deadzone_var, "deadzone"
            ),
            str(self.gyro_stick_anti_deadzone_var): (
                self.gyro_stick_anti_deadzone_var, "stick_anti_deadzone"
            ),
            str(self.gyro_response_curve_var): (
                self.gyro_response_curve_var, "response_curve"
            ),
            str(self.gyro_curve_strength_var): (
                self.gyro_curve_strength_var, "curve_strength"
            ),
            str(self.gyro_smoothing_var): (
                self.gyro_smoothing_var, "smoothing_ms"
            ),
            str(self.gyro_accel_suppression_var): (
                self.gyro_accel_suppression_var, "accel_suppression"
            ),
            str(self.gyro_adaptive_deadzone_var): (
                self.gyro_adaptive_deadzone_var, "adaptive_deadzone"
            ),
            str(self.gyro_button_freeze_var): (
                self.gyro_button_freeze_var, "button_freeze_ms"
            ),
            str(self.gyro_invert_x_var): (
                self.gyro_invert_x_var, "invert_x"
            ),
            str(self.gyro_invert_y_var): (
                self.gyro_invert_y_var, "invert_y"
            ),
            str(self.gyro_player_space_var): (
                self.gyro_player_space_var, "player_space"
            ),
            str(self.gyro_compensation_keep_limit_var): (
                self.gyro_compensation_keep_limit_var,
                "compensation_keep_limit",
            ),
        }
        pair = pairs.get(variable_name)
        if pair is None:
            return None
        variable, key = pair
        return variable, defaults[key]

    def reset_gyro_mapping(self):
        """Restore the canonical gyro baseline from System Default.ini."""
        defaults = self.gyro_system_defaults()
        self.apply_gyro_defaults(defaults)

    def _connection_log_font_family(self):
        installed_fonts = {
            family.casefold(): family for family in tkfont.families(self.root)
        }
        if self.language == "zh":
            candidates = (
                "Microsoft JhengHei UI",
                "Microsoft JhengHei",
                "Noto Sans CJK TC",
            )
            fallback = tkfont.nametofont("TkDefaultFont").actual("family")
        else:
            candidates = ("Cascadia Mono", "Consolas", "Courier New")
            fallback = tkfont.nametofont("TkFixedFont").actual("family")
        return next(
            (
                installed_fonts[name.casefold()]
                for name in candidates
                if name.casefold() in installed_fonts
            ),
            fallback,
        )
    def reset_to_defaults(self):
        """將可調設定恢復為預設值，不修改搖桿校正資料。"""

        confirmed = messagebox.askyesno(
            "還原預設",
            "確定要將所有可調設定恢復為預設值嗎？\n\n"
            "搖桿校正資料不會被修改。\n"
            "方案清單與已儲存方案不會被修改。\n"
            "映射層內容會保留，但所有映射層將取消啟用。\n"
            "HidHide 隱藏設定也會取消。"
        )

        if not confirmed:
            return

        # Build a temporary configuration with the canonical profile applied,
        # then reuse the normal loader so every control follows the same source.
        current_config = self.config
        saved_layer_disk_baseline = getattr(self, "_layer_disk_baseline", None)
        saved_layer_managed_paths = getattr(self, "_layer_managed_paths", None)
        saved_layer_folder_snapshot = getattr(self, "_layer_folder_snapshot", None)
        saved_external_layers_pending = getattr(
            self, "_external_layers_pending_apply", False
        )
        defaults_config = load_config(CONFIG_PATH)
        apply_profile(
            defaults_config,
            read_profile("System Default", PROFILE_DIR),
        )
        try:
            self.config = defaults_config
            self.reload_profile_variables()
        finally:
            self.config = current_config
            if saved_layer_disk_baseline is not None:
                self._layer_disk_baseline = saved_layer_disk_baseline
            if saved_layer_managed_paths is not None:
                self._layer_managed_paths = saved_layer_managed_paths
            if saved_layer_folder_snapshot is not None:
                self._layer_folder_snapshot = saved_layer_folder_snapshot
            self._external_layers_pending_apply = saved_external_layers_pending
            # reload_profile_variables() temporarily rebuilt the right-click
            # baseline from the defaults config. Restore the actual saved
            # profile baseline while leaving the reset values unsaved on screen.
            self.build_parameter_default_registry()

        # Reset only this application's HidHide entries. Other applications and
        # devices remain untouched; global cloaking is disabled only when empty.
        hidhide_result = remove_hidhide_configuration(
            HIDHIDE_APPLICATION_PATHS
        )
        self.hidhide_prompt_shown = False
        self._reset_prompt_preferences_to_defaults()
        self.update_hidhide_status(hidhide_result)
        if hidhide_result.get("state") == "error":
            messagebox.showwarning(
                self.tr("HidHide 還原失敗"),
                self.tr(
                    "可調設定已還原，但無法取消 HidHide 隱藏。請先關閉 "
                    "HidHide Configuration Client 後再試。"
                ) + f"\n\n{hidhide_result.get('error') or ''}",
            )

        messagebox.showinfo(
            "還原完成",
            "可調設定已恢復為預設值。\n\n"
            "方案清單與已儲存方案均已保留。\n"
            "請按「儲存/套用」，才會寫入方案並套用至連線。\n"
            "HidHide 可重新設定。"
        )

    def _reset_prompt_preferences_to_defaults(self):
        """Restore every persistent 'do not show again' choice."""
        self._set_hidhide_missing_prompt_dismissed(False)
        self._set_hidhide_setup_prompt_dismissed(False)
        self._set_close_mode_warning_suppressed(False)


    def run_calibration(self):
        if getattr(self, "_close_in_progress", False):
            return
        if getattr(self, "_esp32_operation_active", False):
            self._show_esp32_operation_busy()
            return
        if self._firmware_operation_is_active():
            messagebox.showinfo(
                self.tr("韌體刷寫中"),
                self.tr("ESP32-S3 韌體偵測或刷寫仍在進行，請等待完成。"),
            )
            return
        calibration_path = Path(__file__).with_name("calibration.py")

        if not calibration_path.exists():
            messagebox.showerror(
                "錯誤",
                "找不到 calibration.py。"
            )
            return

        calibration_process = getattr(self, "calibration_process", None)
        if (
            getattr(self, "_calibration_start_job", None) is not None
            or (
                calibration_process is not None
                and calibration_process.poll() is None
            )
        ):
            messagebox.showinfo(
                "校正已啟動",
                "搖桿校正程式正在啟動或已經在執行。"
            )
            return

        # 校正與主連接程式不能同時占用 ESP32 COM Port
        # 或同一支藍牙手把。先正常停止主程式，再稍後啟動。
        restart_pending = getattr(self, "_main_start_job", None) is not None
        self._cancel_scheduled_job("_main_start_job")
        if (
            restart_pending or (
                self.main_process is not None
                and self.main_process.poll() is None
            )
        ):
            self.stop_main_process()
            self._schedule_calibration_start(calibration_path, 500)
            return

        self._start_calibration_process(calibration_path)

    def _schedule_calibration_start(self, calibration_path, delay_ms):
        if getattr(self, "_calibration_start_job", None) is not None:
            return False

        def start_calibration():
            self._calibration_start_job = None
            self._start_calibration_process(calibration_path)

        self._calibration_start_job = self.root.after(
            delay_ms, start_calibration
        )
        return True

    def _start_calibration_process(self, calibration_path):
        if (
            getattr(self, "_close_in_progress", False)
            or getattr(self, "_esp32_operation_active", False)
            or self._firmware_operation_is_active()
        ):
            return False
        main_process = getattr(self, "main_process", None)
        if main_process is not None and main_process.poll() is None:
            return False
        calibration_process = getattr(self, "calibration_process", None)
        if (
            calibration_process is not None
            and calibration_process.poll() is None
        ):
            return False
        try:
            child_env = os.environ.copy()
            child_env["PYTHONUTF8"] = "1"
            self.calibration_process = subprocess.Popen(
                [
                    str(PYTHON_EXE),
                    str(calibration_path)
                ],
                cwd=str(calibration_path.parent),
                env=child_env,
                creationflags=getattr(
                    subprocess,
                    "CREATE_NEW_CONSOLE",
                    0
                )
            )
            return True
        except Exception as exc:
            messagebox.showerror(
                "錯誤",
                f"無法啟動校正程序：\n{exc}"
            )
            return False

    def stop_main_process(self):
        """先正常關閉主連接程式，失敗時再強制終止。"""

        if (
            self.main_process is None
            or self.main_process.poll() is not None
        ):
            self.main_process = None
            return

        try:
            # 先發送 CTRL_BREAK_EVENT，
            # 讓 main.py 有機會執行 finally：
            # 1. 釋放所有鍵盤按鍵
            # 2. 關閉 ESP32 連接
            self.main_process.send_signal(
                signal.CTRL_BREAK_EVENT
            )

            # Audio (1s), dispatcher (2s), XInput (1s), bridge (6s),
            # plus scheduling/log flush headroom before killing the process.
            self.main_process.wait(
                timeout=12
            )

        except subprocess.TimeoutExpired:
            # Firmware's bridge-only host lease covers a stuck/crashed child.
            subprocess.run(
                [
                    "taskkill",
                    "/PID",
                    str(self.main_process.pid),
                    "/T",
                    "/F"
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(
                    subprocess,
                    "CREATE_NO_WINDOW",
                    0
                )
            )

        except Exception:
            # 發送正常關閉訊號失敗時，
            # 使用原本的強制終止方式
            try:
                subprocess.run(
                    [
                        "taskkill",
                        "/PID",
                        str(self.main_process.pid),
                        "/T",
                        "/F"
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(
                        subprocess,
                        "CREATE_NO_WINDOW",
                        0
                    )
                )
            except Exception:
                pass

        self.main_process = None

    def _can_start_main(self):
        if (
            getattr(self, "_close_in_progress", False)
            or getattr(self, "_esp32_operation_active", False)
            or self._firmware_operation_is_active()
            or getattr(self, "_calibration_start_job", None) is not None
        ):
            return False
        for attribute in ("main_process", "calibration_process"):
            process = getattr(self, attribute, None)
            if process is not None and process.poll() is None:
                return False
        return True

    def start_main(self, main_path):
        if not self._can_start_main():
            return False
        self._cancel_scheduled_job("_main_start_job")
        if not self.prepare_hidhide_before_start():
            return False
        # HidHide prompts run a nested Tk loop: calibration, another start,
        # or shutdown may have taken ownership while the prompt was open.
        if not self._can_start_main():
            return False
        try:
            child_env = os.environ.copy()
            child_env["PYTHONUNBUFFERED"] = "1"
            child_env["PYTHONUTF8"] = "1"
            child_env["PYTHONIOENCODING"] = "utf-8"
            child_env["S2P_GUI_PID"] = str(os.getpid())
            # Keep the connector console visible: it is the live status view
            # for connection, pairing, input and transport diagnostics.
            self.main_process = subprocess.Popen(
                [str(PYTHON_EXE), str(main_path)],
                cwd=str(main_path.parent),
                env=child_env,
                creationflags=(
                    getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                ),
            )
            return True
        except Exception as exc:
            messagebox.showerror(
                "錯誤",
                f"無法啟動連接程式：\n{exc}"
            )
            return False

    def _schedule_main_start(self, main_path, delay_ms):
        """Coalesce connector restarts so only the newest request survives."""
        self._cancel_scheduled_job("_main_start_job")
        if getattr(self, "_close_in_progress", False):
            return False

        def start_connector():
            self._main_start_job = None
            self.start_main(main_path)

        self._main_start_job = self.root.after(delay_ms, start_connector)
        return True

    def start_connection_on_launch(self):
        """啟動 GUI 時立即探測傳輸模式並刷新狀態檔。"""
        if not self.refresh_vigembus_status():
            if not self.vigembus_prompt_shown:
                self.prompt_vigembus_install()
            return
        if (
            self.main_process is not None
            and self.main_process.poll() is None
        ):
            return

        main_path = Path(__file__).with_name("main.py")
        if main_path.exists():
            self.start_main(main_path)

    def _current_gui_settings_snapshot(self, *, strict=True):
        """Collect one canonical snapshot for save and dirty-state checks."""
        return canonical_settings_snapshot(
            collect_gui_settings(self, strict=strict)
        )

    def _loaded_config_settings_snapshot(self):
        """Represent the loaded config through the same canonical schema."""
        return canonical_settings_snapshot(
            config_settings_bundle(self, self.config)
        )

    def has_unsaved_changes(self):
        """Compare canonical GUI/config snapshots and mapping-layer baselines."""
        if getattr(self, "_external_layers_pending_apply", False):
            return True
        if getattr(self, "_mapping_layer_load_error", None):
            return True

        try:
            if (
                self._current_gui_settings_snapshot(strict=True)
                != self._loaded_config_settings_snapshot()
            ):
                return True
        except (
            SettingValidationError,
            ValueError,
            TypeError,
            configparser.Error,
            tk.TclError,
        ):
            # Invalid or partially edited text is always an unsaved state.
            return True

        current_layers = json.loads(json.dumps(self.mapping_layers))
        saved_layers = getattr(self, "_layer_disk_baseline", [])
        return current_layers != saved_layers

    def describe_unsaved_changes(self):
        """Return one display line per difference from the saved profile."""
        lines = []
        if getattr(self, "_mapping_layer_load_error", None):
            lines.append(self.tr("映射層檔案有錯誤，修正後才能儲存。"))
        if getattr(self, "_external_layers_pending_apply", False):
            lines.append(self.tr("映射層資料夾已在外部變更，尚未套用。"))

        snapshot_errors = (
            SettingValidationError,
            ValueError,
            TypeError,
            configparser.Error,
            tk.TclError,
        )
        try:
            current = self._current_gui_settings_snapshot(strict=True)
        except snapshot_errors:
            lines.append(self.tr("有欄位的數值無效或尚未輸入完成。"))
            try:
                current = self._current_gui_settings_snapshot(strict=False)
            except snapshot_errors:
                current = None
        if current is not None:
            try:
                saved = self._loaded_config_settings_snapshot()
            except snapshot_errors:
                saved = None
            if saved is not None:
                lines.extend(
                    change.text()
                    for change in describe_settings_changes(
                        saved,
                        current,
                        language=self.language,
                        value_label=self.stick_mode_label,
                        target_label=self.mapping_target_label,
                    )
                )

        lines.extend(
            change.text()
            for change in describe_layer_changes(
                getattr(self, "_layer_disk_baseline", []),
                json.loads(json.dumps(self.mapping_layers)),
                language=self.language,
            )
        )
        return lines

    def revert_unsaved_changes(self):
        """Put every setting and mapping layer back to the saved profile."""
        pending_external_layers = getattr(
            self, "_external_layers_pending_apply", False
        )
        self.mapping_layers = json.loads(
            json.dumps(getattr(self, "_layer_disk_baseline", []))
        )
        self.reload_profile_variables()
        # Layers reloaded from the folder are already the saved state on disk;
        # the running connector still has to receive them on Save/Apply.
        self._external_layers_pending_apply = pending_external_layers
        self.request_adaptive_window_update()

    def prompt_unsaved_changes(self, message, *, title="尚未儲存設定"):
        """Show what changed and return "save", "revert" or "cancel".

        Save stores and applies the current profile (System Default asks for a
        new name instead), Revert discards the edits, and Cancel neither saves
        nor applies anything.
        """
        protected = is_protected_profile(self.active_profile)
        changes = self.describe_unsaved_changes()
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title(self.tr(title))
        window.resizable(False, False)
        window.transient(self.root)
        result = {"choice": "cancel"}

        content = ttk.Frame(window, padding=(12, 12))
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=self.tr(message),
            justify="left",
            wraplength=420,
        ).pack(fill="x", pady=(0, 8))
        ttk.Label(content, text=self.tr("變更內容：")).pack(anchor="w")

        list_frame = ttk.Frame(content)
        list_frame.pack(fill="both", expand=True, pady=(2, 12))
        visible_lines = max(1, min(len(changes), 12))
        change_text = tk.Text(
            list_frame,
            height=visible_lines,
            width=58,
            wrap="word",
            font="TkDefaultFont",
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground="#A0A0A0",
            background="#FFFFFF",
            padx=6,
            pady=4,
            cursor="arrow",
        )
        change_text.insert(
            "1.0",
            "\n".join(f"• {line}" for line in changes)
            if changes else self.tr("無法列出變更內容。"),
        )
        change_text.configure(state="disabled")
        change_text.pack(side="left", fill="both", expand=True)
        if len(changes) > visible_lines:
            scrollbar = ttk.Scrollbar(
                list_frame, orient="vertical", command=change_text.yview
            )
            change_text.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")

        save_text = "另存新方案" if protected else "儲存並套用"

        actions = ttk.Frame(content)
        actions.pack(fill="x")

        def choose(choice):
            result["choice"] = choice
            window.destroy()

        cancel_button = ttk.Button(
            actions,
            text=self.tr("取消"),
            command=lambda: choose("cancel"),
        )
        cancel_button.pack(side="right")
        save_button = ttk.Button(
            actions,
            text=self.tr(save_text),
            command=lambda: choose("save"),
        )
        save_button.pack(side="right", padx=(0, 8))
        revert_button = ttk.Button(
            actions,
            text=self.tr("還原|unsaved"),
            command=lambda: choose("revert"),
        )
        revert_button.pack(side="right", padx=(0, 8))

        def invoke_focused(_event=None):
            focused = window.focus_get()
            if focused in (cancel_button, save_button, revert_button):
                focused.invoke()
            return "break"

        window.bind("<Return>", invoke_focused)
        window.bind("<Escape>", lambda _event: choose("cancel"))
        window.protocol("WM_DELETE_WINDOW", lambda: choose("cancel"))
        window.update_idletasks()
        self._center_child_window(window)
        self._bring_child_to_front(window, cancel_button)
        try:
            self.root.wait_window(window)
        except tk.TclError:
            pass
        return result["choice"]

    def _save_after_unsaved_prompt(self):
        """Run the save the unsaved-changes prompt's Save button stands for."""
        if is_protected_profile(self.active_profile):
            return self.save_profile_as()
        return self.save_current_profile(show_message=False)

    def _confirm_saved_profile_before_esp32_action(self):
        """Ensure ESP32 actions never combine saved and unsaved UI state."""
        if not self.has_unsaved_changes():
            return True
        if not messagebox.askyesno(
            self.tr("尚未儲存設定"),
            self.tr(
                "目前畫面有尚未儲存的變更。\n\n"
                "為避免 ESP32 寫入內容與畫面不一致，必須先將目前方案"
                "儲存並套用。\n\n"
                "是否現在儲存並套用後繼續？"
            ),
        ):
            return False
        saved = (
            self.save_profile_as()
            if is_protected_profile(self.active_profile)
            else self.save_current_profile(show_message=False)
        )
        if not saved:
            return False
        if self.has_unsaved_changes():
            messagebox.showerror(
                self.tr("尚未儲存設定"),
                self.tr(
                    "仍偵測到尚未儲存的變更，已取消 ESP32 操作。"
                ),
            )
            return False
        return True

    def _confirm_esp32_usb_mode_change(self, target_mode):
        """Explain USB re-enumeration before changing standalone personality."""
        if target_mode not in (
            "standalone_hid",
        ):
            return True
        mode_labels = {
            "standalone_hid": "手機 USB HID 模式",
        }
        mode_name = self.tr(mode_labels[target_mode])
        return messagebox.askokcancel(
            self.tr("切換 ESP32 模式"),
            self.tr(
                "即將寫入目前方案並切換為「{mode}」。\n\n"
                "ESP32 會自動重新啟動，USB 裝置將短暫斷線並以新的"
                "身分重新連接。若裝置沒有重新出現，請拔除後重新插入。"
                "\n\n是否繼續？"
            ).format(mode=mode_name),
        )

    def _show_esp32_operation_busy(self):
        messagebox.showinfo(
            self.tr("ESP32 操作進行中"),
            self.tr("ESP32 設定寫入或模式切換仍在進行，請等待完成。"),
            parent=self.root,
        )

    def _begin_esp32_operation(self):
        if getattr(self, "_close_in_progress", False):
            return False
        if getattr(self, "_esp32_operation_active", False):
            self._show_esp32_operation_busy()
            return False
        if self._firmware_operation_is_active():
            messagebox.showinfo(
                self.tr("韌體刷寫中"),
                self.tr("ESP32-S3 韌體偵測或刷寫仍在進行，請等待完成。"),
            )
            return False
        calibration = getattr(self, "calibration_process", None)
        if (
            getattr(self, "_calibration_start_job", None) is not None
            or (calibration is not None and calibration.poll() is None)
        ):
            messagebox.showinfo(
                self.tr("校正已啟動"),
                self.tr("搖桿校正程式正在啟動或已經在執行。"),
            )
            return False
        self._esp32_operation_active = True
        self._esp32_operation_generation = getattr(self, "_esp32_operation_generation", 0) + 1
        self._esp32_transfer_started = False
        self._esp32_result_queue = queue.Queue()
        self._esp32_restart_pending = self._cancel_scheduled_job("_main_start_job")
        button = getattr(self, "write_esp32_button", None)
        if button is not None:
            button.config(state="disabled")
        return True

    def _release_esp32_operation(self, resume_pending=False):
        if not getattr(self, "_esp32_operation_active", False):
            return
        restart = resume_pending and self._esp32_restart_pending
        self._esp32_operation_active = False
        self._esp32_operation_generation += 1
        self._esp32_transfer_started = False
        self._esp32_restart_pending = False
        self._cancel_scheduled_job("_esp32_start_job")
        self._cancel_scheduled_job("_esp32_poll_job")
        button = getattr(self, "write_esp32_button", None)
        if button is not None:
            button.config(state="normal")
        if restart:
            self._resume_connector_after_firmware_check()

    def _queue_esp32_worker(self, target, args, restart_after, delay_ms):
        generation = self._esp32_operation_generation
        results = self._esp32_result_queue
        self._esp32_transfer_started = True

        def worker():
            try:
                target(*args, result_queue=results)
            except Exception as exc:
                results.put(("finish", False, self._settings_error_text(exc), restart_after))

        def start_worker():
            if generation != self._esp32_operation_generation or not self._esp32_operation_active:
                return
            self._esp32_start_job = None
            try:
                threading.Thread(target=worker, daemon=True, name="ESP32Writer").start()
            except Exception as exc:
                self._finish_esp32_profile_write(False, str(exc), restart_after)
                return
            self._poll_esp32_operation(generation)

        try:
            self._esp32_start_job = self.root.after(delay_ms, start_worker)
        except Exception:
            self._esp32_transfer_started = False
            raise

    def _poll_esp32_operation(self, generation):
        if generation != self._esp32_operation_generation or not self._esp32_operation_active:
            return
        self._esp32_poll_job = None
        while True:
            try:
                event = self._esp32_result_queue.get_nowait()
            except queue.Empty:
                self._esp32_poll_job = self.root.after(
                    50, lambda: self._poll_esp32_operation(generation)
                )
                return
            if event[0] == "migration":
                self._show_esp32_mode_migration(event[1])
            elif event[0] == "finish":
                self._finish_esp32_profile_write(*event[1:])
                return

    def write_current_profile_to_esp32(self, target_mode="standalone_hid"):
        if not self._begin_esp32_operation():
            return
        try:
            self._prepare_esp32_profile_write(target_mode)
        finally:
            if not self._esp32_transfer_started:
                self._release_esp32_operation(resume_pending=True)

    def _prepare_esp32_profile_write(self, target_mode):
        """Compile, review and atomically write the visible standalone profile."""
        if not self._confirm_saved_profile_before_esp32_action():
            return
        if not self._confirm_esp32_usb_mode_change(target_mode):
            return
        try:
            settings = self._current_gui_settings_snapshot(strict=True)
            try:
                controller_status = json.loads(
                    STATUS_PATH.read_text(encoding="utf-8")
                )
                if (
                    controller_status.get("state") != "connected"
                    or time.time()
                    - float(controller_status.get("updated_at", 0.0)) > 3.0
                ):
                    controller_status = {}
            except (
                OSError, ValueError, TypeError, json.JSONDecodeError
            ):
                controller_status = {}
            # The connector and the calibration tool save to config.ini while
            # this window is open, so its own copy can hold older values.
            calibration_config = load_config(CONFIG_PATH, persist=False)
            calibration_id = select_standalone_calibration_id(
                calibration_config, controller_status
            )
            # Standalone output cannot read the desktop's per-controller
            # config.ini after writing, so embed the currently selected
            # controller calibration in the atomic profile document.
            settings["calibration"] = load_stick_calibration(
                calibration_config, calibration_id
            )
            accel_bias, accel_matrix = load_accelerometer_calibration(
                calibration_config, calibration_id
            )
            settings["sensor_calibration"] = {
                "controller_id": calibration_id,
                "gyro_bias": load_gyro_bias(calibration_config, calibration_id),
                "accelerometer_bias": accel_bias,
                "accelerometer_matrix": accel_matrix,
                "magnetometer_bias": load_magnetometer_bias(
                    calibration_config, calibration_id
                ),
                "magnetometer_scale": load_magnetometer_scale(
                    calibration_config, calibration_id
                ),
                "magnetometer_matrix": load_magnetometer_matrix(
                    calibration_config, calibration_id
                ),
            }
            compiled = compile_standalone_profile(
                self.profile_name_var.get(),
                settings,
                self.mapping_layers,
                idle_disconnect_minutes=self.idle_disconnect_minutes,
            )
        except (
            SettingValidationError,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            configparser.Error,
            tk.TclError,
        ) as exc:
            messagebox.showerror(
                self.tr("無法建立 ESP32 設定"),
                self._settings_error_text(exc),
            )
            return

        if compiled.issues:
            ignored = [
                issue for issue in compiled.issues
                if issue.severity == "ignored"
            ]
            blocking = [
                issue for issue in compiled.issues
                if issue.severity == "blocking"
            ]
            lines = []
            if blocking:
                lines.extend((
                    self.tr(
                        "下列設定在獨立模式中會改變操作結果："
                    ),
                    *(
                        self._esp32_issue_text(issue)
                        for issue in blocking
                    ),
                ))
                messagebox.showerror(
                    self.tr(
                        "獨立模式設定無法寫入 ESP32"
                    ),
                    "\n".join(lines),
                )
                return
            if ignored:
                lines.extend((
                    self.tr(
                        "下列 Windows 專用設定將被略過："
                    ),
                    *(
                        self._esp32_issue_text(issue)
                        for issue in ignored
                    ),
                ))
            lines.extend((
                "",
                self.tr(
                    "其他相容設定仍可正常寫入。是否確認忽略並繼續？"
                ),
            ))
            if ignored and not messagebox.askyesno(
                self.tr(
                    "部分設定無法寫入 ESP32"
                ),
                "\n".join(lines),
            ):
                return

        was_running = bool(
            self._esp32_restart_pending or (
                self.main_process is not None
                and self.main_process.poll() is None
            )
        )
        if was_running:
            self.stop_main_process()

        # Give the connector process enough time to release the CDC port.
        self._queue_esp32_worker(
            self._write_esp32_profile_worker, (compiled, was_running, target_mode),
            was_running, 500 if was_running else 0,
        )

    def _esp32_issue_text(self, issue):
        separator = ": " if self.language == "en" else "："
        return f"• {self.tr(issue.feature)}{separator}{self.tr(issue.detail)}"

    def _write_esp32_profile_worker(
        self, compiled, restart_after, target_mode, *, result_queue
    ):
        """Perform serial detection and transfer without blocking Tk."""
        try:
            baudrate = self.config.getint(
                "serial", "baudrate", fallback=2_000_000
            )
            firmware = find_esp32_firmware(baudrate)
            port = firmware.get("port") if firmware else None
            if port is None:
                raise StandaloneTransferError(
                    self.tr(
                        "找不到相容的 ESP32。請確認已接上 OTG 連接埠，"
                        "而且沒有其他程式占用 COM 連接埠。"
                    )
                )
            result_queue.put(("migration", firmware))
            result = write_standalone_profile(
                port,
                baudrate,
                compiled,
                target_mode=target_mode,
            )
        except (
            StandaloneTransferError,
            serial.SerialException,
            OSError,
            ValueError,
        ) as exc:
            result_queue.put(("finish", False, str(exc), restart_after))
            return

        if self.language == "en":
            summary = (
                f"The current profile was written safely to ESP32.\n\n"
                f"Slot: {result.get('slot', '?')}\n"
                f"Length: {result.get('length', len(compiled.payload))} bytes\n"
                f"CRC32: {result.get('crc32', f'{compiled.crc32:08x}')}"
            )
        else:
            summary = (
                f"目前方案已安全寫入 ESP32。\n\n"
                f"設定槽：{result.get('slot', '?')}\n"
                f"資料長度：{result.get('length', len(compiled.payload))} bytes\n"
                f"CRC32：{result.get('crc32', f'{compiled.crc32:08x}')}"
            )
        if target_mode == "standalone_hid":
            summary += self.tr(
                "\n\n已啟用手機 USB HID 模式。重新插入手機後，"
                "ESP32 會顯示為「S2P Mobile Gamepad」。\n"
                "此模式不提供手機遊戲震動；是否支援 Home／Capture "
                "等額外按鍵取決於手機系統與遊戲。"
            )
        if result.get("restart_required", False):
            summary += self.tr(
                "\n\nESP32 已自動重新啟動，USB 裝置會短暫消失。"
                "若數秒後沒有重新出現，請拔除後重新插入 ESP32。"
            )
        result_queue.put(("finish", True, summary, restart_after and target_mode != "standalone_hid"))

    def set_esp32_bridge_mode(self):
        if not self._begin_esp32_operation():
            return
        try:
            self._prepare_esp32_bridge_mode()
        finally:
            if not self._esp32_transfer_started:
                self._release_esp32_operation(resume_pending=True)

    def _prepare_esp32_bridge_mode(self):
        """Return compatible firmware to its desktop bridge personality."""
        if not self._confirm_saved_profile_before_esp32_action():
            return
        if not messagebox.askokcancel(
            self.tr("切換 ESP32 模式"),
            self.tr(
                "即將切回 ESP32 橋接模式。\n\n"
                "ESP32 會自動重新啟動，USB 裝置將短暫斷線並重新連接。"
                "若橋接裝置沒有重新出現，請拔除後重新插入 ESP32。"
                "\n\n是否繼續？"
            ),
        ):
            return
        was_running = bool(
            self._esp32_restart_pending or (
                self.main_process is not None
                and self.main_process.poll() is None
            )
        )
        if was_running:
            self.stop_main_process()
        def worker(*, result_queue):
            try:
                baudrate = self.config.getint(
                    "serial", "baudrate", fallback=2_000_000
                )
                port = find_esp32_port(baudrate)
                if port is None:
                    raise StandaloneTransferError(
                        self.tr(
                            "找不到相容的 ESP32。"
                        )
                    )
                result = set_esp32_mode(port, baudrate, "bridge")
            except (
                StandaloneTransferError,
                serial.SerialException,
                OSError,
                ValueError,
            ) as exc:
                result_queue.put(("finish", False, str(exc), was_running))
                return
            message = self.tr(
                "ESP32 已切回橋接模式。程式將自動啟動連接並重新搜尋手把。"
            )
            if result.get("restart_required", False):
                message += self.tr(
                    "\n\nESP32 已自動重新啟動，USB 裝置會短暫消失。"
                    "請等待橋接裝置重新出現；若數秒後仍未出現，"
                    "請拔除後重新插入 ESP32。"
                )
            result_queue.put(("finish", True, message, True))

        self._queue_esp32_worker(worker, (), was_running, 500 if was_running else 0)

    def _finish_esp32_profile_write(self, succeeded, message, restart_after):
        try:
            if succeeded:
                messagebox.showinfo(self.tr("寫入完成"), message)
            else:
                messagebox.showerror(self.tr("ESP32 寫入失敗"), self.tr(message))
        finally:
            self._release_esp32_operation()
        if restart_after:
            main_path = Path(__file__).with_name("main.py")
            if main_path.exists():
                # A USB personality change needs time to disappear and
                # enumerate again before the connector scans serial ports.
                self._schedule_main_start(main_path, 1800)


    def restart_main(self):
        """正常關閉舊的主連接程式，再重新啟動。"""

        # 檢查是否有尚未儲存的設定變更
        if self.has_unsaved_changes():
            choice = self.prompt_unsaved_changes(
                "系統預設有尚未儲存的調整，重新啟動連接程式前要怎麼處理？"
                if is_protected_profile(self.active_profile)
                else "目前方案有尚未儲存的變更，重新啟動連接程式前要怎麼處理？"
            )
            if choice == "cancel":
                return
            if choice == "save":
                if not self._save_after_unsaved_prompt():
                    return
            else:
                self.revert_unsaved_changes()


        # 每次手動重新啟動前都重新檢查，並提供安裝入口。
        if not self.refresh_vigembus_status():
            self.prompt_vigembus_install()
            return

        main_path = Path(__file__).with_name(
            "main.py"
        )

        if not main_path.exists():
            messagebox.showerror(
                "錯誤",
                "找不到 main.py。"
            )
            return

        # 如果舊的連接程式仍在執行，
        # 先正常關閉，再重新啟動
        if (
            self.main_process is not None
            and self.main_process.poll() is None
        ):
            self.stop_main_process()

            # 等待 COM Port 完全釋放
            self._schedule_main_start(main_path, 500)
            return

        if getattr(self, "_main_start_job", None) is not None:
            self._schedule_main_start(main_path, 500)
            return

        # 沒有舊程序時直接啟動
        self.start_main(
            main_path
        )

    def _prompt_close_mode_warning(self):
        """Explain which connection modes survive closing the settings UI."""
        current = getattr(self, "_close_warning_window", None)
        if current is not None:
            try:
                if current.winfo_exists():
                    current.lift()
                    current.focus_set()
                    return False, False
            except (AttributeError, tk.TclError):
                pass

        window = tk.Toplevel(self.root)
        self._close_warning_window = window
        window.withdraw()
        window.title(self.tr("關閉程式"))
        window.resizable(False, False)
        window.transient(self.root)
        result = {"confirmed": False, "suppress": False}
        suppress_var = tk.BooleanVar(master=window, value=False)

        content = ttk.Frame(window, padding=(10, 10))
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=self.tr(
                "結束程式後：\n\n"
                "• 桌面橋接模式會中斷連線。\n"
                "• ESP32 獨立模式會繼續運作。\n"
                "• 擴充工具會一併關閉。"
            ),
            justify="left",
            wraplength=170,
        ).pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(
            content,
            text=self.tr("以後不再提示"),
            variable=suppress_var,
        ).pack(anchor="w")
        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(12, 0))

        def cancel(_event=None):
            window.destroy()

        def confirm(_event=None):
            result["confirmed"] = True
            result["suppress"] = bool(suppress_var.get())
            window.destroy()

        close_button = ttk.Button(
            actions,
            text=self.tr("仍要關閉"),
            command=confirm,
            width=11,
        )
        close_button.pack(side="right")
        cancel_button = ttk.Button(
            actions,
            text=self.tr("取消"),
            command=cancel,
            width=9,
        )
        cancel_button.pack(side="right", padx=(0, 8))
        window.bind("<Escape>", cancel)
        window.protocol("WM_DELETE_WINDOW", cancel)
        window.update_idletasks()
        self._center_child_window(window, width=200)
        self._bring_child_to_front(window, cancel_button)
        try:
            self.root.wait_window(window)
        except tk.TclError:
            pass
        finally:
            if self._close_warning_window is window:
                self._close_warning_window = None
        return result["confirmed"], result["suppress"]

    def _restore_minimized_root_for_close_prompt(self):
        """Give close prompts a mapped owner instead of Tk's (0, 0) fallback."""
        try:
            if self.root.state() != "iconic":
                return False
            self.root.deiconify()
            # Process the map request without waiting indefinitely for a
            # visibility notification from the Windows window manager.
            self.root.update()
            self.root.lift()
            return True
        except (tk.TclError, AttributeError):
            return False

    def on_close(self):
        """Serialize close attempts across modal Tk message loops."""
        if getattr(self, "_close_in_progress", False):
            return
        self._close_in_progress = True
        restore_to_taskbar = self._restore_minimized_root_for_close_prompt()
        try:
            self._perform_on_close()
        except Exception:
            self._close_in_progress = False
            raise
        finally:
            if (
                restore_to_taskbar and
                not getattr(self, "_close_in_progress", False)
            ):
                try:
                    if self.root.winfo_exists():
                        self.root.iconify()
                except (tk.TclError, AttributeError):
                    pass

    def _refuse_close_while_flashing(self):
        """Keep the window that reports the result while esptool is writing."""
        flash_process = getattr(self, "flash_process", None)
        if flash_process is None or flash_process.poll() is not None:
            return False
        self._close_in_progress = False
        messagebox.showinfo(
            self.tr("韌體刷寫中"),
            self.tr("韌體刷寫完成前無法關閉設定視窗。"),
            parent=self.root,
        )
        return True

    def _perform_on_close(self):
        """關閉 GUI 前檢查未儲存設定，並清理所有子程序。"""

        if getattr(self, "_esp32_operation_active", False):
            # Closing is already rejected. Clear the guard before this modal
            # loop can process a completion that needs to restart connection.
            self._close_in_progress = False
            messagebox.showinfo(
                self.tr("ESP32 操作進行中"),
                self.tr("ESP32 操作完成前無法關閉設定視窗。"),
                parent=self.root,
            )
            return

        if self._refuse_close_while_flashing():
            return

        # 先檢查是否有尚未儲存的設定
        if self.has_unsaved_changes():
            choice = self.prompt_unsaved_changes(
                "系統預設有尚未儲存的調整，關閉前要怎麼處理？"
                if is_protected_profile(self.active_profile)
                else "目前方案有尚未儲存的變更，關閉前要怎麼處理？"
            )
            if choice == "cancel" or (
                choice == "save" and not self._save_after_unsaved_prompt()
            ):
                self._close_in_progress = False
                return
            # Revert: closing discards the edits without writing anything.

        # 關閉獨立的搖桿曲線放大視窗。
        suppress_warning = False
        if not self._close_mode_warning_is_suppressed():
            confirmed, suppress_warning = self._prompt_close_mode_warning()
            if not confirmed:
                self._close_in_progress = False
                return
        # Flash mode may have been detected while the prompts above were open.
        if self._refuse_close_while_flashing():
            return
        if suppress_warning:
            # Persist only after every close confirmation succeeded. The setter
            # reloads the latest config under the shared lock, preserving any
            # calibration write that completed during the modal dialog.
            self._set_close_mode_warning_suppressed(True)

        self.close_stick_zoom_window()
        if self._gamepad_test_startup_job is not None:
            try:
                self.root.after_cancel(self._gamepad_test_startup_job)
            except tk.TclError:
                pass
            self._gamepad_test_startup_job = None
        if self._gamepad_test_exit_job is not None:
            try:
                self.root.after_cancel(self._gamepad_test_exit_job)
            except tk.TclError:
                pass
            self._gamepad_test_exit_job = None
        language_restart_job = getattr(
            self, "_gamepad_test_language_restart_job", None
        )
        if language_restart_job is not None:
            try:
                self.root.after_cancel(language_restart_job)
            except tk.TclError:
                pass
            self._gamepad_test_language_restart_job = None
        self._gamepad_test_reopen_requested = False
        self._close_gamepad_test_process()
        self._cancel_scheduled_job("_main_start_job")
        self._cancel_scheduled_job("_calibration_start_job")
        self._finish_flash_operation()

        # 先正常關閉主連接程式
        # 讓 main.py 執行 finally，
        # 釋放鍵盤按鍵並關閉 ESP32 連接
        self.stop_main_process()

        # 關閉校正程式及其所有子程序
        if (
            self.calibration_process is not None
            and self.calibration_process.poll() is None
        ):
            try:
                subprocess.run(
                    [
                        "taskkill",
                        "/PID",
                        str(self.calibration_process.pid),
                        "/T",
                        "/F"
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(
                        subprocess,
                        "CREATE_NO_WINDOW",
                        0
                    )
                )
            except Exception:
                pass

        self._stop_system_tray()
        self._remove_restore_hook()
        self.root.destroy()

    def save_config(self, show_confirmation=True, *, changes=None):
        expected_layers = getattr(self, "_layer_folder_snapshot", None)

        def prepare_layer_write():
            if expected_layers is not None and self._capture_layer_folder_snapshot() != expected_layers:
                raise ValueError("映射層檔案在儲存前已變更。請重新載入後再試。")

        try:
            if self._mapping_layer_load_error:
                raise ValueError(
                    self.tr(
                        "映射層檔案仍包含無法使用的設定，"
                        "修正檔案前不能儲存/套用。"
                    )
                    + "\n\n"
                    + self.tr(self._mapping_layer_load_error)
                )

            pending_custom_mappings = self._find_pending_custom_mappings()
            if pending_custom_mappings:
                raise ValueError(
                    self.tr(
                        "仍有 CUSTOM_KEYBOARD 尚未完成輸入錄製，"
                        "請重新選擇並完成錄製，或改回其他映射。"
                    )
                    + "\n\n"
                    + "\n".join(
                        self.tr(item)
                        for item in pending_custom_mappings[:8]
                    )
                )

            invalid_mapping_targets = self._find_invalid_mapping_targets()
            if invalid_mapping_targets:
                raise ValueError(
                    self.tr(
                        "發現無法連接到執行端輸出的映射設定，"
                        "本次儲存已取消。"
                    )
                    + "\n\n"
                    + "\n".join(
                        self.tr(item)
                        for item in invalid_mapping_targets[:8]
                    )
                )

            # 手動陀螺儀校正由正在執行的連接程式寫入。
            # 儲存 GUI 設定前先合併磁碟最新版，避免覆蓋剛完成的
            # [gyro] / [gyro.<controller>] 校正資料。
            if changes is not None:
                changes.watch(CONFIG_PATH)
            latest = load_config(CONFIG_PATH, persist=False)
            self._sync_saved_gyro_compensation(latest=latest)

            # Save and dirty-state detection now consume the exact same bundle.
            # This prevents new controls from being added to one path but
            # accidentally omitted from the other.
            settings_bundle = collect_gui_settings(self, strict=True)
            apply_gui_settings_to_config(latest, settings_bundle)

            # Layer JSON files contain the shared mappings.  Only the ordered
            # IDs and enabled IDs belong to the active profile.
            store_layer_state(latest, self.mapping_layers)
            save_layers(
                latest,
                self.mapping_layers,
                LAYER_DIR,
                deletable_paths=getattr(self, "_layer_managed_paths", ()),
                before_write=prepare_layer_write,
                changes=changes,
            )

            write = changes.write_config if changes is not None else atomic_write_config
            write(latest, CONFIG_PATH)

            # 重新載入剛剛實際寫入的設定與映射層。映射層編輯器的
            # DoubleVar 會產生 float，而 JSON 載入後會標準化為字串；
            # 若只更新基準、不重載工作資料，內容雖相同仍會被型別差異
            # 誤判為尚未儲存。
            self.config = load_config(CONFIG_PATH, persist=False)
            if changes is not None:
                changes.check_unchanged(CONFIG_PATH)
            base_buttons = dict(self.config.items("buttons"))
            base_sticks = {
                side: dict(self.config.items(f"stick_direction_{side}"))
                for side in ("left", "right")
            }
            (
                self.mapping_layers,
                self._layer_managed_paths,
                _layer_scan_complete,
            ) = load_layers(
                self.config,
                base_buttons,
                base_sticks,
                SWITCH_BUTTONS,
                LAYER_DIR,
                return_metadata=True,
            )
            self._mapping_layer_load_error = None
            self._layer_disk_baseline = json.loads(json.dumps(self.mapping_layers))
            self._layer_folder_snapshot = self._capture_layer_folder_snapshot()
            self._external_layers_pending_apply = False
            self.refresh_mapping_layer_rows()
            self.build_parameter_default_registry()

            if show_confirmation:
                messagebox.showinfo(
                    "儲存完成",
                    "設定已成功儲存至 config.ini。\n"
                    "請由方案的「儲存/套用」完成套用。"
                )

            return True
        
        except SettingValidationError as exc:
            messagebox.showerror(
                self.tr("設定錯誤"),
                exc.localized(self.language),
            )
            return False

        except ValueError as exc:
            error_text = str(exc)

            # Python 內建的數字格式錯誤改成中文提示
            if (
                "could not convert string to float"
                in error_text
            ):
                error_text = (
                    "輸入的數值格式不正確。\n\n"
                    "請確認所有數值欄位只包含有效的數字。"
                )

            elif (
                "invalid literal for int()"
                in error_text
            ):
                error_text = (
                    "輸入的整數格式不正確。\n\n"
                    "請確認 LF／HF 頻率與最大振幅"
                    "只包含有效的整數。"
                )

            messagebox.showerror(
                self.tr("設定錯誤"),
                self.tr(error_text)
            )

            return False

        except OSError as exc:
            messagebox.showerror(
                "儲存失敗",
                "無法安全寫入 config.ini。\n\n"
                f"錯誤資訊：{exc}"
            )
            return False

def show_startup_window(root):
    """Paint the product artwork before the heavier GUI build."""
    language = "zh"
    try:
        language = load_config(CONFIG_PATH).get(
            "gui", "language", fallback="zh"
        ).strip().lower()
    except (OSError, configparser.Error, ValueError):
        pass
    if language not in ("zh", "en"):
        language = "zh"
    # The overlay runs before ConfigGUI has loaded its own config. Keep the
    # console cache aligned so any early GUI diagnostics use the same language
    # without making a second filesystem read.
    set_current_language(language)

    return StartupOverlay(
        root,
        language=language,
        paint_now=True,
    )


def main(instance=None, *, open_gyro=False):
    instance = instance or SingleInstance(SETTINGS_INSTANCE_NAME, action=GYRO_SETTINGS_ACTION)
    if not instance.is_primary:
        try:
            if not open_gyro or not instance.notify_existing(action=True):
                instance.notify_existing()
        finally:
            instance.close()
        return False
    instance_error = getattr(instance, "error", None)
    if instance_error is not None:
        print(f"Single-instance guard unavailable: {instance_error}")

    if _STARTUP_LOG_STREAM is not None:
        write_startup_field(
            _STARTUP_LOG_STREAM, "PHASE", "creating_tk_root"
        )
    try:
        root = keep_tk_root_until_exit(tk.Tk())
        # Tk starts a new root at its small default geometry. Keep it hidden
        # until every widget has been created and final geometry is ready.
        root.withdraw()
        startup_window = show_startup_window(root)
        root._s2p_startup_overlay = startup_window
        try:
            gui = ConfigGUI(root)
        except Exception:
            root._s2p_startup_overlay = None
            startup_window.destroy()
            raise
        if _STARTUP_LOG_STREAM is not None:
            write_startup_field(
                _STARTUP_LOG_STREAM, "PHASE", "config_gui_built"
            )
        root._s2p_startup_overlay = None
        gui.show_initial_window()
        root.update_idletasks()
        gui._flush_dwm_composition()
        startup_window.destroy()
        if open_gyro:
            gui.open_gyro_settings()

        def poll_activation_request():
            try:
                if instance.activation_requested(action=True):
                    gui.open_gyro_settings()
                elif instance.activation_requested():
                    gui.activate_existing_settings()
                root.after(100, poll_activation_request)
            except (OSError, tk.TclError):
                pass

        root.after(100, poll_activation_request)
        if _STARTUP_LOG_STREAM is not None:
            write_startup_field(
                _STARTUP_LOG_STREAM, "PHASE", "gui_visible"
            )
        root.mainloop()
        return True
    finally:
        instance.close()

if __name__ == "__main__":
    main(open_gyro="--gyro-settings" in sys.argv[1:])
