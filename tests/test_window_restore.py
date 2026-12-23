import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import config_gui


class FakeRoot:
    def __init__(self, alpha):
        self.alpha = float(alpha)
        self.cancelled_jobs = []
        self.after_jobs = []
        self.idle_jobs = []

    def attributes(self, name, *values):
        if name != "-alpha":
            raise AssertionError(name)
        if values:
            self.alpha = float(values[0])
            return None
        return self.alpha

    def after_cancel(self, job):
        self.cancelled_jobs.append(job)

    def after(self, delay, callback):
        token = f"after-{len(self.after_jobs)}"
        self.after_jobs.append((token, delay, callback))
        return token

    def after_idle(self, callback):
        token = f"idle-{len(self.idle_jobs)}"
        self.idle_jobs.append((token, callback))
        return token


class WindowRestoreTests(unittest.TestCase):
    @staticmethod
    def gui(alpha):
        gui = object.__new__(config_gui.ConfigGUI)
        gui.root = FakeRoot(alpha)
        gui._root_restore_cloaked = False
        gui.cloak_calls = []
        gui._set_root_cloaked = (
            lambda cloaked: gui.cloak_calls.append(cloaked) or True
        )
        gui._draw_queued_exposes = lambda: None
        gui._root_restore_animation_off = False
        gui.dwm_calls = []
        gui._set_root_dwm_flag = (
            lambda attribute, enabled:
            gui.dwm_calls.append((attribute, enabled)) or True
        )
        gui._root_restore_generation = 0
        gui._root_restore_repaint_job = None
        gui._root_restore_repaint_retry_job = None
        gui._root_restore_show_job = "pending"
        gui._restore_splash = None
        gui._restore_splash_generation = None
        gui._repaint_root_after_restore = lambda: None
        gui._flush_dwm_composition = lambda: None
        return gui

    def test_restore_artwork_stays_centered_on_the_monitor_when_window_moves(self):
        gui = self.gui(1.0)
        gui.root = Mock()
        gui.root.winfo_width.return_value = 800
        gui.root.winfo_height.return_value = 600
        gui.root.winfo_rootx.side_effect = (100, 900)
        gui.root.winfo_rooty.side_effect = (80, 360)
        gui.language = "en"
        gui.get_work_area = Mock(return_value=(0, 0, 1920, 1040))
        image = Mock()
        image.width.return_value = 600
        image.height.return_value = 340
        window = Mock()
        canvas = Mock()
        canvas.tk.call.return_value = 96 / 72
        banner_font = Mock()
        banner_font.measure.side_effect = len
        with (
            patch("dialog_layout.tkfont.Font", return_value=banner_font),
            patch.object(config_gui.tk, "Toplevel", return_value=window),
            patch.object(config_gui.tk, "PhotoImage", return_value=image),
            patch.object(config_gui.tk, "Canvas", return_value=canvas),
            patch("dialog_layout.fullscreen_monitor_bounds", return_value=(0, 0, 1920, 1080)),
        ):
            gui._show_restore_splash(1)
            gui._show_restore_splash(2)
        self.assertEqual([call.args[0] for call in window.geometry.call_args_list], ["600x340+660+370"] * 2)

    def test_restore_cloaks_once_and_uncloaks_after_painting(self):
        gui = self.gui(1.0)
        with patch.object(config_gui.sys, "platform", "win32"):
            gui._hide_root_until_restore_painted()
            gui._hide_root_until_restore_painted()
            self.assertEqual(gui.cloak_calls, [True])
            gui._show_root_after_restore_painted()

        self.assertEqual(gui.cloak_calls, [True, False])
        self.assertFalse(gui._root_restore_cloaked)
        # Transparency is no longer touched: clearing it at full opacity
        # threw the painted window away and showed black again.
        self.assertEqual(gui.root.alpha, 1.0)

    def test_cloaking_sets_the_dwm_cloak_attribute(self):
        gui = self.gui(1.0)

        self.assertTrue(config_gui.ConfigGUI._set_root_cloaked(gui, True))
        config_gui.ConfigGUI._set_root_cloaked(gui, False)

        self.assertEqual(gui.dwm_calls, [(13, True), (13, False)])

    def test_restore_animation_is_off_while_minimized_and_back_after_reveal(self):
        gui = self.gui(1.0)
        with patch.object(config_gui.sys, "platform", "win32"):
            gui._disable_root_restore_animation()
            gui._disable_root_restore_animation()
            # The animation would replay the picture taken at minimize.
            self.assertEqual(gui.dwm_calls, [(3, True)])
            self.assertTrue(gui._root_restore_animation_off)
            gui._show_root_after_restore_painted()

        self.assertEqual(gui.dwm_calls, [(3, True), (3, False)])
        self.assertFalse(gui._root_restore_animation_off)

    def test_restore_hook_hides_the_window_without_calling_tk(self):
        gui = self.gui(1.0)
        gui.root.frame = lambda: "0x1234"
        cloaked = []
        gui._set_root_dwm_flag = (
            lambda *arguments: cloaked.append(arguments) or True
        )
        with (
            patch.object(config_gui.sys, "platform", "win32"),
            patch.object(config_gui, "RestoreHook") as hook_class,
        ):
            gui._install_restore_hook()
            gui._install_restore_hook()
        hook_class.assert_called_once()
        hwnd, before_restore = hook_class.call_args.args
        self.assertEqual(hwnd, 0x1234)

        gui.root = None  # Windows runs the callback in the middle of a restore.
        before_restore()
        before_restore()

        self.assertEqual(cloaked, [(13, True, 0x1234)])
        self.assertTrue(gui._root_restore_cloaked)
        gui._remove_restore_hook()
        gui._remove_restore_hook()
        hook_class.return_value.close.assert_called_once_with()

    def test_a_window_is_shown_again_when_its_restore_never_finishes(self):
        gui = self.gui(1.0)
        gui._root_restore_show_job = None
        gui.root.frame = lambda: "0x1234"
        gui._set_root_dwm_flag = lambda *arguments: True
        with (
            patch.object(config_gui.sys, "platform", "win32"),
            patch.object(config_gui, "RestoreHook") as hook_class,
        ):
            gui._install_restore_hook()
        before_restore = hook_class.call_args.args[1]

        def next_look():
            gui.root.after_jobs.pop()[2]()

        for _ in range(2):  # The hook stays, so a second failure is covered.
            next_look()
            before_restore()
            next_look()
            self.assertTrue(gui._root_restore_cloaked)
            next_look()
            self.assertFalse(gui._root_restore_cloaked)
        self.assertEqual(gui.cloak_calls, [False, False])

        # <Map> takes over from here, so the watch ends with the hook.
        before_restore()
        gui._remove_restore_hook()
        next_look()
        self.assertEqual(gui.root.after_jobs, [])
        self.assertTrue(gui._root_restore_cloaked)

    def test_a_window_hidden_by_the_hook_is_always_revealed_on_map(self):
        gui = self.gui(1.0)
        gui._root_restore_pending = False
        gui._root_restore_cloaked = True
        gui._main_window_positioned = True
        hook = gui._restore_hook = Mock()
        gui._show_restore_splash = lambda generation: None
        gui._clear_root_topmost = lambda: None
        gui._restore_windows_after_root_map = lambda: None

        gui._on_root_map()
        for _token, callback in gui.root.idle_jobs:
            callback()

        hook.close.assert_called_once_with()
        self.assertEqual(gui.cloak_calls, [False])
        self.assertFalse(gui._root_restore_cloaked)

    def test_a_map_without_a_restore_gives_the_animation_back(self):
        gui = self.gui(1.0)
        gui._root_restore_pending = False
        gui._main_window_positioned = True
        gui._root_restore_animation_off = True
        gui._clear_root_topmost = lambda: None
        gui._restore_windows_after_root_map = lambda: None

        gui._on_root_map()

        self.assertEqual(gui.dwm_calls, [(3, False)])
        self.assertFalse(gui._root_restore_animation_off)

    def test_a_window_still_hidden_after_a_tray_restore_is_shown(self):
        gui = self.gui(1.0)
        gui._root_restore_cloaked = True

        # A restore that is still painting reveals the window itself.
        gui._reveal_root_if_still_hidden()
        self.assertEqual(gui.cloak_calls, [])

        gui._root_restore_show_job = None
        gui._reveal_root_if_still_hidden()
        gui._reveal_root_if_still_hidden()

        self.assertEqual(gui.cloak_calls, [False])
        self.assertFalse(gui._root_restore_cloaked)

    def test_a_failed_cloak_leaves_nothing_to_undo(self):
        gui = self.gui(1.0)
        gui._set_root_cloaked = (
            lambda cloaked: gui.cloak_calls.append(cloaked) and False
        )
        with patch.object(config_gui.sys, "platform", "win32"):
            gui._hide_root_until_restore_painted()
            gui._show_root_after_restore_painted()

        self.assertEqual(gui.cloak_calls, [True])
        self.assertFalse(gui._root_restore_cloaked)

    def test_queued_repaints_are_drawn_before_the_window_is_shown(self):
        gui = self.gui(1.0)
        gui._root_restore_cloaked = True
        events = []
        gui._draw_queued_exposes = lambda: events.append("draw")
        gui._set_root_cloaked = lambda cloaked: events.append(("cloak", cloaked))
        gui._flush_dwm_composition = lambda: events.append("flush")
        gui._hide_restore_splash = lambda generation=None: events.append("splash")

        gui._show_root_after_restore_painted(0)

        self.assertEqual(
            events, ["draw", ("cloak", False), "flush", "splash"]
        )

    def test_a_restore_started_while_drawing_reveals_the_window_itself(self):
        gui = self.gui(1.0)
        gui._root_restore_cloaked = True

        def draw():
            gui._root_restore_generation += 1

        gui._draw_queued_exposes = draw
        gui._show_root_after_restore_painted(0)

        self.assertEqual(gui.cloak_calls, [])
        self.assertTrue(gui._root_restore_cloaked)

    def test_drawing_handles_window_and_idle_events_until_none_are_left(self):
        gui = self.gui(1.0)
        calls = []
        pending = [1, 1, 0]

        def dooneevent(flags):
            calls.append(flags)
            return pending.pop(0)

        gui.root.tk = SimpleNamespace(dooneevent=dooneevent)

        config_gui.ConfigGUI._draw_queued_exposes(gui)

        tkinter_flags = config_gui._tkinter
        flags = (
            tkinter_flags.WINDOW_EVENTS
            | tkinter_flags.IDLE_EVENTS
            | tkinter_flags.DONT_WAIT
        )
        self.assertEqual(calls, [flags, flags, flags])
        # Timers could run arbitrary callbacks in the middle of a restore.
        self.assertFalse(flags & tkinter_flags.TIMER_EVENTS)

    def test_stale_restore_generation_cannot_reveal_window(self):
        gui = self.gui(1.0)
        gui._root_restore_cloaked = True
        gui._root_restore_generation = 4
        splash = Mock()
        gui._restore_splash = splash
        gui._restore_splash_generation = 4

        gui._show_root_after_restore_painted(3)

        self.assertEqual(gui.cloak_calls, [])
        self.assertTrue(gui._root_restore_cloaked)
        splash.destroy.assert_not_called()

        gui._show_root_after_restore_painted(4)

        self.assertEqual(gui.cloak_calls, [False])
        self.assertFalse(gui._root_restore_cloaked)
        splash.destroy.assert_called_once_with()
        self.assertIsNone(gui._restore_splash)

    def test_new_restore_cycle_cancels_every_old_job(self):
        gui = self.gui(1.0)
        gui._root_restore_repaint_job = "paint"
        gui._root_restore_repaint_retry_job = "retry"
        gui._root_restore_show_job = "fallback"

        generation = gui._begin_root_restore_cycle()

        self.assertEqual(generation, 1)
        self.assertEqual(
            gui.root.cancelled_jobs,
            ["paint", "retry", "fallback"],
        )
        self.assertIsNone(gui._root_restore_repaint_job)
        self.assertIsNone(gui._root_restore_repaint_retry_job)
        self.assertIsNone(gui._root_restore_show_job)

    def test_restore_uses_idle_paints_and_150_ms_only_as_fallback(self):
        gui = self.gui(0.0)
        gui._root_restore_show_job = None
        repaints = []
        reveals = []
        gui._repaint_root_after_restore = lambda: repaints.append("paint")
        gui._show_root_after_restore_painted = (
            lambda generation=None: reveals.append(generation)
        )

        generation = gui._schedule_root_restore_repaint()

        self.assertEqual(generation, 1)
        self.assertEqual(len(gui.root.after_jobs), 1)
        fallback_token, delay, stale_fallback = gui.root.after_jobs[0]
        self.assertEqual(delay, 150)
        self.assertEqual(len(gui.root.idle_jobs), 1)

        gui.root.idle_jobs[0][1]()
        self.assertEqual(repaints, ["paint"])
        self.assertEqual(len(gui.root.idle_jobs), 2)

        gui.root.idle_jobs[1][1]()
        self.assertEqual(reveals, [1])
        self.assertIn(fallback_token, gui.root.cancelled_jobs)

        gui._begin_root_restore_cycle()
        stale_fallback()
        self.assertEqual(reveals, [1])

    def test_map_registers_splash_before_scheduling_idle_repaint(self):
        gui = self.gui(0.0)
        gui._root_restore_pending = True
        gui._main_window_positioned = True
        events = []
        gui._hide_root_until_restore_painted = (
            lambda: events.append("hide-root")
        )
        gui._begin_root_restore_cycle = (
            lambda: events.append("begin-cycle") or 7
        )
        gui._show_restore_splash = (
            lambda generation: events.append(("show-splash", generation))
        )
        gui._schedule_root_restore_repaint = (
            lambda generation: events.append(("schedule-paint", generation))
        )
        gui._clear_root_topmost = lambda: None
        gui._restore_windows_after_root_map = lambda: None

        gui._on_root_map()

        self.assertEqual(
            events,
            [
                "hide-root",
                "begin-cycle",
                ("show-splash", 7),
                ("schedule-paint", 7),
            ],
        )

    def test_dwm_flush_waits_for_one_composition(self):
        class FakeFlush:
            def __init__(self):
                self.calls = 0

            def __call__(self):
                self.calls += 1
                return 0

        flush = FakeFlush()
        fake_windll = SimpleNamespace(
            dwmapi=SimpleNamespace(DwmFlush=flush)
        )
        gui = self.gui(1.0)

        with (
            patch.object(config_gui.sys, "platform", "win32"),
            patch.object(config_gui.ctypes, "windll", fake_windll),
        ):
            config_gui.ConfigGUI._flush_dwm_composition(gui)

        self.assertEqual(flush.calls, 1)


if __name__ == "__main__":
    unittest.main()
