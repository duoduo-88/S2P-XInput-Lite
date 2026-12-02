import threading
import unittest
from unittest.mock import patch

from conflict_detection import (
    conflict_warning,
    detect_conflicting_programs,
    hidhide_warning,
    match_conflicting_programs,
)
from usb_environment import (
    describe_usb_environment,
    external_hub_warning,
    instance_id_from_path,
    release_label,
    summarize_usb_environment,
)
import controller_audio
import wired_controller
from wired_controller import WiredController, initialize_usb_reports


class ConflictDetectionTests(unittest.TestCase):
    def test_known_programs_match_case_insensitively_and_deduplicate(self):
        found = match_conflicting_programs([
            "explorer.exe",
            "Steam.exe",
            "reWASDEngine.exe",
            "reWASDTray.exe",
            "duckstation-qt-x64-ReleaseLTCG.exe",
            "HidHideClient.exe",
            "S2P-XInput-Lite.exe",
        ])
        self.assertEqual(found, ["Steam", "reWASD", "DuckStation"])

    def test_no_programs_means_no_warning(self):
        self.assertIsNone(conflict_warning([], "zh"))
        self.assertIsNone(conflict_warning([], "en"))

    def test_warning_names_every_program(self):
        message = conflict_warning(["Steam", "DS4Windows"], "zh")
        self.assertIn("Steam、DS4Windows", message)
        self.assertIn("Steam, DS4Windows", conflict_warning(
            ["Steam", "DS4Windows"], "en"
        ))
        self.assertIn("HidHide", hidhide_warning("zh"))

    def test_detection_never_raises(self):
        with patch(
            "conflict_detection._running_process_names",
            side_effect=OSError("snapshot failed"),
        ):
            self.assertEqual(detect_conflicting_programs(), [])


class UsbEnvironmentTests(unittest.TestCase):
    def test_hid_path_becomes_instance_id(self):
        path = (
            rb"\\?\HID#VID_057E&PID_2069&MI_00#9&218170e3&0&0000#"
            b"{4d1e55b2-f16f-11cf-88cb-001111000030}"
        )
        self.assertEqual(
            instance_id_from_path(path),
            r"HID\VID_057E&PID_2069&MI_00\9&218170E3&0&0000",
        )
        self.assertIsNone(instance_id_from_path(b"garbage"))

    def test_release_label_matches_windows_rev(self):
        self.assertEqual(release_label(513), "REV_0201")
        self.assertEqual(release_label(None), "REV_unknown")

    def _info(self):
        return {
            "chain": [
                {"id": r"HID\VID_057E&PID_2069&MI_00\9&1", "name": "HID",
                 "service": "", "upper": [], "lower": []},
                {"id": r"USB\VID_057E&PID_2069\00", "name": "Composite",
                 "service": "usbccgp", "upper": [], "lower": ["xusbfilter"]},
                {"id": r"USB\VID_05E3&PID_0610\6&1", "name": "Generic USB Hub",
                 "service": "USBHUB3", "upper": [], "lower": []},
                {"id": r"USB\ROOT_HUB30\5&1", "name": "Root Hub",
                 "service": "USBHUB3", "upper": [], "lower": []},
                {"id": r"PCI\VEN_8086&DEV_7AE0&SUBSYS_1&REV_11\3&1",
                 "name": "Intel xHCI", "service": "USBXHCI",
                 "upper": [], "lower": []},
            ],
            "hid_class_upper": ["HidHide"],
            "hid_class_lower": [],
            "usb_class_upper": [],
            "usb_class_lower": [],
        }

    def test_summary_names_hubs_controller_and_filters(self):
        summary = summarize_usb_environment(self._info())
        self.assertEqual(summary["path"], [
            r"Generic USB Hub [USB\VID_05E3&PID_0610]",
            r"Root Hub [USB\ROOT_HUB30]",
            r"Intel xHCI [PCI\VEN_8086&DEV_7AE0]",
        ])
        self.assertEqual(summary["external_hubs"], 1)
        self.assertEqual(summary["hid_class_upper"], ["HidHide"])
        self.assertEqual(
            summary["device_filters"],
            [r"xusbfilter(lower@USB\VID_057E&PID_2069)"],
        )
        self.assertIn("1 external USB hub", external_hub_warning(summary, "en"))

    def test_direct_connection_has_no_console_hint(self):
        info = self._info()
        del info["chain"][2]
        summary = summarize_usb_environment(info)
        self.assertEqual(summary["external_hubs"], 0)
        self.assertIsNone(external_hub_warning(summary, "zh"))

    def test_controller_reports_environment_in_diagnostics_quietly(self):
        info = self._info()
        del info["chain"][2]
        controller = WiredController()
        printed = []
        with (
            patch("wired_controller.describe_usb_environment", return_value=info),
            patch("wired_controller.print", side_effect=printed.append),
        ):
            controller._record_usb_environment(
                {"release_number": 0x0201}, b"path", "WinUSB", "success"
            )
        self.assertEqual(printed, [])
        environment = controller.get_rumble_diagnostics()["usb_environment"]
        self.assertEqual(environment["firmware"], "REV_0201")
        self.assertEqual(environment["init_route"], "WinUSB")
        self.assertEqual(environment["external_hubs"], 0)

    def test_describe_never_raises(self):
        with patch(
            "usb_environment.device_chain", side_effect=OSError("no cfgmgr")
        ), patch(
            "usb_environment.class_filters", side_effect=OSError("no registry")
        ):
            info = describe_usb_environment(rb"\\?\HID#A#B#{x}")
        self.assertEqual(info["chain"], [])
        self.assertEqual(info["hid_class_upper"], [])


class _Clock:
    def __init__(self):
        self.value = 100.0

    def perf_counter(self):
        return self.value

    def sleep(self, duration):
        self.value += max(0.0, float(duration))


class _RefusingHid:
    """Mimics hidapi on Windows: a refused write returns -1 after 1000 ms."""

    def __init__(self, clock, write_seconds):
        self.clock = clock
        self.write_seconds = write_seconds
        self.started = []
        self.write_event = threading.Event()

    def write(self, report):
        self.started.append(self.clock.value)
        self.clock.value += self.write_seconds
        self.write_event.set()
        return -1

    def error(self):
        return "WaitForSingleObject: timed out"


class WiredRumbleTimeoutTests(unittest.TestCase):
    def setUp(self):
        # Never touch the real Windows sound settings from a test.
        patcher = patch(
            "wired_controller.disable_controller_audio", return_value=([], None)
        )
        self.disable_audio = patcher.start()
        self.addCleanup(patcher.stop)

    def _controller(self, device):
        controller = WiredController()
        controller.running = True
        controller.connected = True
        controller._application_ready = True
        controller._rumble_accepting = True
        controller._device = device
        return controller

    def _send_and_wait(self, controller, device):
        device.write_event.clear()
        self.assertTrue(controller.send_pro_rumble(80, 800, 160, 800))
        self.assertTrue(device.write_event.wait(2.0))

    def _stop(self, controller):
        controller._rumble_stop.set()
        controller._rumble_wake.set()
        controller._rumble_thread.join(2.0)

    def test_write_timeout_pauses_rumble_instead_of_reconnecting(self):
        clock = _Clock()
        device = _RefusingHid(clock, write_seconds=1.0)
        controller = self._controller(device)
        controller.physical_hidden = False
        printed = []
        with (
            patch("wired_controller.time.perf_counter", side_effect=clock.perf_counter),
            patch("wired_controller.time.sleep", side_effect=clock.sleep),
            patch("wired_controller.print", side_effect=printed.append),
            patch(
                "wired_controller.detect_conflicting_programs",
                return_value=["Steam"],
            ) as detect,
        ):
            controller._start_rumble_thread()
            try:
                for _ in range(4):
                    self._send_and_wait(controller, device)
            finally:
                self._stop(controller)

        self.assertFalse(controller._recover_requested.is_set())
        self.assertEqual(controller._rumble_write_failures, 0)
        self.assertEqual(controller._rumble_timeout_streak, 4)
        diagnostics = controller.get_rumble_diagnostics()
        self.assertEqual(diagnostics["write_timeouts"], 4)
        self.assertEqual(
            diagnostics["last_write_error"], "WaitForSingleObject: timed out"
        )
        # Each retry waits out a doubling pause measured from the failed
        # write's completion: 2 s, 4 s, then 8 s.
        gaps = [
            later - (earlier + 1.0)
            for earlier, later in zip(device.started, device.started[1:])
        ]
        for gap, pause in zip(gaps, (2.0, 4.0, 8.0)):
            self.assertGreaterEqual(gap, pause - 1e-6)
        # One explanation per 30 s of wall time, naming the conflict and
        # the unhidden physical controller.
        detect.assert_called_once()
        self.assertEqual(len(printed), 5)
        self.assertTrue(any("timed out" in line for line in printed))
        self.assertTrue(any(
            "replug" in line or "拔插" in line for line in printed
        ))
        self.assertTrue(any("Steam" in line for line in printed))
        self.assertTrue(any("HidHide" in line for line in printed))

    def test_timeout_without_known_programs_still_says_to_replug(self):
        controller = WiredController()
        controller.physical_hidden = True
        printed = []
        with (
            patch("wired_controller.print", side_effect=printed.append),
            patch("wired_controller.detect_conflicting_programs", return_value=[]),
            patch("wired_controller.current_language", return_value="en"),
        ):
            controller._handle_rumble_write_timeout(100.0, 1.0)
        self.assertEqual(len(printed), 2)
        self.assertIn("replug", printed[-1])
        self.assertNotIn("another USB port", "".join(printed))

    def test_refused_stop_frame_is_retried_after_the_pause(self):
        clock = _Clock()
        device = _RefusingHid(clock, write_seconds=1.0)
        controller = self._controller(device)
        with (
            patch("wired_controller.time.perf_counter", side_effect=clock.perf_counter),
            patch("wired_controller.time.sleep", side_effect=clock.sleep),
            patch("wired_controller.print"),
            patch("wired_controller.detect_conflicting_programs", return_value=[]),
        ):
            controller._start_rumble_thread()
            try:
                device.write_event.clear()
                self.assertTrue(controller.send_pro_rumble(80, 0, 160, 0))
                self.assertTrue(device.write_event.wait(2.0))
                # No new submission: the refused zero must be written again.
                device.write_event.clear()
                self.assertTrue(device.write_event.wait(2.0))
            finally:
                self._stop(controller)

        self.assertGreaterEqual(len(device.started), 2)
        self.assertGreaterEqual(
            device.started[1] - (device.started[0] + 1.0), 2.0 - 1e-6
        )

    def test_pause_from_an_old_connection_does_not_block_a_new_one(self):
        device = _RefusingHid(_Clock(), write_seconds=0.0)
        device.write = lambda report: (
            device.started.append(0.0), device.write_event.set(), len(report)
        )[-1]
        controller = self._controller(device)
        controller._rumble_paused_generation = controller._connection_generation
        controller._rumble_paused_until = float("inf")
        controller._connection_generation += 1
        controller._start_rumble_thread()
        try:
            self.assertTrue(controller.send_pro_rumble(80, 800, 160, 800))
            self.assertTrue(device.write_event.wait(2.0))
        finally:
            self._stop(controller)

    def test_fast_write_failures_still_request_reconnect(self):
        clock = _Clock()
        device = _RefusingHid(clock, write_seconds=0.001)
        controller = self._controller(device)
        with (
            patch("wired_controller.time.perf_counter", side_effect=clock.perf_counter),
            patch("wired_controller.time.sleep", side_effect=clock.sleep),
        ):
            controller._start_rumble_thread()
            try:
                for _ in range(3):
                    self._send_and_wait(controller, device)
                for _ in range(100):
                    if controller._recover_requested.is_set():
                        break
                    threading.Event().wait(0.01)
            finally:
                self._stop(controller)

        self.assertTrue(controller._recover_requested.is_set())
        self.assertEqual(controller._rumble_timeout_streak, 0)


class UsbInitSerializationTests(unittest.TestCase):
    def setUp(self):
        # Never touch the real Windows sound settings from a test.
        patcher = patch(
            "wired_controller.disable_controller_audio", return_value=([], None)
        )
        self.disable_audio = patcher.start()
        self.addCleanup(patcher.stop)

    def test_overlapping_startups_run_one_at_a_time(self):
        inside = [0]
        peak = [0]
        first_entered = threading.Event()
        release = threading.Event()

        def fake_locked(details):
            inside[0] += 1
            peak[0] = max(peak[0], inside[0])
            first_entered.set()
            release.wait(2.0)
            inside[0] -= 1
            return True

        with patch(
            "wired_controller._initialize_usb_reports_locked",
            side_effect=fake_locked,
        ) as locked:
            first = threading.Thread(target=initialize_usb_reports)
            first.start()
            self.assertTrue(first_entered.wait(2.0))
            second = threading.Thread(target=initialize_usb_reports)
            second.start()
            second.join(0.2)
            self.assertTrue(second.is_alive())
            release.set()
            first.join(2.0)
            second.join(2.0)
        self.assertEqual(locked.call_count, 2)
        self.assertEqual(peak[0], 1)

    def test_stuck_startup_does_not_block_a_new_connection_forever(self):
        details = {}
        with (
            patch("wired_controller.USB_INIT_LOCK_TIMEOUT_S", 0.05),
            patch("wired_controller._initialize_usb_reports_locked") as locked,
        ):
            self.assertTrue(wired_controller._usb_init_lock.acquire(timeout=1.0))
            try:
                self.assertFalse(initialize_usb_reports(details))
            finally:
                wired_controller._usb_init_lock.release()
        locked.assert_not_called()
        self.assertEqual(details["winusb_error"], wired_controller.USB_INIT_BUSY_ERROR)

    def test_skipped_startup_does_not_touch_the_device(self):
        details = {}
        with patch("wired_controller._initialize_usb_reports_locked") as locked:
            self.assertFalse(
                initialize_usb_reports(details, should_run=lambda: False)
            )
        locked.assert_not_called()
        self.assertEqual(details, {"route": None, "winusb_error": "skipped"})

    def test_delayed_reinit_rechecks_the_connection_under_the_lock(self):
        controller = WiredController()
        controller.running = True
        generation = controller._connection_generation
        captured = []
        both_called = threading.Event()

        def fake_init(details=None, should_run=None):
            captured.append(should_run)
            if len(captured) == 2:
                both_called.set()
            return True

        # Keep the patches until the worker's last (second) attempt, so it
        # never reaches the real USB startup.
        with (
            patch("wired_controller.time.sleep"),
            patch("wired_controller.initialize_usb_reports", side_effect=fake_init),
        ):
            controller._start_delayed_reinit(generation)
            self.assertTrue(both_called.wait(2.0))
        self.assertTrue(captured[0]())
        # A reconnect while the worker waits for the lock retires it.
        controller._connection_generation += 1
        self.assertFalse(captured[0]())


class ControllerAudioTests(unittest.TestCase):
    def test_enabled_state_ignores_user_disabled_endpoints(self):
        self.assertTrue(controller_audio.endpoint_enabled(0x00000001))
        self.assertFalse(controller_audio.endpoint_enabled(0x10000001))
        self.assertFalse(controller_audio.endpoint_enabled(0x00000004))

    def test_disables_only_enabled_controller_endpoints(self):
        endpoints = [
            ("render", "{0.0.0.00000000}.{a}", True),
            ("capture", "{0.0.1.00000000}.{b}", False),
        ]
        with (
            patch(
                "controller_audio.controller_audio_endpoints",
                return_value=endpoints,
            ),
            patch("controller_audio._set_endpoint_visibility") as set_visibility,
        ):
            self.assertEqual(
                controller_audio.disable_controller_audio(), (["render"], None)
            )
        set_visibility.assert_called_once_with("{0.0.0.00000000}.{a}", False)

    def test_disable_failure_is_reported_not_raised(self):
        with (
            patch(
                "controller_audio.controller_audio_endpoints",
                return_value=[("render", "{0.0.0.00000000}.{a}", True)],
            ),
            patch(
                "controller_audio._set_endpoint_visibility",
                side_effect=OSError("denied"),
            ),
        ):
            disabled, error = controller_audio.disable_controller_audio()
        self.assertEqual(disabled, [])
        self.assertIn("denied", error)

    def test_controller_prints_notice_when_it_disables_audio(self):
        controller = WiredController()
        printed = []
        with (
            patch(
                "wired_controller.disable_controller_audio",
                return_value=(["render", "capture"], None),
            ),
            patch("wired_controller.print", side_effect=printed.append),
            patch("wired_controller.current_language", return_value="en"),
        ):
            controller._ensure_controller_audio_disabled()
        self.assertEqual(len(printed), 1)
        self.assertIn("headphone and microphone", printed[0])

    def test_controller_reports_a_disable_failure_once(self):
        controller = WiredController()
        printed = []
        with (
            patch(
                "wired_controller.disable_controller_audio",
                return_value=([], "OSError('denied')"),
            ),
            patch("wired_controller.print", side_effect=printed.append),
            patch("wired_controller.current_language", return_value="en"),
        ):
            controller._ensure_controller_audio_disabled()
            controller._ensure_controller_audio_disabled()
        self.assertEqual(len(printed), 1)
        self.assertIn("mmsys.cpl", printed[0])

    def test_rumble_timeout_disables_controller_audio(self):
        controller = WiredController()
        controller.physical_hidden = True
        with (
            patch(
                "wired_controller.disable_controller_audio",
                return_value=([], None),
            ) as disable,
            patch("wired_controller.print"),
            patch("wired_controller.detect_conflicting_programs", return_value=[]),
        ):
            controller._handle_rumble_write_timeout(100.0, 1.0)
        disable.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
