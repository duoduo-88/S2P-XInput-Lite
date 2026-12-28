import ctypes
import sys
import unittest
from ctypes import wintypes
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from restore_hook import RestoreHook


@unittest.skipUnless(sys.platform == "win32", "needs Windows window messages")
class RestoreHookTests(unittest.TestCase):
    """Uses a real window far off screen that never takes the focus."""

    SHOW_NO_ACTIVATE = 4
    MINIMIZE_NO_ACTIVATE = 7

    def setUp(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        )
        self.user32.CreateWindowExW.restype = wintypes.HWND
        for name in ("IsIconic", "DestroyWindow"):
            getattr(self.user32, name).argtypes = (wintypes.HWND,)
        self.user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        self.hwnd = self.window()

    def window(self):
        # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, WS_OVERLAPPEDWINDOW
        hwnd = self.user32.CreateWindowExW(
            0x08000080, "STATIC", "restore hook test", 0x00CF0000,
            -20000, -20000, 200, 100, None, None, None, None,
        )
        self.assertTrue(hwnd)
        self.addCleanup(self.user32.DestroyWindow, hwnd)
        self.user32.ShowWindow(hwnd, self.SHOW_NO_ACTIVATE)
        return hwnd

    def hook(self, callback):
        hook = RestoreHook(self.hwnd, callback)
        self.addCleanup(hook.close)
        return hook

    def test_callback_runs_before_the_window_leaves_the_minimized_state(self):
        minimized = []
        self.hook(
            lambda: minimized.append(bool(self.user32.IsIconic(self.hwnd)))
        )

        self.user32.ShowWindow(self.hwnd, self.MINIMIZE_NO_ACTIVATE)
        self.assertEqual(minimized, [])
        self.user32.ShowWindow(self.hwnd, self.SHOW_NO_ACTIVATE)

        self.assertEqual(minimized, [True])
        self.assertFalse(self.user32.IsIconic(self.hwnd))

    def test_other_windows_and_a_closed_hook_are_ignored(self):
        calls = []
        hook = self.hook(lambda: calls.append(True))
        other = self.window()
        self.user32.ShowWindow(other, self.MINIMIZE_NO_ACTIVATE)
        self.user32.ShowWindow(other, self.SHOW_NO_ACTIVATE)
        self.user32.ShowWindow(self.hwnd, self.MINIMIZE_NO_ACTIVATE)
        hook.close()
        hook.close()
        self.user32.ShowWindow(self.hwnd, self.SHOW_NO_ACTIVATE)

        self.assertEqual(calls, [])

    def test_a_failing_callback_does_not_stop_the_restore(self):
        def fail():
            raise RuntimeError("injected")

        self.hook(fail)
        self.user32.ShowWindow(self.hwnd, self.MINIMIZE_NO_ACTIVATE)
        self.user32.ShowWindow(self.hwnd, self.SHOW_NO_ACTIVATE)

        self.assertFalse(self.user32.IsIconic(self.hwnd))


if __name__ == "__main__":
    unittest.main()
