"""ESP32 hardware keyboard/mouse output on the desktop side."""
import configparser
import ctypes
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import extension_bridge as bridge  # noqa: E402
from desktop_output import (  # noqa: E402
    KEYEVENTF_KEYUP,
    MOUSEEVENTF_HWHEEL,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_WHEEL,
    DesktopOutputManager,
)
from extension_bridge import (  # noqa: E402
    ExtensionManager,
    ExtensionSettings,
    ProtocolError,
    ToolSettings,
    load_extension_settings,
    store_extension_settings,
)
from hardware_desktop_output import (  # noqa: E402
    VK_TO_HID,
    Esp32HidKeyboardMouse,
    HardwareOutputController,
    SwitchableDesktopBackend,
)


class FakeUser32:
    def __init__(self):
        self.events = []

    def keybd_event(self, vk, scan, flags, extra):
        self.events.append(("key", vk, flags))

    def mouse_event(self, flags, dx, dy, data, extra):
        self.events.append(("mouse", flags, int(getattr(dx, "value", dx)),
                            int(getattr(dy, "value", dy)), int(getattr(data, "value", data))))


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class FakeTransport:
    def __init__(self, enabled=True, active=True, supported=True):
        self.lines = []
        self.accept = True
        self.firmware = {"cmd": "bridge_hid", "ok": 1, "bridge_hid_enabled": int(enabled),
                         "bridge_hid_active": int(active), "restart_required": int(enabled != active),
                         "invalid_commands": 0, "timeout_releases": 0}
        self.supported = supported
        self.commands = []

    def send_hid_line(self, line):
        if self.accept:
            self.lines.append(line)
        return self.accept

    def bridge_hid_command(self, argument="status"):
        self.commands.append(argument)
        if not self.supported:
            return None
        if argument in ("on", "off"):
            self.firmware["bridge_hid_enabled"] = int(argument == "on")
            self.firmware["restart_required"] = int(
                self.firmware["bridge_hid_enabled"] != self.firmware["bridge_hid_active"])
        return dict(self.firmware)


def hid(transport=None, clock=None):
    transport = transport or FakeTransport()
    fallback = FakeUser32()
    return Esp32HidKeyboardMouse(transport.send_hid_line, fallback, clock=clock or Clock()), transport, fallback


class HidEncodingTests(unittest.TestCase):
    def test_keys_and_modifiers_send_full_keyboard_state(self):
        target, transport, fallback = hid()
        target.keybd_event(0x11, 0, 0, 0)        # CTRL
        target.keybd_event(0x41, 0, 0, 0)        # A
        target.keybd_event(0x41, 0, 0, 0)        # repeat press: no new line
        target.keybd_event(0x41, 0, KEYEVENTF_KEYUP, 0)
        target.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
        self.assertEqual(transport.lines, [
            "hid kb 01000000000000",
            "hid kb 01040000000000",
            "hid kb 01000000000000",
            "hid kb 00000000000000",
        ])
        self.assertEqual(fallback.events, [])
        self.assertFalse(target.holding)

    def test_every_mapped_key_has_a_usb_usage_except_media_keys(self):
        from desktop_output import VK_KEYS
        missing = {name for name, vk in VK_KEYS.items()
                   if vk not in VK_TO_HID and vk not in (0x10, 0x11, 0x12, 0x5B)}
        self.assertTrue(missing)
        self.assertTrue(all("VOLUME" in name or "MEDIA" in name or "AUDIO" in name for name in missing))

    def test_media_keys_stay_injected(self):
        target, transport, fallback = hid()
        target.keybd_event(0xAF, 0, 0, 0)
        target.keybd_event(0xAF, 0, KEYEVENTF_KEYUP, 0)
        self.assertEqual(transport.lines, [])
        self.assertEqual(fallback.events, [("key", 0xAF, 0), ("key", 0xAF, KEYEVENTF_KEYUP)])

    def test_a_seventh_key_waits_until_an_earlier_key_is_released(self):
        target, transport, _ = hid()
        for vk in range(0x41, 0x49):  # A to H
            target.keybd_event(vk, 0, 0, 0)
        self.assertEqual(transport.lines[-1], "hid kb 00040506070809")
        self.assertEqual((len(transport.lines), target.dropped_keys), (6, 2))
        # H is released while it still waits: nothing changes on the wire.
        target.keybd_event(0x48, 0, KEYEVENTF_KEYUP, 0)
        self.assertEqual(len(transport.lines), 6)
        target.keybd_event(0x41, 0, KEYEVENTF_KEYUP, 0)
        self.assertEqual(transport.lines[-1], "hid kb 0005060708090a")
        for vk in range(0x42, 0x48):
            target.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        self.assertEqual(transport.lines[-1], "hid kb 00000000000000")
        self.assertFalse(target.holding)

    def test_mouse_buttons_motion_and_wheel(self):
        target, transport, _ = hid()
        target.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        target.mouse_event(MOUSEEVENTF_MOVE, ctypes.c_long(10), ctypes.c_long(-5), 0, 0)
        target.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_long(-120), 0)
        target.mouse_event(MOUSEEVENTF_HWHEEL, 0, 0, ctypes.c_long(240), 0)
        target.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
        target.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        target.mouse_event(MOUSEEVENTF_MOVE, 0, 0, 0, 0)   # nothing to send
        self.assertEqual(transport.lines, [
            "hid ms 1 0 0 0 0",
            "hid ms 1 10 -5 0 0",
            "hid ms 1 0 0 -1 0",
            "hid ms 1 0 0 0 2",
            "hid ms 3 0 0 0 0",
            "hid ms 2 0 0 0 0",
        ])

    def test_huge_motion_is_split_within_the_firmware_limit(self):
        target, transport, _ = hid()
        target.mouse_event(MOUSEEVENTF_MOVE, 40000, -70000, 0, 0)
        self.assertEqual(transport.lines, [
            "hid ms 0 32767 -32767 0 0",
            "hid ms 0 7233 -32767 0 0",
            "hid ms 0 0 -4466 0 0",
        ])

    def test_keepalive_resends_only_while_holding(self):
        clock = Clock()
        target, transport, _ = hid(clock=clock)
        target.keepalive()
        self.assertEqual(transport.lines, [])
        target.keybd_event(0x41, 0, 0, 0)
        clock.now += 0.19
        target.keepalive()
        self.assertEqual(len(transport.lines), 1)
        clock.now += 0.01
        target.keepalive()
        self.assertEqual(transport.lines[1:], ["hid kb 00040000000000", "hid ms 0 0 0 0 0"])
        target.release_all()
        self.assertEqual(transport.lines[-1], "hid release")
        clock.now += 10
        target.keepalive()
        self.assertEqual(transport.lines[-1], "hid release")


class SwitchTests(unittest.TestCase):
    def test_switch_moves_held_keys_and_buttons_between_targets(self):
        software = FakeUser32()
        backend = SwitchableDesktopBackend(software)
        manager = DesktopOutputManager(backend=backend)
        manager.acquire_keyboard_combo("SHIFT+A", "btn")
        manager.acquire_mouse_button("LEFT", "btn2")
        software.events.clear()
        hardware, transport, _ = hid()
        backend.switch_to(hardware)
        # Released on the injected path, in reverse order...
        self.assertEqual(software.events, [
            ("key", 0x41, KEYEVENTF_KEYUP), ("key", 0x10, KEYEVENTF_KEYUP),
            ("mouse", MOUSEEVENTF_LEFTUP, 0, 0, 0),
        ])
        # ...and pressed again on the ESP32.
        self.assertEqual(transport.lines, [
            "hid kb 02000000000000", "hid kb 02040000000000", "hid ms 1 0 0 0 0",
        ])
        manager.release_keyboard_combo_source("SHIFT+A", "btn")
        self.assertEqual(transport.lines[-1], "hid kb 00000000000000")
        software.events.clear()
        backend.switch_to(software)
        self.assertEqual(transport.lines[-1], "hid ms 0 0 0 0 0")
        self.assertEqual(software.events, [("mouse", MOUSEEVENTF_LEFTDOWN, 0, 0, 0)])
        backend.switch_to(software)  # no-op
        self.assertEqual(len(software.events), 1)


class ControllerTests(unittest.TestCase):
    def make(self, transport=None):
        software = FakeUser32()
        backend = SwitchableDesktopBackend(software)
        controller = HardwareOutputController(backend, transport, start_threads=False)
        return controller, backend, software

    def test_enable_and_disable_switch_the_output(self):
        transport = FakeTransport()
        controller, backend, software = self.make(transport)
        status = controller.enable("tool")
        self.assertTrue(status["active"] and status["owned"] and status["available"])
        self.assertIsInstance(backend.target, Esp32HidKeyboardMouse)
        backend.keybd_event(0x41, 0, 0, 0)
        self.assertEqual(transport.lines, ["hid kb 00040000000000"])
        self.assertFalse(controller.disable("other"))
        self.assertTrue(controller.disable("tool"))
        self.assertIs(backend.target, software)
        # The held key continues on the injected path; the ESP32 releases all.
        self.assertEqual(software.events, [("key", 0x41, 0)])
        self.assertEqual(transport.lines[-1], "hid release")
        self.assertFalse(controller.status("tool")["active"])

    def test_switches_are_logged_and_counters_reported(self):
        transport = FakeTransport()
        transport.firmware.update(timeout_releases=3, invalid_commands=1)
        log = []
        controller = HardwareOutputController(
            SwitchableDesktopBackend(FakeUser32()), transport, start_threads=False,
            log=lambda active, reason: log.append((active, reason)),
        )
        status = controller.enable("tool")
        self.assertEqual((status["timeout_releases"], status["invalid_commands"]), (3, 1))
        controller.transport_lost()
        self.assertEqual(log, [(True, ""), (False, "transport_lost")])

    def test_a_failing_keepalive_falls_back_instead_of_dying_silently(self):
        controller, backend, software = self.make(FakeTransport())
        controller.enable("tool")
        controller._interval = 0.001

        def broken(hardware=None):
            raise RuntimeError("boom")

        controller.keepalive_once = broken
        controller._keepalive_loop(backend.target, controller._stop)
        self.assertIs(backend.target, software)
        self.assertEqual(controller.status()["reason"], "keepalive_failed")

    def test_an_older_target_never_turns_off_a_newer_one(self):
        transport = FakeTransport()
        controller, backend, _ = self.make(transport)
        controller.enable("tool")
        first = backend.target
        first_stop = controller._stop
        controller.disable("tool")
        first.send_failures = 1          # e.g. its final release was lost
        controller.enable("tool")
        second = backend.target
        self.assertIsNot(first, second)
        self.assertIsNot(first_stop, controller._stop)
        self.assertTrue(first_stop.is_set() and not controller._stop.is_set())
        controller.keepalive_once(first)  # a late tick of the old thread
        self.assertIs(backend.target, second)
        self.assertFalse(controller.disable("tool", expected=first))
        self.assertIs(backend.target, second)

    def test_refusals_explain_why(self):
        cases = (
            (None, "no_esp32"),
            (FakeTransport(supported=False), "firmware_unsupported"),
            (FakeTransport(enabled=False, active=False), "firmware_disabled"),
            (FakeTransport(enabled=True, active=False), "restart_required"),
        )
        for transport, code in cases:
            with self.subTest(code=code):
                controller, backend, software = self.make(transport)
                with self.assertRaises(bridge.HardwareOutputError) as caught:
                    controller.enable("tool")
                self.assertEqual(caught.exception.code, code)
                self.assertIs(backend.target, software)

    def test_second_tool_cannot_take_over(self):
        controller, _, _ = self.make(FakeTransport())
        controller.enable("a")
        controller.enable("a")  # same owner: fine
        with self.assertRaises(bridge.HardwareOutputError) as caught:
            controller.enable("b")
        self.assertEqual(caught.exception.code, "in_use")
        self.assertFalse(controller.status("b")["owned"])

    def test_send_failure_falls_back_to_injected_output(self):
        transport = FakeTransport()
        controller, backend, software = self.make(transport)
        controller.enable("tool")
        transport.accept = False
        backend.keybd_event(0x41, 0, 0, 0)
        controller.keepalive_once()
        self.assertIs(backend.target, software)
        self.assertEqual(software.events, [("key", 0x41, 0)])
        self.assertEqual(controller.status()["reason"], "transport_failed")

    def test_transport_loss_and_firmware_switch(self):
        transport = FakeTransport(enabled=False, active=False)
        controller, backend, software = self.make(transport)
        status = controller.set_firmware(True)
        self.assertEqual((status["firmware_enabled"], status["restart_required"]), (True, True))
        self.assertEqual(transport.commands[-1], "on")
        transport.firmware.update(bridge_hid_active=1, restart_required=0)
        controller.enable("tool")
        controller.transport_lost()
        self.assertIs(backend.target, software)
        self.assertEqual(controller.status()["reason"], "transport_lost")
        with self.assertRaises(bridge.HardwareOutputError):
            HardwareOutputController(SwitchableDesktopBackend(software), None,
                                     start_threads=False).set_firmware(True)


class ExtensionTests(unittest.TestCase):
    TOOL = r"C:\Tools\Sim.exe"

    def setUp(self):
        self.transport = FakeTransport()
        backend = SwitchableDesktopBackend(FakeUser32())
        self.hardware = HardwareOutputController(backend, self.transport, start_threads=False)
        self.backend = backend
        mapping = [{"button": "A", "kind": "keyboard", "target": "SPACE"}]
        xinput = SimpleNamespace(set_extension_input=lambda hub: None,
                                 desktop_mapping_snapshot=lambda: mapping)
        self.manager = ExtensionManager(xinput, hardware_output=self.hardware)

    def open(self, allow_hardware=True, capabilities=("hardware_output",)):
        tool = ToolSettings("sim", self.TOOL, allow_input=False, allow_hardware=allow_hardware)
        self.manager._settings = ExtensionSettings((tool,))
        return self.manager.open_session(1, self.TOOL, {"name": "Sim", "capabilities": list(capabilities)})

    def test_hardware_permission_is_opt_in_and_persisted(self):
        with self.assertRaises(ProtocolError) as caught:
            self.open(allow_hardware=False)
        self.assertEqual(caught.exception.code, "permission_denied")
        self.assertEqual(self.open().granted, ("hardware_output",))
        config = configparser.ConfigParser()
        settings = ExtensionSettings((ToolSettings("sim", self.TOOL, allow_hardware=True),))
        store_extension_settings(config, settings)
        self.assertEqual(load_extension_settings(config), settings)
        self.assertFalse(ToolSettings("x", "y").allow_hardware)

    def test_requests_switch_output_and_closing_the_tool_reverts(self):
        session = self.open()
        reply = self.manager.hardware_request(session, "get_hardware_output", {"type": "get_hardware_output"})
        self.assertEqual(reply["type"], "hardware_output")
        self.assertFalse(reply["active"])
        reply = self.manager.hardware_request(session, "set_hardware_output", {"enable": True})
        self.assertTrue(reply["active"] and reply["owned"])
        self.assertIsInstance(self.backend.target, Esp32HidKeyboardMouse)
        self.manager.close_session(session, bridge.STATE_DISCONNECTED, "tool_closed")
        self.assertNotIsInstance(self.backend.target, Esp32HidKeyboardMouse)
        self.assertEqual(self.transport.lines[-1], "hid release")

    def test_refusals_are_replies_not_disconnects(self):
        session = self.open()
        self.transport.firmware.update(bridge_hid_enabled=0, bridge_hid_active=0)
        reply = self.manager.hardware_request(session, "set_hardware_output", {"enable": True})
        self.assertEqual(reply["error"], "firmware_disabled")
        reply = self.manager.hardware_request(session, "set_bridge_hid", {"enable": True})
        self.assertTrue(reply["firmware_enabled"])
        with self.assertRaises(ProtocolError):
            self.manager.hardware_request(session, "set_hardware_output", {"enable": "yes"})
        no_esp32 = ExtensionManager(SimpleNamespace(set_extension_input=lambda hub: None))
        reply = no_esp32.hardware_request(session, "set_hardware_output", {"enable": True})
        self.assertEqual((reply["available"], reply["error"]), (False, "no_esp32"))

    def test_desktop_mappings_come_from_the_active_mapping(self):
        self.assertEqual(self.manager.desktop_mappings(),
                         [{"button": "A", "kind": "keyboard", "target": "SPACE"}])

    def test_pipe_messages_require_the_permission(self):
        instance = object.__new__(bridge._PipeInstance)
        written = []
        instance.write = written.append
        instance.server = SimpleNamespace(owner=self.manager)
        instance.session = self.open()
        instance._handle({"type": "get_hardware_output"})
        instance._handle({"type": "get_desktop_mappings"})
        self.assertEqual([item["type"] for item in written], ["hardware_output", "desktop_mappings"])
        instance.session = SimpleNamespace(granted=("input",), tool_id="sim")
        for kind in ("get_hardware_output", "set_bridge_hid", "get_desktop_mappings"):
            with self.subTest(kind=kind), self.assertRaises(ProtocolError):
                instance._handle({"type": kind, "enable": True})


class BridgeHidQueryTests(unittest.TestCase):
    """ESP32Bridge.bridge_hid_command: a late reply is never the next answer."""

    def make(self):
        import threading
        import time
        from esp32_bridge import ESP32Bridge

        bridge = ESP32Bridge("test")
        sent = []
        self.replies = []  # replies to deliver, one per command, or None

        def send(line):
            sent.append(line)
            replies = self.replies.pop(0) if self.replies else None
            # One reply, None (no reply), or a list delivered in that order.
            if not isinstance(replies, list):
                replies = [replies]

            def deliver():
                # One thread, like the serial reader, so the order is certain.
                for reply in replies:
                    if reply is not None:
                        time.sleep(0.01)
                        bridge._handle_text(reply)

            threading.Thread(target=deliver, daemon=True).start()
            return True

        bridge.send = send
        return bridge, sent

    @staticmethod
    def reply(enabled):
        return ('{"cmd":"bridge_hid","ok":1,"bridge_hid_enabled":%d,'
                '"bridge_hid_active":1,"restart_required":0}' % enabled).encode()

    def test_reply_is_returned(self):
        bridge, sent = self.make()
        self.replies.append(self.reply(1))
        self.assertEqual(bridge.bridge_hid_command("status")["bridge_hid_enabled"], 1)
        self.assertEqual(sent, ["bridge_hid status"])

    def test_late_reply_of_a_timed_out_query_is_dropped(self):
        bridge, _ = self.make()
        self.replies.append(None)                    # the "off" reply is late...
        self.assertIsNone(bridge.bridge_hid_command("off", timeout=0.05))
        # ...and arrives right after the next query went out, before its answer.
        self.replies.append([self.reply(0), self.reply(1)])
        reply = bridge.bridge_hid_command("status", timeout=1.0)
        self.assertEqual(reply["bridge_hid_enabled"], 1)  # its own answer

    def test_a_reply_landing_as_the_wait_times_out_is_not_left_behind(self):
        import threading

        bridge, _ = self.make()
        late = self.reply(0)

        class TimesOutAsTheReplyLands(threading.Event):
            def wait(self, timeout=None):
                if not self.is_set():
                    # The wait gives up, and the reply arrives before the
                    # query has marked itself as timed out.
                    bridge._handle_text(late)
                    return False
                return True

        bridge._bridge_hid_event = TimesOutAsTheReplyLands()
        self.replies.append(None)
        self.assertEqual(
            bridge.bridge_hid_command("off", timeout=0.05)["bridge_hid_enabled"], 0
        )
        self.assertFalse(bridge._bridge_hid_orphans)

        bridge._bridge_hid_event = threading.Event()
        self.replies.append(self.reply(1))
        reply = bridge.bridge_hid_command("status", timeout=1.0)
        self.assertIsNotNone(reply)
        self.assertEqual(reply["bridge_hid_enabled"], 1)

    def test_a_lost_reply_stops_mattering_after_a_while(self):
        bridge, _ = self.make()
        self.replies.append(None)
        self.assertIsNone(bridge.bridge_hid_command("status", timeout=0.05))
        bridge._bridge_hid_orphans[0] -= bridge.BRIDGE_HID_ORPHAN_SECONDS + 1  # long ago
        self.replies.append(self.reply(1))
        self.assertIsNotNone(bridge.bridge_hid_command("status", timeout=1.0))
        self.assertFalse(bridge._bridge_hid_orphans)

    def test_a_very_late_reply_is_not_taken_as_the_answer_to_off(self):
        bridge, _ = self.make()
        self.replies.append(None)
        self.assertIsNone(bridge.bridge_hid_command("status", timeout=0.05))
        # Its orphan record expired before the reply finally came in.
        bridge._bridge_hid_orphans[0] -= bridge.BRIDGE_HID_ORPHAN_SECONDS + 1
        self.replies.append([self.reply(1), self.reply(0)])
        reply = bridge.bridge_hid_command("off", timeout=1.0)
        self.assertIsNotNone(reply)
        self.assertEqual(reply["bridge_hid_enabled"], 0)

    def test_a_stale_reply_with_no_answer_after_it_times_out(self):
        bridge, _ = self.make()
        self.replies.append(self.reply(0))
        self.assertIsNone(bridge.bridge_hid_command("on", timeout=0.2))

    def test_a_refused_change_is_returned_as_is(self):
        bridge, _ = self.make()
        self.replies.append(b'{"cmd":"bridge_hid","ok":0,"error":"nvs_ESP_FAIL"}')
        reply = bridge.bridge_hid_command("on", timeout=1.0)
        self.assertEqual(reply["ok"], 0)


if __name__ == "__main__":
    unittest.main()
