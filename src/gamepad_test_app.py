"""Independent process entry point for the non-modal gamepad test window."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

from config_utils import CONFIG_PATH, atomic_write_config, config_file_lock, load_config
from dialog_layout import (
    StartupBannerText,
    install_centered_dialogs,
    install_focus_new_windows,
    startup_banner_geometry,
)
from gamepad_test_window import GamepadTestWindow, TEST_ICON_PATH, load_tester_icons
from localization import translate_text
from single_instance import (
    GYRO_SETTINGS_ACTION,
    SETTINGS_INSTANCE_NAME,
    SingleInstance,
    activate_tk_window,
    keep_tk_root_until_exit,
)
from version import VERSION


GAMEPAD_TEST_APP_ID = "S2P-XInput-Lite.GamepadTest"
SUPPORTED_LANGUAGES = frozenset(("zh", "en"))
GAMEPAD_TEST_STARTUP_IMAGE = (
    TEST_ICON_PATH.parent / "S2P-XInput-Lite-600x340.png"
)
GAMEPAD_TEST_SPLASH_MIN_SECONDS = 0.75
GAMEPAD_TEST_INSTANCE_NAME = "S2P-XInput-Lite.GamepadTester.v1"


def command_line_language(arguments):
    """Return an explicit supported language from child-process arguments."""
    arguments = tuple(arguments)
    for index, argument in enumerate(arguments):
        if argument == "--language" and index + 1 < len(arguments):
            language = str(arguments[index + 1]).strip().lower()
            return language if language in SUPPORTED_LANGUAGES else None
        if argument.startswith("--language="):
            language = argument.partition("=")[2].strip().lower()
            return language if language in SUPPORTED_LANGUAGES else None
    return None


def configure_windows_taskbar_identity():
    """Keep the tester in its own Windows taskbar group."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            GAMEPAD_TEST_APP_ID
        )
    except (AttributeError, OSError):
        pass


def apply_root_icon(root):
    """Set the icon Windows reads from Tk's hidden application root."""
    if not TEST_ICON_PATH.is_file():
        return None
    try:
        icons = load_tester_icons(root)
        root.iconphoto(True, *icons)
        return icons
    except tk.TclError:
        return None


class GamepadTestStartupOverlay:
    """Show the product banner while the direct tester is constructed."""

    DOT_INTERVAL_MS = 320

    def __init__(self, root, language="zh"):
        self.root = root
        self.language = (
            language if language in SUPPORTED_LANGUAGES else "zh"
        )
        self._dot_count = 3
        self._animation_job = None
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.image = tk.PhotoImage(
            master=self.window,
            file=str(GAMEPAD_TEST_STARTUP_IMAGE),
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
            0, 0, anchor="nw", image=self.image
        )
        self.text = StartupBannerText(
            self.canvas, width, height, self._loading_text, dots=self._dot_count,
        )
        self.window.geometry(startup_banner_geometry(root, width, height))
        self.window.update_idletasks()
        self.window.deiconify()
        self.window.lift()
        self._schedule_animation()
        root.update()

    def _loading_text(self, dots):
        label = translate_text(
            "手把測試程式啟動中", self.language
        )
        return f"v{VERSION} {label}{'.' * dots}"

    def _schedule_animation(self):
        try:
            self._animation_job = self.window.after(
                self.DOT_INTERVAL_MS,
                self._animate,
            )
        except (AttributeError, tk.TclError):
            self._animation_job = None

    def _animate(self):
        self._animation_job = None
        try:
            if not self.window.winfo_exists():
                return
            self._dot_count = (self._dot_count % 3) + 1
            self.text.show(self._dot_count)
            self.window.update_idletasks()
        except (AttributeError, tk.TclError):
            return
        self._schedule_animation()

    def destroy(self):
        job = self._animation_job
        self._animation_job = None
        if job is not None:
            try:
                self.window.after_cancel(job)
            except (AttributeError, tk.TclError):
                pass
        try:
            self.window.destroy()
        except (AttributeError, tk.TclError):
            pass


def notify_parent(message, stream=None):
    """Send one lifecycle message to the settings process."""
    if stream is None:
        stream = getattr(sys.stdout, "buffer", sys.stdout)
    try:
        stream.write(f"{message}\n".encode("ascii"))
        stream.flush()
        return True
    except (
        AttributeError,
        BrokenPipeError,
        OSError,
        UnicodeError,
        TypeError,
        ValueError,
    ):
        return False


def notify_parent_ready(stream=None):
    """Tell the settings process that the tester window is ready."""
    return notify_parent("ready", stream)


def notify_parent_closing(stream=None):
    """Tell the settings process that the tester has begun closing."""
    return notify_parent("closing", stream)


def watch_parent_commands(stream, shutdown_requested, show_requested):
    """Receive all parent commands without ever calling Tk from this thread."""
    while True:
        try:
            command = stream.readline()
        except (AttributeError, OSError, ValueError):
            shutdown_requested.set()
            return
        command = command.strip().lower()
        if command in {b"close", b"quit", b""}:
            shutdown_requested.set()
            return
        if command == b"show":
            show_requested.set()


class GamepadTestHost:
    """The small subset of ConfigGUI needed by GamepadTestWindow.

    This deliberately does not import ConfigGUI. A separate Tcl/Tk
    interpreter keeps the high-refresh tester independent from settings input.
    """

    def __init__(
        self,
        root,
        language=None,
        allow_automatic_update_prompt=True,
    ):
        self.root = root
        self.allow_automatic_update_prompt = bool(
            allow_automatic_update_prompt
        )
        requested = str(language or "").strip().lower()
        config = load_config(CONFIG_PATH, persist=requested not in SUPPORTED_LANGUAGES)
        saved = config.get("gui", "gamepad_tester_language", fallback="").strip().lower()
        if saved in SUPPORTED_LANGUAGES:
            requested = saved
        if requested not in SUPPORTED_LANGUAGES:
            requested = config.get(
                "gui", "language", fallback="zh"
            ).strip().lower()
        self.language = (
            requested if requested in SUPPORTED_LANGUAGES else "zh"
        )

    def tr(self, text):
        return translate_text(text, self.language)

    def open_gyro_settings(self):
        instance = SingleInstance(SETTINGS_INSTANCE_NAME, action=GYRO_SETTINGS_ACTION)
        try:
            if not instance.is_primary and instance.notify_existing(action=True):
                return
        finally:
            instance.close()
        script = Path(__file__).with_name("config_gui.py")
        executable = Path(sys.executable)
        windowed = executable.with_name("pythonw.exe")
        process = subprocess.Popen(
            [str(windowed if windowed.is_file() else executable), str(script), "--gyro-settings"],
            cwd=script.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            ctypes.windll.user32.AllowSetForegroundWindow(process.pid)
        except (AttributeError, OSError):
            pass

    def set_tester_language(self, language):
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported tester language: {language}")
        with config_file_lock():
            config = load_config(CONFIG_PATH, persist=False)
            config.set("gui", "gamepad_tester_language", language)
            atomic_write_config(config, CONFIG_PATH)
        self.language = language


def main(instance=None):
    instance = instance or SingleInstance(GAMEPAD_TEST_INSTANCE_NAME)
    if not instance.is_primary:
        try:
            instance.notify_existing()
        finally:
            instance.close()
        return False
    instance_error = getattr(instance, "error", None)
    if instance_error is not None:
        print(f"Single-instance guard unavailable: {instance_error}")

    # AppUserModelID must be set before the first top-level window is created.
    try:
        configure_windows_taskbar_identity()
        root = keep_tk_root_until_exit(tk.Tk())
        root_icon = apply_root_icon(root)
        # Keep the PhotoImage alive for the complete Tk interpreter lifetime.
        root._gamepad_test_icon = root_icon
        root.withdraw()
        # New dialogs take the keyboard focus from the window that opened them.
        install_focus_new_windows(root)
        host = GamepadTestHost(
            root,
            language=command_line_language(sys.argv[1:]),
            allow_automatic_update_prompt="--parent-pipe" not in sys.argv,
        )
        splash = None
        splash_started_at = time.monotonic()
        if "--parent-pipe" not in sys.argv:
            try:
                splash = GamepadTestStartupOverlay(
                    root, language=host.language
                )
            except (OSError, tk.TclError):
                splash = None
        tester = GamepadTestWindow(host)
        tester.open()
        # System dialogs without a parent would otherwise use the hidden root.
        install_centered_dialogs(lambda: tester.window)
        if splash is not None:
            delay_ms = max(
                0,
                int(round(
                    (
                        GAMEPAD_TEST_SPLASH_MIN_SECONDS
                        - (time.monotonic() - splash_started_at)
                    )
                    * 1000.0
                )),
            )
            root.after(delay_ms, splash.destroy)

        closing = False

        def close_all():
            nonlocal closing
            if closing:
                return
            closing = True
            try:
                if splash is not None:
                    splash.destroy()
                if "--parent-pipe" in sys.argv:
                    notify_parent_closing()
                tester.close()
            finally:
                root.quit()
                try:
                    root.destroy()
                except tk.TclError:
                    pass

        tester.window.protocol("WM_DELETE_WINDOW", close_all)
        if "--parent-pipe" in sys.argv:
            notify_parent_ready()

        if "--parent-pipe" in sys.argv:
            shutdown_requested = threading.Event()
            show_requested = threading.Event()

            def poll_parent_request():
                if shutdown_requested.is_set():
                    close_all()
                elif not closing:
                    if show_requested.is_set():
                        show_requested.clear()
                        tester.open()
                    root.after(50, poll_parent_request)

            threading.Thread(
                target=watch_parent_commands,
                args=(
                    getattr(sys.stdin, "buffer", sys.stdin),
                    shutdown_requested,
                    show_requested,
                ),
                daemon=True,
                name="GamepadTestParentWatch",
            ).start()
            root.after(50, poll_parent_request)

        def poll_activation_request():
            try:
                if instance.activation_requested() and not closing:
                    tester.open()
                    activate_tk_window(tester.window)
                root.after(100, poll_activation_request)
            except (OSError, tk.TclError):
                pass

        root.after(100, poll_activation_request)
        root.mainloop()
        return True
    finally:
        instance.close()


if __name__ == "__main__":
    main()
