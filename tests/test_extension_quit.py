"""S2P asking a disabled or removed extension tool to quit."""
import ctypes
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from extension_bridge import request_tool_quit, tool_quit_event_name  # noqa: E402


class QuitEventNameTests(unittest.TestCase):
    def test_name_follows_the_normalized_path(self):
        name = tool_quit_event_name(r"C:\Tools\KBM.exe")
        self.assertTrue(name.startswith("Local\\S2P-XInput-Lite.Extension.Quit."))
        self.assertEqual(name, tool_quit_event_name(r"c:\tools\..\Tools\kbm.EXE"))
        self.assertNotEqual(name, tool_quit_event_name(r"C:\Tools\Other.exe"))


@unittest.skipUnless(sys.platform == "win32", "Windows named events")
class RequestToolQuitTests(unittest.TestCase):
    def test_sets_the_event_a_running_tool_waits_on(self):
        path = str(ROOT / "tests" / f"quit-test-{id(self)}.exe")
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.CreateEventW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p)
        kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        kernel32.WaitForSingleObject.restype = ctypes.c_ulong
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        self.assertFalse(request_tool_quit(path))  # nothing listens yet
        event = kernel32.CreateEventW(None, False, False, tool_quit_event_name(path))
        self.assertTrue(event)
        self.addCleanup(kernel32.CloseHandle, event)
        self.assertEqual(kernel32.WaitForSingleObject(event, 0), 0x102)  # not set
        self.assertTrue(request_tool_quit(path))
        self.assertEqual(kernel32.WaitForSingleObject(event, 0), 0)


if __name__ == "__main__":
    unittest.main()
