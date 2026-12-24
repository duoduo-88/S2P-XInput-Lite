import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import config_gui


class _AliveProcess:
    def poll(self):
        return None


class _ImmediateThread:
    def __init__(self, target, **_kwargs):
        self._target = target

    def start(self):
        self._target()


class _DeferredThread:
    def __init__(self, target, **_kwargs):
        self._target = target

    def start(self):
        pass


class _ScheduledRoot:
    def __init__(self):
        self._next_id = 0
        self._jobs = {}

    def after(self, _delay_ms, callback):
        self._next_id += 1
        job = f"job-{self._next_id}"
        self._jobs[job] = callback
        return job

    def after_cancel(self, job):
        self._jobs.pop(job, None)

    def update(self):
        pass

    def run_all(self):
        while self._jobs:
            _job, callback = self._jobs.popitem()
            callback()

    @property
    def active_job_count(self):
        return len(self._jobs)


class GuiOperationSerializationTests(unittest.TestCase):
    def make_gui(self):
        gui = object.__new__(config_gui.ConfigGUI)
        gui.root = _ScheduledRoot()
        gui._close_in_progress = False
        gui._main_start_job = None
        gui._calibration_start_job = None
        gui._flash_detection_job = None
        gui._flash_operation_active = False
        gui._flash_operation_generation = 0
        gui.get_serial_port_infos = Mock(return_value=())
        gui.main_process = None
        gui.calibration_process = None
        gui.flash_process = None
        gui.tr = lambda text: text
        # The fake root cannot host a Toplevel; record the progress steps.
        gui._set_flash_progress = Mock()
        return gui

    def test_silent_flash_steps_show_progress_messages(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.flash_detect_attempts = 0
        gui.ports_before_flash = set()
        gui.detect_flash_port()
        message, detail = gui._set_flash_progress.call_args.args
        self.assertIn("等待 ESP32-S3 進入刷機模式", message)
        self.assertIn("剩餘約 30 秒", detail)

        gui.get_serial_port_infos = Mock(return_value=(
            SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001),
        ))
        with patch.object(config_gui.threading, "Thread", _DeferredThread):
            gui.preflight_firmware_flash("COM4")
        message, detail = gui._set_flash_progress.call_args.args
        self.assertIn("Flash 容量（COM4）", message)
        self.assertIn("請勿拔除", detail)

    def test_waiting_for_flash_mode_can_be_cancelled(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.flash_detect_attempts = 0
        gui.ports_before_flash = set()
        gui.detect_flash_port()
        cancel = gui._set_flash_progress.call_args.kwargs["cancel"]
        self.assertEqual(gui.root.active_job_count, 1)

        cancel()

        self.assertFalse(gui._flash_operation_active)
        self.assertIsNone(gui._flash_detection_job)
        self.assertEqual(gui.root.active_job_count, 0)

    def _wait_for_flash_port_then_cancel(self, connector_running, time_out=False):
        """Run the real flash flow up to the port wait, then cancel or time out."""
        gui = self.make_gui()
        gui.main_process = _AliveProcess() if connector_running else None
        # A cached version check reports resume=False with the connector still up.
        gui.inspect_esp32_firmware = Mock(return_value=({"version": "1.0.0"}, False))
        gui.confirm_firmware_flash = Mock(return_value=True)
        gui.stop_main_process = Mock(
            side_effect=lambda: setattr(gui, "main_process", None)
        )
        gui.get_serial_ports = Mock(return_value=[])
        gui._close_flash_progress = Mock()
        gui._resume_connector_after_firmware_check = Mock()
        present = Path(config_gui.__file__)
        with (
            patch.object(config_gui, "ESPTOOL_PATH", present),
            patch.object(config_gui, "BOOTLOADER_PATH", present),
            patch.object(config_gui, "PARTITION_PATH", present),
            patch.object(config_gui, "APP_FIRMWARE_PATH", present),
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()
        self.assertTrue(gui._flash_operation_active)
        gui.stop_main_process.assert_called_once_with()
        gui._resume_connector_after_firmware_check.assert_not_called()
        if time_out:
            events = Mock()
            gui._resume_connector_after_firmware_check = events.resume
            with patch.object(config_gui.messagebox, "showerror", events.showerror):
                gui.root.run_all()
            self.assertEqual(gui.flash_detect_attempts, 60)
            # The connector comes back only after the timeout message closes.
            self.assertEqual(
                [name for name, _args, _kwargs in events.mock_calls],
                ["showerror", "resume"] if connector_running else ["showerror"],
            )
        else:
            cancel = gui._set_flash_progress.call_args.kwargs["cancel"]
            cancel()
        self.assertFalse(gui._flash_operation_active)
        self.assertEqual(gui.root.active_job_count, 0)
        return gui

    def test_cancelling_the_port_wait_resumes_a_connector_the_flash_stopped(self):
        gui = self._wait_for_flash_port_then_cancel(connector_running=True)
        gui._resume_connector_after_firmware_check.assert_called_once_with()
        self.assertFalse(gui._flash_resume_connector_on_cancel)

    def test_cancelling_the_port_wait_leaves_a_stopped_connector_stopped(self):
        gui = self._wait_for_flash_port_then_cancel(connector_running=False)
        gui._resume_connector_after_firmware_check.assert_not_called()

    def test_flash_port_timeout_resumes_a_connector_the_flash_stopped(self):
        self._wait_for_flash_port_then_cancel(connector_running=True, time_out=True)

    def test_flash_port_timeout_leaves_a_stopped_connector_stopped(self):
        self._wait_for_flash_port_then_cancel(connector_running=False, time_out=True)

    def _abandon_flash_after_the_port_was_found(self, reason, connector_running=True):
        """Run the real flash flow until a check stops it before any write."""
        gui = self.make_gui()
        gui.main_process = _AliveProcess() if connector_running else None
        gui.inspect_esp32_firmware = Mock(return_value=({"version": "1.0.0"}, False))
        gui.confirm_firmware_flash = Mock(return_value=True)
        gui.stop_main_process = Mock(
            side_effect=lambda: setattr(gui, "main_process", None)
        )
        gui._close_flash_progress = Mock()
        events = Mock()
        gui._resume_connector_after_firmware_check = events.resume
        port = SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001)
        gui.get_serial_port_infos = Mock(return_value=(port,))
        size = Mock(return_value=16 * 1024 * 1024)
        popen = Mock(side_effect=AssertionError("Nothing may be written"))
        if reason == "probe failed":
            size.side_effect = OSError("no answer")
        elif reason == "wrong size":
            size.return_value = 8 * 1024 * 1024
        elif reason == "port changed":
            gui._flash_port_identity = Mock(side_effect=["first", "second"])
        elif reason == "port gone":
            gui._flash_port_identity = Mock(return_value=None)
        elif reason == "esptool missing":
            popen.side_effect = OSError("cannot start")
        present = Path(config_gui.__file__)
        with (
            patch.object(config_gui, "ESPTOOL_PATH", present),
            patch.object(config_gui, "BOOTLOADER_PATH", present),
            patch.object(config_gui, "PARTITION_PATH", present),
            patch.object(config_gui, "APP_FIRMWARE_PATH", present),
            patch.object(config_gui, "probe_esp32_flash_size", size),
            patch.object(config_gui.subprocess, "Popen", popen),
            patch.object(config_gui.threading, "Thread", _ImmediateThread),
            patch.object(config_gui.messagebox, "showinfo"),
            patch.object(config_gui.messagebox, "showerror", events.showerror),
        ):
            gui.flash_firmware()
            gui.root.run_all()
        gui.stop_main_process.assert_called_once_with()
        self.assertFalse(gui._flash_operation_active)
        return [name for name, _args, _kwargs in events.mock_calls]

    def test_flash_stopped_before_writing_resumes_the_connector(self):
        for reason in (
            "probe failed", "wrong size", "port changed", "port gone",
            "esptool missing",
        ):
            with self.subTest(reason=reason):
                self.assertEqual(
                    self._abandon_flash_after_the_port_was_found(reason),
                    ["showerror", "resume"],
                )
                self.assertEqual(
                    self._abandon_flash_after_the_port_was_found(
                        reason, connector_running=False
                    ),
                    ["showerror"],
                )

    def test_flash_steps_after_the_port_wait_cannot_be_cancelled(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.get_serial_port_infos = Mock(return_value=(
            SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001),
        ))
        with patch.object(config_gui.threading, "Thread", _DeferredThread):
            gui.preflight_firmware_flash("COM4")
        self.assertIsNone(gui._set_flash_progress.call_args.kwargs.get("cancel"))
        # A stale cancel from the wait step does not stop the capacity check.
        gui._cancel_flash_port_wait()
        self.assertTrue(gui._flash_operation_active)

    def test_version_probe_shows_progress_and_closes_it(self):
        gui = self.make_gui()
        gui._close_flash_progress = Mock()
        with patch.object(config_gui, "find_esp32_firmware", return_value=None):
            with patch.object(gui, "_cached_esp32_firmware_info", return_value=None):
                gui.inspect_esp32_firmware()
        self.assertIn("韌體版本", gui._set_flash_progress.call_args.args[0])
        gui._close_flash_progress.assert_called_once_with()

    def test_version_probe_runs_off_the_tk_thread_while_tk_keeps_updating(self):
        import threading

        gui = self.make_gui()
        gui._close_flash_progress = Mock()
        gui._show_esp32_mode_migration = Mock()
        tk_updated = threading.Event()
        gui.root.update = tk_updated.set
        probe_threads = []

        def probe():
            probe_threads.append(threading.current_thread())
            # Finishing requires the Tk loop to run while the probe is busy.
            self.assertTrue(tk_updated.wait(5))
            return {"version": "1.0.0"}

        with patch.object(config_gui, "find_esp32_firmware", side_effect=probe):
            with patch.object(gui, "_cached_esp32_firmware_info", return_value=None):
                firmware, _resume = gui.inspect_esp32_firmware()
        self.assertEqual(firmware, {"version": "1.0.0"})
        self.assertIsNot(probe_threads[0], threading.main_thread())
        gui._close_flash_progress.assert_called_once_with()

    def test_version_probe_error_still_returns_none(self):
        gui = self.make_gui()
        gui._close_flash_progress = Mock()
        with patch.object(config_gui, "find_esp32_firmware", side_effect=OSError("busy")):
            with patch.object(gui, "_cached_esp32_firmware_info", return_value=None):
                self.assertEqual(gui.inspect_esp32_firmware(), (None, False))
        gui._close_flash_progress.assert_called_once_with()

    def test_repeated_restart_keeps_only_one_pending_start(self):
        gui = self.make_gui()
        gui.main_process = _AliveProcess()
        gui.has_unsaved_changes = Mock(return_value=False)
        gui.refresh_vigembus_status = Mock(return_value=True)
        gui.stop_main_process = Mock(
            side_effect=lambda: setattr(gui, "main_process", None)
        )
        gui.start_main = Mock(return_value=True)

        gui.restart_main()
        gui.restart_main()

        self.assertEqual(gui.root.active_job_count, 1)
        gui.root.run_all()
        gui.start_main.assert_called_once()

    def test_repeated_calibration_keeps_only_one_pending_start(self):
        gui = self.make_gui()
        gui.main_process = _AliveProcess()
        gui.stop_main_process = Mock(
            side_effect=lambda: setattr(gui, "main_process", None)
        )
        gui._start_calibration_process = Mock(return_value=True)

        with patch.object(config_gui.messagebox, "showinfo"):
            gui.run_calibration()
            gui.run_calibration()

        self.assertEqual(gui.root.active_job_count, 1)
        gui.root.run_all()
        gui._start_calibration_process.assert_called_once()

    def test_repeated_flash_request_does_not_duplicate_detection_poll(self):
        gui = self.make_gui()
        gui.stop_main_process = Mock()
        gui.get_serial_ports = Mock(return_value=set())
        gui.get_serial_port_infos = Mock(return_value=())
        gui.inspect_esp32_firmware = Mock(return_value=(
            {"product": "S2P-FW", "version": "1.0.8"},
            False,
        ))

        with (
            patch.object(config_gui.messagebox, "askyesno", return_value=True),
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()
            gui.flash_firmware()

        self.assertTrue(gui._flash_operation_active)
        self.assertEqual(gui.root.active_job_count, 1)
        self.assertEqual(gui.get_serial_ports.call_count, 1)
        self.assertEqual(gui.get_serial_port_infos.call_count, 1)

    def test_matching_firmware_version_can_cancel_without_flash_prompt(self):
        gui = self.make_gui()
        gui.inspect_esp32_firmware = Mock(return_value=(
            {"product": "S2P-FW", "version": "1.0.12"},
            False,
        ))
        gui.stop_main_process = Mock()
        gui.detect_flash_port = Mock()

        with patch.object(
            config_gui.messagebox, "askyesno", return_value=False
        ) as confirm:
            gui.flash_firmware()

        message = confirm.call_args.args[1]
        self.assertIn("S2P-FW v1.0.12", message)
        self.assertIn("目前已是相同版本", message)
        gui.stop_main_process.assert_not_called()
        gui.detect_flash_port.assert_not_called()

    def test_cancel_resumes_connector_stopped_for_version_probe(self):
        gui = self.make_gui()
        gui.inspect_esp32_firmware = Mock(return_value=(
            {"product": "S2P-FW", "version": "1.0.1"},
            True,
        ))
        gui._resume_connector_after_firmware_check = Mock()

        with patch.object(
            config_gui.messagebox, "askyesno", return_value=False
        ):
            gui.flash_firmware()

        gui._resume_connector_after_firmware_check.assert_called_once_with()

    def test_confirmed_version_check_enters_flash_detection(self):
        gui = self.make_gui()
        gui.inspect_esp32_firmware = Mock(return_value=(
            {"product": "S2P-FW", "version": "1.0.1"},
            False,
        ))
        gui.stop_main_process = Mock()
        gui.get_serial_ports = Mock(return_value={"COM7"})
        gui.detect_flash_port = Mock()

        with (
            patch.object(
                config_gui.messagebox, "askyesno", return_value=True
            ),
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()

        self.assertTrue(gui._flash_operation_active)
        gui.stop_main_process.assert_called_once_with()
        gui.detect_flash_port.assert_called_once_with()

    def test_successful_flash_schedules_bridge_reconnect(self):
        gui = self.make_gui()
        process = Mock()
        gui.flash_process = process
        gui._schedule_main_start = Mock()

        with patch.object(config_gui.messagebox, "showinfo"):
            gui.finish_firmware_flash(process, 0)

        self.assertIsNone(gui.flash_process)
        gui._schedule_main_start.assert_called_once()
        self.assertEqual(gui._schedule_main_start.call_args.args[1], 1800)

    def test_return_to_bridge_starts_connector_when_previously_stopped(self):
        gui = self.make_gui()
        gui.config = Mock()
        gui.config.getint.return_value = 2_000_000
        gui._confirm_saved_profile_before_esp32_action = Mock(
            return_value=True
        )
        gui._schedule_main_start = Mock()

        with (
            patch.object(
                config_gui.messagebox, "askokcancel", return_value=True
            ),
            patch.object(config_gui.messagebox, "showinfo"),
            patch.object(config_gui, "find_esp32_port", return_value="COM7"),
            patch.object(
                config_gui,
                "set_esp32_mode",
                return_value={"restart_required": True},
            ),
            patch.object(config_gui.threading, "Thread", _ImmediateThread),
        ):
            gui.set_esp32_bridge_mode()
            gui.root.run_all()

        gui._schedule_main_start.assert_called_once()
        self.assertEqual(gui._schedule_main_start.call_args.args[1], 1800)

    def test_existing_esp32s3_bootloader_port_is_accepted(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.ports_before_flash = {"COM4"}
        gui.get_serial_port_infos = Mock(return_value=(
            SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001),
        ))
        gui.preflight_firmware_flash = Mock()

        with patch.object(config_gui.messagebox, "showinfo"):
            gui.detect_flash_port()

        gui.preflight_firmware_flash.assert_called_once_with("COM4")
        self.assertEqual(gui.root.active_job_count, 0)

    def test_16mb_preflight_allows_write_and_blocks_other_sizes(self):
        for size in (16 * 1024 * 1024, 8 * 1024 * 1024):
            with self.subTest(size=size):
                gui = self.make_gui()
                gui._flash_operation_active = True
                gui.get_serial_port_infos = Mock(return_value=(
                    SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001),
                ))
                gui.start_firmware_flash = Mock()
                with (
                    patch.object(config_gui.threading, "Thread", _ImmediateThread),
                    patch.object(config_gui, "probe_esp32_flash_size", return_value=size),
                    patch.object(config_gui.messagebox, "showerror") as error,
                ):
                    gui.preflight_firmware_flash("COM4")
                if size == 16 * 1024 * 1024:
                    gui.start_firmware_flash.assert_called_once_with("COM4")
                    error.assert_not_called()
                else:
                    gui.start_firmware_flash.assert_not_called()
                    error.assert_called_once()
                    self.assertFalse(gui._flash_operation_active)

    def test_removed_preflight_port_cannot_start_write(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.get_serial_port_infos = Mock(return_value=())
        gui.start_firmware_flash = Mock()

        with (
            patch.object(config_gui.threading, "Thread", _ImmediateThread),
            patch.object(
                config_gui, "probe_esp32_flash_size",
                return_value=16 * 1024 * 1024,
            ),
            patch.object(config_gui.messagebox, "showerror") as error,
        ):
            gui.preflight_firmware_flash("COM4")

        gui.start_firmware_flash.assert_not_called()
        error.assert_called_once()
        self.assertFalse(gui._flash_operation_active)

    def test_stale_preflight_callback_cannot_use_a_new_ports_result(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.start_firmware_flash = Mock()
        gui.get_serial_port_infos = Mock(side_effect=(
            (SimpleNamespace(device="COM4", vid=0x303A, pid=0x1001),),
            (SimpleNamespace(device="COM5", vid=0x303A, pid=0x1001),),
        ))
        with patch.object(config_gui.threading, "Thread", _DeferredThread):
            gui.preflight_firmware_flash("COM4")
            old_job = gui._flash_preflight_poll_job
            old_callback = gui.root._jobs[old_job]
            gui._finish_flash_operation()

            gui._flash_operation_active = True
            gui.preflight_firmware_flash("COM5")
            gui._flash_preflight_queue.put((16 * 1024 * 1024, None))
            old_callback()

        gui.start_firmware_flash.assert_not_called()

    def test_unverified_flash_entrypoint_rejects_direct_write(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        with (
            patch.object(config_gui.messagebox, "showerror") as error,
            patch.object(config_gui.subprocess, "Popen") as popen,
        ):
            gui.start_firmware_flash("COM4")
        popen.assert_not_called()
        error.assert_called_once()

    def test_flash_detection_waits_when_only_existing_bridge_is_present(self):
        gui = self.make_gui()
        gui._flash_operation_active = True
        gui.flash_detect_attempts = 0
        gui.ports_before_flash = {"COM7"}
        gui.get_serial_port_infos = Mock(return_value=(
            SimpleNamespace(device="COM7", vid=0x303A, pid=0x4001),
        ))
        gui.start_firmware_flash = Mock()
        gui.detect_flash_port()

        gui.start_firmware_flash.assert_not_called()
        self.assertEqual(gui.root.active_job_count, 1)

    def test_flash_detection_timeout_error_is_localized(self):
        for language, expected in (
            ("zh", "30 秒內未偵測到新的 COM Port"),
            ("en", "No new COM port was found within 30 seconds"),
        ):
            with self.subTest(language=language):
                gui = self.make_gui()
                gui.language = language
                gui.tr = lambda text: config_gui.translate_text(text, language)
                gui._flash_operation_active = True
                gui.flash_detect_attempts = 59
                gui.ports_before_flash = set()
                gui.get_serial_port_infos = Mock(return_value=())

                with patch.object(config_gui.messagebox, "showerror") as error:
                    gui.detect_flash_port()

                self.assertIn(expected, error.call_args.args[1])

    def test_live_connector_blocks_direct_duplicate_start(self):
        gui = self.make_gui()
        gui.main_process = _AliveProcess()
        gui.prepare_hidhide_before_start = Mock(return_value=True)

        self.assertFalse(gui.start_main(config_gui.Path("main.py")))
        gui.prepare_hidhide_before_start.assert_not_called()

    def test_connector_starts_in_a_visible_console(self):
        gui = self.make_gui()
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        process = Mock()

        with patch.object(
            config_gui.subprocess, "Popen", return_value=process
        ) as popen:
            self.assertTrue(gui.start_main(config_gui.Path("main.py")))

        self.assertIs(gui.main_process, process)
        options = popen.call_args.kwargs
        console_flag = getattr(config_gui.subprocess, "CREATE_NEW_CONSOLE", 0)
        self.assertEqual(
            options["creationflags"] & console_flag,
            console_flag,
        )
        self.assertNotIn("startupinfo", options)

    def test_calibration_cancels_pending_connector_restart(self):
        gui = self.make_gui()
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        gui._schedule_main_start(config_gui.Path("main.py"), 500)
        with patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen:
            gui.run_calibration()
            gui.root.run_all()
        self.assertEqual([config_gui.Path(call.args[0][1]).name for call in popen.call_args_list], ["calibration.py"])
        self.assertIsNone(gui.main_process)
        self.assertIsNotNone(gui.calibration_process)
        self.assertEqual(gui.root.active_job_count, 0)

    def test_connector_cannot_start_during_pending_or_running_calibration(self):
        for pending in (False, True):
            with self.subTest(pending=pending):
                gui = self.make_gui()
                gui.prepare_hidhide_before_start = Mock(return_value=True)
                if pending:
                    gui._schedule_calibration_start(config_gui.Path("calibration.py"), 500)
                else:
                    gui.calibration_process = _AliveProcess()
                with patch.object(config_gui.subprocess, "Popen") as popen:
                    self.assertFalse(gui.start_main(config_gui.Path("main.py")))
                popen.assert_not_called()
                gui.prepare_hidhide_before_start.assert_not_called()

    def test_calibration_start_rechecks_for_a_running_connector(self):
        gui = self.make_gui()
        gui.main_process = _AliveProcess()
        with patch.object(config_gui.subprocess, "Popen") as popen:
            self.assertFalse(gui._start_calibration_process(config_gui.Path("calibration.py")))
        popen.assert_not_called()

    def test_connector_rechecks_state_after_the_hidhide_prompt(self):
        for change in ("connector", "calibration", "pending_calibration", "closing"):
            with self.subTest(change=change):
                gui = self.make_gui()

                def prepare():
                    if change == "closing":
                        gui._close_in_progress = True
                    elif change == "pending_calibration":
                        gui._schedule_calibration_start(config_gui.Path("calibration.py"), 500)
                    else:
                        setattr(gui, "main_process" if change == "connector" else "calibration_process", _AliveProcess())
                    return True

                gui.prepare_hidhide_before_start = prepare
                with patch.object(config_gui.subprocess, "Popen") as popen:
                    self.assertFalse(gui.start_main(config_gui.Path("main.py")))
                popen.assert_not_called()

    def test_connector_can_start_after_calibration_exits(self):
        gui = self.make_gui()
        gui.calibration_process = Mock()
        gui.calibration_process.poll.return_value = 0
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        with patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen:
            self.assertTrue(gui.start_main(config_gui.Path("main.py")))
        popen.assert_called_once()

    def test_calibration_can_start_after_connector_exits(self):
        gui = self.make_gui()
        gui.main_process = Mock()
        gui.main_process.poll.return_value = 0
        with patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen:
            gui.run_calibration()
        popen.assert_called_once()
        self.assertEqual(config_gui.Path(popen.call_args.args[0][1]).name, "calibration.py")
        self.assertIsNotNone(gui.calibration_process)
        self.assertEqual(gui.root.active_job_count, 0)

    def test_firmware_operation_blocks_connector_and_calibration_launches(self):
        for state in ("detecting", "flashing"):
            for action in ("connector", "calibration", "calibration_callback"):
                with self.subTest(state=state, action=action):
                    gui = self.make_gui()
                    gui.prepare_hidhide_before_start = Mock(return_value=True)
                    gui._flash_operation_active = state == "detecting"
                    gui.flash_process = _AliveProcess() if state == "flashing" else None
                    with (
                        patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen,
                        patch.object(config_gui.messagebox, "showinfo"),
                    ):
                        if action == "connector":
                            self.assertFalse(gui.start_main(config_gui.Path("main.py")))
                        elif action == "calibration":
                            gui.run_calibration()
                        else:
                            self.assertFalse(gui._start_calibration_process(config_gui.Path("calibration.py")))
                    popen.assert_not_called()

    def test_calibration_blocks_firmware_probe_and_flash(self):
        for pending in (False, True):
            with self.subTest(pending=pending):
                gui = self.make_gui()
                if pending:
                    gui._schedule_calibration_start(config_gui.Path("calibration.py"), 500)
                else:
                    gui.calibration_process = _AliveProcess()
                gui.inspect_esp32_firmware = Mock(return_value=(None, False))
                gui.confirm_firmware_flash = Mock(return_value=True)
                gui.stop_main_process = Mock()
                gui.detect_flash_port = Mock()
                gui.get_serial_ports = Mock(return_value=set())
                with patch.object(config_gui.messagebox, "showinfo"):
                    gui.flash_firmware()
                gui.inspect_esp32_firmware.assert_not_called()
                gui.detect_flash_port.assert_not_called()
                self.assertFalse(gui._flash_operation_active)

    def test_flash_claims_port_before_the_version_confirmation(self):
        gui = self.make_gui()
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        gui.inspect_esp32_firmware = Mock(return_value=(None, False))

        def confirm(_firmware):
            gui.start_main(config_gui.Path("main.py"))
            gui.run_calibration()
            return False

        gui.confirm_firmware_flash = confirm
        with (
            patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen,
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()
        popen.assert_not_called()
        self.assertFalse(gui._flash_operation_active)

    def test_flash_cancels_pending_connector_restart(self):
        gui = self.make_gui()
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        gui.inspect_esp32_firmware = Mock(return_value=(None, False))
        gui.confirm_firmware_flash = Mock(return_value=True)
        gui.stop_main_process = Mock()
        gui.detect_flash_port = Mock()
        gui.get_serial_ports = Mock(return_value=set())
        gui._schedule_main_start(config_gui.Path("main.py"), 500)
        with (
            patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen,
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()
            self.assertIsNone(gui._main_start_job)
            gui.root.run_all()
        popen.assert_not_called()
        gui.detect_flash_port.assert_called_once()

    def test_canceling_flash_restores_a_pending_connector_restart(self):
        gui = self.make_gui()
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        gui.inspect_esp32_firmware = Mock(return_value=(None, False))
        gui.confirm_firmware_flash = Mock(return_value=False)
        gui._schedule_main_start(config_gui.Path("main.py"), 500)
        original_job = gui._main_start_job
        with (
            patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen,
            patch.object(config_gui.messagebox, "showinfo"),
        ):
            gui.flash_firmware()
            self.assertFalse(gui._flash_operation_active)
            self.assertNotEqual(gui._main_start_job, original_job)
            self.assertEqual(gui.root.active_job_count, 1)
            gui.root.run_all()
        popen.assert_called_once()

    def test_invalidated_flash_probe_or_confirmation_cannot_continue(self):
        for phase in ("probe", "confirmation"):
            with self.subTest(phase=phase):
                gui = self.make_gui()
                gui.stop_main_process = Mock()
                gui.detect_flash_port = Mock()

                def probe():
                    if phase == "probe":
                        gui._finish_flash_operation()
                    return None, False

                def confirm(_firmware):
                    if phase == "confirmation":
                        gui._finish_flash_operation()
                    return True

                gui.inspect_esp32_firmware = probe
                gui.confirm_firmware_flash = Mock(side_effect=confirm)
                gui.flash_firmware()
                gui.detect_flash_port.assert_not_called()
                gui.stop_main_process.assert_not_called()
                self.assertFalse(gui._flash_operation_active)
                if phase == "probe":
                    gui.confirm_firmware_flash.assert_not_called()

    def test_flash_probe_error_releases_launch_guards(self):
        gui = self.make_gui()
        gui.inspect_esp32_firmware = Mock(side_effect=RuntimeError("forced probe error"))
        with self.assertRaisesRegex(RuntimeError, "forced probe error"):
            gui.flash_firmware()
        self.assertFalse(gui._flash_operation_active)
        gui.prepare_hidhide_before_start = Mock(return_value=True)
        with patch.object(config_gui.subprocess, "Popen", return_value=_AliveProcess()) as popen:
            self.assertTrue(gui.start_main(config_gui.Path("main.py")))
        popen.assert_called_once()

    def test_busy_operation_notices_follow_selected_language(self):
        for language in ("en", "zh"):
            for busy in ("firmware", "calibration"):
                with self.subTest(language=language, busy=busy):
                    gui = self.make_gui()
                    gui.tr = lambda text: config_gui.translate_text(text, language)
                    if busy == "firmware":
                        gui._flash_operation_active = True
                    else:
                        gui.calibration_process = _AliveProcess()
                    with patch.object(config_gui.messagebox, "showinfo") as notice:
                        if busy == "firmware":
                            gui.run_calibration()
                        else:
                            gui.flash_firmware()
                    message = " ".join(notice.call_args.args)
                    if language == "en":
                        self.assertNotRegex(message, r"[\u4e00-\u9fff]")
                    else:
                        self.assertRegex(message, r"[\u4e00-\u9fff]")


if __name__ == "__main__":
    unittest.main()
