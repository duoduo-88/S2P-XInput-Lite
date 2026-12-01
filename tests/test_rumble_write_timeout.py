import threading
import unittest
from unittest.mock import patch

from conflict_detection import (
    conflict_warning,
    detect_conflicting_programs,
    hidhide_warning,
    match_conflicting_programs,
)
from wired_controller import WiredController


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


class WiredRumbleTimeoutTests(unittest.TestCase):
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
        self.assertEqual(len(printed), 3)
        self.assertTrue(any("Steam" in line for line in printed))
        self.assertTrue(any("HidHide" in line for line in printed))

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


if __name__ == "__main__":
    unittest.main()
