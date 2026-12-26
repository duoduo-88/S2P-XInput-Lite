import configparser
import ctypes
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC_DIR))
_injected_modules = {}

if not hasattr(ctypes, "windll"):
    class _DummyUser32:
        def __getattr__(self, _name):
            return lambda *args, **kwargs: 0
    ctypes.windll = types.SimpleNamespace(user32=_DummyUser32())

try:
    import vgamepad  # noqa: F401
except ImportError:
    class _Buttons:
        pass
    for index, name in enumerate((
        "XUSB_GAMEPAD_DPAD_UP", "XUSB_GAMEPAD_DPAD_DOWN",
        "XUSB_GAMEPAD_DPAD_LEFT", "XUSB_GAMEPAD_DPAD_RIGHT",
        "XUSB_GAMEPAD_START", "XUSB_GAMEPAD_BACK",
        "XUSB_GAMEPAD_LEFT_THUMB", "XUSB_GAMEPAD_RIGHT_THUMB",
        "XUSB_GAMEPAD_LEFT_SHOULDER", "XUSB_GAMEPAD_RIGHT_SHOULDER",
        "XUSB_GAMEPAD_GUIDE", "XUSB_GAMEPAD_A", "XUSB_GAMEPAD_B",
        "XUSB_GAMEPAD_X", "XUSB_GAMEPAD_Y",
    ), start=1):
        setattr(_Buttons, name, index)
    module = types.ModuleType("vgamepad")
    module.XUSB_BUTTON = _Buttons
    module.VX360Gamepad = lambda: None
    sys.modules["vgamepad"] = module
    _injected_modules["vgamepad"] = module

try:
    import imufusion  # noqa: F401
except ImportError:
    module = types.ModuleType("imufusion")
    class _Ahrs:
        def __init__(self):
            self.settings = None
    module.Ahrs = _Ahrs
    module.Settings = lambda *args: args
    module.CONVENTION_NWU = 0
    sys.modules["imufusion"] = module
    _injected_modules["imufusion"] = module

_modules_before_import = set(sys.modules)

from mapping_layers import normalize_layers
from settings_schema import read_section_settings
from switch2_input import SWITCH_BUTTONS
import xinput_controller as _xinput_controller
from xinput_controller import XInputController

for _module_name, _module in _injected_modules.items():
    if sys.modules.get(_module_name) is _module:
        del sys.modules[_module_name]

# Project modules imported above bound the fakes (for example XB_BUTTONS and
# imufusion.Ahrs). Evict them so later test modules import the real code, or
# fail to import clearly, instead of reusing a module built on the fakes. This
# module keeps its own references. Third-party modules such as numpy stay.
if _injected_modules:
    for _module_name in set(sys.modules) - _modules_before_import:
        _file = getattr(sys.modules[_module_name], "__file__", None) or ""
        try:
            _is_project = Path(_file).resolve().is_relative_to(SRC_DIR)
        except (OSError, ValueError):
            _is_project = False
        if _is_project:
            del sys.modules[_module_name]


class ControllerProfileLoadingTests(unittest.TestCase):
    def test_saved_gyro_bias_wins_over_the_measured_one(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "System Default.ini", encoding="utf-8"))
        calibration = dict.fromkeys(
            ("left", "right"), ((2048, 2048), (4095, 4095), (0, 0))
        )
        controller = XInputController(config, calibration, activate_runtime=False, mapping_layers=[])
        self.assertIsNone(controller.get_learned_gyro_bias())
        partial = ((1.0, 2.0, 3.0), 20, None)
        controller.restore_learned_gyro_bias(partial)
        self.assertEqual(controller.get_learned_gyro_bias(), partial)

        controller.set_gyro_bias((9, 9, 9))
        controller.restore_learned_gyro_bias(partial)
        self.assertEqual(controller._gyro_bias, [9.0, 9.0, 9.0])
        self.assertIsNone(controller.get_learned_gyro_bias())

    def test_stick_direction_change_keeps_the_shared_key_down(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "System Default.ini", encoding="utf-8"))
        config["stick_direction_left"].update(
            mode="8WAY", up="KEYBOARD:W", up_right="KEYBOARD:W+D", right="KEYBOARD:D",
        )
        calibration = {
            side: {"center": (2048, 2048), "max": (1500, 1500), "min": (1500, 1500)}
            for side in ("left", "right")
        }
        events = []
        backend = types.SimpleNamespace(
            keybd_event=lambda vk, _scan, flags, _extra: events.append(
                (chr(vk), "up" if flags & 2 else "down")
            ),
            mouse_event=lambda *_args: None,
        )
        controller = XInputController(
            config, calibration, pad=Mock(), activate_runtime=False,
            mapping_layers=[], desktop_output_backend=backend,
        )
        for offset, expected in (
            ((0, 1500), [("W", "down")]),
            ((1100, 1100), [("D", "down")]),
            ((1500, 0), [("W", "up")]),
            ((0, 0), [("D", "up")]),
        ):
            with self.subTest(offset=offset):
                events.clear()
                controller.update(types.SimpleNamespace(
                    buttons=0, left_stick=(2048 + offset[0], 2048 + offset[1]),
                    right_stick=(2048, 2048), gyroscope=(0, 0, 0),
                    accelerometer=(0, 0, 4096), magnetometer=(0, 0, 0), report_time=None,
                ))
                self.assertEqual(events, expected)

    def _layered_controller(self, base, layer, sticks=None, layer_sticks=None):
        """A controller with one HOLD layer on GL, and its desktop event list."""
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "System Default.ini", encoding="utf-8"))
        config["buttons"].update(base)
        config["stick_direction_left"].update(sticks or {})
        buttons = dict(config.items("buttons"))
        stick_sections = {
            side: dict(config.items(f"stick_direction_{side}")) for side in ("left", "right")
        }
        layers = normalize_layers([{
            "id": "one", "name": "One", "activation_buttons": ["GL"], "mode": "HOLD",
            "buttons": {**buttons, **layer},
            "stick_left": {**stick_sections["left"], **(layer_sticks or {})},
            "stick_right": stick_sections["right"],
        }], buttons, stick_sections, SWITCH_BUTTONS)
        calibration = {
            side: {"center": (2048, 2048), "max": (1500, 1500), "min": (1500, 1500)}
            for side in ("left", "right")
        }
        events = []
        mouse_names = {
            2: ("LMB", "down"), 4: ("LMB", "up"), 8: ("RMB", "down"), 16: ("RMB", "up"),
            0x800: ("WHEEL", "step"),
        }
        controller = XInputController(
            config, calibration, pad=Mock(), activate_runtime=False, mapping_layers=layers,
            desktop_output_backend=types.SimpleNamespace(
                keybd_event=lambda vk, _scan, flags, _extra: events.append(
                    ({0x11: "CTRL"}.get(vk, chr(vk)), "up" if flags & 2 else "down")
                ),
                mouse_event=lambda flags, *_args: events.append(mouse_names[flags]),
            ),
        )

        def step(buttons="", left=(0, 0)):
            events.clear()
            controller.update(types.SimpleNamespace(
                buttons=sum(SWITCH_BUTTONS[name] for name in buttons.split()),
                left_stick=(2048 + left[0], 2048 + left[1]),
                right_stick=(2048, 2048), gyroscope=(0, 0, 0),
                accelerometer=(0, 0, 4096), magnetometer=(0, 0, 0), report_time=None,
            ))
            return list(events)
        return controller, step

    def test_layer_switch_keeps_unchanged_outputs_down(self):
        controller, step = self._layered_controller(
            {"zr": "MOUSE:LEFT", "a": "KEYBOARD:Q", "b": "KEYBOARD:E", "x": "KEYBOARD:C",
             "y": "KEYBOARD:F"},
            {"b": "KEYBOARD:R", "x": "KEYBOARD:CTRL+C", "y": "MOUSE:RIGHT"},
            {"mode": "8WAY", "up": "KEYBOARD:W", "trigger_threshold": "0.60",
             "release_threshold": "0.40"},
        )
        full, between = (0, 1500), (0, 750)
        self.assertEqual(
            sorted(step("ZR A", full)), [("LMB", "down"), ("Q", "down"), ("W", "down")]
        )
        # Nothing moves, even with the stick between its two thresholds.
        self.assertEqual(step("ZR A", between), [])
        self.assertEqual(step("ZR A GL", between), [])
        self.assertEqual(step("ZR A", between), [])
        # A key owned by an extension tool is not the layer's to release.
        nothing, tool = (frozenset(), frozenset()), (frozenset({"T"}), frozenset())
        controller.apply_extension_desktop("EXTENSION:t", nothing, tool)
        self.assertEqual(step("ZR A GL", between), [])
        controller.apply_extension_desktop("EXTENSION:t", tool, nothing)
        # The layer key lifts together with what it held.
        self.assertEqual(
            sorted(step()), [("LMB", "up"), ("Q", "up"), ("W", "up")]
        )

        # Only the mappings that differ move, and releases come first.
        step("B")
        self.assertEqual(step("B GL"), [("E", "up"), ("R", "down")])
        self.assertEqual(step("GL"), [("R", "up")])
        step("X")
        self.assertEqual(step("X GL"), [("C", "up"), ("CTRL", "down"), ("C", "down")])
        self.assertEqual(sorted(step("X")), [("C", "down"), ("C", "up"), ("CTRL", "up")])
        step()
        step("Y")
        self.assertEqual(step("Y GL"), [("F", "up"), ("RMB", "down")])
        self.assertEqual(step("Y"), [("RMB", "up"), ("F", "down")])
        # A button released in the same report as the switch.
        self.assertEqual(step("GL"), [("F", "up")])
        step()
        self.assertEqual(controller._desktop_output.keyboard_key_sources, {})
        self.assertEqual(controller._desktop_output.active_keyboard_buttons, set())

    def test_layer_switch_moves_a_held_stick_direction(self):
        up, diagonal, between = (0, 1500), (1100, 1100), (0, 750)
        base = {"mode": "8WAY", "up": "KEYBOARD:W", "up_right": "KEYBOARD:E",
                "trigger_threshold": "0.60", "release_threshold": "0.40"}
        for layer, first, held, expected in (
            ({"up": "KEYBOARD:W+D"}, up, between, [("D", "down")]),
            ({"up": "KEYBOARD:Z"}, up, between, [("W", "up"), ("Z", "down")]),
            ({"up": "NONE"}, up, between, [("W", "up")]),
            # An analog mode has no direction to keep.
            ({"mode": "\u6620\u5c04\u70ba\u53f3\u6416\u687f"}, up, between, [("W", "up")]),
            # 4WAY has no diagonal, so the stale one must not survive.
            ({"mode": "4WAY"}, diagonal, (550, 550), [("E", "up")]),
            # The neighbouring direction uses the same key.
            ({"mode": "4WAY", "up": "KEYBOARD:E", "right": "KEYBOARD:E"},
             diagonal, (1000, 1300), []),
        ):
            with self.subTest(layer=layer):
                controller, step = self._layered_controller({}, {}, base, layer)
                step("", first)
                step("", held)
                self.assertEqual(step("GL", held), expected)
                step()
                self.assertEqual(controller._desktop_output.keyboard_key_sources, {})

    def test_layer_switch_does_not_repeat_a_held_wheel_step(self):
        _controller, step = self._layered_controller(
            {}, {}, {"mode": "4WAY", "up": "MOUSE:WHEEL_UP"},
        )
        self.assertEqual(step("", (0, 1500)), [("WHEEL", "step")])
        self.assertEqual(step("GL", (0, 1500)), [])
        self.assertEqual(step("", (0, 1500)), [])

    def test_button_spike_guard_keeps_tracking_through_zr_edges(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "FPS-COMP.ini", encoding="utf-8"))
        config["gyro_mapping"].update(
            deadzone="0", smoothing_ms="0", player_space="false",
            stick_sensitivity="1", button_freeze_ms="20",
            button_stabilization_mode="SPIKE",
        )
        calibration = dict.fromkeys(
            ("left", "right"), ((2048, 2048), (4095, 4095), (0, 0))
        )
        controller = XInputController(config, calibration, activate_runtime=False)
        controller.set_gyro_bias((0, 0, 0))
        zl, zr = SWITCH_BUTTONS["ZL"], SWITCH_BUTTONS["ZR"]
        state = types.SimpleNamespace(
            buttons=zl, gyroscope=(0, 0, -143),
            accelerometer=(0, 0, 4096), magnetometer=(0, 0, 0),
        )
        with patch.object(_xinput_controller.time, "perf_counter", return_value=100.0):
            tracking = controller._get_gyro_output(state, 0.008)[0]
            for buttons in (zl | zr, zl):
                with self.subTest(buttons=buttons):
                    state.buttons = buttons
                    state.gyroscope = (0, 0, -1000)
                    guarded = controller._get_gyro_output(state, 0.008)[0]
                    self.assertGreater(guarded, tracking)
                    self.assertLess(guarded, tracking + 0.05)
                    state.gyroscope = (0, 0, -143)
                    self.assertAlmostEqual(controller._get_gyro_output(state, 0.008)[0], tracking)
                    controller._get_gyro_output(state, 0.008)
                    controller._get_gyro_output(state, 0.008)
            state.gyroscope = (0, 0, -1000)
            self.assertAlmostEqual(controller._get_gyro_output(state, 0.008)[0], 1.12)

    def test_fps_comp_uses_speed_adaptive_smoothing(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "FPS-COMP.ini", encoding="utf-8"))
        self.assertEqual(read_section_settings(config, "gyro_mapping")["smoothing_ms"], 10)

    def test_center_gyro_deadzone_preserves_diagonal_motion(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(SRC_DIR / "profiles" / "FPS-COMP.ini", encoding="utf-8"))
        config["gyro_mapping"].update(
            deadzone="0.50",
            adaptive_deadzone="0",
            smoothing_ms="0",
            player_space="false",
            stick_sensitivity="1.00",
        )
        calibration = dict.fromkeys(
            ("left", "right"), ((2048.0, 2048.0), (4095.0, 4095.0), (0.0, 0.0))
        )
        controller = XInputController(config, calibration, activate_runtime=False)
        controller.set_gyro_bias((0, 0, 0))
        for rates, expected in (
            ((-4, 0, -3), (0.0, 0.0)),
            ((0, 0, -8), (0.00096, 0.0)),
            ((-6, 0, -8), (0.00256, -0.00192)),
        ):
            with self.subTest(rates=rates):
                state = types.SimpleNamespace(
                    buttons=SWITCH_BUTTONS["ZL"],
                    gyroscope=rates,
                    accelerometer=(0, 0, 4096),
                    magnetometer=(0, 0, 0),
                )
                x, y, _, _ = controller._get_gyro_output(state, 0.008)
                self.assertAlmostEqual(x, expected[0])
                self.assertAlmostEqual(y, expected[1])

    def test_output_compensation_scales_after_smoothing_and_curve(self):
        config = configparser.ConfigParser()
        config.read(SRC_DIR / "profiles" / "FPS-COMP.ini", encoding="utf-8")
        gyro = config["gyro_mapping"]
        gyro.update(deadzone="0", smoothing_ms="15", player_space="false",
                    response_curve="LATE", curve_strength="100")
        calibration = dict.fromkeys(
            ("left", "right"), ((2048.0, 2048.0), (4095.0, 4095.0), (0.0, 0.0))
        )
        baseline = XInputController(config, calibration, activate_runtime=False)
        gyro.update(x_compensation="0.16", y_compensation="0.50")
        compensated = XInputController(config, calibration, activate_runtime=False)
        for controller in (baseline, compensated):
            controller.set_gyro_bias((0, 0, 0))
        for rates in ((-160, 0, -240), (-30, 0, -50), (0, 0, 0)):
            state = types.SimpleNamespace(
                buttons=SWITCH_BUTTONS["ZL"], gyroscope=rates,
                accelerometer=(0, 0, 4096), magnetometer=(0, 0, 0),
            )
            x, y, _, _ = baseline._get_gyro_output(state, 0.008)
            actual_x, actual_y, _, _ = compensated._get_gyro_output(state, 0.008)
            self.assertEqual(baseline._gyro_smoothed, compensated._gyro_smoothed)
            self.assertAlmostEqual(actual_x, x * 0.16)
            self.assertAlmostEqual(actual_y, y * 0.50)

    def test_compensation_keep_limit_caps_before_scaling(self):
        config = configparser.ConfigParser()
        config.read(SRC_DIR / "profiles" / "FPS-COMP.ini", encoding="utf-8")
        gyro = config["gyro_mapping"]
        gyro.update(deadzone="0", adaptive_deadzone="0", smoothing_ms="0",
                    player_space="false", response_curve="LINEAR",
                    stick_sensitivity="1.35",
                    x_compensation="0.19", y_compensation="1.00")
        calibration = dict.fromkeys(
            ("left", "right"), ((2048.0, 2048.0), (4095.0, 4095.0), (0.0, 0.0))
        )
        uncapped = XInputController(config, calibration, activate_runtime=False)
        gyro["compensation_keep_limit"] = "true"
        capped = XInputController(config, calibration, activate_runtime=False)
        self.assertFalse(uncapped.gyro_compensation_keep_limit)
        self.assertTrue(capped.gyro_compensation_keep_limit)
        for controller in (uncapped, capped):
            controller.set_gyro_bias((0, 0, 0))

        def output(controller, rates):
            state = types.SimpleNamespace(
                buttons=SWITCH_BUTTONS["ZL"], gyroscope=rates,
                accelerometer=(0, 0, 4096), magnetometer=(0, 0, 0),
            )
            return controller._get_gyro_output(state, 0.008)[:2]

        # Micro-aim below full stick is identical with the option on or off.
        slow = output(uncapped, (0, 0, -20))
        self.assertGreater(abs(slow[0]), 0.0)
        for actual, expected in zip(output(capped, (0, 0, -20)), slow):
            self.assertAlmostEqual(actual, expected)
        # A fast turn stops at the compensated full stick instead of passing it.
        fast_uncapped = output(uncapped, (0, 0, -2000))
        fast_capped = output(capped, (0, 0, -2000))
        self.assertGreater(abs(fast_uncapped[0]), 0.19)
        self.assertAlmostEqual(abs(fast_capped[0]), 0.19)
        self.assertAlmostEqual(fast_capped[1], 0.0)

    def test_all_profiles_build_runtime_snapshot(self):
        calibration = {
            "left": ((2048.0, 2048.0), (4095.0, 4095.0), (0.0, 0.0)),
            "right": ((2048.0, 2048.0), (4095.0, 4095.0), (0.0, 0.0)),
        }
        for path in sorted((SRC_DIR / "profiles").glob("*.ini")):
            with self.subTest(profile=path.name):
                config = configparser.ConfigParser()
                self.assertTrue(config.read(path, encoding="utf-8"))
                controller = XInputController(
                    config,
                    calibration,
                    activate_runtime=False,
                )
                left = read_section_settings(config, "stick_curve_left")
                gyro = read_section_settings(config, "gyro_mapping")
                rumble = read_section_settings(config, "rumble")
                self.assertEqual(controller.left_deadzone, left["deadzone"])
                self.assertEqual(
                    controller.left_outer_deadzone,
                    left["outer_deadzone"],
                )
                self.assertEqual(
                    controller.gyro_button_freeze_ms,
                    gyro["button_freeze_ms"],
                )
                self.assertEqual(controller.gyro_target, gyro["target"])
                self.assertEqual(
                    controller.max_amplitude,
                    rumble["max_amplitude"],
                )


if __name__ == "__main__":
    unittest.main()
