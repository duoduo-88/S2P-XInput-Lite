import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


SRC_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC_DIR))

from xinput_controller import (
    FREQUENCY_FLOOR,
    FREQUENCY_MIN_GAP,
    FREQUENCY_CEILING,
    XInputController,
    _advance_rotor,
    _mix_audio_duck,
    _separate_channels,
    _blend_frequency,
    _followed_frequency,
    _frequency_compensation,
    _motor_frequency,
)


class _AdvancingCondition:
    def __init__(self, clock, on_wait=None):
        self.clock = clock
        self.on_wait = on_wait
        self.timeouts = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def wait(self, timeout=None):
        self.timeouts.append(timeout)
        if timeout is not None:
            self.clock[0] += timeout
        if self.on_wait is not None:
            self.on_wait()
        return True


class XInputRumbleDispatchTests(unittest.TestCase):
    @staticmethod
    def make_controller():
        controller = XInputController.__new__(XInputController)
        controller._rumble_running = True
        controller._rumble_sequence = 7
        controller._rumble_timer_period = False
        return controller

    def _mix_output(self, ratio, game, audio):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller.audio_haptics_mode = "MIX"
        controller.audio_haptics_mix_ratio = ratio
        controller.max_amplitude = 1000
        controller.lf_frequency = 215
        controller.hf_frequency = 320
        controller._game_rumble = game
        controller._audio_rumble = audio
        queued = []
        controller._queue_rumble = (
            lambda lf, hf, **_kwargs: queued.append((lf, hf))
        )
        controller._publish_rumble_mix(priority=True)
        return queued[-1]

    def test_a_game_stop_during_an_audio_publish_is_queued_last(self):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller.audio_haptics_mode = "MIX"
        controller.audio_haptics_mix_ratio = 0.5
        controller.max_amplitude = 1000
        controller.lf_frequency = 215
        controller.hf_frequency = 320
        controller._game_rumble = (600, 600)
        controller._audio_rumble = (0, 0)
        queued = []

        def game_stops():
            # What the ViGEm callback does when the game stops rumble.
            with controller._rumble_condition:
                controller._game_rumble = (0, 0)
            controller._publish_rumble_mix(priority=True)

        game_thread = threading.Thread(target=game_stops)

        def queue(lf, hf, **_kwargs):
            if threading.current_thread() is not game_thread:
                # The audio publish has read the game's old strength; the
                # game stops before this publish reaches the queue.
                game_thread.start()
                game_thread.join(timeout=0.2)
            queued.append((lf, hf))

        controller._queue_rumble = queue
        controller._publish_rumble_mix(priority=False)
        game_thread.join(timeout=2.0)

        self.assertFalse(game_thread.is_alive())
        self.assertEqual(len(queued), 2)
        self.assertEqual(queued[-1], (0, 0))

    def assertMix(self, ratio, game, audio, expected):
        # _soft_mix truncates to int, so allow one amplitude step.
        actual = self._mix_output(ratio, game, audio)
        for got, want in zip(actual, expected):
            self.assertLessEqual(abs(got - want), 1, (ratio, actual, expected))

    def test_mix_keeps_full_game_rumble_until_half_ratio(self):
        for ratio in (0.0, 0.2, 0.5):
            self.assertMix(ratio, (600, 400), (0, 0), (600, 400))
        self.assertMix(0.75, (600, 400), (0, 0), (300, 200))
        self.assertMix(1.0, (600, 400), (0, 0), (0, 0))

    def test_mix_audio_share_follows_ratio(self):
        self.assertMix(0.0, (0, 0), (500, 500), (0, 0))
        self.assertMix(0.2, (0, 0), (500, 500), (100, 100))
        self.assertMix(1.0, (0, 0), (500, 500), (500, 500))

    def test_mix_ducks_audio_while_game_rumble_is_strong(self):
        self.assertEqual(_mix_audio_duck(0.0), 1.0)
        self.assertEqual(_mix_audio_duck(0.25), 1.0)
        self.assertEqual(_mix_audio_duck(0.75), 0.5)
        self.assertEqual(_mix_audio_duck(1.0), 0.5)
        ducks = [_mix_audio_duck(level / 20) for level in range(21)]
        self.assertEqual(ducks, sorted(ducks, reverse=True))
        # Audio alone, or under light game rumble, keeps its full share.
        self.assertMix(0.5, (0, 0), (500, 500), (250, 250))
        self.assertMix(0.5, (200, 200), (500, 500), (400, 400))
        # Under strong game rumble audio adds half as much: 825, not 850.
        self.assertMix(0.5, (800, 800), (500, 500), (825, 825))
        # Audio-only Mix has no game part to duck under.
        self.assertMix(1.0, (800, 800), (500, 500), (500, 500))

    def test_followed_frequency_moves_by_octaves_within_hard_limits(self):
        self.assertEqual(_followed_frequency(215, 1.0, 0.0, 0.25), 215)
        self.assertEqual(_followed_frequency(215, 0.0, 1.0, 0.25), 215)
        # A quarter octave up (256 Hz) eases a little toward the 350 Hz limit.
        self.assertEqual(_followed_frequency(215, 1.0, 1.0, 0.25), 254)
        # A quarter octave down (181 Hz) slows near the 190 Hz floor instead
        # of sitting on it.
        self.assertEqual(_followed_frequency(215, -1.0, 1.0, 0.25), 193)
        self.assertEqual(_followed_frequency(240, -1.0, 1.0, 0.25), 207)
        # Follow scales how much of the range is used.
        self.assertEqual(
            _followed_frequency(215, 1.0, 0.5, 0.25), round(215 * 2 ** 0.125)
        )
        self.assertEqual(_followed_frequency(215, 1.0, 1.0, 0.0), 215)

    def test_wide_range_slows_near_limits_instead_of_sticking(self):
        # Far from a limit a shift passes almost unchanged.
        self.assertEqual(
            _followed_frequency(215, 0.2, 1.0, 0.25), round(215 * 2 ** 0.05)
        )
        # 320 Hz has only 0.13 octave to 350 Hz: a hard clamp would send
        # every one of these to 350; eased, they keep rising toward it.
        rising = [
            _followed_frequency(320, tilt, 1.0, 0.5) for tilt in (0.2, 0.3, 0.5)
        ]
        self.assertEqual(rising, sorted(set(rising)))
        self.assertLess(rising[0], 340)
        self.assertEqual(_followed_frequency(320, 1.0, 1.0, 0.5), 350)
        falling = [
            _followed_frequency(215, tilt, 1.0, 0.5)
            for tilt in (-0.15, -0.3, -0.6)
        ]
        self.assertEqual(falling, sorted(set(falling), reverse=True))
        self.assertGreater(falling[-1], FREQUENCY_FLOOR)

    def test_followed_frequency_stays_within_190_and_350(self):
        for tilt in (-1.0, -0.4, 0.3, 1.0):
            for follow in (0.2, 0.6, 1.0):
                for octaves in (0.10, 0.25, 0.50):
                    for base in (215, 320):
                        value = _followed_frequency(
                            base, tilt, follow, octaves
                        )
                        self.assertTrue(
                            FREQUENCY_FLOOR <= value
                            <= FREQUENCY_CEILING,
                            (base, tilt, follow, octaves, value),
                        )
        self.assertEqual(FREQUENCY_FLOOR, 190)
        self.assertEqual(FREQUENCY_CEILING, 350)
        # A user base outside the limits is kept, never pulled into them.
        self.assertEqual(_followed_frequency(400, 1.0, 1.0, 0.5), 400)
        self.assertEqual(_followed_frequency(150, -1.0, 1.0, 0.5), 150)

    def test_audio_never_goes_above_350_hz(self):
        controller, queued = self._audio_controller("AUDIO", 1.0)
        controller.frequency_range = 0.5
        controller.set_audio_rumble(0.5, 0.5, 1.0, 1.0)
        self.assertEqual(queued[-1][2][1], FREQUENCY_CEILING)
        self.assertEqual(FREQUENCY_CEILING, 350)

    def test_lf_stays_100_hz_below_hf(self):
        self.assertEqual(FREQUENCY_MIN_GAP, 100)

        def strong(lf, hf, lf_base=215, hf_base=320):
            return _separate_channels(lf, hf, lf_base, hf_base)

        # Far enough apart: untouched.
        self.assertEqual(strong(215, 320), (215, 320))
        self.assertEqual(strong(230, 330), (230, 330))
        # 260/280 and 220/300 Hz felt grainy: pushed apart around the midpoint.
        self.assertEqual(strong(260, 280), (220, 320))
        self.assertEqual(strong(300, 260), (230, 330))
        # Near the floor, HF moves up instead of LF going below it.
        self.assertEqual(strong(190, 230), (190, 290))
        # Near the ceiling, LF moves down instead of HF going above it.
        self.assertEqual(strong(330, 350), (250, 350))
        # Never wider than the configured frequencies are apart.
        self.assertEqual(strong(300, 300, 260, 330), (265, 335))
        # A configuration that already puts LF above HF is left alone.
        self.assertEqual(strong(330, 300, 330, 300), (330, 300))

    def _dispatch_once(self, state):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller._rumble_sender_supports_priority = False
        controller._rumble_state = state
        controller._rumble_force_zero = False
        controller._rumble_priority = False
        controller.lf_frequency = 215
        controller.hf_frequency = 320
        controller.final_tail_decay_ms = 100.0
        controller.final_tail_strength = 0.0
        controller.max_amplitude = 1000
        sent = []

        def sender(*output):
            sent.append(output)
            with controller._rumble_condition:
                controller._rumble_running = False
                controller._rumble_condition.notify_all()

        controller._rumble_sender = sender
        controller._rumble_dispatch_loop()
        return sent[0]

    def test_dispatcher_keeps_the_gap_whatever_the_amplitudes(self):
        self.assertEqual(
            self._dispatch_once((260, 600, 280, 600)), (220, 600, 320, 600)
        )
        # Fixed, not scaled by amplitude: a slowly rising second channel
        # would otherwise pass through grainy gaps.
        self.assertEqual(
            self._dispatch_once((260, 600, 280, 60)), (220, 600, 320, 60)
        )
        self.assertEqual(
            self._dispatch_once((300, 600, 300, 0)), (250, 600, 350, 0)
        )

    def test_only_lowered_audio_frequency_gets_amplitude_back(self):
        self.assertEqual(_frequency_compensation(215, 215), 1.0)
        self.assertEqual(_frequency_compensation(256, 215), 1.0)
        down = _frequency_compensation(180, 215)
        self.assertGreater(down, 1.0)
        self.assertLess(down, 1.15)
        controller, queued = self._audio_controller("AUDIO", 1.0)
        controller.set_audio_rumble(0.5, 0.5, 0.0, 0.0)
        centred = queued[-1][:2]
        controller.set_audio_rumble(0.5, 0.5, -1.0, -1.0)
        lowered = queued[-1][:2]
        controller.set_audio_rumble(0.5, 0.5, 1.0, 1.0)
        raised = queued[-1][:2]
        self.assertGreater(lowered[0], centred[0])
        self.assertGreater(lowered[1], centred[1])
        self.assertEqual(raised, centred)
        controller.set_audio_rumble(1.0, 1.0, -1.0, -1.0)
        self.assertEqual(queued[-1][:2], (1000, 1000))

    def test_blend_frequency_follows_the_stronger_source(self):
        self.assertEqual(_blend_frequency(215, 255, 0, 0), 215)
        self.assertEqual(_blend_frequency(215, 255, 500, 0), 215)
        self.assertEqual(_blend_frequency(215, 255, 0, 500), 255)
        middle = _blend_frequency(215, 255, 300, 300)
        self.assertGreater(middle, 215)
        self.assertLess(middle, 255)

    def _audio_controller(self, mode, follow):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller.audio_haptics_mode = mode
        controller.audio_haptics_mix_ratio = 0.5
        controller.audio_freq_follow = follow
        controller.frequency_range = 0.25
        controller.max_amplitude = 1000
        controller.lf_curve = controller.hf_curve = 1.0
        controller.lf_strength = controller.hf_strength = 1.0
        controller.lf_to_hf_compensation = 0.0
        controller.hf_to_lf_compensation = 0.0
        controller.lf_frequency = 215
        controller.hf_frequency = 320
        controller._game_rumble = (0, 0)
        controller._audio_rumble = (0, 0)
        controller._audio_frequency = (215, 320)
        queued = []
        controller._queue_rumble = (
            lambda lf, hf, **kwargs: queued.append(
                (lf, hf, kwargs.get("frequencies"))
            )
        )
        return controller, queued

    def test_audio_mode_sends_followed_frequencies(self):
        controller, queued = self._audio_controller("AUDIO", 1.0)
        controller.set_audio_rumble(0.5, 0.5, -1.0, 1.0)
        self.assertEqual(
            queued[-1][2],
            (
                _followed_frequency(215, -1.0, 1.0, 0.25),
                _followed_frequency(320, 1.0, 1.0, 0.25),
            ),
        )
        self.assertEqual(queued[-1][2], (193, 349))

    def test_follow_off_keeps_configured_frequencies(self):
        controller, queued = self._audio_controller("AUDIO", 0.0)
        controller.set_audio_rumble(0.5, 0.5, -1.0, 1.0)
        self.assertEqual(queued[-1][2], (215, 320))

    def test_frequency_change_alone_is_published(self):
        controller, queued = self._audio_controller("AUDIO", 1.0)
        controller.set_audio_rumble(0.5, 0.5, 0.0, 0.0)
        controller.set_audio_rumble(0.5, 0.5, 1.0, 0.0)
        self.assertEqual(len(queued), 2)
        self.assertNotEqual(queued[0][2], queued[1][2])

    def test_motor_frequency_rises_with_drive_and_keeps_half_drive(self):
        self.assertEqual(_motor_frequency(215, 0.5, 1.0, 0.25), 215)
        self.assertEqual(
            _motor_frequency(215, 1.0, 1.0, 0.25),
            _followed_frequency(215, 1.0, 1.0, 0.25),
        )
        self.assertEqual(
            _motor_frequency(215, 0.3, 1.0, 0.25),
            _followed_frequency(215, -0.4, 1.0, 0.25),
        )
        self.assertEqual(_motor_frequency(215, 1.0, 0.0, 0.25), 215)
        self.assertEqual(_motor_frequency(215, 0.0, 1.0, 0.25), 215)
        # 320 Hz eases toward the 350 Hz limit.
        self.assertEqual(_motor_frequency(320, 1.0, 1.0, 0.25), 349)
        frequencies = [
            _motor_frequency(215, value / 20, 1.0, 0.25)
            for value in range(1, 21)
        ]
        self.assertEqual(frequencies, sorted(frequencies))

    def _game_callback(self, controller, large, small):
        controller._rumble_sender = object()
        controller._rumble_input = (0, 0)
        controller._rumble_input_count = 0
        controller._rumble_peak_input = (0, 0)
        controller._vibration_callback(None, None, large, small, 0, None)

    def test_game_rumble_uses_motor_emulation_frequencies(self):
        controller, queued = self._audio_controller("GAME", 0.0)
        controller.motor_emulation = 1.0
        self._game_callback(controller, 255, 255)
        # The gap is applied later, by the dispatcher.
        self.assertEqual(queued[-1][2], (254, 349))
        self._game_callback(controller, 128, 128)
        lf_half = round(215 * 2 ** (0.25 * (2 * 128 / 255 - 1)))
        self.assertEqual(queued[-1][2][0], lf_half)

    def test_cross_compensation_saturates_softly(self):
        controller, queued = self._audio_controller("GAME", 0.0)
        controller.motor_emulation = 0.0
        controller.lf_strength = controller.hf_strength = 0.6
        controller.lf_to_hf_compensation = 0.5
        controller.hf_to_lf_compensation = 0.5
        # Own 600 plus cross 500 used to add to 1100 and clip at 1000.
        self._game_callback(controller, 255, 255)
        self.assertEqual(controller._game_rumble, (800, 800))
        # With one input only, nothing is added to that channel; HF still
        # gets its cross share from the unscaled LF (1000 * 0.5).
        self._game_callback(controller, 255, 0)
        self.assertEqual(controller._game_rumble, (600, 500))
        controller.audio_haptics_mode = "AUDIO"
        controller.set_audio_rumble(1.0, 1.0)
        self.assertEqual(queued[-1][:2], (800, 800))

    def test_rotor_spins_up_fast_and_coasts_down_slowly(self):
        up = _advance_rotor(0.0, 1.0, 0.025, 0.050, 0.160)
        down = _advance_rotor(1.0, 0.0, 0.025, 0.050, 0.160)
        self.assertGreater(up, 0.0)
        self.assertLess(up, 1.0)
        self.assertGreater(down, 1.0 - up)
        self.assertEqual(_advance_rotor(0.4, 0.4, 0.5, 0.05, 0.16), 0.4)
        # Long gaps are bounded rather than trusted blindly.
        self.assertAlmostEqual(_advance_rotor(0.0, 1.0, 60.0, 0.05, 0.16), 1.0)

    def _rotor_controller(self):
        controller, _queued = self._audio_controller("GAME", 0.0)
        controller.motor_emulation = 1.0
        return controller

    @staticmethod
    def _game_plan(lf_drive, hf_drive):
        return ((lf_drive, 600, 215, 0), (hf_drive, 600, 320, 0))

    def test_short_full_pulse_starts_low_and_sweeps_up(self):
        controller = self._rotor_controller()
        plan = self._game_plan(1.0, 1.0)
        lowest = _followed_frequency(215, -1.0, 1.0, 0.25)
        highest = _followed_frequency(215, 1.0, 1.0, 0.25)
        first = controller._rotor_frequencies(plan, 10.0)
        self.assertEqual(first[0], lowest)
        sweep = [
            controller._rotor_frequencies(plan, 10.0 + 0.015 * step)[0]
            for step in range(1, 21)
        ]
        self.assertEqual(sweep, sorted(sweep))
        self.assertLess(sweep[0], 215)
        # 300 ms is six spin-up time constants: within a hertz of full speed.
        self.assertGreaterEqual(sweep[-1], highest - 1)

    def test_released_rotor_coasts_down_and_idle_gap_does_not_jump(self):
        controller = self._rotor_controller()
        full = self._game_plan(1.0, 1.0)
        controller._rotor_frequencies(full, 0.0)
        controller._rotor_frequencies(full, 1.0)
        coasting = self._game_plan(0.0, 0.0)
        controller._rotor_frequencies(coasting, 1.0)
        after_release = controller._rotor_frequencies(coasting, 1.015)
        self.assertGreater(after_release[0], 215)
        # A new pulse after a long silence starts from rest, not full speed.
        controller._rotor_frequencies(full, 30.0)
        restart = controller._rotor_frequencies(full, 30.001)
        self.assertLess(restart[0], 200)

    def test_rotor_frequency_blends_with_audio_and_is_off_without_plan(self):
        controller = self._rotor_controller()
        self.assertIsNone(controller._rotor_frequencies(None, 0.0))
        audio_only = ((1.0, 0, 240, 600), (1.0, 0, 340, 600))
        self.assertEqual(
            controller._rotor_frequencies(audio_only, 0.0), (240, 340)
        )

    def test_separation_that_lowers_lf_is_compensated(self):
        controller, queued = self._audio_controller("AUDIO", 1.0)
        controller.set_audio_rumble(0.5, 0.5, 0.0, 0.0)
        centred = queued[-1]
        # A dull HF pulls toward LF; the separation then lowers LF itself.
        controller.set_audio_rumble(0.5, 0.5, 0.0, -1.0)
        lf_amp, _hf_amp, frequencies = queued[-1]
        self.assertEqual(frequencies[1] - frequencies[0], FREQUENCY_MIN_GAP)
        self.assertLess(frequencies[0], 215)
        self.assertGreater(lf_amp, centred[0])
        # Already separated: the dispatcher's pass leaves the pair alone.
        self.assertEqual(
            _separate_channels(*frequencies, 215, 320), frequencies
        )

    def test_diagnostics_report_the_frequency_actually_sent(self):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller._rumble_sender_supports_priority = False
        # Queued closer than the gap; the dispatcher separates them.
        controller._rumble_state = (260, 600, 280, 600)
        controller._rumble_force_zero = False
        controller._rumble_priority = False
        controller.lf_frequency = 215
        controller.hf_frequency = 320
        controller.final_tail_decay_ms = 100.0
        controller.final_tail_strength = 0.0
        controller.max_amplitude = 1000
        controller.audio_haptics_mode = "GAME"
        controller._rumble_input_count = 1
        controller._rumble_input = (255, 255)
        controller._rumble_peak_input = (255, 255)
        controller._rumble_peak_output = (600, 600)
        controller._audio_rumble = (0, 0)

        def sender(*_output):
            with controller._rumble_condition:
                controller._rumble_running = False
                controller._rumble_condition.notify_all()

        controller._rumble_sender = sender
        controller._rumble_dispatch_loop()
        diagnostics = controller.get_rumble_diagnostics()
        self.assertEqual(diagnostics["frequency"], [220, 320])

    def test_rotor_step_waits_for_a_settings_swap(self):
        controller = self._rotor_controller()
        plan = self._game_plan(1.0, 1.0)
        finished = threading.Event()

        def step():
            controller._rotor_frequencies(plan, 1.0)
            finished.set()

        # reconfigure() swaps state while holding this condition.
        with controller._rumble_condition:
            worker = threading.Thread(target=step)
            worker.start()
            self.assertFalse(finished.wait(0.1))
        self.assertTrue(finished.wait(1.0))
        worker.join(1.0)

    def test_game_publish_carries_the_motor_plan(self):
        controller, _queued = self._audio_controller("GAME", 0.0)
        controller.motor_emulation = 1.0
        plans = []
        controller._queue_rumble = (
            lambda lf, hf, **kwargs: plans.append(kwargs.get("motor_plan"))
        )
        self._game_callback(controller, 255, 0)
        self.assertEqual(plans[-1][0][0], 1.0)
        self.assertEqual(plans[-1][1][0], 0.0)
        controller.motor_emulation = 0.0
        self._game_callback(controller, 255, 0)
        self.assertIsNone(plans[-1])

    def test_motor_emulation_off_keeps_game_frequencies_fixed(self):
        controller, queued = self._audio_controller("GAME", 0.0)
        controller.motor_emulation = 0.0
        self._game_callback(controller, 255, 40)
        self.assertEqual(queued[-1][2], (215, 320))

    def test_mix_blends_emulated_game_and_audio_frequencies(self):
        controller, queued = self._audio_controller("MIX", 1.0)
        controller.motor_emulation = 1.0
        controller._audio_rumble = (0, 0)
        self._game_callback(controller, 255, 0)
        # HF is silent, so full-drive LF keeps its full shift.
        self.assertEqual(
            queued[-1][2], (_followed_frequency(215, 1.0, 1.0, 0.25), 320)
        )

    def test_mix_frequency_is_led_by_game_when_audio_is_silent(self):
        controller, queued = self._audio_controller("MIX", 1.0)
        controller._audio_frequency = (255, 350)
        controller._game_rumble = (600, 600)
        controller._publish_rumble_mix(priority=True)
        self.assertEqual(queued[-1][2], (215, 320))

    def test_active_refresh_uses_positive_one_ms_slices_and_deadline(self):
        controller = self.make_controller()
        clock = [10.0]
        condition = _AdvancingCondition(clock)
        controller._rumble_condition = condition

        with patch(
            "xinput_controller.time.perf_counter",
            side_effect=lambda: clock[0],
        ):
            controller._wait_for_rumble_refresh(7, output_active=True)

        self.assertGreater(len(condition.timeouts), 1)
        self.assertTrue(all(
            timeout is not None and 0.0 < timeout <= 0.001
            for timeout in condition.timeouts
        ))
        self.assertAlmostEqual(clock[0], 10.015, places=9)

    def test_dispatch_loop_finally_restores_active_timer_period(self):
        controller = self.make_controller()
        timer_period = object()
        controller._rumble_timer_period = timer_period

        def fail():
            raise RuntimeError("injected dispatch failure")

        controller._rumble_dispatch_loop_impl = fail
        with (
            patch(
                "xinput_controller._end_windows_timer_period",
            ) as end_timer,
            self.assertRaisesRegex(RuntimeError, "injected"),
        ):
            controller._rumble_dispatch_loop()

        end_timer.assert_called_once_with(timer_period)
        self.assertIs(controller._rumble_timer_period, False)

    def test_timer_period_is_held_across_one_active_window(self):
        controller = self.make_controller()
        timer_period = object()
        with (
            patch(
                "xinput_controller._begin_windows_timer_period",
                return_value=timer_period,
            ) as begin_timer,
            patch(
                "xinput_controller._end_windows_timer_period",
            ) as end_timer,
        ):
            controller._begin_rumble_timer_window()
            controller._begin_rumble_timer_window()
            controller._end_rumble_timer_window()
            controller._end_rumble_timer_window()

        begin_timer.assert_called_once_with()
        end_timer.assert_called_once_with(timer_period)
        self.assertIs(controller._rumble_timer_period, False)

    def test_new_sequence_ends_active_wait_after_notification_slice(self):
        controller = self.make_controller()
        clock = [20.0]

        def publish_new_state():
            controller._rumble_sequence += 1

        condition = _AdvancingCondition(clock, on_wait=publish_new_state)
        controller._rumble_condition = condition

        with patch(
            "xinput_controller.time.perf_counter",
            side_effect=lambda: clock[0],
        ):
            controller._wait_for_rumble_refresh(7, output_active=True)

        self.assertEqual(condition.timeouts, [0.001])
        self.assertAlmostEqual(clock[0], 20.001, places=9)

    def test_inactive_wait_remains_notification_driven(self):
        controller = self.make_controller()
        condition = _AdvancingCondition([30.0])
        controller._rumble_condition = condition

        with patch(
            "xinput_controller._begin_windows_timer_period",
        ) as begin_timer:
            controller._wait_for_rumble_refresh(7, output_active=False)

        self.assertEqual(condition.timeouts, [None])
        begin_timer.assert_not_called()

    def test_pending_priority_survives_latest_nonpriority_payload_until_claim(self):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller._rumble_sender_supports_priority = True
        controller._rumble_state = None
        controller._rumble_force_zero = False
        controller._rumble_priority = False
        controller._rumble_sequence = 0
        controller._rumble_peak_output = (0, 0)
        controller.lf_frequency = 90
        controller.hf_frequency = 180
        controller.final_tail_decay_ms = 100.0
        controller.final_tail_strength = 0.0
        controller.max_amplitude = 1000
        sent = []

        controller._queue_rumble(
            0, 0, force_zero=True, priority=True
        )
        controller._queue_rumble(
            700, 500, force_zero=False, priority=False
        )

        self.assertEqual(controller._rumble_state, (90, 700, 180, 500))
        self.assertFalse(controller._rumble_force_zero)
        self.assertTrue(controller._rumble_priority)

        def sender(*state, **metadata):
            sent.append((state, metadata, controller._rumble_priority))
            with controller._rumble_condition:
                controller._rumble_running = False
                controller._rumble_condition.notify_all()

        controller._rumble_sender = sender
        timer_period = object()
        with (
            patch(
                "xinput_controller._begin_windows_timer_period",
                return_value=timer_period,
            ) as begin_timer,
            patch(
                "xinput_controller._end_windows_timer_period",
            ) as end_timer,
        ):
            controller._rumble_dispatch_loop()

        self.assertEqual(sent[0][0], (90, 700, 180, 500))
        self.assertEqual(
            sent[0][1],
            {"priority": True, "force_zero": False},
        )
        self.assertFalse(sent[0][2])
        self.assertFalse(controller._rumble_priority)
        begin_timer.assert_called_once_with()
        end_timer.assert_called_once_with(timer_period)

    def test_dispatch_loop_uses_perf_counter_for_tail_delta(self):
        controller = self.make_controller()
        controller._rumble_condition = threading.Condition()
        controller._rumble_sender_supports_priority = False
        controller._rumble_state = (90, 120, 180, 80)
        controller._rumble_force_zero = False
        controller._rumble_priority = False
        controller.final_tail_decay_ms = 100.0
        controller.final_tail_strength = 0.0
        controller.max_amplitude = 1000
        sent = []

        def sender(*state):
            sent.append(state)
            with controller._rumble_condition:
                controller._rumble_running = False
                controller._rumble_condition.notify_all()

        controller._rumble_sender = sender
        clock = iter((40.0, 40.004, 40.005))
        with (
            patch(
                "xinput_controller.time.perf_counter",
                side_effect=lambda: next(clock),
            ),
            patch(
                "xinput_controller.time.monotonic",
                side_effect=AssertionError("coarse clock used"),
            ),
        ):
            controller._rumble_dispatch_loop()

        self.assertEqual(sent, [(90, 120, 180, 80)])


if __name__ == "__main__":
    unittest.main()
