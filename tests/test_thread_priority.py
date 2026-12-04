import inspect
import os
import sys
import threading
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import bluetooth_controller
import esp32_bridge
import input_dispatcher
import thread_priority
import wired_controller
from thread_priority import (
    THREAD_PRIORITY_ABOVE_NORMAL,
    THREAD_PRIORITY_HIGHEST,
    get_current_thread_priority,
    set_current_thread_priority,
)


def _priority_in_new_thread(level):
    result = {}

    def run():
        result["before"] = get_current_thread_priority()
        result["accepted"] = set_current_thread_priority(level)
        result["after"] = get_current_thread_priority()

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    return result


def _priority_left_by(target):
    """Run ``target`` on a new thread; return that thread's priority after."""
    result = {}

    def run():
        target()
        result["after"] = get_current_thread_priority()

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(5.0)
    return result.get("after")


@unittest.skipUnless(os.name == "nt", "Windows thread priorities only")
class ThreadPriorityTests(unittest.TestCase):
    def test_highest_is_applied_to_the_calling_thread(self):
        # The previous untyped ctypes call truncated the GetCurrentThread
        # pseudo-handle, so Windows rejected it and the thread stayed Normal.
        result = _priority_in_new_thread(THREAD_PRIORITY_HIGHEST)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["before"], 0)  # a new thread starts Normal
        self.assertEqual(result["after"], THREAD_PRIORITY_HIGHEST)

    def test_above_normal_is_applied_to_the_calling_thread(self):
        result = _priority_in_new_thread(THREAD_PRIORITY_ABOVE_NORMAL)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["after"], THREAD_PRIORITY_ABOVE_NORMAL)

    def test_other_threads_are_not_raised(self):
        # Earlier suite tests may legitimately run a reader loop on this
        # thread, so compare against its own priority rather than Normal.
        before = get_current_thread_priority()
        result = _priority_in_new_thread(THREAD_PRIORITY_ABOVE_NORMAL)
        self.assertEqual(result["after"], THREAD_PRIORITY_ABOVE_NORMAL)
        self.assertEqual(get_current_thread_priority(), before)

    def test_transport_and_dispatcher_use_the_typed_helper(self):
        self.assertIs(
            input_dispatcher._set_current_thread_priority,
            thread_priority.set_current_thread_priority,
        )
        self.assertIs(
            esp32_bridge._set_current_thread_priority,
            thread_priority.set_current_thread_priority,
        )
        self.assertIs(
            wired_controller.set_current_thread_priority,
            thread_priority.set_current_thread_priority,
        )

    def test_wired_reader_raises_itself_before_reading(self):
        source = inspect.getsource(wired_controller.WiredController._run_device)
        raise_at = source.index(
            "set_current_thread_priority(THREAD_PRIORITY_HIGHEST)"
        )
        self.assertLess(raise_at, source.index("device.read(64, 8)"))

    def test_wired_manager_returns_to_normal_after_the_read_loop(self):
        # Reconnect, enumeration and the disconnect callback run on the same
        # manager thread and must not keep the reader's HIGHEST priority.
        controller = wired_controller.WiredController.__new__(
            wired_controller.WiredController
        )
        controller.running = True
        controller.connected = False
        controller._application_ready = False
        controller._connection_generation = 0
        controller._state_lock = threading.Lock()
        controller._rumble_lock = threading.Lock()
        controller.disconnected_callback = None
        seen = {}

        def run_device(_entry):
            set_current_thread_priority(THREAD_PRIORITY_HIGHEST)
            raise RuntimeError("unplugged")

        def close_device():
            seen["teardown"] = get_current_thread_priority()
            controller.running = False

        controller._select_entry = lambda: {"path": b"x"}
        controller._run_device = run_device
        controller._close_device = close_device
        thread = threading.Thread(target=controller._manager_loop)
        with patch.object(wired_controller, "print"):
            thread.start()
            thread.join(2.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(seen["teardown"], thread_priority.THREAD_PRIORITY_NORMAL)

    def test_bluetooth_event_loop_runs_at_highest_priority(self):
        # bleak runs the input notification callback, and with it the inline
        # fast path, on this event loop.
        controller = bluetooth_controller.BluetoothController.__new__(
            bluetooth_controller.BluetoothController
        )
        controller.running = True
        controller._closing = True  # a requested stop: no unavailable callback
        controller.bluetooth_unavailable_callback = None
        controller._loop = None
        controller._rumble_diag_lock = threading.Lock()
        controller._rumble_send_intervals_ms = deque()
        controller._rumble_zero_latencies_ms = deque()
        seen = {}

        async def run():
            seen["loop"] = get_current_thread_priority()

        controller._run = run
        thread = threading.Thread(target=controller._thread_main)
        thread.start()
        thread.join(5.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(seen["loop"], THREAD_PRIORITY_HIGHEST)

    def test_esp32_reader_runs_at_highest_priority(self):
        bridge = esp32_bridge.ESP32Bridge.__new__(esp32_bridge.ESP32Bridge)
        bridge.serial = None  # raises itself, then finds no open port
        self.assertEqual(
            _priority_left_by(bridge._read_loop), THREAD_PRIORITY_HIGHEST
        )

    def test_rumble_writers_run_above_normal(self):
        # Both transports pace rumble in 1 ms deadline slices.
        bridge = esp32_bridge.ESP32Bridge.__new__(esp32_bridge.ESP32Bridge)
        bridge._rumble_condition = threading.Condition()
        bridge._rumble_worker_running = False
        bridge._rumble_pending = None
        wired = wired_controller.WiredController.__new__(
            wired_controller.WiredController
        )
        wired._rumble_stop = threading.Event()
        wired._rumble_stop.set()
        for loop in (bridge._rumble_output_loop, wired._rumble_loop):
            with self.subTest(loop=loop.__qualname__):
                self.assertEqual(
                    _priority_left_by(loop), THREAD_PRIORITY_ABOVE_NORMAL
                )

    def test_dispatcher_worker_runs_at_highest_priority(self):
        seen = threading.Event()
        priority = {}

        def callback(_payload):
            priority["value"] = get_current_thread_priority()
            seen.set()

        dispatcher = input_dispatcher.InputDispatcher(
            callback, inline_fast_path=False
        )
        try:
            dispatcher.submit(bytes(64))
            self.assertTrue(seen.wait(2.0))
        finally:
            dispatcher.stop()
        self.assertEqual(priority["value"], THREAD_PRIORITY_HIGHEST)


if __name__ == "__main__":
    unittest.main()
