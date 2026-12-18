import os
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import config_gui
import system_tray


class SystemTrayBackendTests(unittest.TestCase):
    def test_custom_icon_contains_common_windows_tray_sizes(self):
        icon_data = (ROOT / "image" / "icon.ico").read_bytes()
        reserved, image_type, image_count = struct.unpack_from(
            "<HHH", icon_data
        )
        self.assertEqual((reserved, image_type), (0, 1))
        sizes = []
        for index in range(image_count):
            width, height = struct.unpack_from(
                "<BB", icon_data, 6 + (index * 16)
            )
            sizes.append((width or 256, height or 256))
        self.assertTrue({16, 20, 24, 32, 40, 48, 256}.issubset(
            {width for width, height in sizes if width == height}
        ))

    def test_actions_are_nonblocking_and_fifo(self):
        tray = system_tray.SystemTrayIcon("Test")
        self.assertIsNone(tray.get_action())

        tray._actions.put("show")
        tray._actions.put("exit")

        self.assertEqual(tray.get_action(), "show")
        self.assertEqual(tray.get_action(), "exit")
        self.assertIsNone(tray.get_action())

    def test_menu_labels_can_change_without_restarting_thread(self):
        tray = system_tray.SystemTrayIcon("Test")

        tray.update_labels("顯示設定", "結束程式")

        self.assertEqual(tray._show_label, "顯示設定")
        self.assertEqual(tray._exit_label, "結束程式")

    @unittest.skipUnless(os.name == "nt", "native tray requires Windows")
    def test_native_message_window_starts_and_stops_without_showing_icon(self):
        tray = system_tray.SystemTrayIcon(
            "S2P tray test",
            icon_path=ROOT / "image" / "icon.ico",
        )
        try:
            self.assertTrue(tray.start())
            self.assertTrue(tray.available)
            self.assertFalse(tray.visible)
            self.assertTrue(tray._owned_icons)
        finally:
            tray.stop()
        self.assertFalse(tray.available)


class ConfigGuiTrayTests(unittest.TestCase):
    @staticmethod
    def gui():
        gui = object.__new__(config_gui.ConfigGUI)
        gui.root = Mock()
        gui._hidden_to_system_tray = False
        gui._system_tray_poll_job = None
        gui._root_restore_pending = False
        gui._hide_restore_splash = Mock()
        gui._begin_root_restore_cycle = Mock(return_value=1)
        gui._root_restore_cloaked = False
        gui._root_restore_animation_off = False
        gui._set_root_dwm_flag = Mock(return_value=True)
        return gui

    def test_close_button_hides_only_after_tray_icon_is_confirmed(self):
        gui = self.gui()
        gui.main_process = object()
        gui._system_tray = Mock(available=True)
        gui._system_tray.show.return_value = True
        # A modal dialog holds the grab; Tcl reports its path.
        gui.root.tk.call.side_effect = (
            lambda *args: ".modal" if args[:2] == ("grab", "current") else ""
        )

        self.assertTrue(gui._hide_to_system_tray())

        self.assertTrue(gui._hidden_to_system_tray)
        self.assertTrue(gui._root_restore_pending)
        gui._system_tray.show.assert_called_once_with()
        gui.root.tk.call.assert_any_call("grab", "release", ".modal")
        gui.root.withdraw.assert_called_once_with()
        self.assertIsNotNone(gui.main_process)

    def test_failed_tray_icon_keeps_settings_in_taskbar(self):
        gui = self.gui()
        gui._system_tray = Mock(available=True)
        gui._system_tray.show.return_value = False

        self.assertFalse(gui._hide_to_system_tray())

        self.assertFalse(gui._hidden_to_system_tray)
        gui.root.withdraw.assert_not_called()

    def test_lost_tray_backend_schedules_emergency_restore(self):
        gui = self.gui()
        gui._hidden_to_system_tray = True
        gui._system_tray = Mock(available=False)

        gui._schedule_system_tray_poll()

        gui.root.after_idle.assert_called_once_with(
            gui.restore_from_system_tray
        )

    def test_close_button_hides_to_tray_and_keeps_running(self):
        gui = self.gui()
        gui._hide_to_system_tray = Mock(return_value=True)
        gui.on_close = Mock()

        gui.close_to_system_tray()

        gui._hide_to_system_tray.assert_called_once_with()
        gui.on_close.assert_not_called()

    def test_close_button_closes_when_the_tray_is_unavailable(self):
        gui = self.gui()
        gui._hide_to_system_tray = Mock(return_value=False)
        gui.on_close = Mock()

        gui.close_to_system_tray()

        gui.on_close.assert_called_once_with()

    def test_minimize_stays_in_the_taskbar(self):
        gui = self.gui()
        gui._system_tray = Mock(available=True)
        gui._hide_to_system_tray = Mock()
        gui._hide_root_until_restore_painted = Mock()
        gui._disable_root_restore_animation = Mock()
        gui.root.state.return_value = "iconic"
        scheduled = []
        gui.root.after.side_effect = (
            lambda delay, callback: scheduled.append((delay, callback)) or "job"
        )

        with patch.object(config_gui, "release_grab") as release:
            gui._on_root_unmap()
            for _delay, callback in scheduled:
                callback()

        gui._hide_to_system_tray.assert_not_called()
        gui._system_tray.show.assert_not_called()
        gui.root.withdraw.assert_not_called()
        # Hidden only when restored, so Alt+Tab still lists it meanwhile.
        gui._hide_root_until_restore_painted.assert_not_called()
        # Only the restore animation is turned off while it is minimized.
        gui._disable_root_restore_animation.assert_called_once_with()
        release.assert_called_once_with(gui.root)

    def test_minimizing_during_a_restore_does_not_leave_the_window_hidden(self):
        gui = self.gui()
        # A restore was still painting behind its artwork when the window
        # was minimized again; its reveal has just been cancelled.
        gui._root_restore_cloaked = True
        gui.root.state.return_value = "iconic"
        scheduled = []
        gui.root.after.side_effect = (
            lambda delay, callback: scheduled.append((delay, callback)) or "job"
        )

        with (
            patch.object(config_gui, "release_grab"),
            patch.object(config_gui.sys, "platform", "win32"),
        ):
            gui._on_root_unmap()
            for _delay, callback in scheduled:
                callback()

        # Hidden while minimized, it would drop out of Alt+Tab.
        self.assertFalse(gui._root_restore_cloaked)
        gui._set_root_dwm_flag.assert_any_call(13, False)
        gui._set_root_dwm_flag.assert_any_call(3, True)

    def test_restore_removes_icon_then_maps_and_activates_root(self):
        gui = self.gui()
        gui._hidden_to_system_tray = True
        gui._system_tray = Mock(available=True)
        scheduled = []
        gui.root.after.side_effect = (
            lambda delay, callback: scheduled.append((delay, callback)) or "job"
        )

        order = Mock()
        gui._hide_root_until_restore_painted = order.hide
        gui.root.deiconify = order.deiconify

        with patch.object(config_gui, "activate_tk_window") as activate:
            self.assertTrue(gui.restore_from_system_tray())
            self.assertFalse(gui._hidden_to_system_tray)
            gui._system_tray.hide.assert_called_once_with()
            # Hidden before it is shown, so the picture from before it went
            # to the tray never flashes ahead of the restore artwork.
            self.assertEqual(
                [call[0] for call in order.mock_calls], ["hide", "deiconify"]
            )
            self.assertEqual([delay for delay, _ in scheduled], [75, 2000])
            scheduled[0][1]()
            activate.assert_called_once_with(gui.root)
            self.assertEqual(
                scheduled[1][1], gui._reveal_root_if_still_hidden
            )

    def test_duplicate_launch_restores_tray_window(self):
        gui = self.gui()
        gui.restore_from_system_tray = Mock(return_value=True)

        with patch.object(config_gui, "activate_tk_window") as activate:
            self.assertTrue(gui.activate_existing_settings())

        activate.assert_not_called()

    def test_tray_exit_restores_before_running_normal_close_flow(self):
        gui = self.gui()
        gui._system_tray = Mock(available=True)
        gui._system_tray.get_action.side_effect = ["exit", None]
        gui.restore_from_system_tray = Mock(return_value=True)
        gui.on_close = Mock()
        gui._schedule_system_tray_poll = Mock()
        scheduled = []
        gui.root.after.side_effect = (
            lambda delay, callback: scheduled.append((delay, callback)) or "job"
        )

        gui._poll_system_tray_actions()

        gui.restore_from_system_tray.assert_called_once_with()
        self.assertEqual(scheduled[0][0], 50)
        scheduled[0][1]()
        gui.on_close.assert_called_once_with()
        gui._schedule_system_tray_poll.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
