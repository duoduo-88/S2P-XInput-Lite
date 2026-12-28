import contextlib
import io
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import calibration  # noqa: E402

REST = (2048, 2048)


def _report(left, right, buttons=0):
    def stick(point):
        x, y = point
        return bytes((x & 0xFF, (x >> 8) | ((y & 0x0F) << 4), y >> 4))

    return bytes(4) + buttons.to_bytes(4, "little") + bytes(2) + stick(left) + stick(right)


class StickCalibrationCaptureTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.saved = []
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now)
        for name, value in (
            ("time", clock),
            ("load_config", lambda _path: None),
            ("config_file_lock", contextlib.nullcontext),
            ("store_stick_calibration", lambda _config, data, _id: self.saved.append(data)),
            ("atomic_write_config", lambda _config, _path: None),
        ):
            self.enterContext(patch.object(calibration, name, value))
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.tracker = calibration.CalibrationTracker()
        self.press_button()

    def press_button(self):
        self.tracker.update(_report(REST, REST, buttons=1))
        self.tracker.update(_report(REST, REST))
        self.assertEqual(self.tracker.phase, "prepare")

    def hold(self, seconds, left=REST, right=REST):
        for _ in range(round(seconds / 0.01)):
            self.now += 0.01
            self.tracker.update(_report(left, right))

    def rotate(self, center=REST, positive=1500, negative=1500):
        for step in range(3000):
            if self.tracker.phase != "range":
                return
            self.now += 0.01
            point = tuple(
                round(middle + value * (positive if value > 0 else negative))
                for middle, value in zip(center, (math.cos(step * 0.05), math.sin(step * 0.05)))
            )
            self.tracker.update(_report(point, point))

    def test_released_sticks_are_saved(self):
        self.hold(6.5)
        self.rotate()
        self.assertEqual(self.tracker.phase, "done")
        self.assertEqual(self.saved[0]["left"]["center"], REST)

    def test_an_offset_stick_with_uneven_travel_is_saved(self):
        # Every stick is a little different; only its own travel counts.
        center = (2400, 1800)
        self.hold(6.5, center, center)
        self.rotate(center, positive=1300, negative=1550)
        self.assertEqual(self.tracker.phase, "done")
        self.assertEqual(self.saved[0]["right"]["center"], center)

    def test_a_stick_held_to_one_side_is_not_saved(self):
        self.hold(6.5, left=(2648, 2048))
        self.rotate()
        self.assertEqual(self.saved, [])
        self.assertEqual(self.tracker.phase, "wait_button")
        # The same window can calibrate again.
        self.press_button()
        self.hold(6.5)
        self.rotate()
        self.assertEqual(self.saved[0]["left"]["center"], REST)

    def test_a_moving_stick_restarts_the_center_capture(self):
        self.hold(4)
        self.assertEqual(self.tracker.phase, "center")
        self.hold(0.01, right=(2048, 2300))
        self.assertEqual(self.tracker.phase, "prepare")
        self.hold(6.5)
        self.rotate()
        self.assertEqual(self.saved[0]["right"]["center"], REST)


if __name__ == "__main__":
    unittest.main()
