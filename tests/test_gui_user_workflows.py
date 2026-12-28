from pathlib import Path
from contextlib import contextmanager
from dataclasses import replace
import json
import os
import shutil
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch
from tkinter import ttk


SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import config_gui
import config_utils
import mapping_layers
import profile_history
import console_i18n
import localization
from direction_deadzones import CUSTOM_DEADZONE_KEY

# Saved before setUp patches the class, for the tests that open the real prompt.
REAL_PROMPT_UNSAVED_CHANGES = config_gui.ConfigGUI.prompt_unsaved_changes


class GUIUserWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.profiles = self.directory / "profiles"
        self.layers = self.directory / "layers"
        self.profiles.mkdir()
        self.layers.mkdir()
        for name in ("System Default", "General", "Action"):
            shutil.copy2(SRC / "profiles" / f"{name}.ini", self.profiles / f"{name}.ini")
        shutil.copy2(SRC / "layers" / "mouse.json", self.layers / "mouse.json")
        self.config_path = self.directory / "config.ini"
        config = config_utils.load_config(self.config_path)
        config.set("gui", "active_profile", "General")
        config.set("gui", "language", "en")
        config_utils.atomic_write_config(config, self.config_path)
        self.errors = []
        self.callback_errors = []
        real_load_layers = config_gui.load_layers

        def load_isolated_layers(*args, **kwargs):
            if len(args) < 5 and "layer_dir" not in kwargs:
                kwargs["layer_dir"] = self.layers
            return real_load_layers(*args, **kwargs)

        for patcher in (
            patch.object(config_gui, "CONFIG_PATH", self.config_path),
            patch.object(config_gui, "PROFILE_DIR", self.profiles),
            patch.object(config_gui, "LAYER_DIR", self.layers),
            patch.object(config_gui, "STATUS_PATH", self.directory / "status.json"),
            patch.object(mapping_layers, "PROFILE_DIR", self.profiles),
            patch.object(config_gui, "load_layers", side_effect=load_isolated_layers),
            patch.object(config_gui, "_GUI_ROOT", None),
            patch.object(config_gui, "_GUI_LANGUAGE", "en"),
            patch.object(console_i18n, "_cached_language", console_i18n.current_language()),
            patch.object(config_gui, "configure_tk_dpi", return_value=1),
            patch.object(config_gui, "is_vigembus_installed", return_value=True),
            patch.object(config_gui.ConfigGUI, "update_driver_status"),
            patch.object(config_gui.ConfigGUI, "update_hidhide_status", return_value={"state": "no_device"}),
            patch.object(config_gui.ConfigGUI, "update_controller_status"),
            patch.object(config_gui.ConfigGUI, "_start_system_tray"),
            patch.object(config_gui.ConfigGUI, "start_connection_on_launch"),
            patch.object(config_gui.ConfigGUI, "start_automatic_update_check"),
            patch.object(config_gui.messagebox, "showinfo"),
            patch.object(config_gui.messagebox, "showwarning"),
            patch.object(config_gui.messagebox, "showerror", side_effect=lambda *args, **kwargs: self.errors.append(args)),
            patch.object(config_gui.messagebox, "askyesnocancel", side_effect=AssertionError("Unexpected confirmation dialog")),
            patch.object(config_gui.messagebox, "askyesno", side_effect=AssertionError("Unexpected confirmation dialog")),
            patch.object(config_gui.ConfigGUI, "prompt_unsaved_changes", side_effect=AssertionError("Unexpected unsaved-changes prompt")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root = None
        self.addCleanup(self.close_gui)
        self.open_gui()

    def open_gui(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda *args: self.callback_errors.append(args)
        self.gui = config_gui.ConfigGUI(self.root)
        self.root.update_idletasks()

    def close_gui(self):
        if self.root is None:
            return
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
            if self.root.winfo_exists():
                self.root.destroy()
        except tk.TclError:
            pass
        finally:
            self.root = None

    def tearDown(self):
        self.close_gui()
        self.assertEqual(self.callback_errors, [])
        self.assertEqual(self.errors, [])

    def test_motor_emulation_is_disabled_only_for_audio_only_rumble(self):
        gui = self.gui
        scale = next(
            widget for widget in gui.audio_motor_emulation_widgets
            if isinstance(widget, ttk.Scale)
        )
        for mode, disabled in (("AUDIO", True), ("MIX", False), ("GAME", False)):
            gui.audio_haptics_mode_var.set(mode)
            gui._update_audio_response_state()
            self.root.update_idletasks()
            self.assertEqual(scale.instate(["disabled"]), disabled, mode)

    def test_failed_profile_switch_keeps_the_layer_list_in_step(self):
        gui = self.gui
        with patch.object(gui, "_ask_mapping_layer_name", return_value="Extra"):
            gui.add_mapping_layer()
        (self.profiles / "Action.ini").write_text("not a profile", encoding="utf-8")
        with patch.object(gui, "prompt_unsaved_changes", return_value="revert"):
            gui.apply_selected_profile("Action")
        self.assertEqual(len(self.errors), 1)
        self.errors.clear()
        self.assertEqual(gui.active_profile, "General")
        cards = gui.mapping_layers_list_frame.winfo_children()
        self.assertEqual(len(cards), len(gui.mapping_layers))
        self.assertEqual(gui.mapping_layers[-1]["name"], "Extra")
        enabled = next(
            widget for row in cards[-1].winfo_children()
            for widget in row.winfo_children()
            if isinstance(widget, ttk.Checkbutton)
        )
        enabled.invoke()
        self.assertFalse(gui.mapping_layers[-1]["enabled"])

    def test_profile_switch_with_revert_drops_unsaved_layers(self):
        gui = self.gui
        saved = [layer["name"] for layer in gui.mapping_layers]
        with patch.object(gui, "_ask_mapping_layer_name", return_value="Extra"):
            gui.add_mapping_layer()
        with patch.object(gui, "prompt_unsaved_changes", return_value="revert"):
            gui.apply_selected_profile("Action")
        self.assertEqual(gui.active_profile, "Action")
        self.assertEqual([layer["name"] for layer in gui.mapping_layers], saved)
        self.assertEqual(
            len(gui.mapping_layers_list_frame.winfo_children()), len(saved)
        )
        self.assertFalse(gui.has_unsaved_changes())

    def test_profile_with_three_decimal_values_can_be_loaded_and_saved(self):
        for name in ("Action", "General"):
            path = self.profiles / f"{name}.ini"
            profile = config_utils.read_config_file(path)
            profile.set("stick_direction_left", "trigger_threshold", "0.125")
            profile.set("stick_direction_left", "release_threshold", "0.095")
            profile.set("stick_curve_left", "deadzone", "0.888")
            profile.set("stick_curve_left", "outer_deadzone", "0.111")
            config_utils.atomic_write_config(profile, path)
        self.close_gui()
        self.open_gui()  # General at startup, then a switch to Action.
        for name in ("General", "Action"):
            with self.subTest(profile=name):
                if name != self.gui.active_profile:
                    self.gui.apply_selected_profile(name)
                self.assertEqual(self.gui.active_profile, name)
                self.assertFalse(self.gui.has_unsaved_changes())
                self.assertTrue(self.gui.save_current_profile(show_message=False))
                self.assertFalse(self.gui.has_unsaved_changes())

    def test_footer_buttons(self):
        gui = self.gui
        calibration = gui.calibration_button
        self.assertEqual(calibration.cget("text"), "Calibrate")
        self.assertEqual(calibration.cget("style"), "Dropdown.TButton")
        self.assertEqual(list(calibration._s2p_dropdown_items()), [
            ("校正搖桿", gui.run_calibration), ("感測器校正", gui.calibrate_gyro),
        ])
        self.assertEqual(
            [gui.tr(label) for label in ("校正搖桿", "感測器校正")],
            ["Stick Calibration", "Sensor Calibration"],
        )
        # Sensor calibration progress is shown on the footer menu button.
        self.assertIs(gui.gyro_calibration_button, calibration)
        # The arrow is a right-aligned style element, not part of the caption.
        self.assertEqual(gui.write_esp32_button.cget("text"), "ESP32")
        self.assertEqual(gui.write_esp32_button.cget("style"), "Dropdown.TButton")
        self.assertIn("Dropdown.arrow", str(ttk.Style(gui.root).layout("Dropdown.TButton")))
        # Import Profile / Import Settings are separate buttons again, and the
        # last profile-row button opens Extensions (Gamepad Test lives there).
        row = gui.extensions_button.master
        captions = {
            int(widget.grid_info()["column"]): widget.cget("text")
            for widget in row.winfo_children() if isinstance(widget, ttk.Button)
        }
        self.assertEqual(
            [captions[column] for column in (4, 5, 6)],
            ["Import Profile", "Import Settings", "Extensions"],
        )
        self.assertFalse(hasattr(gui, "gamepad_test_button"))
        gyro_buttons = [
            widget.cget("text") for widget in gui.gyro_curve_button.master.winfo_children()
            if isinstance(widget, ttk.Button)
        ]
        self.assertNotIn(gui.tr("感測器校正"), gyro_buttons)

    def _restore_commands(self):
        """Footer Restore menu rows that restore a saved version."""
        return [
            entry for entry in self.gui.restore_menu_entries()[2:]
            if entry is not None and entry[1] is not None
        ]

    def test_restore_button_replaces_defaults_in_the_same_footer_cell(self):
        gui = self.gui
        button = gui.restore_button
        self.assertEqual(button.cget("text"), "Restore")
        self.assertEqual(button.cget("style"), "Dropdown.TButton")
        self.assertEqual(
            (int(button.grid_info()["row"]), int(button.grid_info()["column"])),
            (1, 1),
        )
        footer_texts = [
            widget.cget("text") for widget in button.master.winfo_children()
            if isinstance(widget, ttk.Button)
        ]
        self.assertNotIn("Defaults", footer_texts)
        # Nothing saved yet: Reset to Defaults and a disabled note.
        gui.fill_restore_menu(gui.restore_menu)
        self.assertEqual(gui.restore_menu.entrycget(0, "label"), "Reset to Defaults")
        self.assertEqual(gui.restore_menu.type(1), "separator")
        self.assertEqual(
            gui.restore_menu.entrycget(2, "label"),
            "No earlier saved versions of “General” yet.",
        )
        self.assertEqual(gui.restore_menu.entrycget(2, "state"), "disabled")
        self.assertIs(gui.restore_menu_entries()[0][1].__func__, config_gui.ConfigGUI.reset_to_defaults)
        gui.toggle_language()
        self.assertEqual(button.cget("text"), "還原")
        gui.toggle_language()
        self.assertEqual(button.cget("text"), "Restore")

    def test_restore_brings_back_the_version_saved_before_the_last_save(self):
        gui = self.gui
        profile_file = self.profiles / "General.ini"
        original = profile_file.read_bytes()
        gui.audio_haptics_voice_suppression_var.set("0.40")
        self.assertTrue(gui.save_current_profile(show_message=False))
        first = profile_file.read_bytes()
        gui.audio_haptics_voice_suppression_var.set("0.80")
        self.assertTrue(gui.save_current_profile(show_message=False))
        second = profile_file.read_bytes()
        self.assertEqual(gui.profile_history_dir(), self.directory / "profile_history")
        versions = config_gui.list_versions("General", gui.profile_history_dir())
        self.assertEqual([version.read_bytes() for version in versions], [first, original])

        # The menu names the moment each version was saved, newest first.
        commands = self._restore_commands()
        self.assertEqual(
            [label for label, _command in commands],
            [
                f"Restore the version saved {gui.format_profile_version_time(version.saved_at)}"
                for version in versions
            ],
        )
        self.assertEqual(
            gui.restore_menu_entries()[2],
            ("Earlier saved versions of “General”:", None),
        )

        # Declining the confirmation changes nothing.
        with patch.object(config_gui.messagebox, "askyesno", return_value=False):
            self.assertFalse(commands[0][1]())
        self.assertEqual(profile_file.read_bytes(), second)

        gui.audio_haptics_voice_suppression_var.set("0.10")
        with patch.object(config_gui.messagebox, "askyesno", return_value=True) as confirm:
            self.assertTrue(commands[0][1]())
        # Unsaved edits are mentioned before they are dropped.
        self.assertIn("Unsaved changes on screen will be discarded.", confirm.call_args.args[1])
        self.assertEqual(profile_file.read_bytes(), first)
        self.assertEqual(float(gui.audio_haptics_voice_suppression_var.get()), 0.40)
        self.assertEqual(
            config_utils.load_config(self.config_path).getfloat(
                "audio_haptics", "voice_suppression"
            ),
            0.40,
        )
        self.assertFalse(gui.has_unsaved_changes())

        # The save just undone stays available, marked newer, and an older
        # version can be restored next.
        commands = self._restore_commands()
        self.assertEqual(len(commands), 2)
        self.assertTrue(commands[0][0].endswith(" (newer)"))
        self.assertFalse(commands[1][0].endswith("(newer)"))
        with patch.object(config_gui.messagebox, "askyesno", return_value=True) as confirm:
            self.assertTrue(commands[1][1]())
        self.assertNotIn("Unsaved changes", confirm.call_args.args[1])
        self.assertEqual(profile_file.read_bytes(), original)
        self.assertFalse(gui.has_unsaved_changes())
        versions = config_gui.list_versions("General", gui.profile_history_dir())
        self.assertEqual([version.read_bytes() for version in versions], [second, first])

        # Restored content is a normal profile: saving it again works.
        gui.audio_haptics_voice_suppression_var.set("0.60")
        self.assertTrue(gui.save_current_profile(show_message=False))
        self.close_gui()
        self.open_gui()
        self.assertEqual(float(self.gui.audio_haptics_voice_suppression_var.get()), 0.60)

    def test_restore_keeps_at_most_the_history_limit(self):
        gui = self.gui
        for index in range(profile_history.HISTORY_LIMIT + 2):
            gui.audio_haptics_voice_suppression_var.set(f"0.{index + 10}")
            self.assertTrue(gui.save_current_profile(show_message=False))
        self.assertEqual(
            len(self._restore_commands()), profile_history.HISTORY_LIMIT
        )

    def test_system_default_has_no_saved_versions_to_restore(self):
        gui = self.gui
        gui.apply_selected_profile("System Default")
        self.assertEqual(gui.active_profile, "System Default")
        entries = gui.restore_menu_entries()
        self.assertEqual(
            entries[2], ("System Default is read-only and keeps no saved versions.", None)
        )
        self.assertEqual(self._restore_commands(), [])
        before = (self.profiles / "System Default.ini").read_bytes()
        version = profile_history.ProfileVersion(
            self.profiles / "General.ini", config_gui.datetime.now()
        )
        with patch.object(config_gui.messagebox, "showwarning") as warning:
            self.assertFalse(gui.restore_profile_version(version))
        warning.assert_called_once()
        self.assertEqual((self.profiles / "System Default.ini").read_bytes(), before)
        self.assertFalse((self.directory / "profile_history" / "System Default").exists())

    def test_profile_rename_and_delete_carry_saved_versions(self):
        gui = self.gui
        gui.apply_selected_profile("Action")
        gui.audio_haptics_voice_suppression_var.set("0.40")
        self.assertTrue(gui.save_current_profile(show_message=False))
        history = gui.profile_history_dir()
        self.assertEqual(len(config_gui.list_versions("Action", history)), 1)
        with patch.object(config_gui.simpledialog, "askstring", return_value="Fight"):
            gui.rename_selected_profile("Action")
        self.assertEqual(gui.active_profile, "Fight")
        self.assertEqual(config_gui.list_versions("Action", history), [])
        self.assertEqual(len(config_gui.list_versions("Fight", history)), 1)
        self.assertEqual(len(self._restore_commands()), 1)
        gui.apply_selected_profile("General")
        with patch.object(config_gui.messagebox, "askyesno", return_value=True):
            gui.delete_selected_profile("Fight")
        self.assertFalse((history / "Fight").exists())

    class _RunningConnector:
        def __init__(self):
            self.exit_code = None

        def poll(self):
            return self.exit_code

    def _start_sensor_calibration_without_controller(self, prompts, running=None):
        gui = self.gui
        connector = self._RunningConnector()
        gui.main_process = running
        started = []

        def restart_main():
            started.append(True)
            gui.main_process = connector

        asked = []
        self.prompt_messages = []

        def askokcancel(title, message, **_kwargs):
            asked.append(title)
            self.prompt_messages.append(message)
            return prompts.pop(0)

        for patcher in (
            patch.object(gui, "restart_main", side_effect=restart_main),
            patch.object(config_gui.messagebox, "askokcancel", side_effect=askokcancel),
            patch.object(config_gui, "GYRO_CALIBRATION_CONNECT_POLL_MS", 1),
            patch.object(config_gui, "activate_tk_window"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        gui.calibrate_gyro()
        return connector, started, asked

    def _pump_until(self, condition, seconds=2.0):
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.005)

    def test_sensor_calibration_connects_first_and_then_continues(self):
        gui = self.gui
        with patch.object(config_gui, "enqueue_controller_command") as enqueue:
            connector, started, asked = self._start_sensor_calibration_without_controller(
                [True, True],
            )
            # The connection starts at once and the button shows the wait.
            self.assertEqual(started, [True])
            self.assertEqual(asked, ["手把尚未連線"])
            self.assertIn("disabled", gui.gyro_calibration_button.state())
            self.assertEqual(gui.gyro_calibration_button.cget("text"), "Waiting for controller...")
            self.root.update()
            self.assertEqual(asked, ["手把尚未連線"])

            config_gui.STATUS_PATH.write_text(json.dumps({
                "state": "connected", "updated_at": time.time(),
                "controller_id": "pad", "connection_id": "c1",
            }), encoding="utf-8")
            self._pump_until(lambda: enqueue.called)

        # Sensor calibration continued with its first step by itself.
        self.assertEqual(asked, ["手把尚未連線", "感測器校正（1/3）"])
        config_gui.activate_tk_window.assert_called_with(gui.root)
        enqueue.assert_called_once_with("calibrate_gyro", connection_id="c1")
        self.assertIsNone(gui._gyro_calibration_wait_job)

    def test_sensor_calibration_restores_settings_hidden_in_the_tray(self):
        gui = self.gui
        with patch.object(config_gui, "enqueue_controller_command") as enqueue, \
                patch.object(gui, "restore_from_system_tray", return_value=True) as restore:
            self._start_sensor_calibration_without_controller([True, True])
            config_gui.STATUS_PATH.write_text(json.dumps({
                "state": "connected", "updated_at": time.time(),
                "controller_id": "pad", "connection_id": "c1",
            }), encoding="utf-8")
            self._pump_until(lambda: enqueue.called)
        # The tray restore keeps the tray icon in step; no second activation.
        restore.assert_called_once_with()
        config_gui.activate_tk_window.assert_not_called()
        enqueue.assert_called_once_with("calibrate_gyro", connection_id="c1")

    def test_sensor_calibration_wait_ends_when_the_connector_stops_on_an_error(self):
        gui = self.gui
        with patch.object(config_gui.messagebox, "showwarning") as warning:
            self._start_sensor_calibration_without_controller([True])
            # The connector stays open on its error until a key is pressed.
            config_gui.STATUS_PATH.write_text(json.dumps({
                "state": "stopped", "updated_at": time.time() + 0.01,
            }), encoding="utf-8")
            self._pump_until(lambda: warning.called)
        warning.assert_called_once()
        self.assertIn("連接程式視窗", warning.call_args.args[1])
        self.assertNotIn("disabled", gui.gyro_calibration_button.state())
        self.assertIsNone(gui._gyro_calibration_wait_job)

    def test_sensor_calibration_restarts_a_connector_stopped_on_an_error(self):
        config_gui.STATUS_PATH.write_text(json.dumps({
            "state": "stopped", "updated_at": time.time() - 30,
        }), encoding="utf-8")
        _connector, started, asked = self._start_sensor_calibration_without_controller(
            [True], running=self._RunningConnector(),
        )
        # A connector waiting on its error message is restarted, and the old
        # "stopped" written before the wait does not end it.
        self.assertEqual(started, [True])
        self.assertIn("自動啟動連線", self.prompt_messages[0])
        self.root.update()
        self.assertIsNotNone(self.gui._gyro_calibration_wait_job)
        self.assertEqual(self.gui.gyro_calibration_button.cget("text"), "Waiting for controller...")

    def test_sensor_calibration_does_not_wait_when_the_restart_is_cancelled(self):
        gui = self.gui
        config_gui.STATUS_PATH.write_text(json.dumps({
            "state": "stopped", "updated_at": time.time() - 30,
        }), encoding="utf-8")
        gui.main_process = self._RunningConnector()
        with (
            patch.object(config_gui.messagebox, "askokcancel", return_value=True),
            patch.object(gui, "has_unsaved_changes", return_value=True),
            patch.object(gui, "prompt_unsaved_changes", return_value="cancel"),
        ):
            gui.calibrate_gyro()
        self.assertIsNone(getattr(gui, "_gyro_calibration_wait_job", None))
        self.assertNotIn("disabled", gui.gyro_calibration_button.state())

    def test_sensor_calibration_wait_ends_when_the_connector_exits(self):
        gui = self.gui
        with patch.object(config_gui.messagebox, "showwarning") as warning:
            connector, started, asked = self._start_sensor_calibration_without_controller([True])
            connector.exit_code = 1
            self._pump_until(lambda: warning.called)
        warning.assert_called_once()
        self.assertEqual(asked, ["手把尚未連線"])
        self.assertNotIn("disabled", gui.gyro_calibration_button.state())
        self.assertEqual(gui.gyro_calibration_button.cget("text"), "Calibrate")
        self.assertIsNone(gui._gyro_calibration_wait_job)

    def test_sensor_calibration_without_controller_can_be_cancelled(self):
        gui = self.gui
        _connector, started, asked = self._start_sensor_calibration_without_controller([False])
        self.assertEqual(started, [])
        self.assertEqual(asked, ["手把尚未連線"])
        self.assertIsNone(getattr(gui, "_gyro_calibration_wait_job", None))
        self.assertNotIn("disabled", gui.gyro_calibration_button.state())

    def test_extensions_window_manages_a_tool_list(self):
        from gui_sections import extensions as extensions_window
        import extension_bridge
        import time as time_module

        status_path = self.directory / "status.json"
        commands = []
        warnings = []
        picks = []
        opened = []
        quits = []
        for patcher in (
            patch.object(extensions_window, "CONFIG_PATH", self.config_path),
            patch.object(extensions_window, "STATUS_PATH", status_path),
            patch.object(extensions_window, "enqueue_controller_command", commands.append),
            patch.object(extensions_window, "request_tool_quit", quits.append),
            patch.object(
                extensions_window.filedialog, "askopenfilename",
                side_effect=lambda **_kwargs: picks.pop(0),
            ),
            patch.object(
                extensions_window.messagebox, "showwarning",
                side_effect=lambda *args, **_kwargs: warnings.append(args),
            ),
            patch.object(self.gui, "_bring_child_to_front"),
            patch.object(self.gui, "open_gamepad_test_window", lambda: opened.append("tester")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        window = self.gui.open_extensions_window()
        self.assertIs(self.gui.open_extensions_window(), window)
        self.assertEqual(window.title(), "Extensions")
        tree = window._s2p_tree
        buttons = window._s2p_buttons
        conflicts = window._s2p_conflict_label
        tester = extensions_window.BUILTIN_GAMEPAD_TESTER

        def saved():
            return extension_bridge.load_extension_settings(
                config_utils.load_config(self.config_path)
            )

        # The built-in Gamepad Test is always listed and opens even when no
        # tool is enabled; it cannot be removed or given permissions.
        self.assertEqual(tree.get_children(), (tester,))
        self.assertEqual(tree.set(tester, "name"), "Gamepad Test")
        tree.selection_set(tester)
        self.root.update()
        self.assertTrue(buttons["remove"].instate(["disabled"]))
        self.assertTrue(window._s2p_options["allow_input"].instate(["disabled"]))
        buttons["open"].invoke()
        self.assertEqual(opened, ["tester"])
        self.assertEqual(conflicts.cget("text"), "No conflicts")

        # No master switch: adding a tool enables it in the list.
        self.assertFalse(hasattr(window, "_s2p_enabled_checkbox"))
        macro =str(self.directory / "Macro.exe")
        multi = str(self.directory / "Multi.exe")
        picks.extend([macro, macro.upper(), multi])
        buttons["add"].invoke()
        buttons["add"].invoke()  # the same EXE again is refused
        buttons["add"].invoke()
        self.assertEqual(len(warnings), 1)
        settings = saved()
        self.assertTrue(settings.enabled)
        self.assertEqual([tool.path for tool in settings.tools], [macro, multi])
        macro_id, multi_id = (tool.tool_id for tool in settings.tools)
        self.assertEqual(tree.get_children(), (tester, macro_id, multi_id))
        self.assertEqual(
            tree.set(macro_id, "status"), "Waiting for connection (connector not running)",
        )
        self.assertEqual(commands, [])  # no connector running: nothing queued
        self.assertEqual(
            conflicts.cget("text"),
            "No conflicts in the settings (the connection is not running, so running "
            "tools are not checked yet)",
        )
        self.assertEqual(
            [key for key, _label in extensions_window.tray_items(self.gui)],
            [tester, macro_id, multi_id],
        )

        tree.selection_set(macro_id)
        self.root.update()
        window._s2p_options["allow_read"].invoke()
        self.assertTrue(saved().tool(macro_id).allow_read)
        self.assertEqual(tree.set(macro_id, "permissions"), "Input / Read")
        # Hardware keyboard/mouse output is a separate opt-in permission.
        hardware_box = window._s2p_options["allow_hardware"]
        hardware_box.invoke()
        self.assertTrue(saved().tool(macro_id).allow_hardware)
        self.assertEqual(tree.set(macro_id, "permissions"), "Input / Read / Hardware KB/M")
        hardware_box.invoke()
        self.assertFalse(saved().tool(macro_id).allow_hardware)
        desktop_box = window._s2p_options["allow_desktop"]
        desktop_box.invoke()
        self.assertTrue(saved().tool(macro_id).allow_desktop)
        self.assertEqual(tree.set(macro_id, "permissions"), "Input / Read / KB/M input")
        desktop_box.invoke()
        self.assertFalse(saved().tool(macro_id).allow_desktop)

        status_path.write_text(json.dumps({
            "state": "connected", "updated_at": time_module.time(),
            "extensions": {"state": "waiting", "tools": {
                macro_id: {"state": "connected", "name": "Macro Tool"},
                multi_id: {
                    "state": "error", "code": "conflict",
                    "stick": "left", "with_tool": "Macro Tool",
                },
            }, "conflicts": [{
                "kind": "stick", "tool": multi_id, "name": "Multi", "stick": "left",
                "with_id": macro_id, "with_tool": "Macro Tool",
            }]},
        }), encoding="utf-8")
        # Permission changes reach a running connector without a manual restart.
        window._s2p_options["allow_read"].invoke()
        self.assertFalse(saved().tool(macro_id).allow_read)
        self.assertEqual(commands, ["extensions_apply"])
        self.assertEqual(tree.set(macro_id, "name"), "Macro Tool")
        self.assertEqual(tree.set(macro_id, "status"), "Connected")
        self.assertIn("Connection failed", tree.set(multi_id, "status"))
        self.assertIn(
            '"Multi" was refused the Left Stick: "Macro Tool" controls it',
            conflicts.cget("text"),
        )

        buttons["open"].invoke()  # the connector launches the selected tool
        self.assertEqual(commands[-1], f"extensions_connect:{macro_id}")

        tree.selection_set(multi_id)
        self.root.update()
        self.assertEqual(quits, [])
        buttons["toggle"].invoke()
        self.assertFalse(saved().tool(multi_id).enabled)
        self.assertEqual(tree.set(multi_id, "status"), "Disabled")
        self.assertTrue(buttons["open"].instate(["disabled"]))
        # Disabling a tool asks its running copy to quit.
        self.assertEqual(quits, [multi])
        buttons["remove"].invoke()
        self.assertEqual([tool.tool_id for tool in saved().tools], [macro_id])
        self.assertEqual(quits, [multi])  # it was no longer running

        # Unticking a box counts as an answer, so S2P will not ask about it.
        tree.selection_set(macro_id)
        self.root.update()
        self.assertEqual(
            saved().tool(macro_id).declined, ("read", "hardware_output", "desktop_input"),
        )
        status = {
            "state": "connected", "updated_at": time_module.time(),
            "extensions": {"state": "waiting", "tools": {
                macro_id: {"state": "error", "code": "permission_denied", "name": "Macro Tool"},
            }, "conflicts": [{
                "kind": "permission", "tool": macro_id, "name": "Macro Tool",
                "denied": ["read", "desktop_input"],
            }]},
        }
        status_path.write_text(json.dumps(status), encoding="utf-8")
        viewable = patch.object(self.root, "winfo_viewable", return_value=True)
        viewable.start()
        self.addCleanup(viewable.stop)
        self.assertIsNone(extensions_window.check_permission_requests(self.gui, status))

        # Permissions nobody has answered for open one prompt, each ticked.
        extensions_window.apply_extension_settings(self.gui, extension_bridge.ExtensionSettings(
            tools=(replace(saved().tool(macro_id), declined=("hardware_output",)),),
        ))
        prompt = extensions_window.check_permission_requests(self.gui, status)
        self.assertEqual(prompt.title(), "Extension Permission Request")
        self.assertIs(extensions_window.check_permission_requests(self.gui, status), prompt)
        self.assertEqual(list(prompt._s2p_variables), ["read", "desktop_input"])
        self.assertTrue(all(item.get() for item in prompt._s2p_variables.values()))
        prompt._s2p_variables["desktop_input"].set(False)
        applied = len(commands)
        prompt._s2p_buttons["allow"].invoke()
        answered = saved().tool(macro_id)
        self.assertTrue(answered.allow_read)
        self.assertFalse(answered.allow_desktop)
        self.assertEqual(answered.declined, ("hardware_output", "desktop_input"))
        self.assertEqual(commands[applied:], ["extensions_apply"])
        self.assertIsNone(getattr(self.gui, "_permission_prompt", None))
        # The connector is told which tools were asked to quit.
        with patch.object(extensions_window, "request_tool_quit", return_value=True):
            tree.selection_set(macro_id)
            self.root.update()
            buttons["toggle"].invoke()
            buttons["toggle"].invoke()
        self.assertEqual(
            commands[applied + 1:], [f"extensions_apply:{macro_id}", "extensions_apply"],
        )
        # The open Extensions window follows the answer.
        self.assertTrue(window._s2p_options["allow_read"].instate(["selected"]))
        # Until the tool reconnects the connector still reports the old
        # refusal; it is answered, so nothing is asked again.
        self.assertIsNone(extensions_window.check_permission_requests(self.gui, status))
        # Ticking the box later forgets the "don't allow".
        window._s2p_options["allow_desktop"].invoke()
        self.assertTrue(saved().tool(macro_id).allow_desktop)
        self.assertEqual(saved().tool(macro_id).declined, ("hardware_output",))
        window.destroy()
        self.assertIsNone(self.gui._extensions_window)

    def test_extensions_window_checks_tool_updates(self):
        from gui_sections import extensions as extensions_window
        import extension_bridge
        import extension_updates
        import time as time_module

        macro = self.directory / "Macro.exe"
        bare = self.directory / "Bare.exe"
        for exe in (macro, bare):
            exe.write_bytes(b"MZ")
        extension_updates.manifest_path(macro).write_text(json.dumps({
            "format": "s2p-extension", "name": "Macro", "version": "0.1.0",
            "update_url": "https://example.test/feed.json",
        }), encoding="utf-8")
        config = config_utils.load_config(self.config_path)
        extension_bridge.store_extension_settings(config, extension_bridge.ExtensionSettings((
            extension_bridge.ToolSettings("m", str(macro)),
            extension_bridge.ToolSettings("b", str(bare)),
        )))
        config_utils.atomic_write_config(config, self.config_path)

        class Feed:
            requests = []

            def __call__(self, request, timeout):
                self.requests.append(request.full_url)
                import io
                return io.BytesIO(json.dumps({
                    "format": "s2p-extension-updates",
                    "tools": {"Macro": {"version": "0.2.0", "url": "https://example.test/v0.2.0"}},
                }).encode("utf-8"))

        feed = Feed()
        real_check = extension_updates.check_tool_updates
        questions, pages = [], []
        for patcher in (
            patch.object(extensions_window, "CONFIG_PATH", self.config_path),
            patch.object(extensions_window, "STATUS_PATH", self.directory / "status.json"),
            patch.object(
                extensions_window, "check_tool_updates",
                lambda tools, **kwargs: real_check(tools, opener=feed, **kwargs),
            ),
            patch.object(
                extensions_window.messagebox, "askyesno",
                side_effect=lambda title, text, **_kwargs: questions.append(text) or True,
            ),
            patch.object(extensions_window.webbrowser, "open",
                         side_effect=lambda url, new=0: pages.append(url)),
            patch.object(self.gui, "_bring_child_to_front"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        window = self.gui.open_extensions_window()
        tree = window._s2p_tree
        button = window._s2p_buttons["updates"]
        self.assertEqual(button.cget("text"), "Check for Updates")
        self.assertNotIn("·", tree.set("m", "status"))  # nothing checked yet

        button.invoke()
        self.assertTrue(button.instate(["disabled"]))
        deadline = time_module.monotonic() + 5
        while not questions and time_module.monotonic() < deadline:
            self.root.update()
            time_module.sleep(0.02)
        self.assertEqual(feed.requests, ["https://example.test/feed.json"])
        self.assertIn("Macro: v0.1.0 → v0.2.0", questions[0])
        self.assertIn("Tools without update info: 1.", questions[0])
        self.assertEqual(pages, ["https://example.test/v0.2.0"])
        self.assertTrue(button.instate(["!disabled"]))
        self.assertIn("Update available: v0.2.0", tree.set("m", "status"))
        self.assertIn("No update info", tree.set("b", "status"))
        self.assertIn(extension_updates.UPDATE_AVAILABLE, tree.item("m", "tags"))

        # Results stay for this S2P session when the window is opened again.
        window.destroy()
        window = self.gui.open_extensions_window()
        self.assertIn("Update available: v0.2.0", window._s2p_tree.set("m", "status"))
        window.destroy()

    def test_gyro_compensation_settings_save_both_axes(self):
        curve = self.gui.gyro_curve_button
        controls = curve.master.pack_slaves()
        compensation = controls[controls.index(curve) + 1]
        self.assertEqual(compensation.cget("text"), self.gui.tr("補償設定"))
        stabilization = self.gui.gyro_stabilization_button_entry.master.master
        help_buttons = [
            widget for row in stabilization.winfo_children() if isinstance(row, ttk.Frame)
            for widget in row.winfo_children()
            if "抑制突波：保留原本的轉動" in getattr(widget, "parameter_help_text", "")
        ]
        self.assertEqual(len(help_buttons), 1)
        self.assertEqual(help_buttons[0].cget("text"), "?")
        compensation.invoke()
        overlay = self.gui._gyro_compensation_window
        overlay.compensation["X"].set("0.75")
        overlay.compensation["Y"].set("0.16")
        overlay.apply_button.invoke()
        self.assertEqual(float(self.gui.gyro_x_ratio_var.get()), 1.0)
        self.assertEqual(float(self.gui.gyro_y_ratio_var.get()), 1.0)
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.close_gui()
        self.open_gui()
        self.assertEqual(float(self.gui.gyro_y_ratio_var.get()), 1.0)
        self.gui.open_gyro_settings()
        self.assertEqual(self.gui.gyro_settings_tab.master.select(), str(self.gui.gyro_settings_tab))
        overlay = self.gui._gyro_compensation_window
        self.assertEqual(overlay.compensation["X"].get(), "0.75")
        self.assertEqual(overlay.compensation["Y"].get(), "0.16")
        self.gui.apply_selected_profile("Action")
        self.assertEqual(self.gui.active_profile, "Action")
        self.assertFalse(overlay.window.winfo_exists())
        self.gui.open_gyro_compensation_window()
        overlay = self.gui._gyro_compensation_window
        self.assertEqual(overlay.compensation["X"].get(), "1.00")
        self.assertEqual(overlay.compensation["Y"].get(), "1.00")

    def test_gyro_compensation_is_hidden_for_mouse_output(self):
        curve = self.gui.gyro_curve_button
        controls = curve.master
        compensation = next(button for button in controls.pack_slaves()
                            if button.cget("text") == self.gui.tr("補償設定"))
        compensation.invoke()
        overlay = self.gui._gyro_compensation_window

        self.gui.gyro_target_var.set("MOUSE")
        self.assertNotIn(compensation, controls.pack_slaves())
        self.assertFalse(overlay.window.winfo_exists())
        self.gui.open_gyro_compensation_window()
        self.assertFalse(self.gui._gyro_compensation_window.window.winfo_exists())

        for target in ("LEFT_STICK", "RIGHT_STICK"):
            self.gui.gyro_target_var.set(target)
            buttons = controls.pack_slaves()
            self.assertEqual(buttons[buttons.index(curve) + 1], compensation)

    def test_confirming_compensation_preserves_saved_changes_to_an_unchanged_axis(self):
        self.gui.open_gyro_compensation_window()
        overlay = self.gui._gyro_compensation_window
        overlay.compensation["X"].set("0.70")
        overlay.compensation["Y"].set("1.0")

        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "x_compensation", "0.40")
        latest.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(latest, self.config_path)
        config_utils.save_profile(latest, "General", self.profiles)
        overlay.apply_button.invoke()

        self.assertFalse(overlay.window.winfo_exists())
        self.assertEqual(self.gui.gyro_compensation_vars["X"].get(), "0.70")
        self.assertEqual(self.gui.gyro_compensation_vars["Y"].get(), "0.55")
        self.assertTrue(self.gui.has_unsaved_changes())
        self.assertEqual(config_utils.load_config(self.config_path, persist=False).getfloat(
            "gyro_mapping", "x_compensation",
        ), 0.40)

    def test_changing_idle_timeout_does_not_hide_new_compensation_from_the_next_save(self):
        self.gui.open_gyro_compensation_window()
        overlay = self.gui._gyro_compensation_window
        overlay.compensation["X"].set("0.70")
        overlay.apply_button.invoke()

        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(latest, self.config_path)
        config_utils.save_profile(latest, "General", self.profiles)
        with patch.object(config_gui, "enqueue_controller_command") as enqueue:
            self.gui.set_idle_disconnect_minutes(15)
        enqueue.assert_called_once_with("reload_settings")

        with patch.object(config_gui.messagebox, "askyesnocancel", return_value=False):
            self.assertTrue(self.gui.save_current_profile(show_message=False))

        config = config_utils.load_config(self.config_path, persist=False)
        profile = config_utils.read_profile("General", self.profiles)
        self.assertEqual(config.getint("gui", "idle_disconnect_minutes"), 15)
        for saved in (config, profile):
            self.assertEqual(saved.getfloat("gyro_mapping", "x_compensation"), 0.70)
            self.assertEqual(saved.getfloat("gyro_mapping", "y_compensation"), 0.55)

    def test_profile_save_merges_preview_compensation_without_a_conflict_prompt(self):
        self.gui.gyro_compensation_vars["X"].set("0.70")
        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(latest, self.config_path)
        profile = config_utils.read_profile("General", self.profiles)
        profile.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(profile, self.profiles / "General.ini")
        self.gui.sync_profile_directory()

        with patch.object(config_gui.messagebox, "askyesnocancel", return_value=None) as conflict:
            self.assertTrue(self.gui.save_current_profile(show_message=False))
        conflict.assert_not_called()
        saved = config_utils.read_profile("General", self.profiles)
        self.assertEqual(saved.getfloat("gyro_mapping", "x_compensation"), 0.70)
        self.assertEqual(saved.getfloat("gyro_mapping", "y_compensation"), 0.55)

    def test_profile_save_still_confirms_an_external_edit_alongside_compensation(self):
        self.gui.gyro_compensation_vars["X"].set("0.70")
        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(latest, self.config_path)
        profile = config_utils.read_profile("General", self.profiles)
        profile.set("gyro_mapping", "y_compensation", "0.55")
        profile.set("rumble", "lf_strength", "0.91")
        path = self.profiles / "General.ini"
        config_utils.atomic_write_config(profile, path)
        before = path.read_bytes()

        with patch.object(config_gui.messagebox, "askyesnocancel", return_value=None) as conflict:
            self.assertFalse(self.gui.save_current_profile(show_message=False))
        conflict.assert_called_once()
        self.assertEqual(path.read_bytes(), before)

    def test_profile_save_keeps_conflict_prompt_when_both_windows_edit_the_same_axis(self):
        self.gui.gyro_compensation_vars["Y"].set("0.75")
        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "y_compensation", "0.55")
        config_utils.atomic_write_config(latest, self.config_path)
        profile = config_utils.read_profile("General", self.profiles)
        profile.set("gyro_mapping", "y_compensation", "0.55")
        path = self.profiles / "General.ini"
        config_utils.atomic_write_config(profile, path)
        before = path.read_bytes()

        with patch.object(config_gui.messagebox, "askyesnocancel", return_value=None) as conflict:
            self.assertFalse(self.gui.save_current_profile(show_message=False))
        conflict.assert_called_once()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.gui.gyro_compensation_vars["Y"].get(), "0.75")

    def test_switch_reads_the_destination_profile_under_the_config_lock(self):
        # Another S2P window completes a profile update while this one waits for the lock.
        @contextmanager
        def wait_for_other_writer():
            profile = config_utils.read_profile("Action", self.profiles)
            profile.set("gyro_mapping", "y_compensation", "0.55")
            config_utils.atomic_write_config(profile, self.profiles / "Action.ini")
            with config_utils.config_file_lock():
                yield

        with patch.object(config_gui, "config_file_lock", wait_for_other_writer):
            self.gui.apply_selected_profile("Action")

        self.assertEqual(self.gui.active_profile, "Action")
        self.assertEqual(float(self.gui.gyro_compensation_vars["Y"].get()), 0.55)
        config = config_utils.load_config(self.config_path, persist=False)
        self.assertEqual(config.getfloat("gyro_mapping", "y_compensation"), 0.55)
        self.assertFalse(self.gui._external_active_profile_changed)

    def test_edit_save_switch_save_as_and_reopen(self):
        self.assertEqual(self.gui.active_profile, "General")
        self.assertFalse(self.gui.has_unsaved_changes())
        self.gui.lf_strength_var.set("0.37")
        self.gui.left_deadzone_var.set("0.07")
        self.gui.button_vars["A"].set("KEYBOARD:CTRL+A")
        zones = '{"4WAY":[[5,20],[0,0],[0,0],[0,0]]}'
        self.gui.stick_direction_custom_deadzone_vars["LEFT"].set(zones)
        self.assertTrue(self.gui.has_unsaved_changes())
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.assertFalse(self.gui.has_unsaved_changes())
        self.gui.apply_selected_profile("Action")
        self.assertEqual(self.gui.active_profile, "Action")
        self.assertFalse(self.gui.has_unsaved_changes())
        self.assertEqual(self.gui.stick_direction_custom_deadzone_vars["LEFT"].get(), "")
        self.gui.apply_selected_profile("General")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.37)
        self.assertEqual(float(self.gui.left_deadzone_var.get()), 0.07)
        self.assertEqual(self.gui.button_vars["A"].get(), "KEYBOARD:CTRL+A")
        self.assertTrue(self.gui.config.has_option("stick_direction_left", CUSTOM_DEADZONE_KEY))
        self.assertTrue(self.gui.stick_direction_custom_deadzone_vars["LEFT"].get())
        self.assertFalse(self.gui.has_unsaved_changes())
        with patch.object(config_gui.simpledialog, "askstring", return_value="My Profile"):
            self.assertTrue(self.gui.save_profile_as())
        self.assertEqual(self.gui.active_profile, "My Profile")
        self.assertFalse(self.gui.has_unsaved_changes())
        self.close_gui()
        self.open_gui()
        self.assertEqual(self.gui.active_profile, "My Profile")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.37)
        self.assertEqual(self.gui.button_vars["A"].get(), "KEYBOARD:CTRL+A")
        self.assertTrue(self.gui.stick_direction_custom_deadzone_vars["LEFT"].get())
        self.assertFalse(self.gui.has_unsaved_changes())
        self.pump()

    def pump(self):
        self.root.update()
        self.assertEqual(self.callback_errors, [])
        self.assertEqual(self.errors, [])

    def test_profile_transition_cancel_discard_save_and_protected_default(self):
        self.gui.lf_strength_var.set("0.43")
        before = self.config_path.read_bytes()
        with patch.object(self.gui, "prompt_unsaved_changes", return_value="cancel"):
            self.gui.apply_selected_profile("Action")
        self.pump()
        self.assertEqual(self.gui.active_profile, "General")
        self.assertEqual(self.config_path.read_bytes(), before)
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.43)
        self.assertTrue(self.gui.has_unsaved_changes())
        with patch.object(self.gui, "prompt_unsaved_changes", return_value="revert"):
            self.gui.apply_selected_profile("Action")
        self.assertEqual(self.gui.active_profile, "Action")
        self.assertFalse(self.gui.has_unsaved_changes())
        self.gui.apply_selected_profile("General")
        self.gui.lf_strength_var.set("0.43")
        with patch.object(self.gui, "prompt_unsaved_changes", return_value="save"):
            self.gui.apply_selected_profile("Action")
        self.gui.apply_selected_profile("General")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.43)
        self.gui.apply_selected_profile("System Default")
        original = (self.profiles / "System Default.ini").read_bytes()
        self.gui.lf_strength_var.set("0.38")
        with (
            patch.object(self.gui, "prompt_unsaved_changes", return_value="save"),
            patch.object(config_gui.simpledialog, "askstring", return_value="Custom Default"),
        ):
            self.gui.apply_selected_profile("Action")
        self.assertEqual((self.profiles / "System Default.ini").read_bytes(), original)
        self.gui.apply_selected_profile("Custom Default")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.38)
        self.assertFalse(self.gui.has_unsaved_changes())
        self.pump()

    def test_unreadable_config_still_reports_and_finishes_the_language_switch(self):
        broken = config_gui.configparser.ParsingError("config.ini")
        language = self.gui.language
        with (
            patch.object(config_gui, "load_config", side_effect=broken),
            patch.object(config_gui.messagebox, "showerror") as error,
        ):
            self.gui.toggle_language()
            self.gui.set_idle_disconnect_minutes(15)
        self.assertEqual(error.call_count, 2)
        self.assertNotEqual(self.gui.language, language)
        self.assertEqual(
            self.gui.write_esp32_button.cget("text"), self.gui.tr("寫入 ESP32")
        )

    def test_startup_uses_another_profile_when_the_active_one_is_unusable(self):
        path = self.profiles / "Action.ini"
        original = path.read_text(encoding="utf-8")
        for data in (
            original.replace("lf_strength = ", "lf_strength = 9", 1).encode("utf-8"),
            b"just some text",
            "[buttons]\na = \u4e2d\u6587\n".encode("cp950"),
        ):
            with self.subTest(data=data[:20]):
                self.close_gui()
                path.write_bytes(data)
                config = config_utils.load_config(self.config_path)
                config.set("gui", "active_profile", "Action")
                config_utils.atomic_write_config(config, self.config_path)
                config_gui.messagebox.showwarning.reset_mock()
                self.open_gui()
                self.pump()
                self.assertEqual(self.gui.active_profile, "General")
                self.assertEqual(self.gui.profile_name_var.get(), "General")
                self.assertFalse(self.gui.has_unsaved_changes())
                self.assertEqual(path.read_bytes(), data)
                message = config_gui.messagebox.showwarning.call_args.args[1]
                self.assertIn("Action", message)
                self.assertIn("General", message)
                self.assertNotRegex(message, r"[\u4e00-\u9fff]")

    def test_startup_keeps_the_active_profile_while_its_file_is_locked(self):
        path = self.profiles / "Action.ini"
        self.gui.apply_selected_profile("Action")
        self.gui.lf_strength_var.set("0.39")
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        read_bytes = Path.read_bytes
        for failures, warned in ((2, False), (1000, True)):
            with self.subTest(failures=failures):
                self.close_gui()
                config_gui.messagebox.showwarning.reset_mock()
                left = [failures]

                def locked(target, left=left):
                    if target == path and left[0] > 0:
                        left[0] -= 1
                        raise PermissionError(13, "Permission denied", str(target))
                    return read_bytes(target)

                with (
                    patch.object(Path, "read_bytes", locked),
                    patch.object(config_utils.time, "sleep"),
                ):
                    self.open_gui()
                    self.pump()
                self.assertEqual(self.gui.active_profile, "Action")
                self.assertEqual(float(self.gui.lf_strength_var.get()), 0.39)
                config = config_utils.load_config(self.config_path, persist=False)
                self.assertEqual(config.get("gui", "active_profile"), "Action")
                self.assertEqual(config_gui.messagebox.showwarning.called, warned)
                # The file is unchanged, so saving asks about no outside edit.
                self.assertTrue(self.gui.save_current_profile(show_message=False))
        message = config_gui.messagebox.showwarning.call_args.args[1]
        self.assertIn("Action", message)
        self.assertNotRegex(message, r"[\u4e00-\u9fff]")

    def test_trigger_direction_menu_follows_profiles_and_resets(self):
        profile = config_utils.read_profile("Action", self.profiles)
        profile.set("stick_direction_left", "mode", "XINPUT_LT_LINEAR")
        profile.set("stick_direction_left", "analog_direction", "DOWN")
        config_utils.atomic_write_config(profile, self.profiles / "Action.ini")

        def menus(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Combobox) and tuple(child.cget("values")) == (
                    "UP", "DOWN", "LEFT", "RIGHT",
                ):
                    yield child
                yield from menus(child)

        left, right = menus(self.root)
        self.assertEqual((left.get(), right.get()), ("UP", "UP"))
        self.gui.apply_selected_profile("Action")
        self.assertEqual((left.get(), right.get()), ("DOWN", "UP"))
        self.gui.reset_stick_direction_mapping("LEFT")
        self.assertEqual((left.get(), right.get()), ("UP", "UP"))

    def visible_texts(self):
        texts = {}

        def collect(widget):
            try:
                if "text" in widget.keys():
                    texts[str(widget)] = str(widget.cget("text"))
            except tk.TclError:
                pass
            for child in widget.winfo_children():
                collect(child)

        collect(self.root)
        return texts

    def test_switching_language_matches_starting_in_that_language(self):
        config = config_utils.load_config(self.config_path)
        config.set("gui", "language", "zh")
        config_utils.atomic_write_config(config, self.config_path)
        self.gui.toggle_language()  # the window was created in English
        switched = self.visible_texts()
        self.close_gui()
        self.open_gui()
        fresh = self.visible_texts()
        shared = switched.keys() & fresh.keys()
        self.assertGreater(len(shared), 250)
        self.assertEqual(
            {name: switched[name] for name in shared},
            {name: fresh[name] for name in shared},
        )

    def test_switching_language_keeps_the_current_values_on_screen(self):
        gui = self.gui
        for language in ("zh", "en"):  # each switch follows new values
            changed = "0.80" if language == "zh" else "0.90"
            for side, mode in (("LEFT", "MOUSE_WHEEL_LINEAR"), ("RIGHT", "8WAY")):
                gui.stick_direction_mode_vars[side].set(mode)
                gui.stick_direction_trigger_vars[side].set(changed)
                gui.stick_mouse_speed_vars[side].set("1500")
            gui.lf_strength_var.set(changed)
            gui.left_output_shape_var.set("3")
            self.pump()
            before = self.visible_texts()
            gui.toggle_language()
            self.pump()
            self.assertEqual(gui.language, language)
            after = self.visible_texts()
            values = {
                name: text for name, text in before.items()
                if name in after and any(character.isdigit() for character in text)
                and not any(character.isalpha() for character in text)
            }
            self.assertGreater(len(values), 30)
            self.assertIn(f"{float(changed) * 100:.0f}%", values.values())
            self.assertEqual({name: after[name] for name in values}, values)
            self.assertIn({"zh": "滾輪速度", "en": "Wheel Speed"}[language], after.values())

    def test_imported_language_and_idle_timeout_apply_at_once(self):
        source = self.directory / "old"
        (source / "src" / "profiles").mkdir(parents=True)
        (source / "src" / "layers").mkdir()
        config = config_utils.load_config(source / "src" / "config.ini")
        config.set("gui", "language", "zh")
        config.set("gui", "idle_disconnect_minutes", "30")
        config_utils.atomic_write_config(config, source / "src" / "config.ini")
        paths = {
            "config_path": self.config_path,
            "profile_dir": self.profiles, "layer_dir": self.layers,
        }
        scan, apply = config_gui.scan_settings_import, config_gui.apply_settings_import
        self.assertEqual((self.gui.language, self.gui.idle_disconnect_minutes), ("en", 15))
        with (
            patch.object(config_gui.filedialog, "askdirectory", return_value=str(source)),
            patch.object(config_gui, "scan_settings_import", lambda root: scan(root, **paths)),
            patch.object(config_gui, "apply_settings_import",
                         lambda plan, **options: apply(plan, **options, **paths)),
            patch.object(config_gui.messagebox, "askokcancel", return_value=True),
        ):
            self.gui.import_settings_folder()
        self.assertEqual((self.gui.language, self.gui.idle_disconnect_minutes), ("zh", 30))
        self.assertEqual(self.gui.flash_firmware_button.cget("text"), "刷入韌體")
        self.assertEqual(config_gui.messagebox.showinfo.call_args.args[0], "設定匯入完成")
        self.assertFalse(self.gui.has_unsaved_changes(), self.gui.describe_unsaved_changes())

    def test_esp32_write_uses_calibration_saved_while_the_window_is_open(self):
        controller_id = "AABBCCDDEEFF"

        def calibrate(bias, center):
            config = config_utils.load_config(self.config_path)
            sticks = config_utils.load_stick_calibration(config, controller_id)
            sticks["left"]["center"] = center
            config_utils.store_stick_calibration(config, sticks, controller_id)
            config_utils.store_gyro_bias(config, bias, controller_id)
            config_utils.atomic_write_config(config, self.config_path)

        calibrate((1.0, 2.0, 3.0), (2000, 2001))
        self.close_gui()
        self.open_gui()
        calibrate((9.0, 8.0, 7.0), (2100, 2101))  # The connector saves a new one.
        self.assertFalse(self.gui.has_unsaved_changes())
        with (
            patch.object(config_gui, "compile_standalone_profile",
                         side_effect=ValueError("stop here")) as compiled,
            patch.object(self.gui, "_confirm_esp32_usb_mode_change", return_value=True),
            patch.object(config_gui.messagebox, "showerror"),
        ):
            self.gui.write_current_profile_to_esp32()
        settings = compiled.call_args.args[1]
        self.assertEqual(settings["sensor_calibration"]["controller_id"], controller_id)
        self.assertEqual(tuple(settings["sensor_calibration"]["gyro_bias"]), (9.0, 8.0, 7.0))
        self.assertEqual(tuple(settings["calibration"]["left"]["center"]), (2100, 2101))

    def test_language_toggle_and_invalid_input_recovery(self):
        self.gui.lf_strength_var.set("0.39")
        self.gui.button_vars["A"].set("KEYBOARD:CTRL+A")
        for expected in ("zh", "en", "zh", "en"):
            self.gui.toggle_language()
            self.pump()
            self.assertEqual(self.gui.language, expected)
            self.assertEqual(self.gui.button_vars["A"].get(), "KEYBOARD:CTRL+A")
            self.assertTrue(self.gui.has_unsaved_changes())
        before = self.config_path.read_bytes()
        self.gui.lf_strength_var.set("bad input")
        with patch.object(config_gui.messagebox, "showerror") as error:
            self.assertFalse(self.gui.save_current_profile(show_message=False))
        error.assert_called_once()
        self.assertEqual(self.config_path.read_bytes(), before)
        self.gui.lf_strength_var.set("0.39")
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.assertFalse(self.gui.has_unsaved_changes())
        self.close_gui()
        self.open_gui()
        self.pump()
        self.assertEqual(self.gui.language, "en")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.39)
        self.assertEqual(self.gui.button_vars["A"].get(), "KEYBOARD:CTRL+A")
        self.assertFalse(self.gui.has_unsaved_changes())

    def _open_combo_picker(self, variable):
        before_children = set(self.root.winfo_children())
        variable.set("CUSTOM_COMBO")
        with patch.object(self.gui, "_bring_child_to_front"):
            self.gui.open_custom_mapping(variable, mouse_mode="buttons")
        dialog = next(child for child in self.root.winfo_children()
                      if child not in before_children and isinstance(child, tk.Toplevel))
        boxes = {widget.cget("text"): widget for widget in self.descendants(dialog)
                 if isinstance(widget, ttk.Checkbutton)}
        buttons = {widget.cget("text"): widget for widget in self.descendants(dialog)
                   if isinstance(widget, ttk.Button)}
        return dialog, boxes, buttons

    def test_flash_progress_window_updates_and_closes_with_operation(self):
        before_children = set(self.root.winfo_children())
        self.gui._set_flash_progress("first", "detail")
        window = next(child for child in self.root.winfo_children()
                      if child not in before_children and isinstance(child, tk.Toplevel))
        self.gui._set_flash_progress("second step", "")
        texts = [widget.cget("text") for widget in self.descendants(window)
                 if isinstance(widget, ttk.Label)]
        self.assertIn("second step", texts)
        self.assertEqual(  # Updates reuse one window instead of stacking new ones.
            [child for child in self.root.winfo_children()
             if child not in before_children and isinstance(child, tk.Toplevel)],
            [window],
        )
        self.gui._finish_flash_operation()
        self.assertFalse(window.winfo_exists())

    def test_flash_progress_offers_cancel_only_for_cancellable_steps(self):
        before_children = set(self.root.winfo_children())
        cancel = Mock()
        self.gui._set_flash_progress("waiting", "", cancel=cancel)
        window = next(child for child in self.root.winfo_children()
                      if child not in before_children and isinstance(child, tk.Toplevel))
        button = next(widget for widget in self.descendants(window)
                      if isinstance(widget, ttk.Button))
        self.assertEqual(button.winfo_manager(), "pack")
        button.invoke()
        window.tk.call(window.protocol("WM_DELETE_WINDOW"))
        self.assertEqual(cancel.call_count, 2)

        self.gui._set_flash_progress("flashing", "")
        self.assertEqual(button.winfo_manager(), "")
        window.tk.call(window.protocol("WM_DELETE_WINDOW"))
        self.assertEqual(cancel.call_count, 2)
        self.assertTrue(window.winfo_exists())
        self.gui._finish_flash_operation()

    def test_gamepad_combo_picker_saves_and_cancel_restores(self):
        variable = self.gui.button_vars["A"]
        variable.set("B")
        dialog, _boxes, buttons = self._open_combo_picker(variable)
        dialog.destroy()  # Closing the window cancels like the Cancel button.
        self.assertEqual(variable.get(), "B")

        dialog, boxes, buttons = self._open_combo_picker(variable)
        accept = buttons[self.gui.tr("確定")]
        self.assertTrue(accept.instate(["disabled"]))
        boxes["X"].invoke()
        self.assertTrue(accept.instate(["disabled"]))  # One button is not a combo.
        for name in ("Y", "LB", "RB"):
            boxes[name].invoke()
        self.assertTrue(boxes["A"].instate(["disabled"]))  # Four is the limit.
        accept.invoke()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual(variable.get(), "COMBO:X+Y+LB+RB")

        dialog, boxes, buttons = self._open_combo_picker(variable)
        self.assertTrue(boxes["X"].instate(["selected"]))  # Reopening keeps the combo.
        boxes["X"].invoke()
        buttons[self.gui.tr("取消")].invoke()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual(variable.get(), "COMBO:X+Y+LB+RB")

        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.close_gui()
        self.open_gui()
        self.assertEqual(self.gui.button_vars["A"].get(), "COMBO:X+Y+LB+RB")
        self.pump()

    @staticmethod
    def descendants(widget):
        yield widget
        for child in widget.winfo_children():
            yield from GUIUserWorkflowTests.descendants(child)

    def test_switching_tabs_does_not_reread_system_default(self):
        def notebooks(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Notebook):
                    yield child
                yield from notebooks(child)

        main = max(notebooks(self.root), key=lambda notebook: len(notebook.tabs()))
        self.root.deiconify()
        for tab in main.tabs():  # first visits bind the reset menus
            main.select(tab)
            self.root.update()
        real_read = config_gui.read_profile
        with patch.object(config_gui, "read_profile", wraps=real_read) as reads:
            for _round in range(2):
                for tab in main.tabs():
                    main.select(tab)
                    self.root.update()
            self.assertEqual(reads.call_count, 0)
            # The cached defaults follow edits to System Default.ini.
            before = self.gui.gyro_system_defaults()
            path = self.profiles / "System Default.ini"
            stat = path.stat()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
            self.assertEqual(self.gui.gyro_system_defaults(), before)
            self.assertEqual(reads.call_count, 1)

    def test_mapping_layer_checkbox_draws_no_focus_box(self):
        def checkboxes(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Checkbutton):
                    yield child
                yield from checkboxes(child)

        boxes = list(checkboxes(self.gui.mapping_layers_list_frame))
        self.assertTrue(boxes)  # the bundled "mouse" layer
        for box in boxes:
            # Without keyboard focus ttk never draws the dotted focus rectangle.
            self.assertFalse(int(box.cget("takefocus")))

    def test_mapping_layer_management_cancel_and_persistence(self):
        original_layers = len(self.gui.mapping_layers)
        with patch.object(self.gui, "_ask_mapping_layer_name", return_value="Workflow Layer"):
            self.gui.add_mapping_layer()
        self.assertEqual(len(self.gui.mapping_layers), original_layers + 1)
        layer_id = self.gui.mapping_layers[-1]["id"]
        with patch.object(self.gui, "_ask_mapping_layer_name", return_value="Renamed Layer"):
            self.gui.rename_mapping_layer(len(self.gui.mapping_layers) - 1)
        self.gui.move_mapping_layer(len(self.gui.mapping_layers) - 1, -original_layers)
        self.assertEqual(self.gui.mapping_layers[0]["id"], layer_id)
        before_editor = repr(self.gui.mapping_layers)
        before_children = set(self.root.winfo_children())
        with patch.object(self.gui, "_bring_child_to_front"):
            self.gui.edit_mapping_layer(0)
        editor = next(child for child in self.root.winfo_children()
                      if child not in before_children and isinstance(child, tk.Toplevel))
        combo = next(widget for widget in self.descendants(editor)
                     if isinstance(widget, config_gui.MappingCombobox))
        combo.variable.set("KEYBOARD:CTRL+B")
        self.assertEqual(combo.full_text(), "KEYBOARD:CTRL+B")
        next(widget for widget in self.descendants(editor)
             if isinstance(widget, ttk.Button) and widget.cget("text") == self.gui.tr("取消")).invoke()
        self.assertFalse(editor.winfo_exists())
        self.assertEqual(repr(self.gui.mapping_layers), before_editor)
        self.assertTrue(self.gui.has_unsaved_changes())
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.assertFalse(self.gui.has_unsaved_changes())
        self.gui.apply_selected_profile("Action")
        self.gui.apply_selected_profile("General")
        self.assertEqual(self.gui.mapping_layers[0]["id"], layer_id)
        self.assertEqual(self.gui.mapping_layers[0]["name"], "Renamed Layer")
        with patch.object(config_gui.messagebox, "askyesno", return_value=False):
            self.gui.delete_mapping_layer(0)
        self.assertEqual(self.gui.mapping_layers[0]["id"], layer_id)
        with patch.object(config_gui.messagebox, "askyesno", return_value=True):
            self.gui.delete_mapping_layer(0)
        self.assertEqual(len(self.gui.mapping_layers), original_layers)
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        self.close_gui()
        self.open_gui()
        self.assertEqual(len(self.gui.mapping_layers), original_layers)
        self.assertNotIn(layer_id, [layer["id"] for layer in self.gui.mapping_layers])
        self.assertFalse(self.gui.has_unsaved_changes())
        self.pump()

    def test_save_keeps_layer_changed_on_disk_before_folder_watcher_runs(self):
        self.gui.lf_strength_var.set("0.42")
        self.gui.mapping_layers[0]["activation_buttons"] = ["B"]
        layer_path = self.layers / "mouse.json"
        external = json.loads(layer_path.read_text(encoding="utf-8"))
        external["layer"]["activation_buttons"] = ["X", "Y"]
        layer_path.write_text(json.dumps(external), encoding="utf-8")
        disk_layer = layer_path.read_bytes()
        disk_config = self.config_path.read_bytes()

        with patch.object(config_gui.messagebox, "showerror") as error:
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        error.assert_called_once()
        self.assertEqual(layer_path.read_bytes(), disk_layer)
        self.assertEqual(self.config_path.read_bytes(), disk_config)
        self.assertEqual(self.gui.mapping_layers[0]["activation_buttons"], ["B"])
        with patch.object(config_gui.messagebox, "askyesno", return_value=True):
            self.gui.sync_mapping_layer_directory()
        self.assertEqual(self.gui.mapping_layers[0]["activation_buttons"], ["X", "Y"])
        self.assertTrue(self.gui.save_current_profile(show_message=False))

    def test_failed_save_requires_reloading_a_new_external_layer_before_retry(self):
        self.gui.lf_strength_var.set("0.42")
        external = json.loads((self.layers / "mouse.json").read_text(encoding="utf-8"))
        external["layer"]["id"] = "external-layer"
        external_path = self.layers / "External.json"

        def fail_after_external_write(*_args, **_kwargs):
            external_path.write_text(json.dumps(external), encoding="utf-8")
            raise OSError("forced profile write failure")

        with patch.object(config_gui.messagebox, "showerror"):
            with patch.object(config_gui, "save_profile", side_effect=fail_after_external_write):
                self.assertFalse(self.gui.save_current_profile(show_message=False))
            self.assertTrue(external_path.exists())
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        self.assertEqual(json.loads(external_path.read_text(encoding="utf-8")), external)

    def test_failed_save_reads_an_external_config_without_rewriting_it(self):
        self.gui.lf_strength_var.set("0.42")
        external = b"[gui]\nactive_profile = Alpha\n"

        def fail_after_external_write(*_args, **_kwargs):
            self.config_path.write_bytes(external)
            raise OSError("forced profile write failure")

        with (
            patch.object(config_gui.messagebox, "showerror"),
            patch.object(config_gui, "save_profile", side_effect=fail_after_external_write),
        ):
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        self.assertEqual(self.config_path.read_bytes(), external)
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.42)

    def test_failed_save_merges_a_newly_saved_compensation_axis_before_retry(self):
        self.gui.open_gyro_compensation_window()
        overlay = self.gui._gyro_compensation_window
        overlay.compensation["X"].set("0.70")
        overlay.apply_button.invoke()
        latest = config_utils.load_config(self.config_path, persist=False)
        latest.set("gyro_mapping", "y_compensation", "0.55")

        def fail_after_external_write(*_args, **_kwargs):
            config_utils.atomic_write_config(latest, self.config_path)
            config_utils.save_profile(latest, "General", self.profiles)
            raise OSError("forced profile write failure")

        with (
            patch.object(config_gui.messagebox, "showerror"),
            patch.object(config_gui, "save_profile", side_effect=fail_after_external_write),
        ):
            self.assertFalse(self.gui.save_current_profile(show_message=False))
        self.assertEqual(self.gui.gyro_compensation_vars["X"].get(), "0.70")

        with patch.object(config_gui.messagebox, "askyesnocancel", return_value=False):
            self.assertTrue(self.gui.save_current_profile(show_message=False))

        config = config_utils.load_config(self.config_path, persist=False)
        profile = config_utils.read_profile("General", self.profiles)
        for saved in (config, profile):
            self.assertEqual(saved.getfloat("gyro_mapping", "x_compensation"), 0.70)
            self.assertEqual(saved.getfloat("gyro_mapping", "y_compensation"), 0.55)

    def test_save_failure_before_first_write_keeps_compensation_marked_unsaved(self):
        self.gui.open_gyro_compensation_window()
        overlay = self.gui._gyro_compensation_window
        overlay.compensation["X"].set("0.70")
        overlay.apply_button.invoke()
        original = self.config_path.read_bytes()

        with (
            patch.object(config_gui.messagebox, "showerror"),
            patch.object(config_gui, "save_layers", side_effect=OSError("forced layer write failure")),
        ):
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        self.assertEqual(self.config_path.read_bytes(), original)
        self.assertEqual(self.gui.gyro_compensation_vars["X"].get(), "0.70")
        self.assertTrue(self.gui.has_unsaved_changes())

    def test_save_rejects_external_config_edits_during_layer_writes(self):
        self.gui.lf_strength_var.set("0.42")
        self.gui.mapping_layers[0]["activation_buttons"] = ["B"]
        layer_path = self.layers / "mouse.json"
        original_layer = layer_path.read_bytes()
        profile_path = self.profiles / "General.ini"
        original_profile = profile_path.read_bytes()
        external = self.config_path.read_bytes() + b"\n[gyro.EXTERNAL]\nbias = 0.1, 0.2, 0.3\n"
        save_layers = config_gui.save_layers

        def save_layers_then_edit_config(*args, **kwargs):
            result = save_layers(*args, **kwargs)
            self.config_path.write_bytes(external)
            return result

        with (
            patch.object(config_gui, "save_layers", side_effect=save_layers_then_edit_config),
            patch.object(config_gui.messagebox, "showerror"),
        ):
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        self.assertEqual(self.config_path.read_bytes(), external)
        self.assertEqual(profile_path.read_bytes(), original_profile)
        self.assertEqual(layer_path.read_bytes(), original_layer)
        self.assertEqual(self.gui.mapping_layers[0]["activation_buttons"], ["B"])

    def test_save_does_not_copy_a_concurrent_config_edit_into_the_profile(self):
        self.gui.lf_strength_var.set("0.42")
        profile_path = self.profiles / "General.ini"
        original_profile = profile_path.read_bytes()
        external_config = config_utils.load_config(self.config_path, persist=False)
        external_config.set("rumble", "lf_strength", "0.91")
        write = config_utils.SettingsFileChanges.write_config

        def write_then_edit_config(changes, config, path):
            write(changes, config, path)
            config_utils.atomic_write_config(external_config, path)

        with (
            patch.object(config_utils.SettingsFileChanges, "write_config", write_then_edit_config),
            patch.object(config_gui.messagebox, "showerror"),
        ):
            self.assertFalse(self.gui.save_current_profile(show_message=False))

        self.assertEqual(profile_path.read_bytes(), original_profile)
        self.assertEqual(config_utils.load_config(self.config_path, persist=False).get("rumble", "lf_strength"), "0.91")
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.42)

    def test_language_sized_slider_rows_keep_the_right_column_width(self):
        import tkinter.font as tkfont

        font = tkfont.nametofont("TkDefaultFont")
        char_width = font.measure("0")
        rows = self.gui._language_sized_rows
        self.assertGreaterEqual(len(rows), 19)
        widths = {}
        for language in ("en", "zh"):
            if self.gui.language != language:
                self.gui.toggle_language()
            self.root.update_idletasks()
            widths[language] = self.gui.right_frame.winfo_reqwidth()
            for label_widget, scale, _chars, base_chars, base_length in rows:
                with self.subTest(language=language, label=label_widget.cget("text")):
                    chars = int(label_widget.cget("width"))
                    self.assertLessEqual(
                        font.measure(label_widget.cget("text")), chars * char_width
                    )
                    self.assertEqual(
                        chars * char_width + int(scale.cget("length")),
                        base_chars * char_width + base_length,
                    )
        self.assertEqual(widths["en"], widths["zh"])
        self.pump()

    def test_slider_labels_fit_the_font_of_an_english_windows(self):
        import tkinter.font as tkfont
        from gui_sections.language_rows import apply_language_sized_rows

        font = tkfont.nametofont("TkDefaultFont")
        # The font belongs to this test's own Tk root and goes away with it.
        # The sizes of 100% and 125% display scaling.
        for size in (-12, -15):
            font.configure(family="Segoe UI", size=size)
            char_width = font.measure("0")
            for language in ("en", "zh"):
                if self.gui.language != language:
                    self.gui.toggle_language()
                apply_language_sized_rows(self.gui)
                for label_widget, scale, _chars, base_chars, base_length in self.gui._language_sized_rows:
                    with self.subTest(size=size, language=language, label=label_widget.cget("text")):
                        chars = int(label_widget.cget("width"))
                        self.assertLessEqual(
                            font.measure(label_widget.cget("text")), chars * char_width
                        )
                        self.assertEqual(
                            chars * char_width + int(scale.cget("length")),
                            base_chars * char_width + base_length,
                        )

    def test_scrollbar_goes_away_when_the_screen_grows_back(self):
        # A full-screen game lowered the desktop resolution during a layout.
        self.gui._check_focus_save_prompt = Mock()
        self.root.deiconify()
        self.root.update()
        small = (0, 0, 1280, 720)
        large = (0, 0, 2560, 1392)
        with patch.object(self.gui, "get_work_area", return_value=small):
            self.gui.update_adaptive_window()
            self.root.update()
            self.assertTrue(self.gui.scrollbar.winfo_ismapped())
        with patch.object(self.gui, "get_work_area", return_value=large):
            self.gui.poll_work_area()
            self.root.update()
            self.assertFalse(self.gui.scrollbar.winfo_ismapped())
            self.assertEqual(self.gui._adaptive_work_area, large)
            # An unchanged screen does not lay the window out again.
            with patch.object(self.gui, "request_adaptive_window_update") as request:
                self.gui.poll_work_area()
            request.assert_not_called()
        self.pump()

    def test_mouse_wheel_steps_the_eq_band_under_the_pointer(self):
        gui = self.gui
        gui._check_focus_save_prompt = Mock()
        self.root.deiconify()
        notebook = gui.audio_haptics_response_frame.master.master
        notebook.select(gui.audio_haptics_response_frame.master)
        gui.audio_haptics_mode_var.set("AUDIO")
        self.root.update()
        canvas = gui.audio_haptics_eq_canvas
        gains = gui.audio_haptics_band_gain_vars

        def band_x(index):
            return 32 + 274 * index // 5

        def wheel(x, delta, state=0):
            canvas.event_generate(
                "<MouseWheel>", x=x, y=60, delta=delta, state=state
            )
            self.root.update()

        gains[3].set("0.40")
        wheel(band_x(3), 120)
        self.assertEqual(gains[3].get(), "0.45")
        wheel(band_x(3) + 10, -240)
        self.assertEqual(gains[3].get(), "0.35")
        # Shift steps finely.
        wheel(band_x(3), 120, state=1)
        self.assertEqual(gains[3].get(), "0.36")
        # Only the band under the pointer moves, within 0..2.
        gains[0].set("2.00")
        wheel(band_x(0), 120)
        self.assertEqual(gains[0].get(), "2.00")
        gains[5].set("0.00")
        wheel(band_x(5), -120)
        self.assertEqual(gains[5].get(), "0.00")
        self.assertEqual(gains[3].get(), "0.36")
        # Off every band, or with the EQ disabled, nothing changes.
        gains[0].set("1.00")
        wheel(2, 120)
        self.assertEqual(gains[0].get(), "1.00")
        gui.audio_haptics_mode_var.set("GAME")
        self.root.update()
        wheel(band_x(3), 120)
        self.assertEqual(gains[3].get(), "0.36")
        self.pump()

    def test_output_source_never_moves_the_tabs_or_status_rows(self):
        # MIX used to add its ratio row, which made the Advanced Rumble tab
        # the tallest one: the notebook grew, the status rows moved down and
        # the content outgrew the window until a later layout added a
        # scrollbar. The row now stays in place, greyed out unless MIX.
        self.gui._check_focus_save_prompt = Mock()
        self.root.deiconify()
        self.root.update()
        notebook = self.gui.audio_haptics_response_frame.master.master
        notebook.select(self.gui.audio_haptics_response_frame.master)
        status = self.gui.controller_status_label.master
        mix_scale = self.gui.audio_mix_ratio_widgets[1]

        layout = {}
        for language in ("en", "zh"):
            if self.gui.language != language:
                self.gui.toggle_language()
            for mode in ("GAME", "AUDIO", "MIX"):
                self.gui.audio_haptics_mode_var.set(mode)
                self.root.update()
                layout[language, mode] = (
                    self.gui.main_frame.winfo_reqheight(),
                    notebook.winfo_height(),
                    status.winfo_y(),
                )
                self.assertTrue(mix_scale.winfo_ismapped(), mode)
                self.assertEqual(mix_scale.instate(["disabled"]), mode != "MIX", mode)
            self.assertEqual(len({layout[language, mode] for mode in ("GAME", "AUDIO", "MIX")}), 1, layout)
            # No tab is taller than the one that already sets the height.
            other_tabs = [
                notebook.nametowidget(tab).winfo_reqheight()
                for tab in notebook.tabs()
                if notebook.nametowidget(tab) is not self.gui.audio_haptics_response_frame.master
            ]
            self.assertLessEqual(
                self.gui.audio_haptics_response_frame.master.winfo_reqheight(), max(other_tabs)
            )
        # The status rows sit at the bottom of the right column.
        right = self.gui.right_frame
        self.assertEqual(status.winfo_y() + status.winfo_height(), right.winfo_height())
        self.pump()

    def test_unsaved_changes_are_listed_and_reverted(self):
        self.gui.lf_strength_var.set("0.44")
        self.gui.button_vars["A"].set("KEYBOARD:CTRL+A")
        self.assertTrue(self.gui.has_unsaved_changes())

        lines = self.gui.describe_unsaved_changes()

        self.assertTrue(any(
            line.startswith("Rumble · LF strength:") and line.endswith("→ 0.44")
            for line in lines
        ), lines)
        self.assertTrue(any(line.startswith("Button mapping · A:") for line in lines), lines)
        for line in lines:
            self.assertNotRegex(line, r"[一-鿿]")

        self.gui.revert_unsaved_changes()
        self.pump()
        self.assertFalse(self.gui.has_unsaved_changes())
        self.assertEqual(self.gui.describe_unsaved_changes(), [])
        self.assertNotEqual(float(self.gui.lf_strength_var.get()), 0.44)

    def test_unsaved_changes_prompt_lists_changes_and_returns_each_choice(self):
        # Showing the window must not also start the leave-window prompt.
        self.gui._check_focus_save_prompt = Mock()
        self.root.deiconify()
        self.gui.lf_strength_var.set("0.44")
        seen = {}

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        def press(label):
            def find_and_press():
                for window in self.root.winfo_children():
                    if not isinstance(window, tk.Toplevel):
                        continue
                    widgets = list(descendants(window))
                    texts = [
                        widget.get("1.0", "end").strip()
                        for widget in widgets
                        if isinstance(widget, tk.Text)
                    ]
                    buttons = {
                        str(widget.cget("text")): widget
                        for widget in widgets
                        if isinstance(widget, ttk.Button)
                    }
                    seen.update(title=window.title(), texts=texts, buttons=sorted(buttons))
                    buttons[label].invoke()
                    return
                self.root.after(20, find_and_press)
            self.root.after(20, find_and_press)

        for label, expected in (
            ("Cancel", "cancel"),
            ("Save/Apply", "save"),
            ("Revert", "revert"),
        ):
            with self.subTest(label=label):
                press(label)
                choice = REAL_PROMPT_UNSAVED_CHANGES(
                    self.gui, "目前方案有尚未儲存的變更。"
                )
                self.assertEqual(choice, expected)
                self.assertEqual(seen["title"], "Unsaved Settings")
                self.assertEqual(seen["buttons"], ["Cancel", "Revert", "Save/Apply"])
                self.assertIn("Rumble · LF strength:", seen["texts"][0])
        # The prompt only answers; the caller decides what to do.
        self.assertTrue(self.gui.has_unsaved_changes())
        self.pump()

    def test_close_and_restart_follow_the_unsaved_prompt_choice(self):
        self.gui.lf_strength_var.set("0.44")
        saved_strength = config_utils.read_profile("General", self.profiles).get("rumble", "lf_strength")
        with (
            patch.object(self.gui, "prompt_unsaved_changes", return_value="revert"),
            patch.object(self.gui, "refresh_vigembus_status", return_value=False),
            patch.object(self.gui, "prompt_vigembus_install", return_value=False),
        ):
            self.gui.restart_main()
        self.assertFalse(self.gui.has_unsaved_changes())
        self.assertEqual(
            config_utils.read_profile("General", self.profiles).get("rumble", "lf_strength"),
            saved_strength,
        )

        self.gui.lf_strength_var.set("0.45")
        with (
            patch.object(self.gui, "prompt_unsaved_changes", return_value="save"),
            patch.object(self.gui, "_close_mode_warning_is_suppressed", return_value=False),
            patch.object(self.gui, "_prompt_close_mode_warning", return_value=(False, False)),
        ):
            self.gui.on_close()
        self.assertTrue(self.root.winfo_exists())
        self.assertEqual(
            config_utils.read_profile("General", self.profiles).getfloat("rumble", "lf_strength"),
            0.45,
        )

        self.gui.lf_strength_var.set("0.46")
        before = (self.profiles / "General.ini").read_bytes()
        with (
            patch.object(self.gui, "prompt_unsaved_changes", return_value="revert"),
            patch.object(self.gui, "_close_mode_warning_is_suppressed", return_value=True),
        ):
            self.gui.on_close()
        self.assertFalse(self.root.tk.call("info", "commands", str(self.root)))
        self.assertEqual((self.profiles / "General.ini").read_bytes(), before)
        self.close_gui()

    def test_close_and_restart_prompts_name_the_system_default(self):
        self.gui.apply_selected_profile("System Default")
        self.gui.lf_strength_var.set("0.39")
        with patch.object(self.gui, "prompt_unsaved_changes", return_value="cancel") as prompt:
            self.gui.restart_main()
            self.gui.on_close()
        messages = [call.args[0] for call in prompt.call_args_list]
        self.assertEqual(len(messages), 2)
        for message in messages:
            self.assertTrue(message.startswith("系統預設"), message)
            self.assertIsNotNone(localization.EN_TEXT.get(message), message)
        self.assertTrue(self.root.winfo_exists())
        self.pump()

    def test_cancel_close_then_save_close_and_reopen(self):
        self.gui.lf_strength_var.set("0.44")
        with patch.object(self.gui, "prompt_unsaved_changes", return_value="cancel"):
            self.gui.on_close()
        self.assertTrue(self.root.winfo_exists())
        self.assertFalse(self.gui._close_in_progress)
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.44)
        self.assertTrue(self.gui.save_current_profile(show_message=False))
        with (
            patch.object(self.gui, "_close_mode_warning_is_suppressed", return_value=False),
            patch.object(self.gui, "_prompt_close_mode_warning", return_value=(False, False)),
        ):
            self.gui.on_close()
        self.assertTrue(self.root.winfo_exists())
        self.assertFalse(self.gui._close_in_progress)
        with (
            patch.object(self.gui, "_close_mode_warning_is_suppressed", return_value=False),
            patch.object(self.gui, "_prompt_close_mode_warning", return_value=(True, False)),
        ):
            self.gui.on_close()
        self.assertFalse(self.root.tk.call("info", "commands", str(self.root)))
        self.close_gui()
        self.open_gui()
        self.assertEqual(float(self.gui.lf_strength_var.get()), 0.44)
        self.assertFalse(self.gui.has_unsaved_changes())
        self.pump()


    def test_bundled_profiles_use_values_the_controls_can_reach(self):
        """A value between two steps is shown rounded and cannot be set again."""
        controls = []
        bind = config_gui.ConfigGUI.bind_numeric_scrubber

        def record(gui, widget, variable, minimum, maximum, **options):
            controls.append((variable, minimum, maximum, options))
            return bind(gui, widget, variable, minimum, maximum, **options)

        self.close_gui()
        with patch.object(config_gui.ConfigGUI, "bind_numeric_scrubber", record):
            self.open_gui()

        def settings():
            sections = self.gui._current_gui_settings_snapshot(strict=False)["sections"]
            return {
                (section, key): value
                for section, values in dict(sections).items()
                for key, value in dict(values).items()
            }

        # Move each control and see which saved setting follows it.
        steps = {}
        for variable, minimum, maximum, options in controls:
            allowed = options.get("allowed_values")
            original, before = variable.get(), settings()
            for value in (allowed or (minimum, maximum))[0], (allowed or (minimum, maximum))[-1]:
                variable.set(f"{value:g}")
                for setting, saved in settings().items():
                    if saved != before[setting]:
                        steps.setdefault(setting, (minimum, maximum, options.get("step"), allowed))
            variable.set(original)
        self.assertIn(("audio_haptics", "strength"), steps)
        self.assertIn(("gyro_mapping", "tilt_smoothing_ms"), steps)
        self.assertGreater(len(steps), 50)

        unreachable = []
        for name in (
            "Action", "Audio", "FPS-COMP", "FPS-IMM", "General", "Movie",
            "Racing", "Rhythm", "System Default",
        ):
            profile = config_utils.read_profile(name, SRC / "profiles")
            for (section, key), (minimum, maximum, step, allowed) in steps.items():
                value = profile.getfloat(section, key)
                nearest = config_gui.normalize_slider_input(
                    value, minimum, maximum, step=step, allowed_values=allowed
                )
                if abs(nearest - value) > 1e-6:
                    unreachable.append(f"{name}: {section}.{key} = {value:g}")
        self.assertEqual(unreachable, [])


if __name__ == "__main__":
    unittest.main()
