"""Extension tools pressing keyboard keys and mouse buttons through S2P."""
import configparser
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import extension_bridge as bridge  # noqa: E402
from config_utils import load_stick_calibration  # noqa: E402
from desktop_output import KEYEVENTF_KEYUP, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP  # noqa: E402
from extension_bridge import (  # noqa: E402
    EMPTY_DESKTOP,
    ExtensionInputHub,
    ExtensionManager,
    ExtensionSettings,
    ProtocolError,
    ToolSettings,
    decode_desktop_state,
    load_extension_settings,
    store_extension_settings,
)
from switch2_input import SWITCH_BUTTONS  # noqa: E402
from xinput_controller import XInputController  # noqa: E402

TOOL = r"C:\Tools\KBM.exe"


class Recorder:
    def __init__(self):
        self.events = []

    def keybd_event(self, vk, scan, flags, extra):
        self.events.append(("key", vk, "up" if flags & KEYEVENTF_KEYUP else "down"))

    def mouse_event(self, flags, *args):
        self.events.append(("mouse", {MOUSEEVENTF_LEFTDOWN: "left down",
                                      MOUSEEVENTF_LEFTUP: "left up"}.get(flags, flags)))


def controller():
    config = configparser.ConfigParser()
    config.read(ROOT / "src" / "profiles" / "System Default.ini", encoding="utf-8")
    config.set("buttons", "a", "KEYBOARD:A")
    xinput = XInputController(config, load_stick_calibration(config), activate_runtime=False)
    recorder = Recorder()
    xinput.desktop_output_backend.switch_to(recorder)
    return xinput, recorder


class DecodeTests(unittest.TestCase):
    def test_valid_states_are_normalised(self):
        self.assertEqual(decode_desktop_state({"keys": ["ctrl", " a "], "mouse": ["left"]}),
                         (frozenset({"CTRL", "A"}), frozenset({"LEFT"})))
        self.assertEqual(decode_desktop_state({}), EMPTY_DESKTOP)

    def test_invalid_states_are_refused(self):
        for message in (
            {"keys": "A"}, {"keys": ["NOT_A_KEY"]}, {"keys": [5]},
            {"mouse": ["WHEEL_UP"]}, {"keys": ["A"] * 17},
        ):
            with self.subTest(message=message), self.assertRaises(ProtocolError):
                decode_desktop_state(message)


class ControllerTests(unittest.TestCase):
    def test_modifiers_go_down_first_and_up_last(self):
        xinput, recorder = controller()
        xinput.apply_extension_desktop("t", EMPTY_DESKTOP, (frozenset({"C", "CTRL"}), frozenset()))
        xinput.apply_extension_desktop("t", (frozenset({"C", "CTRL"}), frozenset()), EMPTY_DESKTOP)
        self.assertEqual(recorder.events, [
            ("key", 0x11, "down"), ("key", 0x43, "down"),
            ("key", 0x43, "up"), ("key", 0x11, "up"),
        ])

    def test_tool_keys_share_sources_with_mappings_and_return_after_reload(self):
        xinput, recorder = controller()
        held = (frozenset({"A"}), frozenset({"LEFT"}))
        xinput.pad = SimpleNamespace(
            reset=lambda: None, update=lambda: None,
            report=SimpleNamespace(wButtons=0, bLeftTrigger=0, bRightTrigger=0,
                                   sThumbLX=0, sThumbLY=0, sThumbRX=0, sThumbRY=0),
        )
        xinput.apply_extension_desktop("t", EMPTY_DESKTOP, held)
        # The physical A mapping presses the same key: no second key-down.
        xinput.update(SimpleNamespace(
            buttons=SWITCH_BUTTONS["A"], left_stick=(2048, 2048), right_stick=(2048, 2048),
            gyroscope=(0, 0, 0), accelerometer=(0, 0, 0), magnetometer=(0, 0, 0), report_time=0,
        ))
        self.assertEqual(recorder.events, [("key", 0x41, "down"), ("mouse", "left down")])
        # A live reload releases everything; the tool's next state presses again.
        xinput.reconfigure(xinput.config, xinput.cal)
        recorder.events.clear()
        xinput.apply_extension_desktop("t", held, held)
        self.assertEqual(recorder.events, [("key", 0x41, "down"), ("mouse", "left down")])
        xinput.apply_extension_desktop("t", held, held)  # a keepalive: nothing new
        self.assertEqual(len(recorder.events), 2)

    def test_tool_key_pressed_during_a_reload_can_still_be_released(self):
        xinput, recorder = controller()
        xinput.pad = SimpleNamespace(reset=lambda: None, update=lambda: None)
        held = (frozenset({"W"}), frozenset({"LEFT"}))
        reset = xinput.reset_output_state

        def reset_then_tool_presses():
            reset()
            # The tool's own thread gets in before the new settings are live.
            xinput.apply_extension_desktop("t", EMPTY_DESKTOP, held)

        xinput.reset_output_state = reset_then_tool_presses
        xinput.reconfigure(xinput.config, xinput.cal)
        xinput.apply_extension_desktop("t", held, EMPTY_DESKTOP)
        self.assertEqual(recorder.events, [
            ("key", 0x57, "down"), ("mouse", "left down"),
            ("mouse", "left up"), ("key", 0x57, "up"),
        ])


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.applied = []
        xinput = SimpleNamespace(
            set_extension_input=lambda hub: None,
            apply_extension_desktop=lambda source, old, new: self.applied.append((source, old, new)),
        )
        self.manager = ExtensionManager(xinput)

    def open(self, allow_desktop=True):
        tool = ToolSettings("kbm", TOOL, allow_input=False, allow_read=True, allow_desktop=allow_desktop)
        self.manager._settings = ExtensionSettings((tool,))
        return self.manager.open_session(1, TOOL, {"name": "KBM", "capabilities": ["desktop_input", "read"]})

    def test_permission_is_opt_in_and_persisted(self):
        self.assertEqual(self.open(allow_desktop=False).granted, ("read",))
        self.manager._sessions.clear()
        self.assertEqual(self.open().granted, ("read", "desktop_input"))
        config = configparser.ConfigParser()
        settings = ExtensionSettings((ToolSettings("kbm", TOOL, allow_desktop=True),))
        store_extension_settings(config, settings)
        self.assertEqual(load_extension_settings(config), settings)
        self.assertFalse(ToolSettings("x", "y").allow_desktop)

    def test_state_changes_reach_the_controller_and_closing_releases(self):
        session = self.open()
        held = (frozenset({"A"}), frozenset())
        self.manager.set_desktop_state(session, *held)
        self.assertTrue(session.desktop_holding)
        self.manager.close_session(session, bridge.STATE_DISCONNECTED, "tool_closed")
        self.assertEqual(self.applied, [
            ("extension:kbm", EMPTY_DESKTOP, held),
            ("extension:kbm", held, EMPTY_DESKTOP),
        ])
        self.assertFalse(session.desktop_holding)

    def test_pipe_messages(self):
        instance = object.__new__(bridge._PipeInstance)
        instance.server = SimpleNamespace(owner=self.manager)
        instance.session = self.open()
        instance._handle({"type": "desktop_state", "keys": ["SPACE"]})
        instance._handle({"type": "release_all"})
        self.assertEqual([new for _, _, new in self.applied],
                         [(frozenset({"SPACE"}), frozenset()), EMPTY_DESKTOP])
        with self.assertRaises(ProtocolError):
            instance._handle({"type": "desktop_state", "keys": ["NOPE"]})
        instance.session = SimpleNamespace(granted=("read",), tool_id="kbm")
        with self.assertRaises(ProtocolError):
            instance._handle({"type": "desktop_state", "keys": ["SPACE"]})


class SwitchButtonTests(unittest.TestCase):
    def test_get_input_reports_the_controller_buttons_before_mapping(self):
        hub = ExtensionInputHub()
        hub.add(bridge.ExtensionInputMixer(), reader=True)
        report = SimpleNamespace(wButtons=0, bLeftTrigger=0, bRightTrigger=0,
                                 sThumbLX=0, sThumbLY=0, sThumbRX=0, sThumbRY=0)
        hub.merge_into(report, SWITCH_BUTTONS["ZR"] | SWITCH_BUTTONS["C"])
        instance = object.__new__(bridge._PipeInstance)
        instance.server = SimpleNamespace(hub=hub)
        reply = instance._input_reply()
        self.assertEqual(sorted(reply["switch_buttons"]), ["C", "ZR"])
        self.assertEqual(reply["buttons"], [])  # mapped output: nothing pressed


if __name__ == "__main__":
    unittest.main()
