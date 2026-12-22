import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_gui
from config_gui import _curve_point_x_bounds


class StickCurvePointTests(unittest.TestCase):
    def test_coordinate_editor_uses_neighbor_aware_x_bounds(self):
        points = (0.10, 0.25, 0.50, 0.75, 0.90)
        self.assertEqual(_curve_point_x_bounds(points, 0), (0.0, 0.24))
        self.assertEqual(_curve_point_x_bounds(points, 2), (0.26, 0.74))
        self.assertEqual(_curve_point_x_bounds(points, 4), (0.76, 1.0))

    def test_coordinate_bounds_reject_an_invalid_point_index(self):
        with self.assertRaises(IndexError):
            _curve_point_x_bounds((0.25, 0.50, 0.75), 3)

    def _editor(self, x_values):
        tk = config_gui.tk
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk is not available: {exc}")
        self.addCleanup(root.destroy)
        root.withdraw()
        points = [
            {"x": tk.DoubleVar(root, x), "y": tk.DoubleVar(root, index * 0.25)}
            for index, x in enumerate(x_values)
        ]
        editor = config_gui.StickCurveEditor(
            root, points, tk.StringVar(root, "0"), tk.StringVar(root, "0"),
            tk.BooleanVar(root, False), tk.BooleanVar(root, False),
            tk.StringVar(root, "LINEAR"),
            default_curve=[(index * 0.25, index * 0.25) for index in range(5)],
        )
        return editor, points

    def _double_click(self, editor, points, index):
        x, y = editor.value_to_canvas(points[index]["x"].get(), points[index]["y"].get())
        editor.on_mouse_double_click(SimpleNamespace(x=x, y=y))

    def test_double_click_reset_stays_between_moved_neighbors(self):
        editor, points = self._editor((0.0, 0.60, 0.70, 0.80, 1.0))
        self._double_click(editor, points, 2)
        # The default 0.50 lies before point 1, so stop just after it.
        self.assertAlmostEqual(points[2]["x"].get(), 0.61)
        self.assertEqual(points[2]["y"].get(), 0.50)
        values = [point["x"].get() for point in points]
        self.assertEqual(values, sorted(values))

    def test_double_click_reset_restores_a_reachable_default(self):
        editor, points = self._editor((0.0, 0.25, 0.60, 0.75, 1.0))
        self._double_click(editor, points, 2)
        self.assertEqual(points[2]["x"].get(), 0.50)

    def test_coordinate_editor_opens_on_the_monitor_of_its_window(self):
        editor, _points = self._editor((0.0, 0.25, 0.50, 0.75, 1.0))
        with patch.object(
            config_gui, "_get_widget_work_area", return_value=(5000, 100, 6920, 1140)
        ):
            editor.open_point_coordinate_editor(2)
        window = next(
            child for child in editor.winfo_toplevel().winfo_children()
            if isinstance(child, config_gui.tk.Toplevel)
        )
        x, y = map(int, window.geometry().split("+")[1:])
        self.assertGreaterEqual(x, 5000)
        self.assertGreaterEqual(y, 100)


if __name__ == "__main__":
    unittest.main()
