"""Best-effort Windows priority for the calling thread only.

``GetCurrentThread()`` returns the pseudo-handle ``(HANDLE)-2``.  Without
explicit prototypes ctypes treats it as a 32-bit int, so on 64-bit Python the
handle reaches ``SetThreadPriority`` as ``0xFFFFFFFE`` and the call fails with
ERROR_INVALID_HANDLE.  A private ``WinDLL`` instance carries the correct
prototypes without changing the shared ``ctypes.windll.kernel32`` object.
"""

import ctypes
import os


THREAD_PRIORITY_NORMAL = 0
THREAD_PRIORITY_ABOVE_NORMAL = 1
THREAD_PRIORITY_HIGHEST = 2
# GetThreadPriority's failure value.
_THREAD_PRIORITY_ERROR_RETURN = 0x7FFFFFFF

_kernel32 = None


def _load_kernel32():
    global _kernel32
    if _kernel32 is None:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentThread.argtypes = ()
        kernel32.GetCurrentThread.restype = wintypes.HANDLE
        kernel32.SetThreadPriority.argtypes = (wintypes.HANDLE, ctypes.c_int)
        kernel32.SetThreadPriority.restype = wintypes.BOOL
        kernel32.GetThreadPriority.argtypes = (wintypes.HANDLE,)
        kernel32.GetThreadPriority.restype = ctypes.c_int
        _kernel32 = kernel32
    return _kernel32


def set_current_thread_priority(level):
    """Raise only the calling thread; return True when Windows accepted it."""
    if os.name != "nt":
        return False
    try:
        kernel32 = _load_kernel32()
        return bool(
            kernel32.SetThreadPriority(kernel32.GetCurrentThread(), int(level))
        )
    except Exception:
        return False


def get_current_thread_priority():
    """Return the calling thread's priority level, or None if unavailable."""
    if os.name != "nt":
        return None
    try:
        kernel32 = _load_kernel32()
        level = int(kernel32.GetThreadPriority(kernel32.GetCurrentThread()))
    except Exception:
        return None
    return None if level == _THREAD_PRIORITY_ERROR_RETURN else level
