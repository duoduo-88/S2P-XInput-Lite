"""Tell a minimized window that Windows is about to restore it.

Tk reports a restore with ``<Map>``, which is handled only after Windows has
already shown the window with its old picture. A CBT hook runs before that.
"""

import ctypes
import logging
from ctypes import wintypes

_WH_CBT = 5
_HCBT_MINMAX = 1
# SW_HIDE, SW_SHOWMINIMIZED, SW_MINIMIZE, SW_SHOWMINNOACTIVE, SW_FORCEMINIMIZE:
# every other show command puts a minimized window back on the screen.
_NOT_RESTORING = frozenset((0, 2, 6, 7, 11))


class RestoreHook:
    """Call ``before_restore`` just before Windows restores ``hwnd``.

    The hook covers only the calling thread, which must own the window. The
    callback runs inside Windows' own window handling, so it must not use Tk.
    """

    def __init__(self, hwnd, before_restore):
        # Private DLL handles keep these prototypes from clobbering other
        # modules that configure the shared ctypes.windll.user32 functions.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user32 = user32
        self._hwnd = int(hwnd)
        self._before_restore = before_restore
        hook_proc = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
        )
        user32.SetWindowsHookExW.argtypes = (
            ctypes.c_int, hook_proc, wintypes.HINSTANCE, wintypes.DWORD,
        )
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = (
            ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
        )
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = (ctypes.c_void_p,)
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        # Keep the callback object alive for as long as the hook is installed.
        self._callback = hook_proc(self._on_event)
        self._hook = user32.SetWindowsHookExW(
            _WH_CBT, self._callback, None, kernel32.GetCurrentThreadId(),
        )
        if not self._hook:
            raise ctypes.WinError(ctypes.get_last_error())

    def _on_event(self, code, wparam, lparam):
        if (
            code == _HCBT_MINMAX
            and wparam == self._hwnd
            and (lparam & 0xFFFF) not in _NOT_RESTORING
        ):
            try:
                self._before_restore()
            except Exception:  # A hook must never raise into Windows.
                logging.getLogger(__name__).debug(
                    "Could not prepare the window restore", exc_info=True
                )
        return self._user32.CallNextHookEx(None, code, wparam, lparam)

    def close(self):
        hook, self._hook = self._hook, None
        if hook:
            self._user32.UnhookWindowsHookEx(hook)
