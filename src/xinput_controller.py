import threading
import time
import math
import ctypes
import os
import imufusion
import numpy as np
import vgamepad as vg
from console_i18n import current_language
from console_i18n import localized_print as print

from imu_calibration import (
    fit_accelerometer_ellipsoid,
    fit_magnetometer_ellipsoid,
    gyro_calibration_quality,
)
from switch2_input import SWITCH_BUTTONS
from config_utils import parse_output_shape_steps as parse_output_shape_steps
from direction_deadzones import pick_direction
from mapping_layers import load_layers
from mapping_targets import (
    validate_button_source,
    validate_button_target,
    validate_direction_target,
    validate_stick_analog_direction as validate_stick_analog_direction,
    validate_stick_setting_key,
)
from stick_curve import apply_stick_curve
from settings_schema import (
    normalize_stick_deadzone_pair,
    read_section_settings,
)
from stick_processing import (
    _compile_direction_zone_edges,
    _apply_compressed_radial_deadzone as _apply_compressed_radial_deadzone,
    _apply_linear_axis_response,
    _calibration_with_center_override,
    _compile_stick_direction_settings,
    _normalize_stick_direction_mode as _normalize_stick_direction_mode,
    _STICK_DIRECTION_NAMES,
    apply_calibration_to_axis,
    apply_output_shape,
    get_stick_curve_slope,
)
from gyro_processing import (
    _adaptive_gyro_deadzone,
    _adaptive_gyro_smoothing_ms,
    _apply_gyro_response_curve,
    _apply_gyro_stick_anti_deadzone,
    _clamp_vector_to_shape,
    _parse_gyro_button_list,
    _soft_deadzone,
)
from runtime_rules import should_freeze_gyro_output
from desktop_output import (
    DesktopOutputManager,
    MOUSE_BUTTON_FLAGS,
    accumulate_wheel_detents,
    parse_keyboard_combo,
    _resolve_user32,
)
from hardware_desktop_output import SwitchableDesktopBackend
from mapping_runtime import (
    MAP_BUTTON,
    MAP_COMBO,
    MAP_KEYBOARD,
    MAP_LT,
    MAP_LX,
    MAP_LY,
    MAP_MOUSE,
    MAP_NONE,
    MAP_RT,
    MAP_RX,
    MAP_RY,
    MappingRuntime,
    MappingRuntimeManager,
    compile_button_mapping,
    compile_combo_output,
)


def _tr(zh, en):
    return en if current_language() == "en" else zh


def _begin_windows_timer_period():
    """Request 1 ms timer resolution and return the acquired WinMM handle."""
    if os.name != "nt":
        return None
    try:
        winmm = ctypes.windll.winmm
        if winmm.timeBeginPeriod(1) == 0:
            return winmm
    except Exception:
        pass
    return None


def _end_windows_timer_period(winmm):
    """Release a successful timer-period request without masking shutdown."""
    if winmm is None:
        return
    try:
        winmm.timeEndPeriod(1)
    except Exception:
        pass


XB_BUTTONS = {
    "UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
    "DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
    "LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
    "RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
    "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
    "L_STK": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
    "R_STK": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
    "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
    "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
    "GUIDE": vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
    "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
    "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
    "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
    "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
}
XB_BUTTON_NAMES = {
    int(mask): name for name, mask in XB_BUTTONS.items()
}
# Stick directions keep their target strings; compile each combo once.
_DIRECTION_COMBO_CACHE = {}
_MISSING = object()

def _soft_mix(first, second, maximum):
    """Combine amplitudes without the harsh clipping of plain addition."""
    if maximum <= 0:
        return 0
    first = max(0.0, min(1.0, first / maximum))
    second = max(0.0, min(1.0, second / maximum))
    return int(maximum * (1.0 - (1.0 - first) * (1.0 - second)))


# Mix ducking: game rumble and the game's own sound usually come from the
# same event, so adding both makes one explosion rumble twice and turns
# strong moments into one undifferentiated block.  While game rumble is
# strong, audio's share is lowered; audio still adds what the game does not
# rumble for.  Game level (strongest channel / max amplitude) where ducking
# starts and where it is full, and how much of audio's share it removes.
MIX_DUCK_GAME_LEVELS = (0.25, 0.75)
MIX_DUCK_DEPTH = 0.5


def _mix_audio_duck(game_level):
    """Return the 0..1 factor for audio's Mix share under game rumble."""
    start, full = MIX_DUCK_GAME_LEVELS
    position = max(0.0, min(1.0, (float(game_level) - start) / (full - start)))
    position = position * position * (3.0 - 2.0 * position)
    return 1.0 - MIX_DUCK_DEPTH * position


# Hard frequency limits, checked on the controller: below 190 Hz rumble
# suddenly weakens and turns grainy, and above 350 Hz it feels odd and
# becomes audible, even for a brief hit.  They are fixed on purpose and
# are not user settings.
FREQUENCY_FLOOR = 190
FREQUENCY_CEILING = 350
# Frequency Range: how many octaves a full tilt may move from the configured
# frequency.  Frequency Follow (audio) or Motor Emulation (game) then scales
# how much of that range is used.
FREQUENCY_RANGE_LIMITS = (0.10, 0.30)
DEFAULT_FREQUENCY_RANGE = 0.20


def _followed_frequency(
    base, tilt, follow, range_octaves=DEFAULT_FREQUENCY_RANGE,
):
    """Shift ``base`` by follow * tilt * range octaves within the hard limits.

    Near a limit the shift slows down instead of stopping dead at it (see
    ``_soft_limit``), so a wide range keeps moving rather than sitting on
    190 or 350 Hz.  A configured base outside the limits is kept, never
    pulled into them.
    """
    base = int(base)
    follow = max(0.0, min(1.0, float(follow)))
    tilt = max(-1.0, min(1.0, float(tilt)))
    range_octaves = max(0.0, float(range_octaves))
    if follow <= 0.0 or tilt == 0.0 or base <= 0 or range_octaves <= 0.0:
        return base
    low = min(FREQUENCY_FLOOR, base)
    high = max(FREQUENCY_CEILING, base)
    shift = follow * range_octaves * tilt
    if shift > 0.0:
        shift = _soft_limit(shift, math.log2(high / base))
    else:
        shift = -_soft_limit(-shift, math.log2(base / low))
    shifted = base * 2.0 ** shift
    return int(round(max(low, min(high, shifted))))


def _soft_limit(shift, headroom):
    """Ease a non-negative octave shift into ``headroom`` octaves.

    Small shifts pass almost unchanged; larger ones approach the headroom
    ever more slowly and never pass it, unlike a hard clamp, which leaves
    everything beyond it flat.
    """
    if headroom <= 0.0:
        return 0.0
    return headroom * math.tanh(shift / headroom)


# LF and HF closer than this beat against each other, which the hand feels
# as a rough, grainy flutter (checked on the controller: 260/280 Hz is very
# grainy and 220/300 Hz still clearly grainy; 215/320 Hz is smooth).
FREQUENCY_MIN_GAP = 100


def _separate_channels(lf, hf, lf_base, hf_base):
    """Keep LF at least FREQUENCY_MIN_GAP below HF.

    The gap is fixed rather than scaled by amplitude: any smaller gap is a
    beat the hand feels once both channels carry some rumble, and a gap that
    grew with the weaker channel passed slowly through exactly those grainy
    gaps.  A pair that drifts closer is pushed apart evenly around its
    midpoint, staying within the limits.  Never wider than the configured
    LF/HF frequencies are apart, and none when they put LF above HF.
    """
    lf, hf = int(lf), int(hf)
    gap = min(FREQUENCY_MIN_GAP, int(hf_base) - int(lf_base))
    if gap <= 0 or hf - lf >= gap:
        return lf, hf
    low = min(FREQUENCY_FLOOR, int(lf_base))
    high = max(FREQUENCY_CEILING, int(hf_base), hf)
    lf = int(math.floor((lf + hf - gap) / 2.0))
    lf = max(low, min(high - gap, lf))
    return lf, lf + gap


# Rumble gets stronger as the frequency rises on this controller, and weaker
# as it falls.  A lowered audio frequency therefore gets a little amplitude
# back, so a faint sound lowered in frequency does not also fade below what
# the hand can feel.  A raised frequency is left alone: the extra force on a
# hit is wanted.  Audio rumble only: Motor Emulation models a real motor,
# whose slow (low) spin is meant to be weaker.  Conservative on purpose:
# dropping LF 215 Hz to the 190 Hz floor adds about 9%.
FREQUENCY_COMPENSATION_PER_OCTAVE = 0.5


def _frequency_compensation(frequency, base):
    """Return an amplitude gain >= 1 for a frequency lowered below base."""
    if frequency <= 0 or base <= 0 or frequency >= base:
        return 1.0
    octaves = math.log2(float(base) / float(frequency))
    return 1.0 + FREQUENCY_COMPENSATION_PER_OCTAVE * octaves


def _motor_frequency(base, intensity, emulation, range_octaves):
    """Emulate an ERM motor: a harder drive spins faster and buzzes higher.

    ``intensity`` is the raw 0..1 XInput motor value, which stands in for
    motor voltage.  Half drive keeps the configured frequency, so tuned
    medium rumble feels unchanged; weaker drive lowers it and stronger
    drive raises it by up to Frequency Range at Motor Emulation 1.00.
    """
    intensity = max(0.0, min(1.0, float(intensity)))
    if intensity <= 0.0:
        return int(base)
    return _followed_frequency(
        base, 2.0 * intensity - 1.0, emulation, range_octaves
    )


# Rotor inertia for Motor Emulation, as (LF, HF) seconds.  An ERM's buzz
# pitch follows how fast its weight is really spinning, not the drive it was
# just given: a short full-drive pulse never reaches full speed, and a
# released motor coasts down with a falling pitch.  The large (LF) weight is
# heavier than the small (HF) one.  Only the frequency carries this inertia;
# amplitude still responds at once, so game rumble gains no latency.
ROTOR_SPIN_UP_SECONDS = (0.050, 0.025)
ROTOR_SPIN_DOWN_SECONDS = (0.160, 0.080)
# Longer gaps than this are treated as a rotor that has fully settled.
ROTOR_MAX_STEP_SECONDS = 1.0


def _advance_rotor(speed, drive, delta_time, spin_up, spin_down):
    """Move a 0..1 rotor speed toward ``drive`` with first-order inertia."""
    drive = max(0.0, min(1.0, float(drive)))
    speed = max(0.0, min(1.0, float(speed)))
    delta_time = max(0.0, min(ROTOR_MAX_STEP_SECONDS, float(delta_time)))
    seconds = spin_up if drive > speed else spin_down
    return drive + (speed - drive) * math.exp(-delta_time / max(1e-6, seconds))


def _blend_frequency(game_frequency, audio_frequency, game_amp, audio_amp):
    """Pick a Mix frequency led by whichever source rumbles harder."""
    game_amp = max(0.0, float(game_amp))
    audio_amp = max(0.0, float(audio_amp))
    total = game_amp + audio_amp
    if total <= 0.0 or audio_frequency == game_frequency or game_frequency <= 0:
        return int(game_frequency)
    weight = audio_amp / total
    ratio = float(audio_frequency) / float(game_frequency)
    return int(round(game_frequency * ratio ** weight))


def _update_rumble_tail(
    current, target, strength, decay_factor, target_changed=False,
):
    """Apply an immediate rise and a configurable decaying fall."""
    target = max(0.0, float(target))
    strength = max(0.0, min(1.0, float(strength)))
    if strength <= 0.0:
        return target
    current = max(0.0, float(current))
    if target >= current:
        return target
    if target_changed:
        current = target + (current - target) * strength
    return max(target, current * max(0.0, min(1.0, decay_factor)))


class CalibrationInProgressError(ValueError):
    """A settings reload would replace a live or unsaved calibration."""


class CalibrationResultPendingError(CalibrationInProgressError):
    """A finished calibration result has not been saved by the connector yet."""


class XInputController:
    GYRO_STATIONARY_SETTLE_SECONDS = 0.50
    GYRO_USABLE_SAMPLES = 16
    GYRO_FINAL_SAMPLES = 64
    GYRO_INITIAL_ABS_LIMIT = 80.0
    GYRO_TRACK_RESIDUAL_LIMIT = 12.0
    GYRO_TRACK_MAX_DRIFT = 18.0
    IMPACT_BIAS_HOLD_SECONDS = 0.30
    IMPACT_ACCEL_REJECT_SECONDS = 0.06
    IMPACT_ACCEL_RECOVERY_SECONDS = 0.20
    MAGNETOMETER_TIMEOUT_SECONDS = 0.50
    MAGNETOMETER_RECOVERY_SECONDS = 0.75
    # A reference is only replaced after the old field has timed out and a
    # different field stays coherent for a complete recovery-sized window.
    # 0.75 s is long enough to reject brief nearby magnets at the controller's
    # nominal 125 Hz report rate without requiring the player to hold still.
    MAG_REFERENCE_CANDIDATE_SECONDS = 0.75
    MAG_REFERENCE_CANDIDATE_MIN_SAMPLES = 24
    MAG_REFERENCE_CANDIDATE_MAGNITUDE_RATIO = 0.08
    MAG_REFERENCE_CANDIDATE_DIRECTION_DEGREES = 8.0
    MAG_REFERENCE_MAX_ANGULAR_SPEED_DPS = 180.0
    AIM_POSE_SETTLE_SECONDS = 0.08
    AIM_BLEND_SECONDS = 0.25
    ACCEL_MIN_ORIENTATION_BINS = 14
    MAG_MIN_ORIENTATION_BINS = 18
    RUNTIME_NEUTRAL_SAMPLE_COUNT = 8
    RUNTIME_NEUTRAL_MAX_OFFSET = 0.04
    RUNTIME_NEUTRAL_STABILITY_RADIUS = 0.02
    RUMBLE_ACTIVE_REFRESH_SECONDS = 0.015
    RUMBLE_WAIT_SLICE_SECONDS = 0.001

    def __init__(
        self, config, calibration, pad=None, activate_runtime=True,
        layer_state_config_path=None, *, mapping_layers=None,
        desktop_output_backend=None,
    ):
        # Parsing a profile/snapshot is read-only unless the real connector
        # explicitly grants the path used to reconcile missing layer IDs.
        self._layer_state_config_path = layer_state_config_path
        # ``activate_runtime=False`` builds a pure-Python settings/state
        # snapshot for reconfigure().  It must never create a ViGEm target,
        # register a native callback, or start another rumble thread.
        self.pad = (
            pad
            if pad is not None
            else (vg.VX360Gamepad() if activate_runtime else None)
        )
        self._test_telemetry = None
        self._extension_input = None
        self._test_xinput_slot = None
        self._test_gyro_active = False
        self._test_input_rate_hz = None
        self.config = config
        self.cal = calibration
        # GUI、方案與執行端共用同一份設定型別與範圍規則。
        # read_section_settings() 對手動修改的異常 INI 採安全正規化，
        # 預設值則一律來自 System Default.ini。
        stick_curve_settings = {
            side: read_section_settings(config, f"stick_curve_{side}")
            for side in ("left", "right")
        }
        self.left_deadzone = stick_curve_settings["left"]["deadzone"]
        self.left_outer_deadzone = (
            stick_curve_settings["left"]["outer_deadzone"]
        )
        self.left_deadzone_compress = (
            stick_curve_settings["left"]["deadzone_compress"]
        )
        self.left_outer_deadzone_compress = (
            stick_curve_settings["left"]["outer_deadzone_compress"]
        )
        self.right_deadzone = stick_curve_settings["right"]["deadzone"]
        self.right_outer_deadzone = (
            stick_curve_settings["right"]["outer_deadzone"]
        )
        self.right_deadzone_compress = (
            stick_curve_settings["right"]["deadzone_compress"]
        )
        self.right_outer_deadzone_compress = (
            stick_curve_settings["right"]["outer_deadzone_compress"]
        )

        # Normalize the static mapping once.  update() runs at 125+ Hz and must
        # not repeat string cleanup and SWITCH_BUTTONS dictionary lookups for
        # every report.
        self.mapping = {
            str(name).strip().upper(): str(target).strip().upper()
            for name, target in config.items("buttons")
        }
        for source_name, target in self.mapping.items():
            try:
                validate_button_source(source_name, SWITCH_BUTTONS)
                validate_button_target(target)
            except ValueError as exc:
                raise ValueError(
                    _tr(
                        f"按鍵映射 {source_name} 無效：{exc}",
                        f"Invalid button mapping for {source_name}: {exc}",
                    )
                ) from exc
        self._compiled_mapping = compile_button_mapping(
            self.mapping, SWITCH_BUTTONS, XB_BUTTONS, MOUSE_BUTTON_FLAGS
        )

        # 左右搖桿的 5 點 XY 反應曲線
        self.stick_curves = {
            side: [
                (
                    stick_curve_settings[side][f"point_{index}_x"],
                    stick_curve_settings[side][f"point_{index}_y"],
                )
                for index in range(5)
            ]
            for side in ("left", "right")
        }
        default_curve = (
            (0.00, 0.00),
            (0.25, 0.25),
            (0.50, 0.50),
            (0.75, 0.75),
            (1.00, 1.00),
        )
        self._stick_curve_is_default = {
            side: all(
                abs(point_x - default_x) < 1e-6
                and abs(point_y - default_y) < 1e-6
                for (point_x, point_y), (default_x, default_y) in zip(
                    self.stick_curves[side], default_curve
                )
            )
            for side in ("left", "right")
        }
        self.stick_curve_interpolation = {
            side: stick_curve_settings[side]["interpolation"]
            for side in ("left", "right")
        }

        # =========================
        # 左右搖桿防抖設定
        # =========================
        #
        # GUI 儲存範圍：0.0 ～ 3.0
        #
        # 0.0：
        # 完全關閉防抖，嚴格旁路濾波。
        #
        # 1.0：
        # 標準補償。
        # 曲線放大幾倍，
        # 就按相同倍率增加防抖。
        #
        # 2.0 ～ 3.0：
        # 進一步加強曲線放大區域的防抖。

        self.stick_smoothing = {
            side: stick_curve_settings[side]["smoothing"]
            for side in ("left", "right")
        }
        # =========================
        # 防抖上一幀輸出狀態
        # =========================
        #
        # None 表示尚未建立歷史值。
        # 左右搖桿完全獨立。

        self._stick_smoothed_magnitude = {
            "left": None,
            "right": None,
        }
        self._stick_smoothing_time = {
            "left": None,
            "right": None,
        }

        self.stick_output_shape = {
            side: stick_curve_settings[side]["output_shape"] / 10.0
            for side in ("left", "right")
        }

        # All Windows keyboard/mouse source tracking is owned by one manager.
        # It emits only the first KeyDown/MouseDown and the final KeyUp/MouseUp
        # when multiple mappings share the same physical output.
        # The backend starts as injected user32 output; the optional ESP32
        # hardware keyboard/mouse can take its place while S2P runs.  A live
        # settings reload passes the running backend in, so a switch to the
        # ESP32 survives it.
        self.desktop_output_backend = (
            desktop_output_backend
            if desktop_output_backend is not None
            else SwitchableDesktopBackend(_resolve_user32())
        )
        self._desktop_output = DesktopOutputManager(
            backend=self.desktop_output_backend
        )

        # =========================
        # 搖桿方向映射設定
        # =========================

        direction_names = _STICK_DIRECTION_NAMES
        self.stick_direction_config = {}
        for side in ("LEFT", "RIGHT"):
            section_name = f"stick_direction_{side.lower()}"
            raw_settings = dict(config.items(section_name))
            for setting_name in raw_settings:
                try:
                    validate_stick_setting_key(setting_name)
                except ValueError as exc:
                    raise ValueError(
                        _tr(
                            f"{side} 搖桿設定欄位無效：{exc}",
                            f"Invalid {side} stick setting field: {exc}",
                        )
                    ) from exc
            settings = read_section_settings(config, section_name)
            mappings = {}
            for direction in direction_names:
                target = str(
                    raw_settings.get(direction.lower(), "NONE")
                ).strip().upper()
                try:
                    validate_direction_target(target)
                except ValueError as exc:
                    raise ValueError(
                        _tr(
                            f"{side} 搖桿方向映射 {direction} 無效：{exc}",
                            f"Invalid {side} stick mapping for {direction}: {exc}",
                        )
                    ) from exc
                mappings[direction] = target
            self.stick_direction_config[side] = {
                "mode": settings["mode"],
                "mappings": mappings,
                "trigger_threshold": settings["trigger_threshold"],
                "release_threshold": settings["release_threshold"],
                "direction_deadzone": settings["direction_deadzone"],
                "direction_zone_edges": _compile_direction_zone_edges(settings),
                "mouse_speed": settings["mouse_speed"],
                "mouse_deadzone": settings["mouse_deadzone"],
                "analog_direction": settings["analog_direction"],
            }

        self._stick_direction_mapping_enabled = {
            side: self._is_stick_direction_mapping_enabled(side)
            for side in ("LEFT", "RIGHT")
        }

        # Secondary layers are complete snapshots of button and stick-direction
        # mappings. Curves, gyro, rumble, and calibration intentionally remain
        # global. Switching only replaces these precompiled hot-path pointers.
        if mapping_layers is None:
            base_buttons = {
                name.lower(): target for name, target in self.mapping.items()
            }
            base_sticks = {
                side: dict(config.items(f"stick_direction_{side}"))
                for side in ("left", "right")
            }
            mapping_layers = load_layers(
                config,
                base_buttons,
                base_sticks,
                SWITCH_BUTTONS,
                config_path=self._layer_state_config_path,
            )
        self.mapping_layers = mapping_layers
        base_runtime = MappingRuntime(
            self._compiled_mapping,
            self.stick_direction_config,
            self._stick_direction_mapping_enabled,
        )
        layer_runtimes = {}
        for layer in self.mapping_layers:
            stick_config = _compile_stick_direction_settings({
                "left": layer["stick_left"],
                "right": layer["stick_right"],
            })
            enabled = {
                side: self._is_stick_direction_config_enabled(
                    stick_config[side]
                )
                for side in ("LEFT", "RIGHT")
            }
            layer_runtimes[layer["id"]] = MappingRuntime(
                compile_button_mapping(
                    {
                        name.upper(): target
                        for name, target in layer["buttons"].items()
                    },
                    SWITCH_BUTTONS,
                    XB_BUTTONS,
                    MOUSE_BUTTON_FLAGS,
                ),
                stick_config,
                enabled,
            )
        self._mapping_runtime = MappingRuntimeManager(
            base_runtime, layer_runtimes, self.mapping_layers, SWITCH_BUTTONS
        )
        self._main_mapping_neutral_raw = {"LEFT": None, "RIGHT": None}
        self._mapping_layer_neutral_raw = {"LEFT": None, "RIGHT": None}
        self._main_mapping_neutral_samples = {"LEFT": None, "RIGHT": None}
        self._mapping_layer_neutral_samples = {"LEFT": None, "RIGHT": None}

        # =========================
        # 搖桿方向目前狀態
        # =========================
        #
        # None：
        # 目前沒有任何方向被觸發。
        #
        # 之後只有方向真正改變時，
        # 才執行按下 / 放開。

        self._active_stick_directions = {
            "LEFT": None,
            "RIGHT": None,
        }

        # =========================
        # 陀螺儀映射
        # =========================
        gyro_settings = read_section_settings(config, "gyro_mapping")
        self.gyro_activation_mode = gyro_settings["activation_mode"]
        legacy_activation_button = config.get(
            "gyro_mapping", "activation_button", fallback="ZL"
        )
        raw_activation_buttons = config.get(
            "gyro_mapping",
            "activation_buttons",
            fallback=legacy_activation_button,
        )
        self.gyro_activation_buttons = _parse_gyro_button_list(
            raw_activation_buttons, SWITCH_BUTTONS, fallback=("ZL",)
        )
        self.gyro_activation_button = self.gyro_activation_buttons[0]
        self.gyro_activation_match = gyro_settings["activation_match"]
        self.gyro_target = gyro_settings["target"]
        self.gyro_motion_mode = gyro_settings["motion_mode"]
        self.gyro_tilt_axis = gyro_settings["tilt_axis"]
        self.gyro_tilt_recenter_button = config.get(
            "gyro_mapping", "tilt_recenter_button", fallback="NONE"
        ).strip().upper()
        if (
            self.gyro_tilt_recenter_button != "NONE"
            and self.gyro_tilt_recenter_button not in SWITCH_BUTTONS
        ):
            self.gyro_tilt_recenter_button = "NONE"
        self.gyro_tilt_max_angle = gyro_settings["tilt_max_angle"]
        self.gyro_tilt_deadzone = gyro_settings["tilt_deadzone"]
        self.gyro_tilt_smoothing_ms = gyro_settings["tilt_smoothing_ms"]
        self.gyro_stick_sensitivity = gyro_settings["stick_sensitivity"]
        self.gyro_response_curve = gyro_settings["response_curve"]
        self.gyro_curve_strength = gyro_settings["curve_strength"] / 10.0
        self.gyro_mouse_sensitivity = gyro_settings["mouse_sensitivity"]
        self.gyro_deadzone = gyro_settings["deadzone"]
        self.gyro_stick_anti_deadzone = (
            gyro_settings["stick_anti_deadzone"] / 100.0
        )
        self.gyro_smoothing_ms = gyro_settings["smoothing_ms"]
        self.gyro_player_space = gyro_settings["player_space"]
        self.gyro_accel_suppression = gyro_settings["accel_suppression"] / 100.0
        self.gyro_adaptive_deadzone = gyro_settings["adaptive_deadzone"] / 100.0
        self.gyro_button_stabilization_mode = gyro_settings["button_stabilization_mode"]
        self.gyro_button_freeze_ms = gyro_settings["button_freeze_ms"]
        legacy_stabilization_button = config.get(
            "gyro_mapping", "stabilization_button", fallback="NONE"
        )
        raw_stabilization_buttons = config.get(
            "gyro_mapping",
            "stabilization_buttons",
            fallback=legacy_stabilization_button,
        )
        self.gyro_stabilization_buttons = _parse_gyro_button_list(
            raw_stabilization_buttons, SWITCH_BUTTONS
        )
        self.gyro_stabilization_button = (
            self.gyro_stabilization_buttons[0]
            if self.gyro_stabilization_buttons else "NONE"
        )
        self.gyro_x_ratio = gyro_settings["x_ratio"]
        self.gyro_y_ratio = gyro_settings["y_ratio"]
        self.gyro_x_compensation = gyro_settings["x_compensation"]
        self.gyro_y_compensation = gyro_settings["y_compensation"]
        self.gyro_compensation_keep_limit = gyro_settings["compensation_keep_limit"]
        self.gyro_invert_x = gyro_settings["invert_x"]
        self.gyro_invert_y = gyro_settings["invert_y"]
        self._gyro_toggle_enabled = False
        self._gyro_trigger_was_pressed = False
        self._gyro_trigger_button_state = 0
        self._gyro_bias = [0.0, 0.0, 0.0]
        self._gyro_bias_samples = 0
        self._gyro_bias_source = "automatic"
        self._gyro_stationary_samples = 0
        self._gyro_stationary_started = None
        self._gyro_stationary_accel_reference = None
        self._gyro_stationary_mag_reference = None
        self._gyro_bias_anchor = None
        self._gyro_bias_block_until = 0.0
        self._gyro_last_raw = None
        self._impact_accel_lp = None
        self._impact_gravity_scale = None
        self._impact_last_gyro_raw = None
        self._impact_accel_reject_until = 0.0
        self._impact_accel_recover_until = 0.0
        self._gyro_smoothed = (0.0, 0.0)
        self._gyro_was_active = False
        self._test_gyro_active = False
        self._gyro_motion_envelope = 0.0
        self._aim_gravity_sign = None
        self._aim_pose_ready_since = None
        self._aim_player_space_blend = 0.0
        self._gyro_freeze_until = 0.0
        self._gyro_button_guard_remaining = 0.0
        self._gyro_button_reference = (0.0, 0.0)
        self._gyro_stabilization_button_state = 0
        self._tilt_recenter_was_pressed = False
        self._tilt_orientation = None
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        self._ahrs = imufusion.Ahrs()
        self._ahrs.settings = imufusion.Settings(
            imufusion.CONVENTION_NWU,
            0.1,
            2000.0,
            10.0,
            20.0,
            625,  # 約 5 秒，125 Hz × 5
        )
        # Reuse the exact float64 arrays consumed by imufusion.  At 250 Hz,
        # constructing Gyro/Accel/Mag arrays for every report added avoidable
        # allocator and NumPy dispatch jitter to the motion hot path.
        self._fusion_gyro = np.empty(3, dtype=np.float64)
        self._fusion_accel = np.empty(3, dtype=np.float64)
        self._fusion_mag = np.empty(3, dtype=np.float64)
        self._mag_bias = [0.0, 0.0, 0.0]
        self._mag_scale = [1.0, 1.0, 1.0]
        self._mag_matrix = None
        self._mag_field_reference = None
        self._mag_field_valid = False
        self._accel_bias = None
        self._accel_matrix = None
        self._nine_axis_orientation = None
        self._nine_axis_quaternion = None
        self._nine_axis_has_magnetometer = False
        self._mag_last_valid_time = None
        self._mag_recovery_started = None
        self._mag_recovery_accumulator = 0.0
        self._reset_adaptive_magnetic_reference()
        self._gyro_calibration_lock = threading.Lock()
        self._gyro_calibration_state = "idle"
        self._gyro_calibration_message = ""
        self._gyro_calibration_started = 0.0
        self._gyro_calibration_stable_started = None
        self._gyro_calibration_last_sample_time = None
        self._gyro_calibration_valid_time = 0.0
        self._gyro_calibration_last_raw = None
        self._gyro_calibration_samples = []
        self._gyro_calibration_result = None
        self._gyro_calibration_quality = None
        self._mag_calibration_state = "idle"
        self._mag_calibration_message = ""
        self._mag_calibration_started = 0.0
        self._mag_calibration_samples = []
        self._mag_orientation_bins = set()
        self._mag_calibration_min = [math.inf, math.inf, math.inf]
        self._mag_calibration_max = [-math.inf, -math.inf, -math.inf]
        self._mag_calibration_result = None
        self._mag_calibration_last_fit = 0.0
        self._mag_calibration_last_error = ""
        self._accel_calibration_state = "idle"
        self._accel_calibration_message = ""
        self._accel_calibration_started = 0.0
        self._accel_calibration_samples = []
        self._accel_calibration_bins = set()
        self._accel_orientation_bins = set()
        self._accel_calibration_last_fit = 0.0
        self._accel_calibration_last_error = ""
        self._accel_calibration_result = None
        self._accel_calibration_quality = None
        self._last_update_time = None
        self._last_report_time = None
        self._last_report_delta = None


        # Rumble and audio-haptics settings share the same normalization rules
        # used by the GUI.  Malformed hand-edited values are clamped or restored
        # from System Default.ini instead of taking a separate runtime path.
        rumble_settings = read_section_settings(config, "rumble")
        audio_settings = read_section_settings(config, "audio_haptics")
        self.lf_strength = rumble_settings["lf_strength"]
        self.hf_strength = rumble_settings["hf_strength"]
        self.lf_curve = rumble_settings["lf_curve"]
        self.hf_curve = rumble_settings["hf_curve"]
        self.lf_to_hf_compensation = rumble_settings["lf_to_hf_compensation"]
        self.hf_to_lf_compensation = rumble_settings["hf_to_lf_compensation"]
        self.lf_frequency = rumble_settings["lf_frequency"]
        self.hf_frequency = rumble_settings["hf_frequency"]
        self.max_amplitude = rumble_settings["max_amplitude"]
        self.audio_haptics_mode = audio_settings["mode"]
        self.audio_haptics_mix_ratio = audio_settings["mix_ratio"]
        self.audio_freq_follow = audio_settings["freq_follow"]
        self.final_tail_strength = audio_settings["final_tail_strength"]
        self.final_tail_decay_ms = audio_settings["final_tail_decay_ms"]
        self.motor_emulation = audio_settings["motor_emulation"]
        self.frequency_range = audio_settings["freq_range"]
        self._game_rumble = (0, 0)
        self._audio_rumble = (0, 0)
        self._audio_frequency = (self.lf_frequency, self.hf_frequency)
        self._game_frequency = (self.lf_frequency, self.hf_frequency)
        # Raw 0..1 XInput motor drive; the dispatcher spins virtual rotors
        # toward it for Motor Emulation (see ROTOR_SPIN_UP_SECONDS).
        self._game_drive = (0.0, 0.0)
        self._rumble_motor_plan = None
        self._rotor_speed = (0.0, 0.0)
        self._rotor_drive = (0.0, 0.0)
        self._rotor_time = None
        self._rumble_output_state = None
        self._rumble_input = (0, 0)
        self._rumble_input_count = 0
        self._rumble_peak_input = (0, 0)
        self._rumble_peak_output = (0, 0)

        self._rumble_sender = None
        self._rumble_sender_supports_priority = False
        self._rumble_condition = threading.Condition()
        self._rumble_state = None
        self._rumble_force_zero = False
        self._rumble_priority = False
        self._rumble_sequence = 0
        self._rumble_running = True
        # False means no active window. None means an active window whose
        # WinMM request was unnecessary or unavailable on this platform.
        self._rumble_timer_period = False
        self._rumble_thread = None
        if activate_runtime:
            self._rumble_thread = threading.Thread(
                target=self._rumble_dispatch_loop,
                daemon=True,
                name="XInputRumbleDispatcher",
            )
            self.pad.register_notification(
                callback_function=self._vibration_callback
            )
            self._rumble_thread.start()

    def reconfigure(self, config, calibration, *, mapping_layers=None):
        """Apply a complete profile without replacing native resources.

        The ViGEm pad owns a native vibration callback whose lifetime must
        match this Python object.  Rebuilding controllers around the same pad
        leaves stale callback pointers behind and can terminate the process.
        Build an inactive snapshot instead, then transplant its Python state
        while preserving the one pad, callback, condition and worker thread.
        """
        with self._gyro_calibration_lock:
            if "running" in (self._gyro_calibration_state, self._mag_calibration_state, self._accel_calibration_state):
                raise CalibrationInProgressError("calibration is running; finish it before applying settings")
            if any(result is not None for result in (
                self._gyro_calibration_result, self._mag_calibration_result, self._accel_calibration_result,
            )):
                raise CalibrationResultPendingError("calibration result is waiting to be saved; apply settings again shortly")

        snapshot = type(self)(
            config,
            calibration,
            pad=None,
            activate_runtime=False,
            layer_state_config_path=self._layer_state_config_path,
            mapping_layers=mapping_layers,
            # The hardware output controller holds this backend: keep it.
            desktop_output_backend=self.desktop_output_backend,
        )

        # Release outputs under the old mapping before its transient tracking
        # dictionaries are replaced.  This prevents stuck keys/mouse buttons.
        self.reset_output_state()

        condition = self._rumble_condition
        with condition:
            preserved = {
                "pad": self.pad,
                "_test_telemetry": self._test_telemetry,
                "_extension_input": self._extension_input,
                "_test_xinput_slot": self._test_xinput_slot,
                "_test_input_rate_hz": self._test_input_rate_hz,
                "_rumble_sender": self._rumble_sender,
                "_rumble_sender_supports_priority": (
                    self._rumble_sender_supports_priority
                ),
                "_rumble_condition": condition,
                "_rumble_state": self._rumble_state,
                "_rumble_force_zero": self._rumble_force_zero,
                "_rumble_priority": self._rumble_priority,
                "_rumble_sequence": self._rumble_sequence,
                "_rumble_running": self._rumble_running,
                "_rumble_timer_period": self._rumble_timer_period,
                "_rumble_thread": self._rumble_thread,
                "_rumble_input": self._rumble_input,
                "_rumble_input_count": self._rumble_input_count,
                "_rumble_peak_input": self._rumble_peak_input,
                "_rumble_peak_output": self._rumble_peak_output,
                "_rumble_output_state": self._rumble_output_state,
                # The dispatcher owns the virtual rotors across a settings
                # change: a reset here would make the pitch jump mid-rumble.
                "_rotor_speed": self._rotor_speed,
                "_rotor_drive": self._rotor_drive,
                "_rotor_time": self._rotor_time,
                "desktop_output_backend": self.desktop_output_backend,
                # An extension tool may press a key on its own thread after
                # the release above.  Only the manager that pressed it can
                # release it again, so the same one stays in charge.
                "_desktop_output": self._desktop_output,
            }
            replacement_state = dict(snapshot.__dict__)
            replacement_state.update(preserved)
            if any(self._game_rumble):
                # The release above cleared this, so the game has started a
                # newer rumble that must keep playing.
                for name in ("_game_rumble", "_game_frequency", "_game_drive"):
                    replacement_state[name] = getattr(self, name)
            # One dict update keeps native vibration callbacks from observing
            # the inactive snapshot's pad/condition between two assignments.
            self.__dict__.update(replacement_state)
            # The audio thread may have queued another level since the release
            # above.  GAME mode ignores its later silence, so rebuild the
            # output from the new settings instead of refreshing that level.
            self._publish_rumble_mix_locked(priority=False, force_zero=True)

    def set_extension_input(self, source):
        """Attach or detach the optional Extensions input mixer.

        One attribute assignment is atomic for the input thread, which reads
        it once per report.  ``None`` restores the plain physical path.
        """
        self._extension_input = source

    def set_test_telemetry(self, telemetry):
        """Attach the optional shared-memory diagnostics publisher."""
        self._test_telemetry = telemetry

    def set_test_input_rate(self, rate_hz):
        """Update the transport's measured report rate for diagnostics."""
        try:
            rate = float(rate_hz)
        except (TypeError, ValueError):
            rate = 0.0
        self._test_input_rate_hz = rate if rate > 0.0 else None

    def get_xinput_user_index(self):
        """Return the real zero-based XInput slot assigned by ViGEm."""
        try:
            from vgamepad.win import vigem_client as vcli
            from vgamepad.win import vigem_commons as vcom

            user_index = ctypes.c_ulong()
            result = vcli.vigem_target_x360_get_user_index(
                self.pad._busp,
                self.pad._devicep,
                ctypes.byref(user_index),
            )
            if result != vcom.VIGEM_ERRORS.VIGEM_ERROR_NONE:
                return None
            value = int(user_index.value)
            return value if 0 <= value <= 3 else None
        except (AttributeError, ImportError, OSError, TypeError, ValueError):
            return None

    def _test_curve_input(self, raw_xy, side):
        """Return the response-curve input magnitude used for diagnostics."""
        cal = self.cal[side]
        (cx, cy), (max_x, max_y), (min_x, min_y) = (
            _calibration_with_center_override(cal, None)
        )
        x = apply_calibration_to_axis(raw_xy[0], cx, max_x, min_x)
        y = apply_calibration_to_axis(raw_xy[1], cy, max_y, min_y)
        magnitude = min(1.0, math.hypot(x, y))
        if side == "left":
            deadzone = self.left_deadzone
            outer_deadzone = self.left_outer_deadzone
            compress_inner = self.left_deadzone_compress
            compress_outer = self.left_outer_deadzone_compress
        else:
            deadzone = self.right_deadzone
            outer_deadzone = self.right_outer_deadzone
            compress_inner = self.right_deadzone_compress
            compress_outer = self.right_outer_deadzone_compress
        start = deadzone if compress_inner else 0.0
        end = 1.0 - outer_deadzone if compress_outer else 1.0
        if end <= start:
            start, end = 0.0, 1.0
        curve_input = max(0.0, min(1.0, (magnitude - start) / (end - start)))
        points = self.stick_curves[side]
        segment = max(0, len(points) - 2)
        for index in range(len(points) - 1):
            if curve_input <= points[index + 1][0]:
                segment = index
                break
        return curve_input, segment

    @staticmethod
    def _test_mapping_target(kind, value):
        if kind == MAP_MOUSE:
            names = {
                "LEFT": "滑鼠左鍵",
                "RIGHT": "滑鼠右鍵",
                "MIDDLE": "滑鼠中鍵",
            }
            return names.get(str(value), f"滑鼠 {value}")
        if kind == MAP_KEYBOARD:
            return f"鍵盤 {value}"
        if kind == MAP_BUTTON:
            return f"XInput {XB_BUTTON_NAMES.get(int(value), value)}"
        if kind == MAP_COMBO:
            return f"XInput {'+'.join(value.members)}"
        if kind == MAP_LT:
            return "XInput LT"
        if kind == MAP_RT:
            return "XInput RT"
        axis_names = {
            MAP_LX: "XInput 左搖桿 X",
            MAP_LY: "XInput 左搖桿 Y",
            MAP_RX: "XInput 右搖桿 X",
            MAP_RY: "XInput 右搖桿 Y",
        }
        return axis_names.get(kind, "無")

    @staticmethod
    def _apply_combo_output(report, combo):
        """Add a combo's buttons and triggers to this report only."""
        if combo is None:
            return
        report.wButtons |= combo.buttons
        if combo.left_trigger:
            report.bLeftTrigger = 255
        if combo.right_trigger:
            report.bRightTrigger = 255

    @staticmethod
    def _direction_combo_output(target):
        combo = _DIRECTION_COMBO_CACHE.get(target, _MISSING)
        if combo is _MISSING:
            combo = compile_combo_output(target, XB_BUTTONS)
            _DIRECTION_COMBO_CACHE[target] = combo
        return combo

    @staticmethod
    def _test_direction_target(target):
        target = str(target or "NONE").strip().upper()
        if target in ("", "NONE"):
            return "無"
        if target.startswith("KEYBOARD:"):
            return f"鍵盤 {target[len('KEYBOARD:'):]}"
        if target.startswith("MOUSE:"):
            mouse_value = target[len("MOUSE:"):]
            names = {
                "LEFT": "滑鼠左鍵",
                "RIGHT": "滑鼠右鍵",
                "MIDDLE": "滑鼠中鍵",
                "WHEEL_UP": "滑鼠滾輪 ↑",
                "WHEEL_DOWN": "滑鼠滾輪 ↓",
            }
            return names.get(mouse_value, f"滑鼠 {mouse_value}")
        if target in ("LT", "RT"):
            return f"XInput {target}"
        if target.startswith("COMBO:"):
            return f"XInput {target[len('COMBO:'):]}"
        if target in XB_BUTTONS:
            return f"XInput {target}"
        return target

    def _publish_test_telemetry(
        self, state, physical_left, physical_right, gyro_xy,
        final_left, final_right, report,
    ):
        channel = self._test_telemetry
        now_ns = time.monotonic_ns()
        if channel is None or not channel.reader_is_active(now_ns):
            return
        channel.write_trail_sample(
            now_ns,
            physical_left,
            physical_right,
            gyro_xy,
            final_left,
            final_right,
        )
        if not channel.publish_due(now_ns):
            return
        if self._test_xinput_slot is None:
            self._test_xinput_slot = self.get_xinput_user_index()

        pressed = []
        for switch_name, mask, kind, value, _source in self._compiled_mapping:
            if mask is None or not (state.buttons & mask):
                continue
            pressed.append({
                "source": switch_name,
                "target": self._test_mapping_target(kind, value),
            })
        direction_labels = {
            "UP": "↑",
            "DOWN": "↓",
            "LEFT": "←",
            "RIGHT": "→",
            "UP_LEFT": "↖",
            "UP_RIGHT": "↗",
            "DOWN_LEFT": "↙",
            "DOWN_RIGHT": "↘",
        }
        for side_name, side_label in (
            ("LEFT", "左搖桿"), ("RIGHT", "右搖桿")
        ):
            direction = self._active_stick_directions.get(side_name)
            if direction is None:
                continue
            target = self.stick_direction_config[side_name]["mappings"].get(
                direction, "NONE"
            )
            pressed.append({
                "source": (
                    f"{side_label} "
                    f"{direction_labels.get(direction, direction)}"
                ),
                "target": self._test_direction_target(target),
            })

        analog_mapping_names = {
            "映射為滑鼠": "滑鼠移動",
            "MOUSE_WHEEL_LINEAR": "滑鼠滾輪（線性）",
            "XINPUT_LT_LINEAR": "XInput LT（線性）",
            "XINPUT_RT_LINEAR": "XInput RT（線性）",
            "映射為左搖桿": "XInput 左搖桿",
            "映射為右搖桿": "XInput 右搖桿",
        }
        for side_name, side_label, values in (
            ("LEFT", "左搖桿", physical_left),
            ("RIGHT", "右搖桿", physical_right),
        ):
            mode = self.stick_direction_config[side_name].get("mode")
            target = analog_mapping_names.get(mode)
            if target and math.hypot(*values) > 0.001:
                pressed.append({"source": side_label, "target": target})
        physical_buttons = [
            name for name, mask in SWITCH_BUTTONS.items()
            if state.buttons & mask
        ]
        layer_id = self._mapping_runtime.active_id
        layer_name = "主方案"
        if layer_id is not None:
            for layer in self.mapping_layers:
                if layer.get("id") == layer_id:
                    layer_name = str(layer.get("name") or "映射層")
                    break

        left_curve_input, left_segment = self._test_curve_input(
            state.left_stick, "left"
        )
        right_curve_input, right_segment = self._test_curve_input(
            state.right_stick, "right"
        )
        if self.gyro_motion_mode == "CENTER":
            active_gyro_deadzone = _adaptive_gyro_deadzone(
                self.gyro_deadzone,
                self._gyro_motion_envelope,
                self.gyro_adaptive_deadzone,
            )
        else:
            active_gyro_deadzone = self.gyro_tilt_deadzone

        target_side = (
            "left" if self.gyro_target == "LEFT_STICK"
            else "right" if self.gyro_target == "RIGHT_STICK"
            else None
        )
        linear_trigger_mappings = []
        for side_name, side_label in (
            ("LEFT", "左搖桿"), ("RIGHT", "右搖桿")
        ):
            settings = self.stick_direction_config[side_name]
            mode = settings.get("mode")
            if mode not in ("XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR"):
                continue
            linear_trigger_mappings.append({
                "trigger": "LT" if mode == "XINPUT_LT_LINEAR" else "RT",
                "source": side_label,
                "direction": str(settings.get("analog_direction") or "UP"),
            })
        payload = {
            "timestamp_ns": now_ns,
            "source_rate_hz": self._test_input_rate_hz,
            "xinput_slot": self._test_xinput_slot,
            "buttons_mask": int(report.wButtons),
            "buttons": physical_buttons,
            "pressed_mappings": pressed,
            "linear_trigger_mappings": linear_trigger_mappings,
            "mapping_layer": layer_name,
            "triggers": [
                int(report.bLeftTrigger) / 255.0,
                int(report.bRightTrigger) / 255.0,
            ],
            "left": {
                "physical": list(physical_left),
                "gyro": list(gyro_xy) if target_side == "left" else [0.0, 0.0],
                "final": list(final_left),
                "curve_input": left_curve_input,
                "curve_segment": left_segment,
                "curve_points": [list(point) for point in self.stick_curves["left"]],
                "deadzone": self.left_deadzone,
                "outer_deadzone": self.left_outer_deadzone,
                "output_shape": self.stick_output_shape["left"],
            },
            "right": {
                "physical": list(physical_right),
                "gyro": list(gyro_xy) if target_side == "right" else [0.0, 0.0],
                "final": list(final_right),
                "curve_input": right_curve_input,
                "curve_segment": right_segment,
                "curve_points": [list(point) for point in self.stick_curves["right"]],
                "deadzone": self.right_deadzone,
                "outer_deadzone": self.right_outer_deadzone,
                "output_shape": self.stick_output_shape["right"],
            },
            "gyro": {
                "available": target_side is not None,
                "target": target_side,
                "active": bool(self._test_gyro_active),
                "activation_mode": self.gyro_activation_mode,
                "activation_buttons": list(self.gyro_activation_buttons),
                "activation_match": self.gyro_activation_match,
                "motion_mode": self.gyro_motion_mode,
                "base_deadzone": self.gyro_deadzone,
                "active_deadzone": active_gyro_deadzone,
                "tilt_deadzone": self.gyro_tilt_deadzone,
                "adaptive_deadzone": self.gyro_adaptive_deadzone,
                "stick_anti_deadzone": self.gyro_stick_anti_deadzone,
                "stick_sensitivity": self.gyro_stick_sensitivity,
                "mouse_sensitivity": self.gyro_mouse_sensitivity,
                "tilt_max_angle": self.gyro_tilt_max_angle,
                "x_ratio": self.gyro_x_ratio,
                "y_ratio": self.gyro_y_ratio,
                "x_compensation": self.gyro_x_compensation,
                "y_compensation": self.gyro_y_compensation,
                "compensation_keep_limit": self.gyro_compensation_keep_limit,
                "response_curve": self.gyro_response_curve,
                "curve_strength": self.gyro_curve_strength,
                "smoothing_ms": self.gyro_smoothing_ms,
                "tilt_smoothing_ms": self.gyro_tilt_smoothing_ms,
                "accel_suppression": self.gyro_accel_suppression,
                "button_freeze_ms": self.gyro_button_freeze_ms,
                "stabilization_buttons": list(
                    self.gyro_stabilization_buttons
                ),
            },
            "gyro_stick_sensitivity": self.gyro_stick_sensitivity,
            "audio_haptics_mode": self.audio_haptics_mode,
        }
        channel.publish_if_requested(payload, now_ns)

    def _acquire_keyboard_combo(self, combo_text, source):
        self._desktop_output.acquire_keyboard_combo(combo_text, source)

    def _release_keyboard_combo_source(self, combo_text, source):
        self._desktop_output.release_keyboard_combo_source(combo_text, source)

    def release_all_keyboard_buttons(self):
        self._desktop_output.release_all_keyboard_buttons()
        for side in self._active_stick_directions:
            self._active_stick_directions[side] = None

    def _acquire_mouse_button(self, button, source):
        self._desktop_output.acquire_mouse_button(button, source)

    def _release_mouse_button(self, button, source):
        self._desktop_output.release_mouse_button(button, source)

    def _emit_mouse_wheel(self, direction):
        self._desktop_output.emit_mouse_wheel(direction)

    def release_all_mouse_buttons(self):
        self._desktop_output.release_all_mouse_buttons()

    _MODIFIER_KEYS = ("CTRL", "SHIFT", "ALT", "WIN")

    def apply_extension_desktop(self, source, previous, current):
        """Move one extension tool's held keys/buttons from ``previous`` to ``current``.

        Called from IPC threads; DesktopOutputManager serialises with the
        input thread.  Modifiers go down first and come up last, so a state
        such as {CTRL, C} reaches applications as Ctrl+C.
        """
        output = self._desktop_output
        (old_keys, old_mouse), (keys, mouse) = previous, current

        def order(names):
            return sorted(names, key=lambda name: (name not in self._MODIFIER_KEYS, name))

        for button in sorted(old_mouse - mouse):
            output.release_mouse_button(button, source)
        for key in reversed(order(old_keys - keys)):
            output.release_keyboard_combo_source(key, source)
        for key in order(keys):
            output.acquire_keyboard_combo(key, source)
        for button in sorted(mouse):
            output.acquire_mouse_button(button, source)

    def desktop_mapping_snapshot(self):
        """Buttons currently mapped to keyboard or mouse output.

        Safe from another thread: the compiled mapping is replaced as a whole
        when a profile or mapping layer changes, never edited in place.
        """
        kinds = {MAP_KEYBOARD: "keyboard", MAP_MOUSE: "mouse"}
        rows = [
            {"button": switch_name, "kind": kinds[kind], "target": value}
            for switch_name, mask, kind, value, _source in self._compiled_mapping
            # A target that compiled to no output (value None) does nothing.
            if mask is not None and kind in kinds and value
        ]
        # Stick directions mapped to the keyboard or mouse. "button" stays a
        # readable name for tools that only show that field.
        stick_config = self.stick_direction_config
        prefixes = (("KEYBOARD:", "keyboard"), ("MOUSE:", "mouse"))
        for side, short in (("LEFT", "LS"), ("RIGHT", "RS")):
            config_data = stick_config.get(side) or {}
            mappings = config_data.get("mappings") or {}
            for direction in self._active_stick_direction_names(
                config_data.get("mode")
            ):
                target = str(mappings.get(direction) or "").strip().upper()
                for prefix, kind in prefixes:
                    value = target[len(prefix):].strip()
                    if target.startswith(prefix) and value:
                        rows.append({
                            "button": f"{short}_{direction}",
                            "kind": kind,
                            "target": value,
                            "stick": side,
                            "direction": direction,
                        })
        return rows

    def reset_output_state(self):
        """Immediately release every virtual gamepad and keyboard output."""
        self.release_all_keyboard_buttons()
        self.release_all_mouse_buttons()
        self._stick_smoothed_magnitude["left"] = None
        self._stick_smoothed_magnitude["right"] = None
        self._stick_smoothing_time["left"] = None
        self._stick_smoothing_time["right"] = None
        self._gyro_toggle_enabled = False
        self._gyro_trigger_was_pressed = False
        self._gyro_trigger_button_state = 0
        self._gyro_smoothed = (0.0, 0.0)
        self._gyro_was_active = False
        self._test_gyro_active = False
        self._gyro_motion_envelope = 0.0
        self._aim_gravity_sign = None
        self._aim_pose_ready_since = None
        self._aim_player_space_blend = 0.0
        self._gyro_freeze_until = 0.0
        self._gyro_button_guard_remaining = 0.0
        self._gyro_button_reference = (0.0, 0.0)
        self._gyro_stabilization_button_state = 0
        self._tilt_recenter_was_pressed = False
        self._tilt_orientation = None
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        self._ahrs.reset()
        self._reset_magnetic_fusion_state()
        self._nine_axis_orientation = None
        self._nine_axis_quaternion = None
        self._nine_axis_has_magnetometer = False
        with self._gyro_calibration_lock:
            if self._gyro_calibration_state == "running":
                self._gyro_calibration_state = "failed"
                self._gyro_calibration_message = "disconnected"
            if self._mag_calibration_state == "running":
                self._mag_calibration_state = "failed"
                self._mag_calibration_message = "disconnected"
            if self._accel_calibration_state == "running":
                self._accel_calibration_state = "failed"
                self._accel_calibration_message = "disconnected"
        self._last_update_time = None
        self._last_report_time = None
        self._last_report_delta = None
        self._desktop_output.reset_motion_residuals()

        base_runtime = self._mapping_runtime.reset()
        self._main_mapping_neutral_raw = {"LEFT": None, "RIGHT": None}
        self._mapping_layer_neutral_raw = {"LEFT": None, "RIGHT": None}
        self._main_mapping_neutral_samples = {"LEFT": None, "RIGHT": None}
        self._mapping_layer_neutral_samples = {"LEFT": None, "RIGHT": None}
        self._apply_mapping_runtime(base_runtime)

        with self._rumble_condition:
            self._game_rumble = (0, 0)
            self._game_drive = (0.0, 0.0)
            self._audio_rumble = (0, 0)
        self._queue_rumble(0, 0, force_zero=True)

        self.pad.reset()
        self.pad.update()

    def set_rumble_sender(self, sender, supports_priority=False):
        """Register a rumble sender; ESP32 may accept priority metadata."""
        with self._rumble_condition:
            self._rumble_sender = sender
            self._rumble_sender_supports_priority = bool(supports_priority)
            self._rumble_condition.notify_all()

    def get_rumble_diagnostics(self):
        """Return the latest host input and converted HD Rumble parameters."""
        with self._rumble_condition:
            state = self._rumble_state or (
                self.lf_frequency, 0, self.hf_frequency, 0
            )
            # The frequency last sent, once the dispatcher has sent one: the
            # queued state precedes the motor rotor and LF/HF separation.
            sent = getattr(self, "_rumble_output_state", None) or state
            return {
                "received": self._rumble_input_count,
                "input": list(self._rumble_input),
                "peak_input": list(self._rumble_peak_input),
                "frequency": [int(sent[0]), int(sent[2])],
                "output": [int(state[1]), int(state[3])],
                "peak_output": list(self._rumble_peak_output),
                "audio_output": list(self._audio_rumble),
                "mode": self.audio_haptics_mode,
                "max_amplitude": int(self.max_amplitude),
            }

    def set_audio_rumble(
        self, lf_level, hf_level, lf_tilt=0.0, hf_tilt=0.0,
    ):
        """Receive normalized audio levels and publish the selected mix.

        ``lf_tilt``/``hf_tilt`` are -1..1 frequency positions from the audio
        DSP; Frequency Follow and Frequency Range decide how far they move
        each frequency.
        """
        with self._rumble_condition:
            if self.audio_haptics_mode == "GAME":
                self._audio_rumble = (0, 0)
                return
        follow = getattr(self, "audio_freq_follow", 0.0)
        range_octaves = getattr(
            self, "frequency_range", DEFAULT_FREQUENCY_RANGE
        )
        # Separate before compensating: a separation that pushes LF below its
        # configured frequency must earn the same amplitude back as Follow.
        # The dispatcher separates again, which leaves this pair unchanged.
        frequencies = _separate_channels(
            _followed_frequency(
                self.lf_frequency, lf_tilt, follow, range_octaves
            ),
            _followed_frequency(
                self.hf_frequency, hf_tilt, follow, range_octaves
            ),
            self.lf_frequency,
            self.hf_frequency,
        )
        lf_input = max(0.0, min(1.0, lf_level))
        hf_input = max(0.0, min(1.0, hf_level))
        raw_lf_amp = int(self.max_amplitude * (lf_input ** self.lf_curve))
        raw_hf_amp = int(self.max_amplitude * (hf_input ** self.hf_curve))
        # Cross compensation saturates softly, like the game path.
        lf_amp = _soft_mix(
            int(raw_lf_amp * self.lf_strength),
            int(raw_hf_amp * self.hf_to_lf_compensation),
            self.max_amplitude,
        )
        hf_amp = _soft_mix(
            int(raw_hf_amp * self.hf_strength),
            int(raw_lf_amp * self.lf_to_hf_compensation),
            self.max_amplitude,
        )
        lf_amp = int(lf_amp * _frequency_compensation(
            frequencies[0], self.lf_frequency
        ))
        hf_amp = int(hf_amp * _frequency_compensation(
            frequencies[1], self.hf_frequency
        ))
        lf_amp = max(0, min(self.max_amplitude, lf_amp))
        hf_amp = max(0, min(self.max_amplitude, hf_amp))
        with self._rumble_condition:
            if (
                self._audio_rumble == (lf_amp, hf_amp)
                and getattr(self, "_audio_frequency", None) == frequencies
            ):
                return
            self._audio_rumble = (lf_amp, hf_amp)
            self._audio_frequency = frequencies
        self._publish_rumble_mix(priority=False)

    def _publish_rumble_mix(self, priority=False, force_zero=False):
        # The game callback and the audio thread both publish.  Holding the
        # lock from the read to the queue keeps a slower publisher from
        # queuing a mix built from the other side's older value last: a game
        # stop could otherwise leave its old strength playing until the next
        # game or audio change.  The condition's RLock lets _queue_rumble
        # take it again.
        with self._rumble_condition:
            self._publish_rumble_mix_locked(priority, force_zero)

    def _publish_rumble_mix_locked(self, priority, force_zero):
        base_frequencies = (self.lf_frequency, self.hf_frequency)
        game_lf, game_hf = self._game_rumble
        audio_lf, audio_hf = self._audio_rumble
        audio_frequencies = getattr(
            self, "_audio_frequency", base_frequencies
        )
        game_frequencies = getattr(
            self, "_game_frequency", base_frequencies
        )
        game_drive = getattr(self, "_game_drive", (0.0, 0.0))

        frequencies = game_frequencies
        # Per channel: (game drive, game amp, audio frequency, audio amp).
        # The dispatcher turns the drive into a rotor speed and blends again.
        motor_plan = None
        emulating = getattr(self, "motor_emulation", 0.0) > 0.0
        if self.audio_haptics_mode == "AUDIO":
            lf_amp, hf_amp = audio_lf, audio_hf
            frequencies = audio_frequencies
        elif self.audio_haptics_mode == "MIX":
            # Audio keeps its proportional share, but game rumble stays at
            # full strength until the ratio passes 0.5 and only then fades
            # to the audio-only endpoint.  A crossfade weakened native game
            # feedback even at small ratios (0.20 left only 80%).
            ratio = max(0.0, min(1.0, float(self.audio_haptics_mix_ratio)))
            game_weight = min(1.0, 2.0 * (1.0 - ratio))
            game_part = (int(game_lf * game_weight), int(game_hf * game_weight))
            game_level = (
                max(game_part) / float(self.max_amplitude)
                if self.max_amplitude > 0 else 0.0
            )
            audio_weight = ratio * _mix_audio_duck(game_level)
            audio_part = (
                int(audio_lf * audio_weight), int(audio_hf * audio_weight)
            )
            lf_amp = _soft_mix(game_part[0], audio_part[0], self.max_amplitude)
            hf_amp = _soft_mix(game_part[1], audio_part[1], self.max_amplitude)
            frequencies = tuple(
                _blend_frequency(game, audio, game_amp, audio_amp)
                for game, audio, game_amp, audio_amp in zip(
                    game_frequencies, audio_frequencies, game_part, audio_part
                )
            )
            if emulating:
                motor_plan = tuple(zip(
                    game_drive, game_part, audio_frequencies, audio_part
                ))
        else:
            lf_amp, hf_amp = game_lf, game_hf
            if emulating:
                motor_plan = tuple(zip(
                    game_drive, (game_lf, game_hf), base_frequencies, (0, 0)
                ))
        # Game-originated updates use the 7.5 ms priority path. Audio-only
        # changes remain at 16.6 ms. A true mixed zero is also prioritized.
        effective_force_zero = bool(force_zero and lf_amp <= 0 and hf_amp <= 0)
        self._queue_rumble(
            lf_amp,
            hf_amp,
            force_zero=effective_force_zero,
            priority=bool(priority or effective_force_zero),
            frequencies=frequencies,
            motor_plan=motor_plan,
        )

    def set_calibration(self, calibration):
        """Atomically replace calibration when a controller identity is known."""
        normalized = {}
        for side in ("left", "right"):
            values = calibration[side]
            normalized[side] = {
                "center": tuple(int(v) for v in values["center"]),
                "max": tuple(max(1, int(v)) for v in values["max"]),
                "min": tuple(max(1, int(v)) for v in values["min"]),
            }
        self.cal = normalized
        self._stick_smoothed_magnitude["left"] = None
        self._stick_smoothed_magnitude["right"] = None
        self._stick_smoothing_time["left"] = None
        self._stick_smoothing_time["right"] = None

    def _queue_rumble(
        self, lf_amp, hf_amp, force_zero=False, priority=False,
        frequencies=None, motor_plan=None,
    ):
        lf_frequency, hf_frequency = (
            (self.lf_frequency, self.hf_frequency)
            if frequencies is None else frequencies
        )
        with self._rumble_condition:
            self._rumble_motor_plan = motor_plan
            self._rumble_state = (
                int(lf_frequency),
                int(lf_amp),
                int(hf_frequency),
                int(hf_amp),
            )
            self._rumble_peak_output = (
                max(self._rumble_peak_output[0], int(lf_amp)),
                max(self._rumble_peak_output[1], int(hf_amp)),
            )
            self._rumble_force_zero = bool(force_zero)
            # Urgency belongs to the whole unsent pending run. A newer audio
            # payload may replace a game/zero payload, but it must not extend
            # an already requested 7.5 ms deadline back to 16.6 ms.
            self._rumble_priority = bool(
                self._rumble_priority or priority or force_zero
            )
            self._rumble_sequence += 1
            self._rumble_condition.notify_all()

    def _wait_for_rumble_refresh(self, sequence, output_active):
        """Wait for a new state or the next active-tail refresh deadline.

        A single 15 ms ``Condition.wait()`` depends on the condition's timeout
        clock and can overshoot on Windows.  Short, blocking slices retain
        immediate notification/stop wakeups, while the perf-counter deadline
        prevents timeout rounding from accumulating across slices. The caller
        owns the Windows timer-period request across the whole active window.
        """
        if not output_active:
            with self._rumble_condition:
                if (
                    self._rumble_running
                    and self._rumble_sequence == sequence
                ):
                    self._rumble_condition.wait()
            return

        with self._rumble_condition:
            deadline = (
                time.perf_counter()
                + self.RUMBLE_ACTIVE_REFRESH_SECONDS
            )
            while (
                self._rumble_running
                and self._rumble_sequence == sequence
            ):
                remaining = deadline - time.perf_counter()
                if remaining <= 0.0:
                    return
                self._rumble_condition.wait(
                    timeout=min(
                        remaining,
                        self.RUMBLE_WAIT_SLICE_SECONDS,
                    )
                )

    def _begin_rumble_timer_window(self):
        if getattr(self, "_rumble_timer_period", False) is False:
            self._rumble_timer_period = _begin_windows_timer_period()

    def _end_rumble_timer_window(self):
        timer_period = getattr(self, "_rumble_timer_period", False)
        if timer_period is False:
            return
        self._rumble_timer_period = False
        _end_windows_timer_period(timer_period)

    def _rumble_dispatch_loop(self):
        try:
            self._rumble_dispatch_loop_impl()
        finally:
            self._end_rumble_timer_window()

    def _rotor_frequencies(self, motor_plan, now):
        """Advance the virtual rotors and return Motor Emulation frequencies.

        Called only from the dispatcher thread, which owns the rotor state.
        The active refresh keeps calling it every ~15 ms, so spin-up and a
        coast-down under the final-output tail are rendered as a sweep.
        Returns None when no game motor is being emulated.

        The rotor step is one critical section under the rumble condition,
        which ``reconfigure`` also holds while it swaps state, so a settings
        change can neither reset a rotor mid-step nor be undone by it.
        """
        with self._rumble_condition:
            last_time = getattr(self, "_rotor_time", None)
            delta_time = 0.0 if last_time is None else now - last_time
            self._rotor_time = now
            # The elapsed interval ran under the drive in force before this
            # update; a new drive only acts from now on.  Otherwise the first
            # frame after an idle gap would jump straight to full speed.
            speeds = tuple(
                _advance_rotor(speed, drive, delta_time, spin_up, spin_down)
                for speed, drive, spin_up, spin_down in zip(
                    getattr(self, "_rotor_speed", (0.0, 0.0)),
                    getattr(self, "_rotor_drive", (0.0, 0.0)),
                    ROTOR_SPIN_UP_SECONDS,
                    ROTOR_SPIN_DOWN_SECONDS,
                )
            )
            self._rotor_speed = speeds
            self._rotor_drive = (
                (0.0, 0.0) if motor_plan is None
                else (motor_plan[0][0], motor_plan[1][0])
            )
        if motor_plan is None:
            return None
        emulation = getattr(self, "motor_emulation", 0.0)
        range_octaves = getattr(
            self, "frequency_range", DEFAULT_FREQUENCY_RANGE
        )
        lf_frequency, hf_frequency = (
            _blend_frequency(
                # A rotor at rest is the slowest pitch, unlike a zero drive
                # in _motor_frequency, which means "no motor" (no shift).
                _followed_frequency(
                    base, 2.0 * speed - 1.0, emulation, range_octaves
                ),
                audio_frequency,
                game_amp,
                audio_amp,
            )
            for speed, (_drive, game_amp, audio_frequency, audio_amp),
            base in zip(
                speeds,
                motor_plan,
                (self.lf_frequency, self.hf_frequency),
            )
        )
        return lf_frequency, hf_frequency

    def _rumble_dispatch_loop_impl(self):
        """Send rumble and continue any configured final-output tail."""
        last_sequence = -1
        tail_lf = 0.0
        tail_hf = 0.0
        last_time = time.perf_counter()
        while True:
            with self._rumble_condition:
                while (
                    self._rumble_running
                    and (
                        self._rumble_sender is None
                        or self._rumble_state is None
                    )
                ):
                    self._end_rumble_timer_window()
                    self._rumble_condition.wait()
                if not self._rumble_running:
                    return
                sender = self._rumble_sender
                state = self._rumble_state
                sequence = self._rumble_sequence
                force_zero = self._rumble_force_zero
                priority = self._rumble_priority
                motor_plan = getattr(self, "_rumble_motor_plan", None)
                # Claim pending urgency with this snapshot. Later updates begin
                # a fresh pending run while force_zero remains latest-only.
                self._rumble_priority = False
                supports_priority = self._rumble_sender_supports_priority

            now = time.perf_counter()
            delta_time = max(0.001, min(0.1, now - last_time))
            last_time = now
            target_lf = max(0, int(state[1]))
            target_hf = max(0, int(state[3]))
            target_changed = sequence != last_sequence

            if force_zero:
                tail_lf = 0.0
                tail_hf = 0.0
            else:
                decay_seconds = max(0.05, self.final_tail_decay_ms / 1000.0)
                decay_factor = math.exp(-delta_time / decay_seconds)
                tail_lf = _update_rumble_tail(
                    tail_lf,
                    target_lf,
                    self.final_tail_strength,
                    decay_factor,
                    target_changed,
                )
                tail_hf = _update_rumble_tail(
                    tail_hf,
                    target_hf,
                    self.final_tail_strength,
                    decay_factor,
                    target_changed,
                )

            rotor_frequencies = self._rotor_frequencies(motor_plan, now)
            lf_frequency, hf_frequency = (
                (state[0], state[2])
                if rotor_frequencies is None else rotor_frequencies
            )
            lf_output = max(0, min(self.max_amplitude, int(round(tail_lf))))
            hf_output = max(0, min(self.max_amplitude, int(round(tail_hf))))
            # One place for every mode: game, audio, mix and rotor.
            lf_frequency, hf_frequency = _separate_channels(
                lf_frequency,
                hf_frequency,
                getattr(self, "lf_frequency", state[0]),
                getattr(self, "hf_frequency", state[2]),
            )
            output_state = (lf_frequency, lf_output, hf_frequency, hf_output)
            with self._rumble_condition:
                # Diagnostics report what the controller is really sent,
                # after the rotor, the tail and the LF/HF separation.
                self._rumble_output_state = output_state
            try:
                if supports_priority:
                    sender(
                        *output_state,
                        priority=priority,
                        force_zero=force_zero,
                    )
                else:
                    sender(*output_state)
            except Exception as exc:
                print(f"震動傳送失敗：{exc}")

            last_sequence = sequence
            output_active = output_state[1] > 0 or output_state[3] > 0
            if output_active:
                self._begin_rumble_timer_window()
            else:
                self._end_rumble_timer_window()
            self._wait_for_rumble_refresh(sequence, output_active)

    def stop_rumble_dispatcher(self, timeout=1.0):
        """Stop producing physical rumble without touching virtual-pad state."""
        deadline = time.perf_counter() + max(0.0, float(timeout))
        with self._rumble_condition:
            self._game_rumble = (0, 0)
            self._audio_rumble = (0, 0)
            self._rumble_force_zero = True
            self._rumble_priority = True
            self._rumble_sequence += 1
            self._rumble_condition.notify_all()
        time.sleep(0.02)
        with self._rumble_condition:
            self._rumble_running = False
            self._rumble_condition.notify_all()
        rumble_thread = self._rumble_thread
        if (
            rumble_thread is not None
            and rumble_thread.is_alive()
            and threading.current_thread() is not rumble_thread
        ):
            rumble_thread.join(
                timeout=max(0.0, deadline - time.perf_counter())
            )
        return rumble_thread is None or not rumble_thread.is_alive()

    def close(self):
        """Stop the dispatcher after sending the final zero frame."""
        self.reset_output_state()
        return self.stop_rumble_dispatcher(timeout=1.0)

    def _vibration_callback(
        self,
        client,
        target,
        large_motor,
        small_motor,
        led_number,
        user_data,
    ):
        del client, target, led_number, user_data

        if self._rumble_sender is None:
            return

        with self._rumble_condition:
            self._rumble_input = (int(large_motor), int(small_motor))
            self._rumble_input_count += 1
            self._rumble_peak_input = (
                max(self._rumble_peak_input[0], int(large_motor)),
                max(self._rumble_peak_input[1], int(small_motor)),
            )

        # LF 與 HF 強度都為 0 時視為完整關閉震動。
        # 必須在補償計算前處理，否則非零的交叉補償仍會產生輸出。
        if self.lf_strength <= 0.0 and self.hf_strength <= 0.0:
            with self._rumble_condition:
                self._game_rumble = (0, 0)
            self._publish_rumble_mix(priority=True)
            return

        # 將 XInput 震動輸入轉換為 0.0 ～ 1.0
        lf_input = max(
            0.0,
            min(1.0, int(large_motor) / 255.0)
        )

        hf_input = max(
            0.0,
            min(1.0, int(small_motor) / 255.0)
        )

        # 套用 LF / HF 獨立震動曲線
        lf_output = lf_input ** self.lf_curve
        hf_output = hf_input ** self.hf_curve

        # 套用最大振幅與強度
        # 曲線處理後、強度調整前的原始振幅
        raw_lf_amp = int(
            self.max_amplitude
            * lf_output
        )

        raw_hf_amp = int(
            self.max_amplitude
            * hf_output
        )

        # 各通道自身的強度調整
        lf_amp = int(
            raw_lf_amp
            * self.lf_strength
        )

        hf_amp = int(
            raw_hf_amp
            * self.hf_strength
        )

        # 交叉補償以柔和飽和疊加：兩個通道都強時不會硬性削頂，
        # 強震動之間的差異得以保留。只有一邊有值時結果不變。
        lf_amp = _soft_mix(
            lf_amp,
            int(raw_hf_amp * self.hf_to_lf_compensation),
            self.max_amplitude,
        )
        hf_amp = _soft_mix(
            hf_amp,
            int(raw_lf_amp * self.lf_to_hf_compensation),
            self.max_amplitude,
        )

        emulation = getattr(self, "motor_emulation", 0.0)
        range_octaves = getattr(
            self, "frequency_range", DEFAULT_FREQUENCY_RANGE
        )
        game_frequencies = (
            _motor_frequency(
                self.lf_frequency, lf_input, emulation, range_octaves
            ),
            _motor_frequency(
                self.hf_frequency, hf_input, emulation, range_octaves
            ),
        )
        with self._rumble_condition:
            self._game_rumble = (lf_amp, hf_amp)
            self._game_frequency = game_frequencies
            self._game_drive = (lf_input, hf_input)
        self._publish_rumble_mix(priority=True)

    def _axis_pair(
        self,
        raw_xy,
        side,
        minimum_deadzone=0.0,
        compress_minimum_deadzone=False,
        center_override=None,
    ):
        # =========================
        # 選擇目前搖桿的死區設定
        # =========================

        if side == "left":
            deadzone = self.left_deadzone
            outer_deadzone = (
                self.left_outer_deadzone
            )
            deadzone_compress = (
                self.left_deadzone_compress
            )
            outer_deadzone_compress = (
                self.left_outer_deadzone_compress
            )

        elif side == "right":
            deadzone = self.right_deadzone
            outer_deadzone = (
                self.right_outer_deadzone
            )
            deadzone_compress = (
                self.right_deadzone_compress
            )
            outer_deadzone_compress = (
                self.right_outer_deadzone_compress
            )

        else:
            raise ValueError(_tr(
                f"未知的搖桿 side：{side!r}",
                f"Unknown stick side: {side!r}",
            ))

        # Pointer and linear-wheel mapping need their drift guard in physical
        # stick space, before a response curve can amplify a neutral offset.
        # Treat it as a minimum so the normal stick deadzone is never weakened.
        minimum_deadzone = max(0.0, min(0.30, float(minimum_deadzone)))
        if minimum_deadzone > deadzone:
            deadzone = minimum_deadzone
        if compress_minimum_deadzone:
            deadzone_compress = True

        # A pointer-specific minimum deadzone can be larger than the profile's
        # normal center deadzone. Re-normalize the pair here as well so that
        # this runtime override cannot overlap the configured outer deadzone.
        deadzone, outer_deadzone = normalize_stick_deadzone_pair(
            deadzone, outer_deadzone
        )

        cal = self.cal[side]
        (
            (cx, cy),
            (max_x, max_y),
            (min_x, min_y),
        ) = _calibration_with_center_override(cal, center_override)

        # Same current processing path used by Tommy:
        # per-axis calibration -> clamp -> 3% radial deadzone.
        x = max(-1.0, min(1.0, apply_calibration_to_axis(
            raw_xy[0], cx, max_x, min_x
        )))
        y = max(-1.0, min(1.0, apply_calibration_to_axis(
            raw_xy[1], cy, max_y, min_y
        )))

        # =========================
        # 死區最高優先級
        # =========================
        #
        # 死區判定永遠使用：
        # 「校正後、套用曲線前」的原始搖桿位置。
        #
        # 因此 XY 曲線無法：
        # 1. 突破中心死區
        # 2. 延後或取消外圍死區

        raw_x = x
        raw_y = y

        raw_magnitude = (
            raw_x * raw_x
            + raw_y * raw_y
        ) ** 0.5

        # =========================
        # 最高優先級 1：中心死區
        # =========================
        if raw_magnitude < deadzone:
            self._stick_smoothed_magnitude[
                side
            ] = 0.0
            self._stick_smoothing_time[side] = None

            return 0.0, 0.0

        # =========================
        # 依照搖桿徑向距離套用曲線
        # =========================
        #
        # 曲線只改變「推動距離」，
        # 不改變原始搖桿方向。
        #
        # 這樣斜方向不會因為 X、Y
        # 分別被放大而超出單位圓。

        curve_points = self.stick_curves[
            side
        ]

        # =========================
        # 檢查是否為預設 1:1 線性曲線
        # =========================
        #
        # 如果曲線完全是預設值，
        # 就完全旁路曲線處理。
        #
        # 這樣可以 100% 保留原本的
        # raw_x / raw_y，不額外圓形化。

        is_default_curve = self._stick_curve_is_default[side]

        # =========================
        # 預設曲線：完全旁路
        # =========================
        if (
            is_default_curve
            and not deadzone_compress
            and not outer_deadzone_compress
        ):
            x = raw_x
            y = raw_y

        # =========================
        # 自定義曲線：徑向比例縮放
        # =========================
        else:
            # 使用校正後、曲線前的徑向距離
            # 作為曲線的輸入值。
            #
            # 如果原始斜方向本來超過 1.0，
            # 曲線輸入最多只取 1.0，
            # 避免破壞原本 raw 的外圍形狀。
            raw_curve_magnitude = min(
                1.0,
                raw_magnitude
            )

            # =========================
            # 取得曲線實際作用範圍
            # =========================

            curve_start = (
                deadzone
                if deadzone_compress
                else 0.0
            )

            curve_end = (
                1.0 - outer_deadzone
                if outer_deadzone_compress
                else 1.0
            )

            # =========================
            # 防止壓縮範圍重疊或反轉
            # =========================
            #
            # 正常情況：
            # curve_start < curve_end
            #
            # 如果設定異常導致有效範圍
            # 為 0 或反轉，則取消本次壓縮，
            # 回到完整 0.0 ～ 1.0 範圍。

            if curve_end <= curve_start:
                curve_start = 0.0
                curve_end = 1.0

            curve_width = (
                curve_end
                - curve_start
            )

            # =========================
            # 實際輸入
            # → 曲線內部 0.0 ～ 1.0
            # =========================

            input_magnitude = (
                (
                    raw_curve_magnitude
                    - curve_start
                )
                / curve_width
            )

            input_magnitude = max(
                0.0,
                min(
                    1.0,
                    input_magnitude
                )
            )

            # 對換算後的徑向距離
            # 套用自定義曲線。
            output_magnitude = apply_stick_curve(
                input_magnitude,
                curve_points,
                self.stick_curve_interpolation[side],
            )

            # 曲線輸出限制在 0.0 ～ 1.0
            output_magnitude = max(
                0.0,
                min(
                    1.0,
                    output_magnitude
                )
            )

            # =========================
            # 曲線斜率動態防抖
            # =========================
            smoothing_strength = (
                self.stick_smoothing[
                    side
                ]
            )

            # =========================
            # 0%：嚴格旁路
            # =========================
            if smoothing_strength <= 0.0:
                # 當前輸出完全不修改。
                #
                # 只同步歷史狀態，
                # 避免之後改成非 0% 時，
                # 使用過期的舊數值。
                self._stick_smoothed_magnitude[
                    side
                ] = output_magnitude

            else:
                curve_slope = (
                    get_stick_curve_slope(
                        input_magnitude,
                        curve_points,
                        self.stick_curve_interpolation[side],
                    )
                )

                # =========================
                # 計入死區壓縮造成的
                # 實際輸入斜率放大
                # =========================
                #
                # 例如曲線被壓縮到
                # 實際輸入 0.10 ～ 0.90：
                #
                # curve_width = 0.80
                #
                # 原本曲線內部的 1× 斜率，
                # 相對實際搖桿輸入會變成：
                #
                # 1.0 / 0.80 = 1.25×

                curve_slope = (
                    curve_slope
                    / curve_width
                )

                # =========================
                # 只處理曲線額外放大的區域
                # =========================
                if curve_slope <= 1.0:
                    base_alpha = 1.0

                else:
                    # 限制極端斜率，
                    # 避免垂直線段產生無限大的防抖倍率。
                    effective_slope = min(
                        curve_slope,
                        10.0
                    )

                    filter_multiplier = (
                        1.0
                        + (
                            effective_slope
                            - 1.0
                        )
                        * smoothing_strength
                    )

                    base_alpha = min(
                        1.0,
                        1.0
                        / filter_multiplier
                    )

                now = time.perf_counter()
                previous_time = self._stick_smoothing_time[side]
                self._stick_smoothing_time[side] = now

                # Preserve the old control response at a nominal 120 Hz while
                # making the result independent of the actual BLE/USB report rate.
                if base_alpha >= 1.0 or previous_time is None:
                    alpha = 1.0
                else:
                    nominal_dt = 1.0 / 120.0
                    time_constant = (
                        -nominal_dt / math.log(1.0 - base_alpha)
                    )
                    delta_time = max(0.0, min(0.1, now - previous_time))
                    alpha = 1.0 - math.exp(
                        -delta_time / time_constant
                    )

                previous_magnitude = (
                    self._stick_smoothed_magnitude[
                        side
                    ]
                )

                # 第一次沒有歷史值：
                # 直接使用目前曲線結果，
                # 不製造啟動跳變。
                if previous_magnitude is None:
                    smoothed_magnitude = (
                        output_magnitude
                    )

                else:
                    smoothed_magnitude = (
                        previous_magnitude
                        + (
                            output_magnitude
                            - previous_magnitude
                        )
                        * alpha
                    )

                output_magnitude = (
                    smoothed_magnitude
                )

                self._stick_smoothed_magnitude[
                    side
                ] = output_magnitude

            # =========================
            # 按相同比例縮放 raw X / Y
            # =========================
            #
            # 不使用 max(|X|, |Y|)，
            # 因此不會額外產生方形／十字形。
            #
            # 不重新建立單位圓座標，
            # 只用相同比例縮放原始 X / Y。

            if raw_magnitude > 0.0:
                scale = (
                    output_magnitude
                    / raw_magnitude
                )

                x = raw_x * scale
                y = raw_y * scale

            else:
                x = 0.0
                y = 0.0

        # =========================
        # 最高優先級 2：外圍死區
        # =========================
        #
        # 外圍死區使用曲線前的
        # raw_magnitude 判定。
        #
        # 與自定義曲線使用相同的
        # 徑向座標系，避免十字軸附近
        # 因不同判定方式產生跳變。

        if outer_deadzone > 0.0:
            outer_threshold = (
                1.0
                - outer_deadzone
            )

            if (
                raw_magnitude
                >= outer_threshold
            ):
                # 使用原始 raw 方向，
                # 強制徑向長度到 1.0。
                if raw_magnitude > 0.0:
                    x = (
                        raw_x
                        / raw_magnitude
                    )

                    y = (
                        raw_y
                        / raw_magnitude
                    )

                    # 外圍死區具有最高優先級，
                    # 實際輸出已直接到達 1.0。
                    #
                    # 同步防抖歷史值，
                    # 避免離開外圍死區後
                    # 使用過期的平滑狀態。
                    self._stick_smoothed_magnitude[
                        side
                    ] = 1.0

        # Apply one explicit output shape after every curve/deadzone path so
        # default and custom curves have identical outer-range behavior.
        return apply_output_shape(
            x,
            y,
            self.stick_output_shape[side],
        )

    def _linear_trigger_amount(
        self, raw_xy, side, direction, center_override=None,
    ):
        """Return calibrated, curved 0..1 travel for one cardinal axis."""
        side = str(side).lower()
        calibration = self.cal[side]
        center, maximum, minimum = _calibration_with_center_override(
            calibration, center_override
        )
        direction = str(direction).upper()
        axis = 0 if direction in ("LEFT", "RIGHT") else 1
        calibrated = apply_calibration_to_axis(
            raw_xy[axis], center[axis], maximum[axis], minimum[axis]
        )
        amount = (
            calibrated
            if direction in ("UP", "RIGHT")
            else -calibrated
        )
        if side == "left":
            deadzone = self.left_deadzone
            outer_deadzone = self.left_outer_deadzone
            deadzone_compress = self.left_deadzone_compress
            outer_deadzone_compress = self.left_outer_deadzone_compress
        else:
            deadzone = self.right_deadzone
            outer_deadzone = self.right_outer_deadzone
            deadzone_compress = self.right_deadzone_compress
            outer_deadzone_compress = self.right_outer_deadzone_compress
        return _apply_linear_axis_response(
            amount,
            deadzone,
            outer_deadzone,
            deadzone_compress,
            outer_deadzone_compress,
            self.stick_curves[side],
            self.stick_curve_interpolation[side],
        )

    def _get_stick_direction(
        self,
        x,
        y,
        side
    ):
        """
        根據搖桿 XY 判斷目前方向。

        支援：
        - 4WAY：上 / 下 / 左 / 右
        - 8WAY：包含四個斜方向

        使用觸發 / 放開雙門檻，
        避免搖桿在門檻附近抖動。
        """

        magnitude = (x * x + y * y) ** 0.5
        current_direction = self._active_stick_directions[side]
        config_data = self.stick_direction_config[side]
        trigger_threshold = config_data["trigger_threshold"]
        release_threshold = config_data["release_threshold"]
        direction_deadzone = config_data["direction_deadzone"]

        # =========================
        # 遲滯判定
        # =========================

        # 目前沒有方向：
        # 必須達到「觸發門檻」才開始判定
        if current_direction is None:
            if (
                magnitude
                < trigger_threshold
            ):
                return None

        # 目前已有方向：
        # 只有低於「放開門檻」才完全放開
        else:
            if (
                magnitude
                <= release_threshold
            ):
                return None

        mode = config_data["mode"]

        angle = math.degrees(math.atan2(y, x)) % 360.0
        edges = config_data.get("direction_zone_edges")
        if edges:
            return pick_direction(mode, angle, edges, current_direction)
        if mode == "4WAY":
            sector_names = ("RIGHT", "UP", "LEFT", "DOWN")
            sector_step = 90.0
        else:
            sector_names = (
                "RIGHT", "UP_RIGHT", "UP", "UP_LEFT",
                "LEFT", "DOWN_LEFT", "DOWN", "DOWN_RIGHT",
            )
            sector_step = 45.0

        half_sector = sector_step / 2.0
        sector_index = int((angle + half_sector) // sector_step) % len(
            sector_names
        )
        candidate = sector_names[sector_index]
        candidate_center = sector_index * sector_step
        candidate_distance = abs(
            (angle - candidate_center + 180.0) % 360.0 - 180.0
        )

        # 已觸發時讓原方向穿越整個分界死區，直到明確進入
        # 新扇形才切換，避免輸出在邊界上斷開或快速往復。
        if current_direction in sector_names:
            current_center = sector_names.index(current_direction) * sector_step
            current_distance = abs(
                (angle - current_center + 180.0) % 360.0 - 180.0
            )
            if current_distance <= half_sector + direction_deadzone:
                return current_direction

        # 從未觸發狀態進入分界死區時不輸出方向。已觸發後
        # 若大幅跳到另一個分界，也繼續保留原方向。
        if candidate_distance > half_sector - direction_deadzone:
            return current_direction

        return candidate

    def _is_stick_direction_mapping_enabled(
        self,
        side
    ):
        """
        判斷指定搖桿目前是否啟用方向映射。

        只檢查目前模式實際使用的方向：
        - 4WAY：上下左右
        - 8WAY：全部 8 個方向

        只要其中任何一個方向不是 NONE，
        就視為這支搖桿已切換成方向映射模式。
        """

        config_data = self.stick_direction_config[side]
        return self._is_stick_direction_config_enabled(config_data)

    @staticmethod
    def _active_stick_direction_names(mode):
        """Directions a stick mode emits; none for the analog modes."""

        # 映射為另一邊類比搖桿、滑鼠或扳機時，
        # 不屬於方向按鍵映射。
        if mode in (
            "映射為右搖桿",
            "映射為左搖桿",
            "映射為滑鼠",
            "MOUSE_WHEEL_LINEAR",
            "XINPUT_LT_LINEAR",
            "XINPUT_RT_LINEAR",
        ):
            return ()
        if mode == "4WAY":
            return ("UP", "RIGHT", "DOWN", "LEFT")
        return (
            "UP",
            "UP_RIGHT",
            "RIGHT",
            "DOWN_RIGHT",
            "DOWN",
            "DOWN_LEFT",
            "LEFT",
            "UP_LEFT",
        )

    @staticmethod
    def _is_stick_direction_config_enabled(config_data):
        """Pure variant used while precompiling secondary layer settings."""

        mappings = config_data["mappings"]
        for direction in XInputController._active_stick_direction_names(
            config_data["mode"]
        ):
            target = mappings.get(direction, "NONE").strip().upper()
            if target not in ("", "NONE"):
                return True
        return False

    @staticmethod
    def _orientation_bin(values, threshold=0.35):
        """Quantize a non-zero 3D vector into one of 26 cube directions."""
        vector = np.asarray(values, dtype=np.float64)
        magnitude = float(np.linalg.norm(vector))
        if vector.shape != (3,) or not math.isfinite(magnitude) or magnitude <= 1e-9:
            return None
        unit = vector / magnitude
        direction = tuple(
            1 if value >= threshold else -1 if value <= -threshold else 0
            for value in unit
        )
        return direction if direction != (0, 0, 0) else None

    @staticmethod
    def _orientation_bins(samples, center, threshold=0.35):
        """Every direction of ``_orientation_bin`` that ``samples`` cover.

        Binning them together keeps this off the input thread's report budget
        while a calibration collects thousands of samples.
        """
        vectors = np.asarray(samples, dtype=np.float64) - center
        magnitudes = np.linalg.norm(vectors, axis=1)
        usable = np.isfinite(magnitudes) & (magnitudes > 1e-9)
        units = vectors[usable] / magnitudes[usable, None]
        directions = (units >= threshold).astype(int) - (units <= -threshold)
        codes = np.unique((directions + 1) @ (9, 3, 1))
        return {
            (int(code) // 9 - 1, int(code) // 3 % 3 - 1, int(code) % 3 - 1)
            for code in codes if code != 13  # 13: no clear direction
        }

    @staticmethod
    def _gyro_accel_is_plausible(accelerometer):
        accel_magnitude = math.sqrt(
            sum(float(value) * float(value) for value in accelerometer)
        )
        return (
            abs(accel_magnitude - 4096.0) < 850.0
            or abs(accel_magnitude - 16384.0) < 3000.0
        )

    def set_gyro_bias(self, bias):
        """Apply a validated persistent three-axis gyro zero bias."""
        if bias is None:
            self._gyro_bias = [0.0, 0.0, 0.0]
            self._gyro_bias_samples = 0
            self._gyro_bias_source = "automatic"
            self._gyro_stationary_samples = 0
            self._gyro_stationary_started = None
            self._gyro_bias_anchor = None
            self._gyro_last_raw = None
            return
        values = tuple(float(value) for value in bias)
        if len(values) != 3 or any(
            not math.isfinite(value) or abs(value) > 4096.0
            for value in values
        ):
            raise ValueError("invalid gyro bias")
        self._gyro_bias = list(values)
        self._gyro_bias_samples = self.GYRO_FINAL_SAMPLES
        self._gyro_bias_source = "saved"
        self._gyro_stationary_samples = 0
        self._gyro_stationary_started = None
        self._gyro_bias_anchor = list(values)
        self._gyro_last_raw = None

    def get_learned_gyro_bias(self):
        """Return the zero bias measured so far on this connection, or None."""
        if self._gyro_bias_source != "automatic" or self._gyro_bias_samples <= 0:
            return None
        anchor = self._gyro_bias_anchor
        return (
            tuple(self._gyro_bias),
            self._gyro_bias_samples,
            None if anchor is None else tuple(anchor),
        )

    def restore_learned_gyro_bias(self, learned):
        """Keep a measured bias across a settings reload.

        A saved calibration that the reload just applied wins.
        """
        if learned is None or self._gyro_bias_source != "automatic":
            return
        bias, samples, anchor = learned
        self._gyro_bias = list(bias)
        self._gyro_bias_samples = samples
        self._gyro_bias_anchor = None if anchor is None else list(anchor)

    def get_gyro_initialization_status(self):
        """Return the live automatic gyro-bias startup state for console/UI use."""
        samples = max(0, int(self._gyro_bias_samples))
        now = time.perf_counter()
        stable_started = self._gyro_stationary_started
        stable_elapsed = (
            max(0.0, now - stable_started)
            if stable_started is not None else 0.0
        )
        if samples >= self.GYRO_FINAL_SAMPLES:
            state = "complete"
        elif self._gyro_calibration_state == "running":
            state = "manual_calibration"
        elif stable_started is None:
            state = "waiting"
        elif stable_elapsed < self.GYRO_STATIONARY_SETTLE_SECONDS:
            state = "stabilizing"
        else:
            state = "collecting"
        return {
            "state": state,
            "source": getattr(self, "_gyro_bias_source", "automatic"),
            "samples": samples,
            "usable_samples": self.GYRO_USABLE_SAMPLES,
            "final_samples": self.GYRO_FINAL_SAMPLES,
            "ready": samples >= self.GYRO_USABLE_SAMPLES,
            "complete": samples >= self.GYRO_FINAL_SAMPLES,
            "stable_elapsed": stable_elapsed,
            "settle_seconds": self.GYRO_STATIONARY_SETTLE_SECONDS,
        }

    def _reset_magnetic_fusion_state(self):
        self._mag_last_valid_time = None
        self._mag_recovery_started = None
        self._mag_recovery_accumulator = 0.0
        self._nine_axis_has_magnetometer = False
        self._reset_adaptive_magnetic_reference()
        self._aim_gravity_sign = None
        self._aim_pose_ready_since = None
        self._aim_player_space_blend = 0.0

    def _reset_adaptive_magnetic_reference(self):
        """Forget only runtime heading-reference state, never calibration."""
        self._mag_reference_state = "NORMAL"
        self._mag_heading_offset_degrees = 0.0
        self._mag_heading_transform_valid = False
        self._reset_magnetic_reference_candidate()

    def _reset_magnetic_reference_candidate(self):
        self._mag_candidate_started = None
        self._mag_candidate_samples = 0
        self._mag_candidate_magnitude = None
        self._mag_candidate_direction = None
        self._mag_candidate_max_magnitude_ratio = 0.0
        self._mag_candidate_max_direction_delta = 0.0

    def set_accelerometer_calibration(self, bias, matrix=None):
        """Apply a validated per-controller multi-pose ellipsoid calibration."""
        if bias is None or matrix is None:
            self._accel_bias = None
            self._accel_matrix = None
            self._ahrs.reset()
            self._reset_magnetic_fusion_state()
            self._nine_axis_orientation = None
            self._nine_axis_quaternion = None
            return
        bias_values = np.asarray(bias, dtype=np.float64)
        matrix_values = np.asarray(matrix, dtype=np.float64)
        if (
            bias_values.shape != (3,)
            or matrix_values.shape != (3, 3)
            or not np.all(np.isfinite(bias_values))
            or not np.all(np.isfinite(matrix_values))
            or float(np.max(np.abs(matrix_values - matrix_values.T))) > 1e-9
            # The ellipsoid correction must be positive definite. An absolute
            # determinant cutoff rejects valid small gains (e.g. 16384 LSB/g).
            or float(np.min(np.linalg.eigvalsh(matrix_values))) <= 0.0
        ):
            raise ValueError("invalid accelerometer calibration")
        self._accel_bias = bias_values
        self._accel_matrix = matrix_values
        self._ahrs.reset()
        self._reset_magnetic_fusion_state()
        self._nine_axis_orientation = None
        self._nine_axis_quaternion = None
        self._nine_axis_has_magnetometer = False

    def _correct_accelerometer(self, accelerometer, output=None):
        try:
            raw_x = float(accelerometer[0])
            raw_y = float(accelerometer[1])
            raw_z = float(accelerometer[2])
        except (IndexError, TypeError, ValueError):
            return None
        if not all(map(math.isfinite, (raw_x, raw_y, raw_z))):
            return None
        corrected = output if output is not None else np.empty(3, dtype=np.float64)
        accel_bias = getattr(self, "_accel_bias", None)
        accel_matrix = getattr(self, "_accel_matrix", None)
        if accel_bias is not None and accel_matrix is not None:
            delta_x = raw_x - float(accel_bias[0])
            delta_y = raw_y - float(accel_bias[1])
            delta_z = raw_z - float(accel_bias[2])
            corrected[0] = (
                float(accel_matrix[0][0]) * delta_x
                + float(accel_matrix[0][1]) * delta_y
                + float(accel_matrix[0][2]) * delta_z
            )
            corrected[1] = (
                float(accel_matrix[1][0]) * delta_x
                + float(accel_matrix[1][1]) * delta_y
                + float(accel_matrix[1][2]) * delta_z
            )
            corrected[2] = (
                float(accel_matrix[2][0]) * delta_x
                + float(accel_matrix[2][1]) * delta_y
                + float(accel_matrix[2][2]) * delta_z
            )
        else:
            magnitude = math.sqrt(
                raw_x * raw_x + raw_y * raw_y + raw_z * raw_z
            )
            if magnitude <= 1e-9:
                return None
            gravity_scale = min(
                (4096.0, 16384.0),
                key=lambda scale: abs(magnitude - scale),
            )
            inverse_scale = 1.0 / gravity_scale
            corrected[0] = raw_x * inverse_scale
            corrected[1] = raw_y * inverse_scale
            corrected[2] = raw_z * inverse_scale
        corrected_magnitude_squared = (
            float(corrected[0]) * float(corrected[0])
            + float(corrected[1]) * float(corrected[1])
            + float(corrected[2]) * float(corrected[2])
        )
        if not 0.0625 <= corrected_magnitude_squared <= 6.25:
            return None
        return corrected

    def set_magnetometer_calibration(
        self, bias, scale=None, matrix=None, *, field_reference=None,
    ):
        """Apply validated per-controller hard/soft-iron calibration."""
        if bias is None:
            self._mag_bias = [0.0, 0.0, 0.0]
            self._mag_scale = [1.0, 1.0, 1.0]
            self._mag_matrix = None
            self._mag_field_reference = None
            self._mag_field_valid = False
            self._ahrs.reset()
            self._reset_magnetic_fusion_state()
            self._nine_axis_orientation = None
            self._nine_axis_quaternion = None
            self._nine_axis_has_magnetometer = False
            return
        bias_values = tuple(float(value) for value in bias)
        scale_values = tuple(
            float(value) for value in (scale or (1.0, 1.0, 1.0))
        )
        if len(bias_values) != 3 or any(
            not math.isfinite(value) or not -32768.0 <= value <= 32767.0
            for value in bias_values
        ):
            raise ValueError("invalid magnetometer bias")
        if len(scale_values) != 3 or any(
            not math.isfinite(value) or not 0.25 <= value <= 4.0
            for value in scale_values
        ):
            raise ValueError("invalid magnetometer scale")
        matrix_values = None
        if matrix is not None:
            matrix_values = np.asarray(matrix, dtype=np.float64)
            if matrix_values.shape != (3, 3) or not np.all(
                np.isfinite(matrix_values)
            ):
                raise ValueError("invalid magnetometer matrix")
            determinant = float(np.linalg.det(matrix_values))
            if determinant <= 1e-12:
                raise ValueError("invalid magnetometer matrix")
        self._mag_bias = list(bias_values)
        self._mag_scale = list(scale_values)
        self._mag_matrix = matrix_values
        self._mag_field_reference = field_reference
        self._mag_field_valid = field_reference is not None
        self._ahrs.reset()
        self._reset_magnetic_fusion_state()
        self._nine_axis_orientation = None
        self._nine_axis_quaternion = None
        self._nine_axis_has_magnetometer = False

    def set_magnetometer_bias(self, bias):
        """Backward-compatible bias-only calibration entry point."""
        self.set_magnetometer_calibration(bias)

    def start_gyro_calibration(self):
        """Begin a one-second stationary zero-bias calibration."""
        with self._gyro_calibration_lock:
            if self._gyro_calibration_result is not None:
                return False
            self._gyro_calibration_state = "running"
            self._gyro_calibration_message = "keep_still"
            self._gyro_calibration_started = time.perf_counter()
            self._gyro_calibration_stable_started = None
            self._gyro_calibration_last_sample_time = None
            self._gyro_calibration_valid_time = 0.0
            self._gyro_calibration_last_raw = None
            self._gyro_calibration_samples = []
            self._gyro_calibration_quality = None
        self._gyro_toggle_enabled = False
        self._gyro_smoothed = (0.0, 0.0)
        self._gyro_was_active = False
        self._tilt_recenter_was_pressed = False
        self._tilt_orientation = None
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        self._ahrs.reset()
        self._reset_magnetic_fusion_state()
        self._nine_axis_orientation = None
        self._nine_axis_quaternion = None
        self._nine_axis_has_magnetometer = False
        return True

    def get_gyro_calibration_status(self):
        with self._gyro_calibration_lock:
            return {
                "state": self._gyro_calibration_state,
                "message": self._gyro_calibration_message,
                "samples": len(self._gyro_calibration_samples),
                "quality": self._gyro_calibration_quality,
            }

    def consume_gyro_calibration_result(self):
        with self._gyro_calibration_lock:
            result = self._gyro_calibration_result
            self._gyro_calibration_result = None
            return result

    def start_accelerometer_calibration(self):
        """Collect many low-motion gravity directions for ellipsoid fitting."""
        with self._gyro_calibration_lock:
            if self._accel_calibration_result is not None:
                return False
            self._accel_calibration_state = "running"
            self._accel_calibration_message = "move_and_pause"
            self._accel_calibration_started = time.perf_counter()
            self._accel_calibration_samples = []
            self._accel_calibration_bins = set()
            self._accel_orientation_bins = set()
            self._accel_calibration_last_fit = 0.0
            self._accel_calibration_last_error = ""
            self._accel_calibration_quality = None
        self._gyro_toggle_enabled = False
        self._gyro_smoothed = (0.0, 0.0)
        self._gyro_was_active = False
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        return True

    def get_accelerometer_calibration_status(self):
        with self._gyro_calibration_lock:
            samples = self._accel_calibration_samples
            if samples:
                spans = tuple(
                    max(sample[index] for sample in samples)
                    - min(sample[index] for sample in samples)
                    for index in range(3)
                )
            else:
                spans = (0.0, 0.0, 0.0)
            elapsed = (
                max(0.0, time.perf_counter() - self._accel_calibration_started)
                if self._accel_calibration_state == "running"
                else 0.0
            )
            progress = int(round(95.0 * min(
                1.0,
                elapsed / 18.0,
                len(samples) / 120.0,
                min(spans) / 6000.0,
                len(self._accel_orientation_bins)
                / self.ACCEL_MIN_ORIENTATION_BINS,
            )))
            if self._accel_calibration_state == "success":
                progress = 100
            return {
                "state": self._accel_calibration_state,
                "message": self._accel_calibration_message,
                "samples": len(samples),
                "spans": spans,
                "progress": max(0, min(100, progress)),
                "quality": self._accel_calibration_quality,
                "orientation_bins": tuple(sorted(self._accel_orientation_bins)),
                "orientation_coverage": len(self._accel_orientation_bins) / 26.0,
            }

    def consume_accelerometer_calibration_result(self):
        with self._gyro_calibration_lock:
            result = self._accel_calibration_result
            self._accel_calibration_result = None
            return result

    def _process_accelerometer_calibration(self, accelerometer, gyroscope):
        now = time.perf_counter()
        raw = tuple(float(value) for value in accelerometer)
        with self._gyro_calibration_lock:
            if self._accel_calibration_state != "running":
                return False
            elapsed = now - self._accel_calibration_started
            raw_magnitude = math.sqrt(sum(value * value for value in raw))
            gravity_scale = min(
                (4096.0, 16384.0),
                key=lambda scale: abs(raw_magnitude - scale),
            )
            gyro_speed = math.sqrt(sum(
                ((float(gyroscope[index]) - self._gyro_bias[index]) / 14.285714) ** 2
                for index in range(3)
            ))
            valid_gravity = (
                self._gyro_accel_is_plausible(raw)
                and abs(raw_magnitude - gravity_scale) <= gravity_scale * 0.12
            )
            if valid_gravity and gyro_speed <= 30.0:
                direction = tuple(
                    int(round(value / raw_magnitude * 16.0)) for value in raw
                )
                if direction not in self._accel_calibration_bins:
                    self._accel_calibration_bins.add(direction)
                    self._accel_calibration_samples.append(raw)
                orientation_bin = self._orientation_bin(raw)
                if orientation_bin is not None:
                    self._accel_orientation_bins.add(orientation_bin)

            samples = self._accel_calibration_samples
            if samples:
                spans = tuple(
                    max(sample[index] for sample in samples)
                    - min(sample[index] for sample in samples)
                    for index in range(3)
                )
            else:
                spans = (0.0, 0.0, 0.0)
            ready_to_fit = (
                elapsed >= 18.0
                and len(samples) >= 120
                and min(spans) >= 6000.0
                and len(self._accel_orientation_bins)
                >= self.ACCEL_MIN_ORIENTATION_BINS
                and now - self._accel_calibration_last_fit >= 1.0
            )
            if not ready_to_fit and elapsed < 40.0:
                return True
            if not ready_to_fit:
                self._accel_calibration_state = "failed"
                self._accel_calibration_message = (
                    self._accel_calibration_last_error
                    or "insufficient_accelerometer_coverage"
                )
                return True
            self._accel_calibration_last_fit = now
            try:
                bias, matrix, quality = fit_accelerometer_ellipsoid(samples)
            except ValueError as exc:
                self._accel_calibration_last_error = str(exc)
                self._accel_calibration_message = "more_orientations"
                return True
            self._accel_calibration_quality = quality
            self._accel_calibration_result = (bias, matrix, quality)
            self._accel_calibration_state = "success"
            self._accel_calibration_message = "ready_to_save"
            return True

    def start_magnetometer_calibration(self):
        """Begin a guided full-orientation magnetometer calibration."""
        with self._gyro_calibration_lock:
            if self._mag_calibration_result is not None:
                return False
            self._mag_calibration_state = "running"
            self._mag_calibration_message = "move_figure_eight"
            self._mag_calibration_started = time.perf_counter()
            self._mag_calibration_samples = []
            self._mag_orientation_bins = set()
            self._mag_calibration_min = [math.inf, math.inf, math.inf]
            self._mag_calibration_max = [-math.inf, -math.inf, -math.inf]
            self._mag_calibration_last_fit = 0.0
            self._mag_calibration_last_error = ""
        self._gyro_toggle_enabled = False
        self._gyro_smoothed = (0.0, 0.0)
        self._gyro_was_active = False
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        return True

    def get_magnetometer_calibration_status(self):
        with self._gyro_calibration_lock:
            spans = tuple(
                max(0.0, self._mag_calibration_max[index]
                    - self._mag_calibration_min[index])
                for index in range(3)
            )
            elapsed = max(
                0.0, time.perf_counter() - self._mag_calibration_started
            ) if self._mag_calibration_state == "running" else 0.0
            coverage = min(1.0, min(spans) / 60.0) if spans else 0.0
            progress = int(round(95.0 * min(
                coverage,
                elapsed / 12.0,
                len(self._mag_orientation_bins) / self.MAG_MIN_ORIENTATION_BINS,
            )))
            if self._mag_calibration_state == "success":
                progress = 100
            return {
                "state": self._mag_calibration_state,
                "message": self._mag_calibration_message,
                "samples": len(self._mag_calibration_samples),
                "spans": spans,
                "progress": max(0, min(100, progress)),
                "orientation_bins": tuple(sorted(self._mag_orientation_bins)),
                "orientation_coverage": len(self._mag_orientation_bins) / 26.0,
            }

    def consume_magnetometer_calibration_result(self):
        with self._gyro_calibration_lock:
            result = self._mag_calibration_result
            self._mag_calibration_result = None
            return result

    def _process_magnetometer_calibration(self, magnetometer):
        now = time.perf_counter()
        with self._gyro_calibration_lock:
            if self._mag_calibration_state != "running":
                return False
            elapsed = now - self._mag_calibration_started
            if self._magnetometer_is_plausible(magnetometer):
                sample = tuple(float(value) for value in magnetometer)
                self._mag_calibration_samples.append(sample)
                for index in range(3):
                    self._mag_calibration_min[index] = min(
                        self._mag_calibration_min[index], sample[index]
                    )
                    self._mag_calibration_max[index] = max(
                        self._mag_calibration_max[index], sample[index]
                    )
                # Recenter all samples periodically so hard-iron offset does not
                # bias the visual 26-direction coverage. At 125 Hz this refreshes
                # roughly every 64 ms without adding meaningful CPU load.
                if len(self._mag_calibration_samples) % 8 == 0:
                    center = tuple(
                        (self._mag_calibration_min[index]
                         + self._mag_calibration_max[index]) * 0.5
                        for index in range(3)
                    )
                    self._mag_orientation_bins = self._orientation_bins(
                        self._mag_calibration_samples, center
                    )

            spans = tuple(
                self._mag_calibration_max[index]
                - self._mag_calibration_min[index]
                for index in range(3)
            )
            ready_to_fit = (
                elapsed >= 12.0
                and len(self._mag_calibration_samples) >= 300
                and min(spans) >= 60.0
                and len(self._mag_orientation_bins)
                >= self.MAG_MIN_ORIENTATION_BINS
                and now - self._mag_calibration_last_fit >= 0.75
            )
            if not ready_to_fit and elapsed < 30.0:
                return True
            if not ready_to_fit:
                self._mag_calibration_state = "failed"
                self._mag_calibration_message = (
                    self._mag_calibration_last_error
                    or "insufficient_3d_coverage"
                )
                return True
            self._mag_calibration_last_fit = now
            try:
                bias, matrix, quality = fit_magnetometer_ellipsoid(
                    self._mag_calibration_samples
                )
            except ValueError as exc:
                self._mag_calibration_last_error = str(exc)
                self._mag_calibration_message = "more_orientations"
                return True

            self._mag_calibration_result = (bias, matrix, quality)
            self._mag_calibration_state = "success"
            self._mag_calibration_message = "ready_to_save"
            return True

    def _process_gyro_calibration(self, gyroscope, accelerometer):
        now = time.perf_counter()
        raw = tuple(float(value) for value in gyroscope)
        with self._gyro_calibration_lock:
            if self._gyro_calibration_state != "running":
                return False
            if now - self._gyro_calibration_started > 10.0:
                self._gyro_calibration_state = "failed"
                self._gyro_calibration_message = "timeout_or_movement"
                return True

            previous = self._gyro_calibration_last_raw
            self._gyro_calibration_last_raw = raw
            stable = (
                self._gyro_accel_is_plausible(accelerometer)
                and previous is not None
                and max(
                    abs(raw[index] - previous[index]) for index in range(3)
                ) <= 35.0
            )
            if not stable:
                self._gyro_calibration_stable_started = None
                self._gyro_calibration_last_sample_time = None
                self._gyro_calibration_valid_time = 0.0
                self._gyro_calibration_samples = []
                self._gyro_calibration_message = "keep_still"
                return True

            if self._gyro_calibration_stable_started is None:
                self._gyro_calibration_stable_started = now
                self._gyro_calibration_last_sample_time = now
            else:
                sample_dt = max(
                    0.0,
                    min(0.05, now - self._gyro_calibration_last_sample_time),
                )
                self._gyro_calibration_valid_time += sample_dt
                self._gyro_calibration_last_sample_time = now
            self._gyro_calibration_samples.append(raw)
            if (
                self._gyro_calibration_valid_time < 5.0
                or len(self._gyro_calibration_samples) < 150
            ):
                return True

            samples = self._gyro_calibration_samples
            axis_ranges = tuple(
                max(sample[index] for sample in samples)
                - min(sample[index] for sample in samples)
                for index in range(3)
            )
            try:
                bias, quality = gyro_calibration_quality(samples)
            except ValueError:
                self._gyro_calibration_state = "failed"
                self._gyro_calibration_message = "unstable"
                return True
            if max(axis_ranges) > 180.0 or any(
                not math.isfinite(value) or abs(value) > 4096.0
                for value in bias
            ):
                self._gyro_calibration_state = "failed"
                self._gyro_calibration_message = "unstable"
                return True

            self._gyro_calibration_result = bias
            self._gyro_calibration_quality = quality
            self._gyro_calibration_state = "success"
            self._gyro_calibration_message = "ready_to_save"
            return True

    @staticmethod
    def _unit_vector(values):
        vector = tuple(float(value) for value in values)
        magnitude = math.sqrt(sum(value * value for value in vector))
        if not math.isfinite(magnitude) or magnitude <= 1e-9:
            return None
        inverse = 1.0 / magnitude
        return tuple(value * inverse for value in vector)

    def _update_impact_state(self, gyroscope, accelerometer, dt):
        """Latch short impact protection without suppressing gyro output."""
        now = time.perf_counter()
        raw_gyro = tuple(float(value) for value in gyroscope)
        raw_accel = tuple(float(value) for value in accelerometer)
        accel_magnitude = math.sqrt(sum(value * value for value in raw_accel))
        gravity_scale = self._impact_gravity_scale
        if gravity_scale is None:
            gravity_scale = min(
                (4096.0, 16384.0),
                key=lambda scale: abs(accel_magnitude - scale),
            )
            if abs(accel_magnitude - gravity_scale) <= gravity_scale * 0.35:
                self._impact_gravity_scale = gravity_scale
            else:
                self._impact_accel_lp = None
                self._impact_last_gyro_raw = raw_gyro
                return False
        inverse_gravity = 1.0 / gravity_scale
        accel_g = tuple(value * inverse_gravity for value in raw_accel)
        if dt <= 0.0 or dt > 0.10 or not all(map(math.isfinite, accel_g)):
            self._impact_accel_lp = accel_g
            self._impact_last_gyro_raw = raw_gyro
            return False

        previous_accel = self._impact_accel_lp
        alpha = 1.0 - math.exp(-dt / 0.020)
        filtered_accel = accel_g if previous_accel is None else tuple(
            previous_accel[index]
            + (accel_g[index] - previous_accel[index]) * alpha
            for index in range(3)
        )
        previous_gyro = self._impact_last_gyro_raw
        self._impact_accel_lp = filtered_accel
        self._impact_last_gyro_raw = raw_gyro
        if previous_accel is None or previous_gyro is None:
            return False

        jerk = math.sqrt(sum(
            (filtered_accel[index] - previous_accel[index]) ** 2
            for index in range(3)
        )) / dt
        gyro_acceleration = math.sqrt(sum(
            (raw_gyro[index] - previous_gyro[index]) ** 2
            for index in range(3)
        )) / 14.285714 / dt
        magnitude_error = abs(
            math.sqrt(sum(value * value for value in filtered_accel)) - 1.0
        )

        rumble_state = getattr(self, "_rumble_state", None)
        rumble_amplitude = (
            max(float(rumble_state[1]), float(rumble_state[3]))
            if rumble_state is not None and len(rumble_state) >= 4
            else 0.0
        )
        rumble_ratio = min(
            1.0, rumble_amplitude / max(1.0, float(self.max_amplitude))
        )
        threshold_scale = 1.0 + rumble_ratio
        indicators = (
            magnitude_error > 0.35 * threshold_scale,
            jerk > 15.0 * threshold_scale,
            gyro_acceleration > 900.0 * threshold_scale,
        )
        impact = sum(bool(value) for value in indicators) >= 2
        impact = impact or (
            magnitude_error > 0.65 * threshold_scale
            and jerk > 22.0 * threshold_scale
        )
        if impact:
            self._gyro_bias_block_until = max(
                self._gyro_bias_block_until,
                now + self.IMPACT_BIAS_HOLD_SECONDS,
            )
            self._impact_accel_reject_until = max(
                self._impact_accel_reject_until,
                now + self.IMPACT_ACCEL_REJECT_SECONDS,
            )
            self._impact_accel_recover_until = max(
                self._impact_accel_recover_until,
                now + self.IMPACT_ACCEL_RECOVERY_SECONDS,
            )
            self._gyro_stationary_samples = 0
            self._gyro_stationary_started = None
        return impact

    def _update_gyro_bias(self, gyroscope, accelerometer, magnetometer=None):
        """Learn bias only after sustained, orientation-stable stillness."""
        now = time.perf_counter()
        raw = tuple(float(value) for value in gyroscope)
        previous_raw = self._gyro_last_raw
        self._gyro_last_raw = raw
        if now < self._gyro_bias_block_until:
            self._gyro_stationary_samples = 0
            self._gyro_stationary_started = None
            return

        accel_plausible = self._gyro_accel_is_plausible(accelerometer)
        delta_small = (
            previous_raw is not None
            and max(abs(raw[index] - previous_raw[index]) for index in range(3))
            <= 12.0
        )
        residual = max(
            abs(raw[index] - self._gyro_bias[index]) for index in range(3)
        )
        rate_plausible = (
            max(abs(value) for value in raw) <= self.GYRO_INITIAL_ABS_LIMIT
            if self._gyro_bias_samples < self.GYRO_FINAL_SAMPLES
            else residual <= self.GYRO_TRACK_RESIDUAL_LIMIT
        )
        accel_direction = self._unit_vector(accelerometer) if accel_plausible else None
        mag_direction = (
            self._unit_vector(magnetometer)
            if magnetometer is not None
            and self._magnetometer_is_plausible(magnetometer)
            else None
        )
        candidate = accel_direction is not None and delta_small and rate_plausible

        if candidate and self._gyro_stationary_started is None:
            self._gyro_stationary_started = now
            self._gyro_stationary_accel_reference = accel_direction
            self._gyro_stationary_mag_reference = mag_direction
            self._gyro_stationary_samples = 1
            return

        if candidate:
            accel_reference = self._gyro_stationary_accel_reference
            accel_stable = (
                accel_reference is not None
                and sum(
                    accel_reference[index] * accel_direction[index]
                    for index in range(3)
                ) >= math.cos(math.radians(1.5))
            )
            mag_reference = self._gyro_stationary_mag_reference
            mag_stable = (
                mag_reference is None
                or (
                    mag_direction is not None
                    and sum(
                        mag_reference[index] * mag_direction[index]
                        for index in range(3)
                    ) >= math.cos(math.radians(2.0))
                )
            )
            candidate = accel_stable and mag_stable

        if not candidate:
            self._gyro_stationary_samples = 0
            self._gyro_stationary_started = None
            self._gyro_stationary_accel_reference = None
            self._gyro_stationary_mag_reference = None
            return

        self._gyro_stationary_samples += 1
        if (
            now - self._gyro_stationary_started
            < self.GYRO_STATIONARY_SETTLE_SECONDS
            or self._gyro_stationary_samples < 8
        ):
            return

        if self._gyro_bias_samples < self.GYRO_FINAL_SAMPLES:
            self._gyro_bias_samples += 1
            weight = 1.0 / self._gyro_bias_samples
            for index in range(3):
                self._gyro_bias[index] += (
                    raw[index] - self._gyro_bias[index]
                ) * weight
            if self._gyro_bias_samples == self.GYRO_FINAL_SAMPLES:
                self._gyro_bias_anchor = list(self._gyro_bias)
            return

        if self._gyro_bias_anchor is None:
            self._gyro_bias_anchor = list(self._gyro_bias)
        if residual <= self.GYRO_TRACK_RESIDUAL_LIMIT:
            for index in range(3):
                proposed = self._gyro_bias[index] + (
                    raw[index] - self._gyro_bias[index]
                ) * 0.002
                lower = self._gyro_bias_anchor[index] - self.GYRO_TRACK_MAX_DRIFT
                upper = self._gyro_bias_anchor[index] + self.GYRO_TRACK_MAX_DRIFT
                self._gyro_bias[index] = max(lower, min(upper, proposed))
    @staticmethod
    def _wrap_degrees(value):
        """Return the shortest signed representation of an angle."""
        return (float(value) + 180.0) % 360.0 - 180.0

    @staticmethod
    def _quaternion_conjugate(quaternion):
        w, x, y, z = (float(value) for value in quaternion)
        return (w, -x, -y, -z)

    @staticmethod
    def _quaternion_multiply(left, right):
        lw, lx, ly, lz = (float(value) for value in left)
        rw, rx, ry, rz = (float(value) for value in right)
        return (
            lw * rw - lx * rx - ly * ry - lz * rz,
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
        )

    @classmethod
    def _relative_orientation_from_quaternions(cls, current, neutral):
        """Return relative (yaw, -roll) without subtracting absolute Euler angles."""
        relative = cls._quaternion_multiply(
            cls._quaternion_conjugate(neutral), current
        )
        norm = math.sqrt(sum(value * value for value in relative))
        if norm <= 1e-9 or not math.isfinite(norm):
            return None
        relative = np.asarray(
            [value / norm for value in relative], dtype=np.float64
        )
        try:
            euler = imufusion.Quaternion(relative).to_euler()
        except (TypeError, ValueError, RuntimeError):
            return None
        if len(euler) < 3:
            return None
        return (
            cls._wrap_degrees(float(euler[2])),
            cls._wrap_degrees(-float(euler[0])),
        )

    @staticmethod
    def _tilt_axes_from_orientation(orientation, neutral, dual_axis):
        """Map fused roll/pitch to virtual-stick X/Y axes.

        Steering left/right is controller roll and therefore virtual-stick X.
        Forward/back tilt is controller pitch and is the optional stick Y.
        """
        horizontal = -XInputController._wrap_degrees(
            orientation[0] - neutral[0]
        )
        vertical = (
            -XInputController._wrap_degrees(
                orientation[1] - neutral[1]
            )
            if dual_axis
            else 0.0
        )
        return horizontal, vertical

    @classmethod
    def _tilt_orientation_from_accel(cls, accelerometer):
        """Return absolute roll/pitch from gravity, or None if unreliable."""
        if not cls._gyro_accel_is_plausible(accelerometer):
            return None
        return cls._orientation_from_gravity_values(accelerometer)

    @classmethod
    def _orientation_from_gravity_values(cls, accelerometer):
        accel_x, accel_y, accel_z = (
            float(value) for value in accelerometer
        )
        return (
            cls._wrap_degrees(
                math.degrees(math.atan2(accel_z, -accel_y))
            ),
            cls._wrap_degrees(
                math.degrees(
                    math.atan2(
                        -accel_x,
                        math.hypot(accel_z, accel_y),
                    )
                )
            ),
        )

    @staticmethod
    def _magnetometer_is_plausible(magnetometer):
        try:
            values = tuple(float(value) for value in magnetometer)
        except (TypeError, ValueError):
            return False
        if len(values) != 3 or not all(math.isfinite(value) for value in values):
            return False
        magnitude = math.sqrt(sum(value * value for value in values))
        return 1.0 <= magnitude <= 100000.0

    def _correct_magnetometer(self, magnetometer):
        """Apply full ellipsoid calibration or a legacy diagonal profile."""
        if not self._magnetometer_is_plausible(magnetometer):
            return None
        raw_x = float(magnetometer[0]) - self._mag_bias[0]
        raw_y = float(magnetometer[1]) - self._mag_bias[1]
        raw_z = float(magnetometer[2]) - self._mag_bias[2]
        if getattr(self, "_mag_matrix", None) is not None:
            matrix = self._mag_matrix
            corrected = (
                float(matrix[0][0]) * raw_x
                + float(matrix[0][1]) * raw_y
                + float(matrix[0][2]) * raw_z,
                float(matrix[1][0]) * raw_x
                + float(matrix[1][1]) * raw_y
                + float(matrix[1][2]) * raw_z,
                float(matrix[2][0]) * raw_x
                + float(matrix[2][1]) * raw_y
                + float(matrix[2][2]) * raw_z,
            )
            if not all(map(math.isfinite, corrected)):
                return None
            return corrected
        scale = getattr(self, "_mag_scale", (1.0, 1.0, 1.0))
        return tuple(
            value * float(scale[index])
            for index, value in enumerate((raw_x, raw_y, raw_z))
        )

    def _magnetic_field_is_stable(self, corrected):
        """Reject field-strength disturbances before they can pull the AHRS."""
        magnitude = math.sqrt(sum(value * value for value in corrected))
        if not math.isfinite(magnitude) or magnitude <= 1e-9:
            self._mag_field_valid = False
            return False
        reference = getattr(self, "_mag_field_reference", None)
        if reference is None or reference <= 1e-9:
            self._mag_field_reference = magnitude
            self._mag_field_valid = True
            return True
        ratio = magnitude / reference
        stable = 0.70 <= ratio <= 1.30
        self._mag_field_valid = stable
        if stable:
            # Very slow learning follows environmental scale without accepting
            # a sudden magnet or powered-device disturbance as the new normal.
            self._mag_field_reference += (magnitude - reference) * 0.001
        return stable

    @classmethod
    def _magnetic_heading_from_corrected(cls, accelerometer, corrected_mag):
        """Return tilt-compensated magnetic yaw in the AHRS sensor frame."""
        accel_x, accel_y, accel_z = (
            float(value) for value in accelerometer
        )
        mag_x, mag_y, mag_z = (
            float(corrected_mag[0]),
            float(corrected_mag[2]),
            float(corrected_mag[1]),
        )
        roll = math.atan2(accel_y, accel_z)
        pitch = math.atan2(-accel_x, math.hypot(accel_y, accel_z))
        horizontal_x = mag_x * math.cos(pitch) + mag_z * math.sin(pitch)
        horizontal_y = (
            mag_x * math.sin(roll) * math.sin(pitch)
            + mag_y * math.cos(roll)
            - mag_z * math.sin(roll) * math.cos(pitch)
        )
        if not math.isfinite(horizontal_x) or not math.isfinite(horizontal_y):
            return None
        if math.hypot(horizontal_x, horizontal_y) < 1e-6:
            return None
        return cls._wrap_degrees(math.degrees(math.atan2(-horizontal_y, horizontal_x)))

    @staticmethod
    def _rotate_vector_around_axis(vector, axis, angle_degrees, output):
        """Apply a world-yaw-equivalent 3D rotation around current gravity."""
        axis_x, axis_y, axis_z = (float(value) for value in axis)
        axis_magnitude = math.sqrt(
            axis_x * axis_x + axis_y * axis_y + axis_z * axis_z
        )
        if not math.isfinite(axis_magnitude) or axis_magnitude <= 1e-9:
            return False
        axis_x /= axis_magnitude
        axis_y /= axis_magnitude
        axis_z /= axis_magnitude
        value_x, value_y, value_z = (float(value) for value in vector)
        radians = math.radians(float(angle_degrees))
        cosine = math.cos(radians)
        sine = math.sin(radians)
        dot = axis_x * value_x + axis_y * value_y + axis_z * value_z
        output[0] = (
            value_x * cosine
            + (axis_y * value_z - axis_z * value_y) * sine
            + axis_x * dot * (1.0 - cosine)
        )
        output[1] = (
            value_y * cosine
            + (axis_z * value_x - axis_x * value_z) * sine
            + axis_y * dot * (1.0 - cosine)
        )
        output[2] = (
            value_z * cosine
            + (axis_x * value_y - axis_y * value_x) * sine
            + axis_z * dot * (1.0 - cosine)
        )
        return all(math.isfinite(float(value)) for value in output)

    def _current_fusion_heading(self):
        try:
            euler = self._ahrs.quaternion.to_euler()
            heading = float(euler[2])
        except (IndexError, TypeError, ValueError, RuntimeError):
            return None
        return self._wrap_degrees(heading) if math.isfinite(heading) else None

    def _update_magnetic_reference_candidate(
        self, corrected_mag, accelerometer, angular_speed, now
    ):
        """Accept a replacement field only after stable world-relative yaw."""
        magnetic_heading = self._magnetic_heading_from_corrected(
            accelerometer, corrected_mag
        )
        gyro_heading = self._current_fusion_heading()
        magnitude = math.sqrt(sum(value * value for value in corrected_mag))
        direction = (
            None if magnetic_heading is None or gyro_heading is None
            else self._wrap_degrees(magnetic_heading - gyro_heading)
        )
        if (
            not math.isfinite(magnitude)
            or magnitude <= 1e-9
            or direction is None
            or angular_speed > self.MAG_REFERENCE_MAX_ANGULAR_SPEED_DPS
        ):
            self._reset_magnetic_reference_candidate()
            return False

        candidate_magnitude = self._mag_candidate_magnitude
        candidate_direction = self._mag_candidate_direction
        if candidate_magnitude is None or candidate_direction is None:
            self._mag_candidate_started = now
            self._mag_candidate_samples = 1
            self._mag_candidate_magnitude = magnitude
            self._mag_candidate_direction = direction
            self._mag_candidate_max_magnitude_ratio = 0.0
            self._mag_candidate_max_direction_delta = 0.0
            self._mag_reference_state = "CANDIDATE"
            return False

        magnitude_ratio = abs(magnitude - candidate_magnitude) / candidate_magnitude
        direction_delta = abs(self._wrap_degrees(direction - candidate_direction))
        if (
            magnitude_ratio > self.MAG_REFERENCE_CANDIDATE_MAGNITUDE_RATIO
            or direction_delta > self.MAG_REFERENCE_CANDIDATE_DIRECTION_DEGREES
        ):
            self._reset_magnetic_reference_candidate()
            return self._update_magnetic_reference_candidate(
                corrected_mag, accelerometer, angular_speed, now
            )
        self._mag_candidate_samples += 1
        self._mag_candidate_max_magnitude_ratio = max(
            self._mag_candidate_max_magnitude_ratio, magnitude_ratio
        )
        self._mag_candidate_max_direction_delta = max(
            self._mag_candidate_max_direction_delta, direction_delta
        )
        # Low-pass only the candidate; the accepted magnetic reference remains
        # immutable until a later reject/timeout.
        self._mag_candidate_magnitude += (
            magnitude - self._mag_candidate_magnitude
        ) * 0.05
        self._mag_candidate_direction = self._wrap_degrees(
            self._mag_candidate_direction
            + self._wrap_degrees(direction - self._mag_candidate_direction) * 0.05
        )
        if (
            now - self._mag_candidate_started
            < self.MAG_REFERENCE_CANDIDATE_SECONDS
            or self._mag_candidate_samples
            < self.MAG_REFERENCE_CANDIDATE_MIN_SAMPLES
        ):
            return False

        self._mag_heading_offset_degrees = self._wrap_degrees(
            gyro_heading - magnetic_heading
        )
        self._mag_heading_transform_valid = True
        self._mag_field_reference = self._mag_candidate_magnitude
        self._mag_field_valid = True
        self._reset_magnetic_reference_candidate()
        self._mag_reference_state = "RECOVERING"
        return True

    def _absolute_steering_orientation(self, accelerometer, magnetometer):
        """Return direct calibrated (magnetic yaw, gravity pitch)."""
        corrected_accel = self._correct_accelerometer(accelerometer)
        if corrected_accel is None or not self._magnetometer_is_plausible(magnetometer):
            return None

        raw_mag = self._correct_magnetometer(magnetometer)
        if raw_mag is None:
            return None
        heading = self._magnetic_heading_from_corrected(corrected_accel, raw_mag)
        if heading is None:
            return None
        roll = math.atan2(float(corrected_accel[1]), float(corrected_accel[2]))
        return heading, self._wrap_degrees(-math.degrees(roll))

    def _update_nine_axis_orientation(
        self, gyroscope, accelerometer, magnetometer, dt
    ):
        """Return magnetometer-anchored (yaw, pitch), or None without 9-axis data."""
        accel = self._correct_accelerometer(
            accelerometer, self._fusion_accel
        )
        if dt <= 0.0 or accel is None:
            return self._nine_axis_orientation if self._nine_axis_has_magnetometer else None

        gyro = self._fusion_gyro
        gyro_scale = 1.0 / 14.285714
        gyro[0] = (float(gyroscope[0]) - self._gyro_bias[0]) * gyro_scale
        gyro[1] = (float(gyroscope[1]) - self._gyro_bias[1]) * gyro_scale
        gyro[2] = (float(gyroscope[2]) - self._gyro_bias[2]) * gyro_scale
        # Blend toward predicted gravity during normal high acceleration and
        # force it briefly after a detected impact. Gyro/mouse output continues.
        gravity = self._ahrs.gravity
        gravity_x = float(gravity[0])
        gravity_y = float(gravity[1])
        gravity_z = float(gravity[2])
        gravity_magnitude = math.sqrt(
            gravity_x * gravity_x
            + gravity_y * gravity_y
            + gravity_z * gravity_z
        )
        accel_magnitude = math.sqrt(
            float(accel[0]) * float(accel[0])
            + float(accel[1]) * float(accel[1])
            + float(accel[2]) * float(accel[2])
        )
        angular_speed = None
        blend = 0.0
        accel_suppression = getattr(self, "gyro_accel_suppression", 0.0)
        if (
            accel_suppression > 0.0
            and 0.5 <= gravity_magnitude <= 1.5
            and accel_magnitude > 1e-9
        ):
            angular_speed = math.sqrt(
                float(gyro[0]) * float(gyro[0])
                + float(gyro[1]) * float(gyro[1])
                + float(gyro[2]) * float(gyro[2])
            )
            speed_ratio = angular_speed / 30.0
            speed_factor = speed_ratio * speed_ratio / (1.0 + speed_ratio * speed_ratio)
            magnitude_factor = min(1.0, abs(accel_magnitude - 1.0) / 0.12)
            blend = accel_suppression * max(speed_factor, magnitude_factor)

        now = time.perf_counter()
        if now < self._impact_accel_reject_until:
            impact_blend = 1.0
        elif now < self._impact_accel_recover_until:
            recovery_span = max(
                1e-6,
                self._impact_accel_recover_until - self._impact_accel_reject_until,
            )
            impact_blend = (
                self._impact_accel_recover_until - now
            ) / recovery_span
        else:
            impact_blend = 0.0
        blend = max(blend, impact_blend)
        if blend > 0.0 and 0.5 <= gravity_magnitude <= 1.5:
            accel_weight = 1.0 - blend
            accel[0] = float(accel[0]) * accel_weight + gravity_x * blend
            accel[1] = float(accel[1]) * accel_weight + gravity_y * blend
            accel[2] = float(accel[2]) * accel_weight + gravity_z * blend
        corrected_mag = self._correct_magnetometer(magnetometer)
        magnetometer_valid = (
            corrected_mag is not None
            and self._magnetic_field_is_stable(corrected_mag)
        )
        use_magnetometer = False
        reference_state = self._mag_reference_state
        if reference_state in ("REJECTED", "CANDIDATE"):
            if corrected_mag is None:
                self._reset_magnetic_reference_candidate()
                self._mag_reference_state = "REJECTED"
            else:
                if angular_speed is None:
                    angular_speed = math.sqrt(
                        float(gyro[0]) * float(gyro[0])
                        + float(gyro[1]) * float(gyro[1])
                        + float(gyro[2]) * float(gyro[2])
                    )
                promoted = self._update_magnetic_reference_candidate(
                    corrected_mag, accel, angular_speed, now
                )
                if promoted:
                    # Promotion atomically replaces only the field-strength
                    # reference.  The calibration and AHRS keep their existing
                    # instances, so the following recovery remains gradual.
                    self._mag_last_valid_time = now
                    self._mag_recovery_started = now
                    self._mag_recovery_accumulator = 0.0
                    self._nine_axis_has_magnetometer = False
        elif magnetometer_valid:
            previous_valid = self._mag_last_valid_time
            if (
                previous_valid is None
                or now - previous_valid > self.MAGNETOMETER_TIMEOUT_SECONDS
            ):
                self._mag_recovery_started = now
                self._mag_recovery_accumulator = 0.0
                self._nine_axis_has_magnetometer = False
            self._mag_last_valid_time = now
            if self._mag_recovery_started is None:
                self._mag_recovery_started = now
            recovery_weight = min(
                1.0,
                max(0.0, now - self._mag_recovery_started)
                / self.MAGNETOMETER_RECOVERY_SECONDS,
            )
            if recovery_weight >= 1.0:
                use_magnetometer = True
            else:
                # Gradually increase how often magnetic correction is applied.
                # This avoids a heading snap while keeping every AHRS step valid.
                self._mag_recovery_accumulator += recovery_weight
                if self._mag_recovery_accumulator >= 1.0:
                    self._mag_recovery_accumulator -= 1.0
                    use_magnetometer = True
            if (
                self._mag_reference_state == "RECOVERING"
                and recovery_weight >= 1.0
            ):
                self._mag_reference_state = "NORMAL"
        elif (
            self._mag_last_valid_time is None
            or now - self._mag_last_valid_time
            > self.MAGNETOMETER_TIMEOUT_SECONDS
        ):
            self._mag_recovery_started = None
            self._mag_recovery_accumulator = 0.0
            self._nine_axis_has_magnetometer = False
            self._reset_magnetic_reference_candidate()
            self._mag_reference_state = "REJECTED"

        try:
            if use_magnetometer:
                # Align the magnetic package frame with the controller's
                # accelerometer/gyro frame before 9-axis fusion.  A promoted
                # local magnetic environment is rotated around gravity here,
                # before AHRS feedback, never as an Euler-output workaround.
                mag = self._fusion_mag
                mag[0] = corrected_mag[0]
                mag[1] = corrected_mag[2]
                mag[2] = corrected_mag[1]
                if self._mag_heading_transform_valid:
                    self._rotate_vector_around_axis(
                        mag, gravity, -self._mag_heading_offset_degrees, mag
                    )
                self._ahrs.update(gyro, accel, mag, float(min(dt, 0.05)))
                self._nine_axis_has_magnetometer = True
            else:
                self._ahrs.update_no_magnetometer(
                    gyro, accel, float(min(dt, 0.05))
                )
        except (TypeError, ValueError, RuntimeError):
            return self._nine_axis_orientation if self._nine_axis_has_magnetometer else None

        euler = self._ahrs.quaternion.to_euler()
        if len(euler) < 3 or not all(math.isfinite(float(value)) for value in euler):
            return self._nine_axis_orientation if self._nine_axis_has_magnetometer else None
        quaternion = self._ahrs.quaternion
        self._nine_axis_quaternion = tuple(
            float(value) for value in quaternion.wxyz
        )
        self._nine_axis_orientation = (
            self._wrap_degrees(float(euler[2])),
            self._wrap_degrees(-float(euler[0])),
        )
        return self._nine_axis_orientation if self._nine_axis_has_magnetometer else None

    def _update_tilt_orientation(self, gyroscope, accelerometer, dt):
        """Track roll/pitch with gyro response and accelerometer drift correction."""
        if dt <= 0.0:
            return self._tilt_orientation

        # Native Switch 2 Pro IMU order is pitch, -yaw, roll.  Keep the
        # complementary filter in the same physical frame as the gravity
        # angles below; feeding yaw into pitch causes rapid neutral drift.
        raw_pitch, _raw_yaw, raw_roll = (
            float(value) for value in gyroscope
        )
        pitch_rate = (raw_pitch - self._gyro_bias[0]) / 14.285714
        roll_rate = (raw_roll - self._gyro_bias[2]) / 14.285714

        if self._tilt_orientation is None:
            predicted_roll = 0.0
            predicted_pitch = 0.0
        else:
            predicted_roll = self._tilt_orientation[0] + roll_rate * dt
            predicted_pitch = self._tilt_orientation[1] + pitch_rate * dt

        corrected_accel = self._correct_accelerometer(accelerometer)
        accel_orientation = (
            self._orientation_from_gravity_values(corrected_accel)
            if corrected_accel is not None
            else None
        )
        if accel_orientation is not None:
            accel_roll, accel_pitch = accel_orientation
            if self._tilt_orientation is None:
                predicted_roll = accel_roll
                predicted_pitch = accel_pitch
            else:
                # A slow gravity correction preserves quick gyro response while
                # preventing long-term roll/pitch drift.  It is time based, so
                # BLE and ESP32 report-rate differences do not change the feel.
                accel_magnitude = math.sqrt(
                    sum(
                        float(value) * float(value)
                        for value in accelerometer
                    )
                )
                nominal_gravity = min(
                    (4096.0, 16384.0),
                    key=lambda scale: abs(accel_magnitude - scale),
                )
                magnitude_error = abs(
                    accel_magnitude - nominal_gravity
                ) / nominal_gravity
                magnitude_confidence = max(
                    0.0, 1.0 - magnitude_error / 0.12
                )
                # A large orientation error must not suppress gravity recovery:
                # that made an over-range turn take many seconds to return to
                # its original center.  During motion, trust gyro response and
                # correct gently; once rotation stops, converge quickly to the
                # absolute gravity angle.
                angular_speed = math.hypot(roll_rate, pitch_rate)
                motion_ratio = min(1.0, angular_speed / 10.0)
                correction_time = 0.15 + 1.35 * motion_ratio
                accel_confidence = (
                    magnitude_confidence * magnitude_confidence
                )
                correction = (
                    1.0 - math.exp(-dt / correction_time)
                ) * accel_confidence
                predicted_roll += self._wrap_degrees(
                    accel_roll - predicted_roll
                ) * correction
                predicted_pitch += self._wrap_degrees(
                    accel_pitch - predicted_pitch
                ) * correction
        elif self._tilt_orientation is None:
            return None

        self._tilt_orientation = (
            self._wrap_degrees(predicted_roll),
            self._wrap_degrees(predicted_pitch),
        )
        return self._tilt_orientation

    def _gravity_aware_aim_axes(self, gyroscope, dt):
        """Project gyro rates into gravity-aligned player-space aiming axes."""
        gyro_scale = 1.0 / 14.285714
        rate_x = (float(gyroscope[0]) - self._gyro_bias[0]) * gyro_scale
        rate_y = (float(gyroscope[1]) - self._gyro_bias[1]) * gyro_scale
        rate_z = (float(gyroscope[2]) - self._gyro_bias[2]) * gyro_scale
        legacy = (-rate_z, rate_x)
        if not self.gyro_player_space:
            self._aim_gravity_sign = None
            self._aim_pose_ready_since = None
            self._aim_player_space_blend = 0.0
            return legacy

        # Each Hold/Toggle activation begins on the familiar fixed axes. A valid
        # pose is then accepted and blended in, preventing an edge-on start from
        # selecting an arbitrary hemisphere or causing a one-frame axis jump.
        if not self._gyro_was_active:
            self._aim_gravity_sign = None
            self._aim_pose_ready_since = None
            self._aim_player_space_blend = 0.0
        if self._nine_axis_quaternion is None:
            return legacy

        gravity = self._ahrs.gravity
        try:
            gravity_x = float(gravity[0])
            gravity_y = float(gravity[1])
            gravity_z = float(gravity[2])
        except (IndexError, TypeError, ValueError):
            return legacy
        magnitude_squared = (
            gravity_x * gravity_x
            + gravity_y * gravity_y
            + gravity_z * gravity_z
        )
        if (
            not math.isfinite(magnitude_squared)
            or not 0.25 <= magnitude_squared <= 2.25
        ):
            return legacy
        inverse_magnitude = 1.0 / math.sqrt(magnitude_squared)
        gravity_x *= inverse_magnitude
        gravity_y *= inverse_magnitude
        gravity_z *= inverse_magnitude
        now = time.perf_counter()

        if self._aim_gravity_sign is None:
            if abs(gravity_z) < 0.25:
                self._aim_pose_ready_since = None
                return legacy
            if self._aim_pose_ready_since is None:
                self._aim_pose_ready_since = now
                return legacy
            if now - self._aim_pose_ready_since < self.AIM_POSE_SETTLE_SECONDS:
                return legacy
            self._aim_gravity_sign = 1.0 if gravity_z >= 0.0 else -1.0
        gravity_sign = self._aim_gravity_sign
        gravity_x *= gravity_sign
        gravity_y *= gravity_sign
        gravity_z *= gravity_sign

        # Project the controller X axis onto the plane perpendicular to
        # gravity.  Scalar math avoids allocating three NumPy arrays for every
        # 250 Hz report while preserving the original vector calculation.
        vertical_x = 1.0 - gravity_x * gravity_x
        vertical_y = -gravity_x * gravity_y
        vertical_z = -gravity_x * gravity_z
        vertical_norm = math.sqrt(
            vertical_x * vertical_x
            + vertical_y * vertical_y
            + vertical_z * vertical_z
        )
        if vertical_norm <= 0.15:
            return legacy
        inverse_vertical_norm = 1.0 / vertical_norm
        vertical_x *= inverse_vertical_norm
        vertical_y *= inverse_vertical_norm
        vertical_z *= inverse_vertical_norm
        transformed = (
            -(
                rate_x * gravity_x
                + rate_y * gravity_y
                + rate_z * gravity_z
            ),
            (
                rate_x * vertical_x
                + rate_y * vertical_y
                + rate_z * vertical_z
            ),
        )

        blend_alpha = 1.0 - math.exp(
            -max(0.0, float(dt)) / self.AIM_BLEND_SECONDS
        )
        self._aim_player_space_blend += (
            1.0 - self._aim_player_space_blend
        ) * blend_alpha
        singularity_confidence = max(
            0.0, min(1.0, (vertical_norm - 0.15) / 0.25)
        )
        blend = self._aim_player_space_blend * singularity_confidence
        return (
            legacy[0] + (transformed[0] - legacy[0]) * blend,
            legacy[1] + (transformed[1] - legacy[1]) * blend,
        )
    def reset_tilt_neutral(self):
        """Use the next active Tilt sample as the new neutral pose."""
        if self.gyro_motion_mode != "TILT" or self.gyro_target == "MOUSE":
            return False
        self._gyro_was_active = False
        self._tilt_neutral = None
        self._tilt_neutral_quaternion = None
        self._gyro_smoothed = (0.0, 0.0)
        return True

    def _get_gyro_output(self, state, dt):
        """Return (stick_x, stick_y, mouse_dx, mouse_dy) for this report."""
        trigger_states = []
        for button in self.gyro_activation_buttons:
            mask = SWITCH_BUTTONS.get(button)
            pressed = bool(mask is not None and state.buttons & mask)
            trigger_states.append(pressed)
        if self.gyro_activation_match == "ALL":
            trigger_pressed = bool(trigger_states) and all(trigger_states)
        else:
            trigger_pressed = any(trigger_states)
        rising_edge = trigger_pressed and not self._gyro_trigger_was_pressed
        if self.gyro_activation_mode == "TOGGLE" and rising_edge:
            self._gyro_toggle_enabled = not self._gyro_toggle_enabled
        self._gyro_trigger_was_pressed = trigger_pressed

        if self.gyro_activation_mode == "OFF":
            active = False
            self._gyro_toggle_enabled = False
        elif self.gyro_activation_mode == "HOLD":
            active = trigger_pressed
        else:
            active = self._gyro_toggle_enabled
        self._test_gyro_active = bool(active)
        recenter_mask = SWITCH_BUTTONS.get(self.gyro_tilt_recenter_button)
        recenter_pressed = bool(
            recenter_mask is not None and state.buttons & recenter_mask
        )
        recenter_rising_edge = (
            recenter_pressed and not self._tilt_recenter_was_pressed
        )
        self._tilt_recenter_was_pressed = recenter_pressed
        if self.gyro_motion_mode == "TILT" and recenter_rising_edge:
            self.reset_tilt_neutral()
        stabilization_button_state = 0
        for button in getattr(self, "gyro_stabilization_buttons", ()):
            mask = SWITCH_BUTTONS.get(button)
            if mask is not None and state.buttons & mask:
                stabilization_button_state |= mask
        stabilization_changed = stabilization_button_state != getattr(
            self, "_gyro_stabilization_button_state", 0
        )
        self._gyro_stabilization_button_state = stabilization_button_state
        button_guard_triggered = should_freeze_gyro_output(
            self.gyro_activation_mode,
            getattr(self, "gyro_button_freeze_ms", 0.0),
            stabilization_changed,
        )
        use_spike_guard = (
            self.gyro_motion_mode == "CENTER"
            and self.gyro_button_stabilization_mode == "SPIKE"
            and self.gyro_button_freeze_ms > 0.0
            and bool(self.gyro_stabilization_buttons)
        )
        if button_guard_triggered and not use_spike_guard:
            self._gyro_freeze_until = max(
                getattr(self, "_gyro_freeze_until", 0.0),
                time.perf_counter()
                + getattr(self, "gyro_button_freeze_ms", 0.0) / 1000.0,
            )
        gyroscope = getattr(state, "gyroscope", (0, 0, 0))
        accelerometer = getattr(state, "accelerometer", (0, 0, 0))
        magnetometer = getattr(state, "magnetometer", (0, 0, 0))
        self._update_impact_state(gyroscope, accelerometer, dt)
        if self._process_accelerometer_calibration(accelerometer, gyroscope):
            self._gyro_smoothed = (0.0, 0.0)
            self._gyro_was_active = False
            self._tilt_neutral = None
            self._tilt_neutral_quaternion = None
            return 0.0, 0.0, 0.0, 0.0
        if self._process_magnetometer_calibration(magnetometer):
            self._gyro_smoothed = (0.0, 0.0)
            self._gyro_was_active = False
            self._tilt_neutral = None
            self._tilt_neutral_quaternion = None
            return 0.0, 0.0, 0.0, 0.0
        if self._process_gyro_calibration(gyroscope, accelerometer):
            self._gyro_smoothed = (0.0, 0.0)
            self._gyro_was_active = False
            self._tilt_neutral = None
            self._tilt_neutral_quaternion = None
            return 0.0, 0.0, 0.0, 0.0
        # Tilt uses full attitude directly. Center/mouse keeps low-latency angular
        # velocity output, but runs AHRS to rotate those rates into player space.
        tilt_tracking_enabled = (
            self.gyro_activation_mode != "OFF"
            and self.gyro_motion_mode == "TILT"
            and self.gyro_target != "MOUSE"
        )
        player_space_tracking_enabled = (
            self.gyro_activation_mode != "OFF"
            and self.gyro_motion_mode == "CENTER"
            and self.gyro_player_space
        )
        nine_axis_orientation = None
        if tilt_tracking_enabled or player_space_tracking_enabled:
            nine_axis_orientation = self._update_nine_axis_orientation(
                gyroscope, accelerometer, magnetometer, dt
            )
        if not active:
            self._update_gyro_bias(gyroscope, accelerometer, magnetometer)
            if tilt_tracking_enabled:
                self._update_tilt_orientation(gyroscope, accelerometer, dt)
            self._gyro_smoothed = (0.0, 0.0)
            self._gyro_was_active = False
            self._gyro_motion_envelope = 0.0
            self._tilt_neutral = None
            self._tilt_neutral_quaternion = None
            return 0.0, 0.0, 0.0, 0.0
        # If the user is already holding/toggling the activation button when the
        # connector starts, still allow a stationary controller to establish its
        # initial center. Otherwise that session could remain at zero forever.
        if self._gyro_bias_samples < self.GYRO_USABLE_SAMPLES:
            self._update_gyro_bias(gyroscope, accelerometer, magnetometer)
            if tilt_tracking_enabled:
                self._update_tilt_orientation(gyroscope, accelerometer, dt)
            self._gyro_smoothed = (0.0, 0.0)
            self._gyro_was_active = False
            return 0.0, 0.0, 0.0, 0.0
        if dt <= 0.0:
            return 0.0, 0.0, 0.0, 0.0
        if time.perf_counter() < getattr(self, "_gyro_freeze_until", 0.0):
            self._gyro_smoothed = (0.0, 0.0)
            return 0.0, 0.0, 0.0, 0.0

        if self.gyro_motion_mode == "TILT" and self.gyro_target != "MOUSE":
            # Use one consistent 9-axis attitude for both axes: magnetic yaw
            # drives steering X, gravity-stabilized roll drives optional Y.
            orientation = nine_axis_orientation
            if orientation is None:
                orientation = self._update_tilt_orientation(
                    gyroscope, accelerometer, dt
                )
            if orientation is None:
                self._gyro_was_active = True
                self._gyro_smoothed = (0.0, 0.0)
                return 0.0, 0.0, 0.0, 0.0
            current_quaternion = self._nine_axis_quaternion
            if (
                not self._gyro_was_active
                or self._tilt_neutral is None
                or (
                    current_quaternion is not None
                    and self._tilt_neutral_quaternion is None
                )
            ):
                # Each Hold press / Toggle enable defines a comfortable neutral
                # without overwriting the persistent gyro zero-bias calibration.
                self._tilt_neutral = orientation
                self._tilt_neutral_quaternion = current_quaternion
                self._gyro_smoothed = (0.0, 0.0)
            relative_orientation = None
            if (
                current_quaternion is not None
                and self._tilt_neutral_quaternion is not None
            ):
                relative_orientation = self._relative_orientation_from_quaternions(
                    current_quaternion, self._tilt_neutral_quaternion
                )
            if relative_orientation is not None:
                horizontal = -relative_orientation[0]
                vertical = (
                    -relative_orientation[1]
                    if self.gyro_tilt_axis == "DUAL"
                    else 0.0
                )
            else:
                horizontal, vertical = self._tilt_axes_from_orientation(
                    orientation,
                    self._tilt_neutral,
                    self.gyro_tilt_axis == "DUAL",
                )
        else:
            horizontal, vertical = self._gravity_aware_aim_axes(gyroscope, dt)
            if use_spike_guard:
                horizontal, vertical = self._guard_gyro_button_spike(
                    horizontal, vertical, dt, button_guard_triggered
                )
        if self.gyro_motion_mode == "TILT":
            horizontal = _soft_deadzone(horizontal, self.gyro_tilt_deadzone)
            vertical = _soft_deadzone(vertical, self.gyro_tilt_deadzone)
            self._gyro_motion_envelope = 0.0
        else:
            motion_speed = math.hypot(horizontal, vertical)
            time_constant = (
                0.035
                if motion_speed > getattr(self, "_gyro_motion_envelope", 0.0)
                else 0.120
            )
            envelope_alpha = 1.0 - math.exp(-dt / time_constant)
            self._gyro_motion_envelope = getattr(
                self, "_gyro_motion_envelope", 0.0
            ) + (
                motion_speed - getattr(self, "_gyro_motion_envelope", 0.0)
            ) * envelope_alpha
            active_deadzone = _adaptive_gyro_deadzone(
                self.gyro_deadzone,
                self._gyro_motion_envelope,
                getattr(self, "gyro_adaptive_deadzone", 0.0),
            )
            if motion_speed <= active_deadzone:
                horizontal = vertical = 0.0
            else:
                scale = (motion_speed - active_deadzone) / motion_speed
                horizontal *= scale
                vertical *= scale
        horizontal *= self.gyro_x_ratio
        vertical *= self.gyro_y_ratio
        if self.gyro_invert_x:
            horizontal = -horizontal
        if self.gyro_invert_y:
            vertical = -vertical

        if self.gyro_motion_mode == "TILT" and self.gyro_target != "MOUSE":
            # Bound the command before it enters the smoothing state.  This
            # prevents rotations beyond the configured maximum from creating
            # a hidden over-range value that takes time to unwind on return.
            tilt_range = max(
                1.0, self.gyro_tilt_max_angle - self.gyro_tilt_deadzone
            )
            target_side = (
                "left" if self.gyro_target == "LEFT_STICK" else "right"
            )
            bounded_x, bounded_y = _clamp_vector_to_shape(
                horizontal / tilt_range,
                vertical / tilt_range,
                self.stick_output_shape[target_side],
            )
            horizontal = bounded_x * tilt_range
            vertical = bounded_y * tilt_range

        active_smoothing_ms = (
            self.gyro_tilt_smoothing_ms
            if self.gyro_motion_mode == "TILT"
            else _adaptive_gyro_smoothing_ms(
                self.gyro_smoothing_ms,
                math.hypot(horizontal, vertical),
            )
        )
        if active_smoothing_ms <= 0.0:
            smoothed_x, smoothed_y = horizontal, vertical
        else:
            alpha = 1.0 - math.exp(
                -dt / max(0.001, active_smoothing_ms / 1000.0)
            )
            previous_x, previous_y = self._gyro_smoothed
            smoothed_x = previous_x + (horizontal - previous_x) * alpha
            smoothed_y = previous_y + (vertical - previous_y) * alpha
        self._gyro_smoothed = (smoothed_x, smoothed_y)
        self._gyro_was_active = True

        if self.gyro_target == "MOUSE":
            return (
                0.0,
                0.0,
                smoothed_x * self.gyro_mouse_sensitivity * dt,
                -smoothed_y * self.gyro_mouse_sensitivity * dt,
            )
        if self.gyro_motion_mode == "TILT":
            # Deadzone is subtracted above; compensate the remaining range so
            # the configured maximum angle still reaches full stick output.
            stick_scale = 1.0 / max(
                1.0, self.gyro_tilt_max_angle - self.gyro_tilt_deadzone
            )
        else:
            stick_scale = self.gyro_stick_sensitivity * 0.016
        stick_x = smoothed_x * stick_scale
        stick_y = smoothed_y * stick_scale
        if self.gyro_motion_mode == "CENTER":
            stick_x, stick_y = _apply_gyro_response_curve(
                stick_x,
                stick_y,
                self.gyro_response_curve,
                self.gyro_curve_strength,
            )
            if getattr(self, "gyro_compensation_keep_limit", False):
                # Cap at full stick before compensation, so the compensated
                # gyro keeps the turn-speed ceiling of the original game setting.
                target_side = (
                    "left" if self.gyro_target == "LEFT_STICK" else "right"
                )
                stick_x, stick_y = _clamp_vector_to_shape(
                    stick_x, stick_y, self.stick_output_shape[target_side]
                )
        return (
            stick_x * self.gyro_x_compensation,
            stick_y * self.gyro_y_compensation,
            0.0,
            0.0,
        )

    def _guard_gyro_button_spike(self, x, y, dt, triggered):
        """Bound sudden deviations from the pre-button angular velocity."""
        if not self._gyro_was_active:
            self._gyro_button_reference = (x, y)
            self._gyro_button_guard_remaining = 0.0
            return x, y

        reference_x, reference_y = self._gyro_button_reference
        duration = self.gyro_button_freeze_ms / 1000.0
        remaining = (
            duration if triggered else max(0.0, self._gyro_button_guard_remaining - dt)
        )
        self._gyro_button_guard_remaining = remaining
        delta_x, delta_y = x - reference_x, y - reference_y
        if remaining > 0.0:
            # Widen the allowance after the edge to let deliberate turns through.
            allowance = 2.0 + 400.0 * (duration - remaining)
            deviation = math.hypot(delta_x, delta_y)
            if deviation > allowance:
                scale = allowance / deviation
                return reference_x + delta_x * scale, reference_y + delta_y * scale
        else:
            alpha = 1.0 - math.exp(-dt / 0.020)
            self._gyro_button_reference = (
                reference_x + delta_x * alpha, reference_y + delta_y * alpha
            )
        return x, y

    def _emit_mouse_move(self, delta_x, delta_y):
        self._desktop_output.emit_mouse_move(delta_x, delta_y)

    def _begin_runtime_stick_neutral_capture(self, eligible_modes, layer=False):
        """Start a short temporary-center capture for eligible sticks."""
        samples = {
            side: []
            if self.stick_direction_config[side]["mode"] in eligible_modes
            else None
            for side in ("LEFT", "RIGHT")
        }
        if layer:
            self._mapping_layer_neutral_raw = {"LEFT": None, "RIGHT": None}
            self._mapping_layer_neutral_samples = samples
        else:
            self._main_mapping_neutral_raw = {"LEFT": None, "RIGHT": None}
            self._main_mapping_neutral_samples = samples

    def _advance_runtime_stick_neutral_capture(self, state):
        """Accept stable samples only very near the permanent calibration."""
        if self._mapping_runtime.active_id is None:
            samples_by_side = self._main_mapping_neutral_samples
            captured = self._main_mapping_neutral_raw
        else:
            samples_by_side = self._mapping_layer_neutral_samples
            captured = self._mapping_layer_neutral_raw

        for side, raw_xy in (
            ("LEFT", state.left_stick), ("RIGHT", state.right_stick),
        ):
            samples = samples_by_side[side]
            if samples is None:
                continue
            cal = self.cal[side.lower()]
            cx, cy = cal["center"]
            max_x, max_y = cal["max"]
            min_x, min_y = cal["min"]
            offset_x = apply_calibration_to_axis(raw_xy[0], cx, max_x, min_x)
            offset_y = apply_calibration_to_axis(raw_xy[1], cy, max_y, min_y)
            if (
                math.hypot(offset_x, offset_y)
                > self.RUNTIME_NEUTRAL_MAX_OFFSET
            ):
                # Reject a deliberately held position, but remain armed so the
                # capture can begin after the stick genuinely returns neutral.
                samples.clear()
                continue

            sample = (
                float(raw_xy[0]), float(raw_xy[1]), offset_x, offset_y,
            )
            if samples and math.hypot(
                offset_x - samples[0][2], offset_y - samples[0][3]
            ) > self.RUNTIME_NEUTRAL_STABILITY_RADIUS:
                # Still settling: restart the stability window here.
                samples[:] = [sample]
            else:
                samples.append(sample)
            if len(samples) < self.RUNTIME_NEUTRAL_SAMPLE_COUNT:
                continue

            captured[side] = (
                sum(item[0] for item in samples) / len(samples),
                sum(item[1] for item in samples) / len(samples),
            )
            samples_by_side[side] = None

    def _apply_mapping_runtime(self, runtime):
        self._compiled_mapping = runtime.compiled_mapping
        self.stick_direction_config = runtime.stick_direction_config
        self._stick_direction_mapping_enabled = (
            runtime.stick_direction_mapping_enabled
        )

    def _carry_held_outputs(self, runtime, buttons):
        """Release only the held keys that the next mapping does not hold.

        Lifting and pressing an unchanged W or left mouse button again would
        reach games as a double tap or a second shot.
        """
        output = self._desktop_output
        held_combos = {
            name: value
            for name, _mask, kind, value, _source in self._compiled_mapping
            if kind == MAP_KEYBOARD and name in output.active_keyboard_buttons
        }
        combo_changes = []
        for name, mask, kind, value, source in runtime.compiled_mapping:
            pressed = bool(mask and buttons & mask)
            held_mouse = output.active_mouse_buttons.get(name)
            if held_mouse and not (
                pressed and kind == MAP_MOUSE and value == held_mouse
            ):
                self._release_mouse_button(held_mouse, source)
                output.active_mouse_buttons.pop(name)
            if name in held_combos:
                combo = value if pressed and kind == MAP_KEYBOARD else None
                combo_changes.append((held_combos[name], combo, source))
                if combo is None:
                    output.active_keyboard_buttons.discard(name)

        for side in ("LEFT", "RIGHT"):
            settings = runtime.stick_direction_config[side]
            directions = (
                self._active_stick_direction_names(settings["mode"])
                if runtime.stick_direction_mapping_enabled[side] else ()
            )
            if self._active_stick_directions[side] not in directions:
                # For example a diagonal, which 4WAY does not have.
                self._active_stick_directions[side] = None
            held = output.active_stick_keyboard[side]
            if held is None:
                continue
            # This report's stick position decides the new keys later on. Keys
            # that no direction of the new layer uses go up here, together
            # with the buttons.
            reachable = set()
            for direction in directions:
                target = settings["mappings"].get(direction, "NONE")
                if target.startswith("KEYBOARD:"):
                    reachable.update(parse_keyboard_combo(target[len("KEYBOARD:"):]))
            if not reachable & set(parse_keyboard_combo(held)):
                combo_changes.append((held, None, "STICK:" + side))
                output.active_stick_keyboard[side] = None
        output.replace_keyboard_combos(combo_changes)

    def _select_mapping_layer(self, state):
        """Apply a precompiled layer runtime only when its selection changes."""
        transition = self._mapping_runtime.update(state.buttons)
        if transition is None:
            return
        if not transition.changed:
            if transition.first_report and transition.layer_id is None:
                self._begin_runtime_stick_neutral_capture(
                    {
                        "映射為滑鼠", "MOUSE_WHEEL_LINEAR",
                        "XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR",
                    },
                )
            return

        # A mapping can change while its old keyboard/mouse action is held.
        # Move held outputs to the new layer before processing this same
        # report, preventing stuck keys without adding a frame gap.
        self._carry_held_outputs(transition.runtime, state.buttons)
        self._desktop_output.reset_motion_residuals()
        self._apply_mapping_runtime(transition.runtime)
        self._mapping_layer_neutral_raw = {"LEFT": None, "RIGHT": None}
        if transition.layer_id is not None:
            analog_modes = {
                "映射為滑鼠", "MOUSE_WHEEL_LINEAR",
                "XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR",
            }
            self._begin_runtime_stick_neutral_capture(analog_modes, layer=True)
        elif not any(self._main_mapping_neutral_raw.values()):
            # The connection may have begun while a HOLD layer was active.
            # Capture the main mapping the first time it actually becomes active.
            self._begin_runtime_stick_neutral_capture(
                {
                    "映射為滑鼠", "MOUSE_WHEEL_LINEAR",
                    "XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR",
                },
            )


    def update(self, state):
        # Reuse the ctypes XUSB_REPORT instead of allocating a new structure in
        # vgamepad.reset() for every input frame.
        report = self.pad.report
        report.wButtons = 0
        report.bLeftTrigger = 0
        report.bRightTrigger = 0
        report.sThumbLX = 0
        report.sThumbLY = 0
        report.sThumbRX = 0
        report.sThumbRY = 0
        self._select_mapping_layer(state)
        self._advance_runtime_stick_neutral_capture(state)
        now = time.perf_counter()
        if self._last_update_time is None:
            host_dt = 0.0
        else:
            host_dt = max(0.0, min(0.05, now - self._last_update_time))
        self._last_update_time = now
        dt = host_dt
        report_time = getattr(state, "report_time", None)
        if report_time is not None:
            report_time = int(report_time) & 0xFFFFFFFF
            if self._last_report_time is not None:
                delta = (report_time - self._last_report_time) & 0xFFFFFFFF
                if 0 < delta < 0x80000000:
                    self._last_report_delta = delta
                    # Real Switch 2 captures show 7/8 timer units at ~125 Hz
                    # and ~500 units over each 500 ms status interval.  The
                    # report clock is therefore milliseconds.  Prefer it over
                    # BLE/serial arrival timing, with a conservative fallback
                    # for resets, stalls, or malformed reports.
                    sensor_dt = delta / 1000.0
                    if 0.001 <= sensor_dt <= 0.05:
                        dt = sensor_dt
            self._last_report_time = report_time

        # =========================
        # Switch 按鍵 → Xbox 搖桿方向
        # =========================
        #
        # 這些值稍後會和正常的類比搖桿輸出整合。

        button_lx = 0.0
        button_ly = 0.0

        button_rx = 0.0
        button_ry = 0.0


        for switch_name, mask, kind, value, source in self._compiled_mapping:

            if mask is None:
                continue

            is_pressed = bool(
                state.buttons & mask
            )

            # A configured Tilt recenter shortcut is dedicated to neutral reset
            # and must not simultaneously trigger its game/keyboard mapping.
            if (
                self.gyro_motion_mode == "TILT"
                and self.gyro_tilt_recenter_button != "NONE"
                and switch_name == self.gyro_tilt_recenter_button
            ):
                continue

            # =========================
            # 自定義滑鼠按鍵映射
            # =========================
            if kind == MAP_MOUSE:
                previous_mouse_action = self._desktop_output.active_mouse_buttons.get(switch_name)
                current_mouse_action = value if is_pressed else None
                if (
                    previous_mouse_action
                    and previous_mouse_action != current_mouse_action
                ):
                    self._release_mouse_button(previous_mouse_action, source)
                    self._desktop_output.active_mouse_buttons.pop(switch_name, None)
                if (
                    current_mouse_action
                    and current_mouse_action != previous_mouse_action
                ):
                    self._acquire_mouse_button(current_mouse_action, source)
                    self._desktop_output.active_mouse_buttons[switch_name] = current_mouse_action
                continue

            # =========================
            # 自定義鍵盤映射
            # =========================
            if kind == MAP_KEYBOARD:
                # Switch 按鍵剛按下
                if (
                    is_pressed
                    and switch_name
                    not in self._desktop_output.active_keyboard_buttons
                ):
                    self._acquire_keyboard_combo(
                        value,
                        source
                    )

                    self._desktop_output.active_keyboard_buttons.add(
                        switch_name
                    )

                # Switch 按鍵剛放開
                elif (
                    not is_pressed
                    and switch_name
                    in self._desktop_output.active_keyboard_buttons
                ):
                    self._release_keyboard_combo_source(
                        value,
                        source
                    )

                    self._desktop_output.active_keyboard_buttons.discard(
                        switch_name
                    )

                continue

            # =========================
            # 一般 XInput 映射
            # =========================
            if not is_pressed or kind == MAP_NONE:
                continue

            # =========================
            # Xbox 左搖桿方向
            # =========================
            if kind == MAP_LX:
                button_lx = value
            elif kind == MAP_LY:
                button_ly = value
            elif kind == MAP_RX:
                button_rx = value
            elif kind == MAP_RY:
                button_ry = value
            elif kind == MAP_LT:
                report.bLeftTrigger = 255
            elif kind == MAP_RT:
                report.bRightTrigger = 255
            elif kind == MAP_BUTTON:
                report.wButtons |= value
            elif kind == MAP_COMBO:
                self._apply_combo_output(report, value)

        # =========================
        # 搖桿
        # =========================
        left_pointer_mode = self.stick_direction_config["LEFT"]["mode"] in (
            "映射為滑鼠", "MOUSE_WHEEL_LINEAR"
        )
        right_pointer_mode = self.stick_direction_config["RIGHT"]["mode"] in (
            "映射為滑鼠", "MOUSE_WHEEL_LINEAR"
        )
        neutral_raw = (
            self._mapping_layer_neutral_raw
            if self._mapping_runtime.active_id is not None
            else self._main_mapping_neutral_raw
        )
        lx, ly = self._axis_pair(
            state.left_stick,
            "left",
            self.stick_direction_config["LEFT"]["mouse_deadzone"]
            if left_pointer_mode else 0.0,
            left_pointer_mode,
            neutral_raw["LEFT"],
        )

        rx, ry = self._axis_pair(
            state.right_stick,
            "right",
            self.stick_direction_config["RIGHT"]["mouse_deadzone"]
            if right_pointer_mode else 0.0,
            right_pointer_mode,
            neutral_raw["RIGHT"],
        )

        # 判斷左右搖桿是否啟用方向映射
        left_mapping_enabled = self._stick_direction_mapping_enabled["LEFT"]
        right_mapping_enabled = self._stick_direction_mapping_enabled["RIGHT"]

        # =========================
        # 搖桿方向映射
        # =========================

        if left_mapping_enabled:
            left_direction = (
                self._get_stick_direction(
                    lx,
                    ly,
                    "LEFT"
                )
            )

            self._active_stick_directions[
                "LEFT"
            ] = left_direction

        else:
            left_direction = None

            self._active_stick_directions[
                "LEFT"
            ] = None

        if right_mapping_enabled:
            right_direction = (
                self._get_stick_direction(
                    rx,
                    ry,
                    "RIGHT"
                )
            )

            self._active_stick_directions[
                "RIGHT"
            ] = right_direction

        else:
            right_direction = None

            self._active_stick_directions[
                "RIGHT"
            ] = None

        # =========================
        # 方向 → Xbox / 鍵盤映射
        # =========================

        for side, direction in (
            ("LEFT", left_direction),
            ("RIGHT", right_direction),
        ):
            # 取得這支搖桿上一幀
            # 正在保持的鍵盤組合
            previous_keyboard = (
                self._desktop_output.active_stick_keyboard[
                    side
                ]
            )

            # 預設目前沒有鍵盤輸出
            current_keyboard = None

            # =========================
            # 取得目前方向的映射
            # =========================
            if direction is not None:
                target = self.stick_direction_config[side]["mappings"].get(
                    direction, "NONE"
                )

            else:
                target = "NONE"

            # 滾輪是進入方向時觸發一次的瞬時事件。
            current_mouse_action = None
            if target in ("MOUSE:WHEEL_UP", "MOUSE:WHEEL_DOWN"):
                current_mouse_action = target[len("MOUSE:"):]
            previous_mouse_action = self._desktop_output.active_stick_mouse_action[side]
            source = "STICK:" + side
            if (
                current_mouse_action
                and current_mouse_action != previous_mouse_action
            ):
                self._emit_mouse_wheel(current_mouse_action)
            self._desktop_output.active_stick_mouse_action[side] = current_mouse_action

            # =========================
            # 鍵盤映射
            # =========================
            if target.startswith(
                "KEYBOARD:"
            ):
                current_keyboard = target[
                    len("KEYBOARD:"):
                ].strip()

            # =========================
            # 鍵盤組合改變：
            # 只放開新組合沒有的鍵，再按下新增的鍵
            # =========================
            # source 是每支搖桿自己的唯一來源
            if current_keyboard != previous_keyboard:
                self._desktop_output.replace_keyboard_combo(
                    previous_keyboard, current_keyboard, source
                )

            # 保存目前鍵盤狀態
            self._desktop_output.active_stick_keyboard[
                side
            ] = current_keyboard

            # =========================
            # Xbox 映射
            # =========================

            # NONE 或鍵盤映射
            # 不需要再處理 Xbox 輸出
            if (
                target in (
                    "",
                    "NONE"
                )
                or target.startswith(
                    "KEYBOARD:"
                )
                or target.startswith(
                    "MOUSE:"
                )
            ):
                continue

            # 手把組合：同一幀同時按下多個 Xbox 按鍵
            if target.startswith("COMBO:"):
                self._apply_combo_output(
                    report, self._direction_combo_output(target)
                )

            # LT
            elif target == "LT":
                report.bLeftTrigger = 255

            # RT
            elif target == "RT":
                report.bRightTrigger = 255

            # 一般 Xbox 按鍵
            elif target in XB_BUTTONS:
                report.wButtons |= int(XB_BUTTONS[target])

        # =========================
        # 類比搖桿重新映射模式
        # =========================

        left_stick_mode = (
            self.stick_direction_config[
                "LEFT"
            ][
                "mode"
            ]
        )

        right_stick_mode = (
            self.stick_direction_config[
                "RIGHT"
            ][
                "mode"
            ]
        )

        # 左實體搖桿 → Xbox 右搖桿
        left_to_right = (
            left_stick_mode
            == "映射為右搖桿"
        )

        # 右實體搖桿 → Xbox 左搖桿
        right_to_left = (
            right_stick_mode
            == "映射為左搖桿"
        )
        left_to_mouse = left_stick_mode == "映射為滑鼠"
        right_to_mouse = right_stick_mode == "映射為滑鼠"
        left_to_wheel = left_stick_mode == "MOUSE_WHEEL_LINEAR"
        right_to_wheel = right_stick_mode == "MOUSE_WHEEL_LINEAR"
        left_to_trigger = left_stick_mode in (
            "XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR"
        )
        right_to_trigger = right_stick_mode in (
            "XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR"
        )


        # =========================
        # 輸出類比搖桿
        # =========================
        #
        # 如果該搖桿啟用了方向映射：
        # 原本的 XInput 類比搖桿輸出歸零。
        #
        # 如果沒有啟用方向映射：
        # 保持原本的類比搖桿輸出。

        # =========================
        # 最終左搖桿輸出
        # =========================

        left_button_stick_active = (
            button_lx != 0.0
            or button_ly != 0.0
        )

        if left_button_stick_active:
            # Switch 按鍵模擬 Xbox 左搖桿
            # 優先級最高。
            final_lx = button_lx
            final_ly = button_ly

        elif right_to_left:
            # 右實體搖桿
            # → Xbox 左搖桿
            final_lx = rx
            final_ly = ry

        elif left_to_right:
            # 左實體搖桿已改送到 Xbox 右搖桿，
            # 因此不再輸出自己的 Xbox 左搖桿。
            final_lx = 0.0
            final_ly = 0.0

        elif left_to_mouse or left_to_wheel or left_to_trigger:
            final_lx = 0.0
            final_ly = 0.0

        elif left_mapping_enabled:
            # 左實體搖桿作為方向映射使用
            final_lx = 0.0
            final_ly = 0.0

        else:
            # 正常實體左搖桿輸出
            final_lx = lx
            final_ly = ly

        # =========================
        # 最終右搖桿輸出
        # =========================

        right_button_stick_active = (
            button_rx != 0.0
            or button_ry != 0.0
        )

        if right_button_stick_active:
            # Switch 按鍵模擬 Xbox 右搖桿
            # 優先級最高。
            final_rx = button_rx
            final_ry = button_ry

        elif left_to_right:
            # 左實體搖桿
            # → Xbox 右搖桿
            final_rx = lx
            final_ry = ly

        elif right_to_left:
            # 右實體搖桿已改送到 Xbox 左搖桿，
            # 因此不再輸出自己的 Xbox 右搖桿。
            final_rx = 0.0
            final_ry = 0.0

        elif right_to_mouse or right_to_wheel or right_to_trigger:
            final_rx = 0.0
            final_ry = 0.0

        elif right_mapping_enabled:
            # 右實體搖桿作為方向映射使用
            final_rx = 0.0
            final_ry = 0.0

        else:
            # 正常實體右搖桿輸出
            final_rx = rx
            final_ry = ry

        # =========================
        # 陀螺儀與滑鼠輸出整合
        # =========================
        gyro_x, gyro_y, mouse_dx, mouse_dy = self._get_gyro_output(state, dt)

        # 搖桿映射為游標時使用實際時間積分，更新頻率改變不會改變速度。
        if left_to_mouse:
            mouse_speed = self.stick_direction_config["LEFT"]["mouse_speed"]
            mouse_dx += lx * mouse_speed * dt
            mouse_dy += -ly * mouse_speed * dt
        if right_to_mouse:
            mouse_speed = self.stick_direction_config["RIGHT"]["mouse_speed"]
            mouse_dx += rx * mouse_speed * dt
            mouse_dy += -ry * mouse_speed * dt

        # A wheel has discrete 120-unit detents. Integrate the curved stick
        # value over real time so its detent rate remains linear and transport
        # polling frequency does not alter scrolling speed.
        for side, enabled, x_value, y_value in (
            ("LEFT", left_to_wheel, lx, ly),
            ("RIGHT", right_to_wheel, rx, ry),
        ):
            residual = self._desktop_output.wheel_residual[side]
            if not enabled:
                residual[0] = residual[1] = 0.0
                continue
            detents_per_second = (
                self.stick_direction_config[side]["mouse_speed"] / 50.0
            )
            horizontal_steps, vertical_steps = accumulate_wheel_detents(
                residual, x_value, y_value, detents_per_second, dt
            )
            for _ in range(abs(horizontal_steps)):
                self._emit_mouse_wheel(
                    "WHEEL_RIGHT" if horizontal_steps > 0 else "WHEEL_LEFT"
                )
            for _ in range(abs(vertical_steps)):
                self._emit_mouse_wheel(
                    "WHEEL_UP" if vertical_steps > 0 else "WHEEL_DOWN"
                )

        # Linear trigger modes calibrate the selected physical axis directly,
        # then apply that stick's deadzones and response curve. This preserves
        # the calibrated endpoint without a perpendicular component or output
        # shape reducing the XInput 0..255 maximum. Physical/digital trigger
        # mappings remain valid; the stronger source wins for each channel.
        for side, mode, raw_xy in (
            ("LEFT", left_stick_mode, state.left_stick),
            ("RIGHT", right_stick_mode, state.right_stick),
        ):
            if mode not in ("XINPUT_LT_LINEAR", "XINPUT_RT_LINEAR"):
                continue
            amount = self._linear_trigger_amount(
                raw_xy,
                side.lower(),
                self.stick_direction_config[side]["analog_direction"],
                neutral_raw[side],
            )
            trigger_value = max(0, min(255, round(amount * 255.0)))
            if mode == "XINPUT_LT_LINEAR":
                report.bLeftTrigger = max(
                    int(report.bLeftTrigger), trigger_value
                )
            else:
                report.bRightTrigger = max(
                    int(report.bRightTrigger), trigger_value
                )

        # 陀螺儀與實體搖桿採向量相加，再依目標搖桿的輸出形狀限制邊界。
        # 這保留小幅實體微調，也避免逐軸截斷造成斜向失真。
        if self.gyro_target == "LEFT_STICK":
            if self.gyro_motion_mode == "CENTER":
                gyro_x, gyro_y = _apply_gyro_stick_anti_deadzone(
                    gyro_x,
                    gyro_y,
                    self.gyro_stick_anti_deadzone,
                    math.hypot(final_lx, final_ly),
                )
            final_lx, final_ly = _clamp_vector_to_shape(
                final_lx + gyro_x,
                final_ly + gyro_y,
                self.stick_output_shape["left"],
            )
        elif self.gyro_target == "RIGHT_STICK":
            if self.gyro_motion_mode == "CENTER":
                gyro_x, gyro_y = _apply_gyro_stick_anti_deadzone(
                    gyro_x,
                    gyro_y,
                    self.gyro_stick_anti_deadzone,
                    math.hypot(final_rx, final_ry),
                )
            final_rx, final_ry = _clamp_vector_to_shape(
                final_rx + gyro_x,
                final_ry + gyro_y,
                self.stick_output_shape["right"],
            )

        self._emit_mouse_move(mouse_dx, mouse_dy)

        # =========================
        # 寫入 Xbox 虛擬搖桿
        # =========================

        report.sThumbLX = round(final_lx * 32767)
        report.sThumbLY = round(final_ly * 32767)
        report.sThumbRX = round(final_rx * 32767)
        report.sThumbRY = round(final_ry * 32767)

        # Optional Extensions input is merged into this one report; S2P keeps
        # the only virtual pad.  Disabled costs a single attribute check.
        extension_input = self._extension_input
        if extension_input is not None:
            extension_input.merge_into(report, state.buttons)

        self._publish_test_telemetry(
            state,
            (lx, ly),
            (rx, ry),
            (gyro_x, gyro_y),
            (final_lx, final_ly),
            (final_rx, final_ry),
            report,
        )
        self.pad.update()
