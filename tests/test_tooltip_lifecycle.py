from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
import unittest
from types import SimpleNamespace
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from config_gui import ConfigGUI, ToolTip
import gamepad_test_window
from readable_combobox import MappingCombobox
import tooltip_layout


class TooltipLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.update_idletasks()
        self.root.destroy()

    def test_destroying_control_closes_its_visible_tooltip(self):
        label = ttk.Label(self.root, text="Help")
        tooltip = ToolTip(label, "Explanation")
        tooltip.show()
        popup = str(tooltip.window)
        self.assertTrue(self.root.tk.call("winfo", "exists", popup))
        label.destroy()
        self.assertFalse(self.root.tk.call("winfo", "exists", popup))
        self.assertIsNone(tooltip.window)
        tooltip.hide()

    def test_tester_tooltip_opens_on_the_monitor_of_its_control(self):
        label = ttk.Label(self.root, text="Help")
        tip = tooltip_layout.HoverTip(label, "Explanation")
        with patch.object(
            tooltip_layout, "window_work_area", create=True,
            return_value=(5000, 100, 6920, 1140),
        ):
            tip.show()
        x, y = map(int, tip._window.geometry().split("+")[1:])
        self.assertGreaterEqual(x, 5005)
        self.assertGreaterEqual(y, 105)
        tip.hide()

    def test_tester_value_editor_opens_on_the_monitor_of_its_window(self):
        tester = object.__new__(gamepad_test_window.GamepadTestWindow)
        tester.gui = SimpleNamespace(tr=lambda text: text)
        tester.root = tester.window = self.root
        tester._parameter_editor_window = None
        with (
            patch.object(
                gamepad_test_window, "window_work_area", create=True,
                return_value=(5000, 100, 6920, 1140),
            ),
            patch.object(tk.Toplevel, "grab_set"),
        ):
            tester._open_parameter_editor(
                tk.DoubleVar(self.root, 1.0), "軌跡", 0.0, 5.0, step=0.1,
                number_format=".1f", on_change=None, state_widget=None,
            )
        x, y = map(int, tester._parameter_editor_window.geometry().split("+")[1:])
        self.assertGreaterEqual(x, 5000)
        self.assertGreaterEqual(y, 100)
        tester._parameter_editor_window.destroy()

    def test_closing_repeated_editor_controls_releases_all_combobox_registrations(self):
        gui = object.__new__(ConfigGUI)
        gui.root = self.root
        gui.profile_combo = None
        gui._parameter_wheel_bound_widgets = set()
        gui._parameter_reset_bound_widgets = set()
        gui._combobox_overflow_bound_widgets = set()
        gui._combobox_overflow_tooltips = {}
        for _iteration in range(4):
            dialog = tk.Toplevel(self.root)
            dialog.withdraw()
            variable = tk.StringVar(dialog, value="KEYBOARD:1")
            combo = MappingCombobox(dialog, textvariable=variable, values=("NONE",))
            gui.parameter_binding_for_widget = lambda _widget: (variable, "NONE", "NONE")
            gui._bind_parameter_reset_widget(combo)
            tooltip = gui._combobox_overflow_tooltips[str(combo)]
            tooltip.show()
            self.assertEqual(len(gui._combobox_overflow_tooltips), 1)
            dialog.destroy()
            self.assertIsNone(tooltip.window)
            self.assertEqual(gui._combobox_overflow_tooltips, {})
            self.assertEqual(gui._combobox_overflow_bound_widgets, set())
            self.assertEqual(gui._parameter_wheel_bound_widgets, set())
            self.assertEqual(gui._parameter_reset_bound_widgets, set())


if __name__ == "__main__":
    unittest.main()
