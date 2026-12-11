import os
import subprocess
import sys
import textwrap
import unittest
import uuid
from unittest.mock import Mock, patch

import config_gui
import gamepad_test_app
from single_instance import SingleInstance, activate_tk_window


class SingleInstanceTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows named events required")
    def test_second_instance_signals_the_primary_instance(self):
        name = f"S2P-XInput-Lite.Tests.{uuid.uuid4()}"
        primary = SingleInstance(name)
        duplicate = SingleInstance(name)
        self.addCleanup(primary.close)
        self.addCleanup(duplicate.close)

        self.assertTrue(primary.is_primary)
        self.assertFalse(duplicate.is_primary)
        self.assertFalse(primary.activation_requested())
        self.assertTrue(duplicate.notify_existing())
        self.assertTrue(primary.activation_requested())
        self.assertFalse(primary.activation_requested())

    def test_duplicate_settings_notifies_existing_window_without_tk(self):
        instance = Mock(is_primary=False)

        with patch.object(config_gui.tk, "Tk") as tk_root:
            self.assertFalse(config_gui.main(instance=instance))

        tk_root.assert_not_called()
        instance.notify_existing.assert_called_once_with()
        instance.close.assert_called_once_with()

    def test_connector_without_ownership_leaves_status_and_queue_intact(self):
        import main as connector

        for primary, error in ((False, None), (True, OSError("guard unavailable"))):
            with self.subTest(primary=primary):
                instance = Mock(is_primary=primary, error=error)
                with (
                    patch.object(connector, "SingleInstance", return_value=instance),
                    patch.object(connector, "install_async_stdio") as logging,
                    patch.object(connector, "ControllerCommandInbox") as inbox,
                    patch.object(connector, "ControllerStatusPublisher") as status,
                    patch.object(connector, "print"),
                ):
                    self.assertEqual(connector.main(), 1)
                logging.assert_not_called()
                inbox.assert_not_called()
                status.assert_not_called()
                instance.close.assert_called_once_with()

    def test_connector_releases_its_guard_and_logging_when_startup_fails(self):
        import main as connector

        events = []
        instance = Mock(is_primary=True, error=None)
        instance.close.side_effect = lambda: events.append("release")
        with (
            patch.object(connector, "SingleInstance", return_value=instance),
            patch.object(connector, "install_async_stdio"),
            patch.object(connector, "shutdown_async_stdio", side_effect=lambda: events.append("flush")),
            patch.object(connector, "ControllerCommandInbox"),
            patch.object(connector, "ControllerStatusPublisher"),
            patch.object(connector, "load_config", side_effect=OSError("startup failed")),
        ):
            with self.assertRaisesRegex(OSError, "startup failed"):
                connector.main()

        self.assertEqual(events, ["flush", "release"])

    @unittest.skipUnless(os.name == "nt", "Windows named events required")
    def test_gyro_settings_action_is_delivered_separately_from_activation(self):
        name = f"S2P-XInput-Lite.Tests.{uuid.uuid4()}"
        primary = SingleInstance(name, action="GyroSettings")
        duplicate = SingleInstance(name, action="GyroSettings")
        self.addCleanup(primary.close)
        self.addCleanup(duplicate.close)
        self.assertTrue(primary.is_primary)
        self.assertFalse(duplicate.is_primary)
        self.assertTrue(duplicate.notify_existing(action=True))
        self.assertFalse(primary.activation_requested())
        self.assertTrue(primary.activation_requested(action=True))
        self.assertFalse(primary.activation_requested(action=True))

    def test_tester_routes_gyro_settings_to_existing_instance_or_launches_it(self):
        host = gamepad_test_app.GamepadTestHost.__new__(gamepad_test_app.GamepadTestHost)
        with (patch.object(gamepad_test_app, "SingleInstance") as guard,
              patch.object(gamepad_test_app.subprocess, "Popen") as launch):
            instance = guard.return_value
            instance.is_primary = False
            instance.notify_existing.return_value = True
            host.open_gyro_settings()
            instance.notify_existing.assert_called_once_with(action=True)
            launch.assert_not_called()
            instance.is_primary = True
            launch.return_value.pid = 1234
            host.open_gyro_settings()
            self.assertTrue(launch.call_args.args[0][1].endswith("config_gui.py"))
            self.assertEqual(launch.call_args.args[0][2], "--gyro-settings")

    def test_duplicate_tester_notifies_existing_window_without_tk(self):
        instance = Mock(is_primary=False)

        with patch.object(gamepad_test_app.tk, "Tk") as tk_root:
            self.assertFalse(gamepad_test_app.main(instance=instance))

        tk_root.assert_not_called()
        instance.notify_existing.assert_called_once_with()
        instance.close.assert_called_once_with()

    def test_tester_exits_even_if_window_cleanup_raises(self):
        instance = Mock(is_primary=True, error=None)
        root = Mock()
        tester = Mock()
        tester.close.side_effect = OSError("renderer cleanup failed")

        def run_close_callback():
            event, callback = tester.window.protocol.call_args.args
            self.assertEqual(event, "WM_DELETE_WINDOW")
            # Tk reports callback exceptions and relies on quit to exit mainloop.
            with self.assertRaisesRegex(OSError, "renderer cleanup failed"):
                callback()
            root.quit.assert_called_once_with()
            root.destroy.assert_called_once_with()

        root.mainloop.side_effect = run_close_callback
        with (
            patch.object(gamepad_test_app.tk, "Tk", return_value=root),
            patch.object(gamepad_test_app.sys, "argv", ["GamepadTester"]),
            patch.object(gamepad_test_app, "configure_windows_taskbar_identity"),
            patch.object(gamepad_test_app, "apply_root_icon"),
            patch.object(gamepad_test_app, "GamepadTestHost"),
            patch.object(gamepad_test_app, "GamepadTestStartupOverlay"),
            patch.object(gamepad_test_app, "GamepadTestWindow", return_value=tester),
        ):
            self.assertTrue(gamepad_test_app.main(instance=instance))

        instance.close.assert_called_once_with()

    def test_tk_window_is_restored_focused_and_not_left_topmost(self):
        window = Mock()
        window.winfo_exists.return_value = True
        window.state.return_value = "iconic"
        scheduled = []
        window.after.side_effect = lambda _delay, callback: scheduled.append(
            callback
        )

        with patch("single_instance.os.name", "posix"):
            self.assertTrue(activate_tk_window(window))

        window.deiconify.assert_called_once_with()
        window.attributes.assert_called_once_with("-topmost", True)
        window.lift.assert_called_once_with()
        window.focus_force.assert_called_once_with()
        self.assertEqual(len(scheduled), 1)
        scheduled[0]()
        self.assertEqual(
            window.attributes.call_args_list[-1].args,
            ("-topmost", False),
        )


class TkRootLifetimeTests(unittest.TestCase):
    SCRIPT = textwrap.dedent("""
        import sys, threading, time, tkinter as tk
        sys.path.insert(0, sys.argv[1])
        from single_instance import keep_tk_root_until_exit
        try:
            root = tk.Tk()
        except tk.TclError:
            sys.exit(3)
        if sys.argv[2] == "keep":
            keep_tk_root_until_exit(root)
        root.withdraw()

        class Gui:
            def __init__(self, root):
                self.root = root

        def worker(gui):
            time.sleep(0.3)  # the window closes meanwhile
            del gui  # this thread drops the last reference to the GUI

        holder = [Gui(root)]
        thread = threading.Thread(target=worker, args=(holder.pop(),))
        thread.start()
        root.destroy()
        del root
        thread.join()
    """)

    def run_script(self, mode):
        src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
        return subprocess.run(
            [sys.executable, "-c", self.SCRIPT, src, mode],
            capture_output=True, text=True, timeout=30,
        )

    def test_a_worker_holding_the_gui_at_close_does_not_crash_tcl(self):
        kept = self.run_script("keep")
        if kept.returncode == 3:
            self.skipTest("Tk is not available")
        self.assertEqual(kept.returncode, 0, kept.stderr)
        # Without the keep-alive the same close ends in a Tcl panic on the
        # bundled threaded Tcl.  That shows the script still reproduces the
        # crash; a Tcl build that no longer panics is not a failure.
        dropped = self.run_script("drop")
        if dropped.returncode == 0:
            self.skipTest("this Tcl build does not panic; the keep-alive is not exercised")
        self.assertIn("wrong thread", dropped.stderr)


if __name__ == "__main__":
    unittest.main()
