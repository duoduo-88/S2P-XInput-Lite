import configparser
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from audio_haptics import (
    AUDIO_BANDS_HZ,
    AudioHaptics,
    _LowHearingFilter,
    _dsp_v2_targets,
    _empty_feature_state,
    _extract_audio_features,
    _route_band_levels,
    _channel_tilts,
    _empty_hf_rhythm_state,
    _empty_texture_state,
    _follow_tilt,
    _hf_rhythm_level,
    _newest_hop_share,
    _onset_corrected_band_rms,
    _onset_strength,
    _spectral_band_rms,
    _texture_offset,
    _texture_tilt,
)


class AudioHapticsBandTests(unittest.TestCase):
    def _default_audio(self, callback=lambda _lf, _hf: None):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(
            ROOT / "src" / "profiles" / "System Default.ini",
            encoding="utf-8",
        ))
        return AudioHaptics(config, callback)

    def _run_synthetic(
        self,
        waveform,
        sample_rate=48000,
        hop_frames=240,
        strength=0.32,
        band_gains=(1.0,) * 6,
    ):
        """Run real waveforms through rolling FFT, feature, and target DSP."""
        analysis_frames = sample_rate // 50
        rolling = np.zeros(analysis_frames, dtype=np.float32)
        previous = (0.0,) * len(AUDIO_BANDS_HZ)
        previous_feature_levels = (0.0,) * len(AUDIO_BANDS_HZ)
        state = _empty_feature_state()
        records = []
        waveform = np.asarray(waveform, dtype=np.float32)
        for start in range(0, len(waveform), hop_frames):
            mono = waveform[start:start + hop_frames]
            if len(mono) != hop_frames:
                mono = np.pad(mono, (0, hop_frames - len(mono)))
            rolling[:-hop_frames] = rolling[hop_frames:]
            rolling[-hop_frames:] = mono
            band_rms = _spectral_band_rms(rolling, sample_rate)
            usable = tuple(max(0.0, (rms - 0.04) / 0.96) for rms in band_rms)
            feature_energies = tuple(
                energy * np.sqrt(gain)
                for energy, gain in zip(usable, band_gains)
            )
            levels = tuple(
                min(1.0, energy * 4.0 * gain * strength)
                for energy, gain in zip(usable, band_gains)
            )
            feature_levels = tuple(min(1.0, energy) for energy in feature_energies)
            lf, hf, state, features, tactile = _dsp_v2_targets(
                levels,
                previous,
                0.0,
                state,
                hop_frames / sample_rate,
                analysis_frames / sample_rate,
                feature_levels=feature_levels,
                previous_feature_levels=previous_feature_levels,
                band_energies=feature_energies,
                hop_rms=float(np.sqrt(np.mean(mono * mono))),
                peak_level=float(np.max(np.abs(mono))),
            )
            records.append((lf, hf, features, tactile, levels))
            previous = levels
            previous_feature_levels = feature_levels
        return records

    @staticmethod
    def _sine(frequency, seconds, amplitude=0.65, sample_rate=48000):
        axis = np.arange(int(seconds * sample_rate), dtype=np.float32) / sample_rate
        return amplitude * np.sin(2.0 * np.pi * frequency * axis)

    def test_six_bands_split_the_high_range_at_4000_hz(self):
        self.assertEqual(
            AUDIO_BANDS_HZ,
            (
                (20.0, 120.0),
                (120.0, 300.0),
                (300.0, 700.0),
                (700.0, 2000.0),
                (2000.0, 4000.0),
                (4000.0, 8000.0),
            ),
        )

    def test_high_frequency_tones_reach_their_separate_bands(self):
        sample_rate = 48000
        sample_count = sample_rate // 50
        time_axis = np.arange(sample_count, dtype=np.float32) / sample_rate

        lower_high = np.sin(2.0 * np.pi * 2500.0 * time_axis)
        upper_high = np.sin(2.0 * np.pi * 6000.0 * time_axis)

        self.assertEqual(
            int(np.argmax(_spectral_band_rms(lower_high, sample_rate))),
            4,
        )
        self.assertEqual(
            int(np.argmax(_spectral_band_rms(upper_high, sample_rate))),
            5,
        )

    def test_packaged_default_detail_boost_is_off(self):
        audio = self._default_audio()
        self.assertEqual(audio.detail_boost, 0.0)
        for level in (0.0, 0.05, 0.3, 1.0):
            self.assertEqual(audio._shape_level(level), level)

    def test_detail_boost_lifts_quiet_levels_but_keeps_full_scale(self):
        audio = self._default_audio()
        audio.detail_boost = 0.4
        self.assertEqual(audio._shape_level(0.0), 0.0)
        self.assertAlmostEqual(audio._shape_level(1.0), 1.0)
        # Above the knee the full power curve applies.
        knee = audio.CURVE_KNEE
        for level in (knee, 0.3, 0.6):
            self.assertAlmostEqual(audio._shape_level(level), level ** 0.6)
        self.assertGreater(audio._shape_level(0.1), 0.2)
        levels = [audio._shape_level(value / 1000) for value in range(1001)]
        self.assertEqual(levels, sorted(levels))

    def test_detail_boost_does_not_amplify_near_gate_background(self):
        audio = self._default_audio()
        audio.detail_boost = 0.4
        # A bare power curve would lift 0.01 to ~0.063 (6x) and turn
        # background sound into constant buzz.
        self.assertLess(audio._shape_level(0.01), 0.01 * 1.3)
        self.assertLess(audio._shape_level(0.02), 0.02 * 1.8)

    def test_detail_boost_is_bounded_when_loaded(self):
        config = configparser.ConfigParser()
        config.read(
            ROOT / "src" / "profiles" / "System Default.ini", encoding="utf-8"
        )
        config.set("audio_haptics", "detail_boost", "0.95")
        self.assertEqual(AudioHaptics(config, lambda *_: None).detail_boost, 0.70)
        config.set("audio_haptics", "detail_boost", "-0.2")
        self.assertEqual(AudioHaptics(config, lambda *_: None).detail_boost, 0.0)

    def test_loud_bass_does_not_leak_into_upper_bands(self):
        sample_rate = 48000
        time_axis = np.arange(sample_rate // 50) / sample_rate
        expected = 0.5 / np.sqrt(2.0)
        for frequency in (40.0, 60.0, 100.0):
            for phase in np.linspace(0.0, np.pi, 8, endpoint=False):
                tone = 0.5 * np.sin(2 * np.pi * frequency * time_axis + phase)
                levels = _spectral_band_rms(tone, sample_rate)
                self.assertGreater(levels[0], expected * 0.7)
                # The former open-edge window leaked ~0.15 of the level here.
                self.assertLess(max(levels[2:]), expected * 0.06)

    def test_balance_moves_middle_band_without_moving_anchors(self):
        middle = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        lf_bias = _route_band_levels(middle, -1.0)
        hf_bias = _route_band_levels(middle, 1.0)
        self.assertGreater(lf_bias[0], hf_bias[0])
        self.assertLess(lf_bias[1], hf_bias[1])

        bass = _route_band_levels((1, 0, 0, 0, 0, 0), 1.0)
        detail = _route_band_levels((0, 0, 0, 0, 0, 1), -1.0)
        self.assertEqual(bass, (1.0, 0.0))
        self.assertEqual(detail, (0.0, 0.75))

    def test_packaged_default_loads_six_gains_and_balance(self):
        audio = self._default_audio()

        self.assertEqual(len(audio.band_gains), 6)
        self.assertEqual(audio.lf_hf_balance, 0.0)

    def test_band_gain_influences_ratios_without_linearly_dominating_them(self):
        audio = self._default_audio()
        raw_rms = (0.40,) * 6
        unity = tuple(
            audio._feature_energy_from_rms(rms, 1.0) for rms in raw_rms
        )
        low_boost = tuple(
            audio._feature_energy_from_rms(rms, 2.0 if index < 2 else 1.0)
            for index, rms in enumerate(raw_rms)
        )
        levels = tuple(min(1.0, energy) for energy in unity)
        unity_features, _ = _extract_audio_features(
            levels, (0.0,) * 6, _empty_feature_state(), 0.005, 0.020,
            band_energies=unity,
        )
        boosted_features, _ = _extract_audio_features(
            levels, (0.0,) * 6, _empty_feature_state(), 0.005, 0.020,
            band_energies=low_boost,
        )

        self.assertAlmostEqual(
            unity_features.low_ratio + unity_features.mid_ratio + unity_features.high_ratio,
            1.0,
        )
        self.assertGreater(boosted_features.low_ratio, unity_features.low_ratio)
        self.assertLess(boosted_features.low_ratio, 0.5)

    def test_band_gain_keeps_the_original_linear_production_curve(self):
        audio = self._default_audio()
        rms = 0.40
        usable = (rms - audio.noise_gate) / (1.0 - audio.noise_gate)
        for gain in (0.0, 0.5, 1.0, 1.5, 2.0):
            expected = min(1.0, usable * 4.0 * gain * audio.strength)
            self.assertAlmostEqual(audio._level_from_rms(rms, gain), expected)

    def test_strength_scales_targets_without_changing_tactile_classification(self):
        waveform = self._sine(6000.0, 0.015)
        low_strength = self._run_synthetic(waveform, strength=0.16)
        high_strength = self._run_synthetic(waveform, strength=0.64)
        low = max(low_strength, key=lambda item: item[3].sharpness)
        high = max(high_strength, key=lambda item: item[3].sharpness)

        for field in (
            "overall_level", "low_ratio", "mid_ratio", "high_ratio",
            "positive_flux", "crest", "energy_stability",
            "sustain_evidence",
        ):
            self.assertAlmostEqual(getattr(low[2], field), getattr(high[2], field))
        for field in ("punch", "weight", "sharpness", "sustain"):
            self.assertAlmostEqual(getattr(low[3], field), getattr(high[3], field))
        self.assertGreater(high[1], low[1])


    def test_sustained_bass_builds_weight_and_sustain_after_its_onset(self):
        records = self._run_synthetic(self._sine(80.0, 0.45))
        first = records[0]
        stable = records[-1]

        self.assertGreater(first[3].punch, stable[3].punch)
        self.assertGreater(stable[3].weight, first[3].weight)
        self.assertGreater(stable[3].sustain, first[3].sustain)
        self.assertGreater(stable[0], stable[1])
        self.assertLess(stable[3].sharpness, stable[3].weight)
        self.assertLess(stable[3].punch, 0.08)

    def test_bass_impact_has_more_punch_and_lf_attack_than_stable_bass(self):
        stable_bass = self._run_synthetic(self._sine(80.0, 0.45))[-1]
        burst = self._sine(80.0, 0.015)
        impact_records = self._run_synthetic(burst)
        impact = max(impact_records, key=lambda record: record[3].punch)
        impact_base_lf, _ = _route_band_levels(impact[4])

        self.assertGreater(impact[3].punch, stable_bass[3].punch)
        self.assertGreater(impact[0], impact_base_lf)
        self.assertGreater(impact[0] - impact_base_lf, impact[1])

    def test_equal_rms_high_crest_pulse_has_more_crest_and_punch(self):
        sample_rate = 48000
        duration = 0.12
        sine = self._sine(500.0, duration, amplitude=0.25)
        # A 1/16-duty pulse needs four times the sine RMS to match hop RMS.
        # That makes its peak ~0.71 here: high crest, but below full scale.
        pulse = np.zeros_like(sine)
        hop = sample_rate // 200
        for start in range(0, len(pulse), hop):
            pulse[start:start + max(1, hop // 16)] = 4.0 * np.sqrt(np.mean(sine * sine))
        sine_record = self._run_synthetic(sine)[-1]
        pulse_record = self._run_synthetic(pulse)[0]

        self.assertAlmostEqual(
            sine_record[2].rms_level, pulse_record[2].rms_level, places=4
        )
        self.assertGreater(pulse_record[2].crest, sine_record[2].crest)
        self.assertGreater(pulse_record[3].punch, sine_record[3].punch)

    def test_high_click_routes_sharp_attack_to_hf(self):
        click = self._sine(6000.0, 0.010)
        record = max(
            self._run_synthetic(click), key=lambda item: item[3].sharpness
        )

        self.assertGreater(record[2].high_ratio, record[2].low_ratio)
        self.assertGreater(record[3].sharpness, record[3].weight)
        self.assertGreater(record[1], record[0])

    def test_sustained_high_tone_keeps_hf_body_without_continuous_sharpness(self):
        records = self._run_synthetic(self._sine(6000.0, 0.45))
        onset = records[0]
        stable = records[-1]

        self.assertGreater(onset[3].punch, stable[3].punch)
        self.assertGreater(onset[3].sharpness, stable[3].sharpness)
        self.assertGreater(stable[1], stable[0])
        self.assertLess(stable[3].sharpness, 0.05)

    def test_mid_body_has_mid_ratio_without_weight_or_sharpness(self):
        stable = self._run_synthetic(self._sine(800.0, 0.45))[-1]

        self.assertGreater(stable[2].mid_ratio, stable[2].low_ratio)
        self.assertGreater(stable[2].mid_ratio, stable[2].high_ratio)
        self.assertLess(stable[3].weight, 0.1)
        self.assertLess(stable[3].sharpness, 0.05)

    def test_broadband_impact_has_bounded_lf_and_hf_attack(self):
        rng = np.random.default_rng(20260912)
        noise = rng.normal(0.0, 0.55, 480).astype(np.float32)
        record = max(self._run_synthetic(noise), key=lambda item: item[3].punch)

        self.assertGreater(record[3].punch, 0.2)
        self.assertGreater(record[0], 0.0)
        self.assertGreater(record[1], 0.0)
        self.assertLessEqual(record[0], 1.0)
        self.assertLessEqual(record[1], 1.0)

    def test_stable_loud_compressed_audio_is_sustain_not_impact(self):
        # Multi-tone constant-amplitude signal: high RMS, low variation,
        # moderate crest, and no recurring spectral onset after settling.
        signal = (
            self._sine(80.0, 0.50, 0.38)
            + self._sine(800.0, 0.50, 0.22)
            + self._sine(6000.0, 0.50, 0.16)
        )
        stable = self._run_synthetic(signal)[-1]

        self.assertGreater(stable[2].overall_level, 0.05)
        self.assertLess(stable[2].positive_flux, 0.08)
        self.assertLess(stable[3].punch, 0.08)
        self.assertGreater(stable[3].sustain, 0.5)

    def test_stable_bass_does_not_hide_a_new_high_event(self):
        silence = np.zeros(48000 // 100, dtype=np.float32)
        bass = self._sine(80.0, 0.25)
        high_burst = self._sine(6000.0, 0.015)
        records = self._run_synthetic(np.concatenate((silence, bass, high_burst, bass)))
        event = max(records, key=lambda item: item[3].sharpness)

        self.assertGreater(event[3].sharpness, 0.1)
        self.assertGreater(event[1], 0.04)

    def test_stable_high_body_does_not_hide_a_new_low_event(self):
        high = self._sine(6000.0, 0.25)
        low_burst = self._sine(80.0, 0.015)
        records = self._run_synthetic(np.concatenate((high, low_burst, high)))
        before = records[49]
        event = max(records[50:53], key=lambda item: item[2].positive_flux)

        self.assertGreater(event[3].punch, 0.2)
        self.assertGreater(event[0], before[0] + 0.3)
        self.assertGreater(event[0], event[1])

    def test_silence_resets_feature_state_before_the_next_attack(self):
        burst = self._sine(80.0, 0.015)
        silence = np.zeros(48000 // 2, dtype=np.float32)
        records = self._run_synthetic(np.concatenate((burst, silence, burst)))
        first = max(records[:3], key=lambda item: item[3].punch)
        second = max(records[-3:], key=lambda item: item[3].punch)

        self.assertGreater(first[3].punch, 0.1)
        self.assertGreater(second[3].punch, first[3].punch * 0.7)
        self.assertEqual(records[-4][2].sustain_evidence, 0.0)

    def test_capture_callback_is_suppressed_after_close(self):
        events = []
        audio = self._default_audio(lambda lf, hf, *_tilts: events.append((lf, hf)))
        audio.mode = "AUDIO"
        audio._running = True
        self.assertTrue(audio._emit_capture_levels(0.7, 0.3, audio._stop_event))
        self.assertTrue(audio.close())
        self.assertFalse(audio._emit_capture_levels(0.9, 0.9, audio._stop_event))
        self.assertEqual(events, [(0.7, 0.3), (0.0, 0.0)])

    def test_switching_to_game_serializes_zero_with_inflight_capture(self):
        callback_entered = threading.Event()
        callback_resume = threading.Event()
        reconfigure_started = threading.Event()
        reconfigure_done = threading.Event()
        events = []

        def callback(lf, hf, *_tilts):
            if lf or hf:
                callback_entered.set()
                self.assertTrue(callback_resume.wait(1.0))
            events.append((lf, hf))

        audio = self._default_audio(callback)
        audio.mode = "AUDIO"
        audio._running = True
        capture = threading.Thread(
            target=audio._emit_capture_levels,
            args=(0.8, 0.4, audio._stop_event),
        )
        capture.start()
        self.assertTrue(callback_entered.wait(1.0))

        config = configparser.ConfigParser()
        self.assertTrue(config.read(
            ROOT / "src" / "profiles" / "System Default.ini",
            encoding="utf-8",
        ))
        config.set("audio_haptics", "mode", "GAME")

        def reconfigure():
            reconfigure_started.set()
            audio.reconfigure(config)
            reconfigure_done.set()

        transition = threading.Thread(target=reconfigure)
        transition.start()
        self.assertTrue(reconfigure_started.wait(1.0))
        reconfigure_done.wait(0.05)
        callback_resume.set()
        capture.join(1.0)
        transition.join(1.0)

        self.assertFalse(capture.is_alive())
        self.assertFalse(transition.is_alive())
        self.assertEqual(events, [(0.8, 0.4), (0.0, 0.0)])

    def test_close_wakes_capture_before_a_blocking_read(self):
        class EmptyStream:
            read_calls = 0

            @staticmethod
            def get_read_available():
                return 0

            def read(self, *_args, **_kwargs):
                self.read_calls += 1
                raise AssertionError("read must wait until a full hop is ready")

        audio = self._default_audio()
        audio.mode = "AUDIO"
        audio._stream = EmptyStream()
        audio._running = True
        capture_thread = threading.Thread(
            target=audio._process_stream,
            args=(48000, 2, 240, 960),
        )
        audio._thread = capture_thread
        capture_thread.start()
        time.sleep(0.01)

        started = time.perf_counter()
        self.assertTrue(audio.close())
        elapsed = time.perf_counter() - started

        self.assertFalse(capture_thread.is_alive())
        self.assertIsNone(audio._thread)
        self.assertEqual(audio._stream.read_calls, 0)
        self.assertLess(elapsed, 0.1)

    def test_start_defers_until_winding_generation_has_exited(self):
        audio = self._default_audio()
        audio.mode = "AUDIO"
        old_thread = Mock()
        old_thread.is_alive.return_value = True
        audio._thread = old_thread
        audio._running = False
        audio._stop_event.set()

        self.assertFalse(audio.start())
        self.assertTrue(audio._restart_after_exit)

        old_thread.is_alive.return_value = False
        new_thread = Mock()
        with patch(
            "audio_haptics.threading.Thread",
            return_value=new_thread,
        ):
            self.assertTrue(audio.start())

        self.assertIs(audio._thread, new_thread)
        self.assertFalse(audio._stop_event.is_set())
        self.assertEqual(audio._generation, 1)
        new_thread.start.assert_called_once_with()

    def test_game_mode_drains_without_dsp_callbacks(self):
        callbacks = []
        audio = self._default_audio(
            lambda lf, hf, *_tilts: callbacks.append((lf, hf))
        )

        class OneHopStream:
            @staticmethod
            def get_read_available():
                return 240

            def read(self, *_args, **_kwargs):
                audio._running = False
                return np.zeros(480, dtype=np.float32).tobytes()

        audio.mode = "GAME"
        audio._stream = OneHopStream()
        audio._running = True
        audio._process_stream(48000, 2, 240, 960)

        self.assertEqual(callbacks, [])

    def test_game_mode_clears_fft_history_before_audio_resumes(self):
        callbacks = []
        audio = self._default_audio(
            lambda lf, hf, *_tilts: callbacks.append((lf, hf))
        )

        class SwitchingStream:
            calls = 0

            @staticmethod
            def get_read_available():
                return 240

            def read(self, *_args, **_kwargs):
                self.calls += 1
                if self.calls == 1:
                    audio.mode = "AUDIO"
                    return np.ones(240, dtype=np.float32).tobytes()
                if self.calls == 2:
                    audio.mode = "GAME"
                    return np.zeros(240, dtype=np.float32).tobytes()
                audio.mode = "AUDIO"
                audio._running = False
                return np.zeros(240, dtype=np.float32).tobytes()

        audio.mode = "AUDIO"
        audio._stream = SwitchingStream()
        audio._running = True
        audio._process_stream(48000, 1, 240, 960)

        self.assertGreater(max(callbacks[0]), 0.0)
        self.assertEqual(callbacks[-1], (0.0, 0.0))

    @staticmethod
    def _chunked_stream(waveform, channels, hop_frames=240):
        """A loopback stand-in that stops delivering after ``waveform``."""
        frames = np.asarray(waveform, dtype=np.float32)
        if frames.ndim == 1:
            # Mono test signals are duplicated onto every channel.
            frames = np.repeat(frames[:, np.newaxis], channels, axis=1)
        chunks = [
            frames[start:start + hop_frames].tobytes()
            for start in range(0, len(frames) - hop_frames + 1, hop_frames)
        ]

        class ChunkStream:
            @staticmethod
            def get_read_available():
                return hop_frames if chunks else 0

            @staticmethod
            def read(*_args, **_kwargs):
                return chunks.pop(0)

        return ChunkStream(), chunks

    def _run_stream(
        self, stream, channels, until, timeout=3.0, with_tilts=False,
        configure=None,
    ):
        callbacks = []
        audio = self._default_audio(
            lambda lf, hf, *tilts: callbacks.append(
                (lf, hf, *tilts) if with_tilts else (lf, hf)
            )
        )
        audio.mode = "AUDIO"
        if configure is not None:
            configure(audio)
        audio._running = True
        capture = threading.Thread(
            target=audio._process_stream,
            args=(48000, channels, 240, 960),
            kwargs={"stream": stream, "stop_event": audio._stop_event},
            daemon=True,
        )
        capture.start()
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline and not until(callbacks):
            time.sleep(0.005)
        return audio, capture, callbacks

    def test_onset_needs_a_clear_jump_over_the_previous_hops(self):
        self.assertEqual(_onset_strength(1.0, [1.0, 1.0, 1.0]), 0.0)
        self.assertEqual(_onset_strength(2.5, [1.0, 1.0, 1.0]), 0.0)
        self.assertEqual(_onset_strength(6.0, [1.0, 1.0, 1.0]), 1.0)
        middle = _onset_strength(4.0, [1.0, 1.0, 1.0])
        self.assertGreater(middle, 0.0)
        self.assertLess(middle, 1.0)
        # Sound out of silence is an onset; near-silence is not.
        self.assertEqual(_onset_strength(0.01, []), 1.0)
        self.assertEqual(_onset_strength(1e-7, []), 0.0)

    def test_onset_correction_lifts_only_the_new_part(self):
        share = _newest_hop_share(960, 240, 48000.0)
        self.assertGreater(share, 0.25)
        self.assertLess(share, 0.40)
        cap = 1.0 / np.sqrt(share)
        # Out of silence a band is lifted by the full under-read.
        lifted = _onset_corrected_band_rms((0.5,), (0.0,), 1.0, share)
        self.assertAlmostEqual(lifted[0], 0.5 * cap, places=6)
        # A band that did not change, or no onset, is left alone.
        self.assertEqual(
            _onset_corrected_band_rms((0.5,), (0.5,), 1.0, share), (0.5,)
        )
        self.assertEqual(
            _onset_corrected_band_rms((0.5,), (0.0,), 0.0, share), (0.5,)
        )
        # A falling band is never lowered, and half an onset lifts halfway.
        self.assertEqual(
            _onset_corrected_band_rms((0.3,), (0.6,), 1.0, share), (0.3,)
        )
        half = _onset_corrected_band_rms((0.5,), (0.0,), 0.5, share)
        self.assertAlmostEqual(half[0], 0.5 + 0.5 * (0.5 * cap - 0.5))

    def _first_levels(self, waveform, hops):
        stream, chunks = self._chunked_stream(waveform, 1)
        audio, capture, callbacks = self._run_stream(
            stream, 1, lambda seen: len(seen) >= hops
        )
        audio._stop_event.set()
        capture.join(1.0)
        return [max(lf, hf) for lf, hf in callbacks[:hops]]

    def test_new_sound_reaches_its_level_one_hop_sooner(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 10) / sample_rate
        waveform = np.concatenate((
            np.zeros(sample_rate // 50),
            0.4 * np.sin(2 * np.pi * 1000 * t),
        )).astype(np.float32)
        hops = len(waveform) // 240
        corrected = self._first_levels(waveform, hops)
        with patch("audio_haptics.ONSET_RATIO_START", 1e9), patch(
            "audio_haptics.ONSET_RATIO_FULL", 2e9
        ):
            plain = self._first_levels(waveform, hops)
        onset = next(i for i, level in enumerate(plain) if level > 0.0)
        self.assertGreater(corrected[onset], plain[onset] * 1.2)
        # Steady sound afterwards is unchanged, apart from the slow
        # followers remembering a slightly stronger first hop.
        for got, want in zip(corrected[onset + 6:], plain[onset + 6:]):
            self.assertLessEqual(abs(got - want), 0.03 * max(want, 1e-3))

    def test_steady_bass_is_not_lifted(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 5) / sample_rate
        waveform = (0.4 * np.sin(2 * np.pi * 40 * t)).astype(np.float32)
        hops = len(waveform) // 240
        corrected = self._first_levels(waveform, hops)
        with patch("audio_haptics.ONSET_RATIO_START", 1e9), patch(
            "audio_haptics.ONSET_RATIO_FULL", 2e9
        ):
            plain = self._first_levels(waveform, hops)
        for got, want in zip(corrected[6:], plain[6:]):
            self.assertLessEqual(abs(got - want), 0.03 * max(want, 1e-3))

    def test_hf_rhythm_pulses_on_each_sharp_attack(self):
        state = _empty_hf_rhythm_state()
        hit = (0.0, 0.0, 0.0, 0.05, 0.0, 0.0)
        silent = (0.0,) * len(AUDIO_BANDS_HZ)
        pulses = []
        for _beat in range(8):
            for index in range(50):
                level, state = _hf_rhythm_level(
                    hit if index < 10 else silent, state, 0.005, 1.0
                )
                pulses.append(level)
        last_beat = pulses[-50:]
        self.assertGreater(max(last_beat), 0.95)
        self.assertLess(min(last_beat), 0.1)

    def test_hf_rhythm_follows_loudness_and_strength(self):
        def first_pulse(energy, strength):
            level, _state = _hf_rhythm_level(
                (0.0, 0.0, 0.0, energy, 0.0, 0.0),
                _empty_hf_rhythm_state(), 0.005, strength,
            )
            return level

        # A quiet attack, or a low Strength, pulses lightly.
        self.assertAlmostEqual(first_pulse(0.05, 1.0), 1.0)
        self.assertAlmostEqual(first_pulse(0.01, 1.0), 0.3)
        self.assertAlmostEqual(first_pulse(0.01, 0.5), 0.15)
        self.assertEqual(first_pulse(0.0, 1.0), 0.0)

    def test_hf_rhythm_ignores_swells_and_held_notes(self):
        state = _empty_hf_rhythm_state()
        levels = []
        # A note fades in over 300 ms, swells twice, and holds.
        for hop in range(600):
            seconds = hop * 0.005
            swell = min(1.0, seconds / 0.3) * (
                0.6 + 0.4 * np.sin(2 * np.pi * seconds) ** 2
            )
            energies = (0.0, 0.0, 0.0, 0.05 * swell, 0.03 * swell, 0.0)
            level, state = _hf_rhythm_level(energies, state, 0.005, 1.0)
            levels.append(level)
        # Only the very start of the fade-in, still quiet, reads as a rise.
        self.assertLess(max(levels), 0.25)
        self.assertLess(max(levels[100:]), 0.001)

    def test_hf_rhythm_ignores_a_melody_moving_between_bands(self):
        state = _empty_hf_rhythm_state()
        levels = []
        for hop in range(600):
            band = 2 + (hop // 40) % 4
            vibrato = 1.0 + 0.1 * np.sin(2 * np.pi * 6 * hop * 0.005)
            energies = [0.0] * len(AUDIO_BANDS_HZ)
            energies[band] = 0.05 * vibrato
            level, state = _hf_rhythm_level(energies, state, 0.005, 1.0)
            levels.append(level)
        # The first note out of silence is an attack; no note change is.
        self.assertGreater(levels[0], 0.5)
        self.assertLess(max(levels[60:]), 0.01)

    def test_hf_rhythm_ignores_bass(self):
        state = _empty_hf_rhythm_state()
        for index in range(200):
            bass = 0.5 if index % 50 < 10 else 0.0
            level, state = _hf_rhythm_level(
                (bass, 0.3 * bass, 0.0, 0.0, 0.0, 0.0), state, 0.005, 1.0
            )
            self.assertEqual(level, 0.0)

    def _hf_levels(self, waveform, amount):
        hops = len(waveform) // 240
        stream, _chunks = self._chunked_stream(waveform, 1)

        def configure(audio):
            audio.hf_rhythm = amount

        audio, capture, callbacks = self._run_stream(
            stream, 1, lambda seen: len(seen) >= hops, timeout=10.0,
            configure=configure,
        )
        audio._stop_event.set()
        capture.join(1.0)
        self.assertGreaterEqual(len(callbacks), hops)
        return callbacks[:hops]

    @staticmethod
    def _bass_drone(t):
        return 0.35 * (
            np.sin(2 * np.pi * 45 * t) + 0.5 * np.sin(2 * np.pi * 90 * t)
        )

    def test_hf_rhythm_brings_a_quiet_beat_out_over_a_bass_drone(self):
        t = np.arange(48000 * 2) / 48000
        pluck = np.exp(-(t % 0.25) / 0.06) * np.sin(2 * np.pi * 1500 * t)
        waveform = (self._bass_drone(t) + 0.12 * pluck).astype(np.float32)
        plain = self._hf_levels(waveform, 0.0)
        rhythm = self._hf_levels(waveform, 1.0)
        later = slice(len(plain) // 2, None)
        plain_hf = [hf for _lf, hf in plain[later]]
        rhythm_hf = [hf for _lf, hf in rhythm[later]]
        # Without it the beat is lost: HF stays near zero under the drone.
        self.assertLess(max(plain_hf), 0.05)
        # System Default Strength is 0.40, so even at the top this quiet beat
        # pulses lightly.
        self.assertGreater(max(rhythm_hf), 0.10)
        self.assertLess(min(rhythm_hf), 0.5 * max(rhythm_hf))
        # LF, the drone, is untouched.
        self.assertEqual(
            [lf for lf, _hf in plain], [lf for lf, _hf in rhythm]
        )

    def test_hf_rhythm_stays_off_through_a_swelling_held_note(self):
        sample_rate = 48000
        t = np.arange(sample_rate * 3) / sample_rate
        swell = np.clip(t / 0.15, 0, 1) * (
            0.5 + 0.5 * np.sin(2 * np.pi * t - np.pi / 2) ** 2
        )
        tone = sum(
            0.7 ** h * np.sin(2 * np.pi * 523 * h * t) for h in range(1, 8)
        )
        waveform = (self._bass_drone(t) + 0.25 * swell * tone).astype(
            np.float32
        )
        plain = self._hf_levels(waveform, 0.0)
        rhythm = self._hf_levels(waveform, 1.0)
        later = slice(len(plain) // 4, None)
        added = [
            got[1] - base[1] for got, base in zip(rhythm[later], plain[later])
        ]
        self.assertLess(max(added), 0.02)

    def test_low_hearing_filter_weights_sub_bass_like_hearing(self):
        sample_rate = 48000
        t = np.arange(sample_rate) / sample_rate

        def gain(frequency):
            output = _LowHearingFilter(sample_rate).process(
                np.sin(2 * np.pi * frequency * t)
            )
            return float(np.sqrt(2 * np.mean(output[sample_rate // 2:] ** 2)))

        self.assertAlmostEqual(gain(40), 0.54, delta=0.02)
        self.assertAlmostEqual(gain(50), 0.71, delta=0.02)
        self.assertAlmostEqual(gain(60), 0.82, delta=0.02)
        self.assertAlmostEqual(gain(100), 0.97, delta=0.02)
        self.assertAlmostEqual(gain(300), 1.00, delta=0.01)
        # State carries across hops: filtering in pieces equals one pass.
        signal = np.sin(2 * np.pi * 50 * t[:960]).astype(np.float32)
        whole = _LowHearingFilter(sample_rate).process(signal)
        pieces = _LowHearingFilter(sample_rate)
        joined = np.concatenate(
            [pieces.process(signal[i:i + 240]) for i in range(0, 960, 240)]
        )
        np.testing.assert_allclose(whole, joined, atol=1e-6)

    def test_sub_bass_rumbles_less_than_bass_of_equal_level(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 2) / sample_rate

        def settled_lf(frequency, low_cut=None):
            tone = (0.3 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)
            stream, chunks = self._chunked_stream(tone, 1)
            hops = len(chunks)

            def configure(audio):
                if low_cut is not None:
                    audio.low_cut_hz = low_cut

            audio, capture, callbacks = self._run_stream(
                stream, 1, lambda seen, n=hops: len(seen) >= n,
                configure=configure,
            )
            audio._stop_event.set()
            capture.join(1.0)
            return float(np.mean([lf for lf, _hf in callbacks[hops // 2:hops]]))

        # A 40 Hz line the ear barely hears rumbles well under a 100 Hz one.
        self.assertLess(settled_lf(40), 0.75 * settled_lf(100))
        # A higher Low Cut takes more off, and 0 leaves it as loud as bass.
        self.assertLess(settled_lf(40, 80), 0.8 * settled_lf(40))
        self.assertGreater(settled_lf(40, 0), 0.95 * settled_lf(100, 0))

    def test_low_cut_is_read_from_the_profile_and_bounded(self):
        def low_cut(value):
            config = configparser.ConfigParser()
            config.read_dict({"audio_haptics": {"low_cut_hz": value}})
            return AudioHaptics(config, lambda *_args: None).low_cut_hz

        self.assertEqual(low_cut("30"), 30.0)
        self.assertEqual(low_cut("0"), 0.0)
        self.assertEqual(low_cut("200"), 80.0)
        self.assertEqual(
            AudioHaptics(configparser.ConfigParser(), lambda *_a: None)
            .low_cut_hz,
            50.0,
        )

    def test_loopback_stall_releases_rumble_instead_of_holding_it(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 5) / sample_rate
        bass = 0.4 * np.sin(2 * np.pi * 60 * t)
        stream, chunks = self._chunked_stream(bass, 2)
        real_hops = len(chunks)
        audio, capture, callbacks = self._run_stream(
            stream, 2, lambda seen: bool(seen) and seen[-1] == (0.0, 0.0)
        )
        settled_count = len(callbacks)
        time.sleep(0.08)
        audio._stop_event.set()
        capture.join(1.0)

        self.assertEqual(callbacks[-1], (0.0, 0.0))
        self.assertGreater(max(lf for lf, _hf in callbacks[:real_hops]), 0.2)
        tail = [lf for lf, _hf in callbacks[real_hops:]]
        self.assertTrue(tail)
        self.assertTrue(all(b <= a for a, b in zip(tail, tail[1:])))
        # Once released, a silent stream stops producing callback traffic.
        self.assertEqual(len(callbacks), settled_count)

    def test_stream_that_never_delivers_audio_emits_nothing(self):
        stream, _chunks = self._chunked_stream(np.zeros(0), 2)
        audio, capture, callbacks = self._run_stream(
            stream, 2, lambda _seen: False, timeout=0.15
        )
        audio._stop_event.set()
        capture.join(1.0)
        self.assertEqual(callbacks, [])

    def test_identical_stereo_matches_mono_band_levels(self):
        sample_rate = 48000
        t = np.arange(960) / sample_rate
        mono = (0.5 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
        stereo = np.stack((mono, mono), axis=1)
        np.testing.assert_allclose(
            _spectral_band_rms(stereo, sample_rate),
            _spectral_band_rms(mono, sample_rate),
            rtol=1e-5,
        )

    def test_surround_endpoint_does_not_dilute_stereo_content(self):
        sample_rate = 48000
        t = np.arange(960) / sample_rate
        mono = (0.5 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
        stereo = np.stack((mono, mono), axis=1)
        surround = np.zeros((960, 8), dtype=np.float32)
        surround[:, :2] = stereo
        np.testing.assert_allclose(
            _spectral_band_rms(surround, sample_rate),
            _spectral_band_rms(stereo, sample_rate),
            rtol=1e-5,
        )
        # LFE-only content reads like one stereo channel (half), not the
        # 1/6 that averaging all six channels used to leave.
        lfe_only = np.zeros((960, 6), dtype=np.float32)
        lfe_only[:, 3] = mono
        left_only = np.zeros((960, 2), dtype=np.float32)
        left_only[:, 0] = mono
        np.testing.assert_allclose(
            _spectral_band_rms(lfe_only, sample_rate),
            _spectral_band_rms(left_only, sample_rate),
            rtol=1e-5,
        )

    def test_wide_stereo_keeps_the_original_downmix_level(self):
        # Uncorrelated L/R must not read louder than the original
        # (L + R) / 2 downmix; summing power did, by about 3 dB.
        rng = np.random.default_rng(7)
        stereo = (0.1 * rng.standard_normal((960, 2))).astype(np.float32)
        np.testing.assert_allclose(
            _spectral_band_rms(stereo, 48000),
            _spectral_band_rms(stereo.mean(axis=1), 48000),
            rtol=1e-5,
        )

    def test_surround_capture_matches_stereo_capture(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 10) / sample_rate
        bass = (0.4 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
        stereo = np.stack((bass, bass), axis=1)
        surround = np.zeros((len(bass), 8), dtype=np.float32)
        surround[:, :2] = stereo
        results = []
        for frames, channels in ((stereo, 2), (surround, 8)):
            stream, chunks = self._chunked_stream(frames, channels)
            hops = len(chunks)
            audio, capture, callbacks = self._run_stream(
                stream, channels, lambda seen, n=hops: len(seen) >= n
            )
            audio._stop_event.set()
            capture.join(1.0)
            results.append(callbacks[:hops])
        np.testing.assert_allclose(results[0], results[1], rtol=1e-4, atol=1e-6)

    def test_channel_tilts_follow_the_bands_driving_each_actuator(self):
        sub_bass = _channel_tilts((1.0, 0, 0, 0, 0, 0))
        low_mid = _channel_tilts((0, 1.0, 0, 0, 0, 0))
        self.assertAlmostEqual(sub_bass[0], -1.0)
        self.assertAlmostEqual(low_mid[0], 1.0)
        self.assertEqual(sub_bass[1], 1.0)
        bright = _channel_tilts((0, 0, 0, 0, 0, 1.0))
        dull = _channel_tilts((0, 0, 1.0, 0, 0, 0))
        self.assertAlmostEqual(bright[2], 1.0)
        self.assertAlmostEqual(dull[2], -1.0)
        self.assertEqual(_channel_tilts((0.0,) * 6), (0.0, 0.0, 0.0, 0.0))
        quiet = _channel_tilts((0.01, 0, 0, 0, 0, 0))
        self.assertLess(quiet[1], 1.0)

    def test_tilt_holds_without_presence_and_moves_with_it(self):
        self.assertEqual(_follow_tilt(0.5, -1.0, 0.0, 0.005), 0.5)
        moved = _follow_tilt(0.5, -1.0, 1.0, 0.005)
        self.assertLess(moved, 0.5)
        self.assertGreater(moved, -1.0)

    def test_capture_emits_tilts_that_follow_bass_pitch(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 5) / sample_rate
        results = {}
        for frequency in (45.0, 220.0):
            tone = (0.4 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)
            stream, chunks = self._chunked_stream(tone, 2)
            hops = len(chunks)
            audio, capture, callbacks = self._run_stream(
                stream, 2, lambda seen, n=hops: len(seen) >= n,
                with_tilts=True,
            )
            audio._stop_event.set()
            capture.join(1.0)
            self.assertEqual(len(callbacks[0]), 4)
            results[frequency] = callbacks[hops - 1][2]
        # The onset's texture raise is still fading 200 ms in, so the low
        # tone has not reached its full spectral depth yet.
        self.assertLess(results[45.0], -0.2)
        self.assertGreater(results[220.0], 0.3)

    def _capture_tilts(self, waveform):
        stream, chunks = self._chunked_stream(waveform, 2)
        hops = len(chunks)
        audio, capture, callbacks = self._run_stream(
            stream, 2, lambda seen, n=hops: len(seen) >= n, with_tilts=True,
        )
        audio._stop_event.set()
        capture.join(1.0)
        return callbacks[:hops]

    def test_quiet_sound_lowers_frequency_more_than_loud_sound(self):
        t = np.arange(48000 * 6 // 10) / 48000
        # The Low band is hearing-weighted and reads 60 Hz at 0.82, so these
        # amplitudes give the band levels of 0.5 and 0.08 unweighted.
        loud = self._capture_tilts(0.61 * np.sin(2 * np.pi * 60 * t))
        quiet = self._capture_tilts(0.0976 * np.sin(2 * np.pi * 60 * t))
        # 300 ms in: before the sustain drop dominates either tone.
        self.assertLess(quiet[60][2], loud[60][2] - 0.2)

    def test_ring_out_lowers_frequency_but_steady_sound_holds(self):
        t = np.arange(48000 * 6 // 10) / 48000
        rng = np.random.default_rng(11)
        boom = 0.9 * rng.standard_normal(len(t)) * np.exp(-t / 0.25)
        ring = self._capture_tilts(boom.astype(np.float32))
        peak_index = max(range(len(ring)), key=lambda i: ring[i][3])
        self.assertGreater(ring[peak_index][3], 0.5)
        self.assertLess(
            min(record[3] for record in ring[peak_index:]),
            ring[peak_index][3] - 0.5,
        )
        t = np.arange(48000 * 2) / 48000
        engine = self._capture_tilts(
            0.35 * np.sin(2 * np.pi * 90 * t)
            + 0.175 * np.sin(2 * np.pi * 180 * t)
        )
        settled = [record[2] for record in engine[200:]]
        self.assertLess(max(settled) - min(settled), 0.1)
        self.assertGreater(min(settled), -0.3)

    def test_loudness_is_judged_against_recent_sound(self):
        t = np.arange(48000 * 3) / 48000
        tone = np.sin(2 * np.pi * 70 * t)
        full = self._capture_tilts(0.6 * tone)
        lowered = self._capture_tilts(0.2 * tone)
        # Lowering the volume by 10 dB barely moves the frequency.
        self.assertLess(abs(full[-1][2] - lowered[-1][2]), 0.15)
        # The same soft passage right after a loud one reads as faint.
        scene = np.concatenate([0.6 * tone[:96000], 0.15 * tone[:96000]])
        tilts = self._capture_tilts(scene)
        self.assertLess(tilts[440][2], tilts[380][2] - 0.2)

    def test_sharp_hits_raise_frequency(self):
        rng = np.random.default_rng(3)
        clicks = np.zeros(48000, dtype=np.float32)
        for start in range(0, len(clicks), 7200):
            clicks[start:start + 480] = 0.9 * rng.standard_normal(480)
        tilts = self._capture_tilts(clicks)
        self.assertGreater(max(record[3] for record in tilts), 0.6)

    def test_repeating_hits_keep_a_steady_pitch(self):
        sample_rate = 48000
        t = np.arange(sample_rate * 4) / sample_rate
        # A plucked 58 Hz bass note every 0.4 s, each ringing out.
        bass = 0.4 * np.exp(-(t % 0.4) / 0.15) * np.sin(2 * np.pi * 58 * t)
        stream, chunks = self._chunked_stream(bass.astype(np.float32), 1)
        hops = len(chunks)
        audio, capture, callbacks = self._run_stream(
            stream, 1, lambda seen, n=hops: len(seen) >= n,
            timeout=10.0, with_tilts=True,
        )
        audio._stop_event.set()
        capture.join(1.0)
        lf_tilts = [record[2] for record in callbacks[:hops]]
        note = 80
        first = np.ptp(lf_tilts[:note])
        last = np.ptp(lf_tilts[-note:])
        # The first note flicks the pitch up and lets it ring down; once the
        # notes keep coming, the pitch holds.
        self.assertGreater(first, 0.4)
        self.assertLess(last, 0.3 * first)

    def test_steady_low_bass_rumbles_smoothly(self):
        sample_rate = 48000
        t = np.arange(sample_rate // 2) / sample_rate
        for frequency in (45, 58, 65):
            tone = (0.3 * np.sin(2 * np.pi * frequency * t)).astype(np.float32)
            stream, chunks = self._chunked_stream(tone, 1)
            hops = len(chunks)
            audio, capture, callbacks = self._run_stream(
                stream, 1, lambda seen, n=hops: len(seen) >= n
            )
            audio._stop_event.set()
            capture.join(1.0)
            settled = np.array([lf for lf, _hf in callbacks[hops // 2:hops]])
            # The window holds only a cycle or two, yet the level holds.
            self.assertLess(np.ptp(settled), 0.06 * settled.mean(), frequency)

    def test_texture_offset_cues(self):
        def features(slow, sustain, valid=True, fast=None):
            return SimpleNamespace(
                valid=valid, slow_envelope=slow, sustain_evidence=sustain,
                fast_envelope=slow if fast is None else fast,
            )

        def tactile(punch):
            return SimpleNamespace(punch=punch)

        hit, state = _texture_offset(
            features(0.0, 0.0), tactile(1.0), _empty_texture_state(), 0.005,
        )
        self.assertGreater(hit, 0.6)
        quiet, _ = _texture_offset(
            features(0.0, 0.0), tactile(0.0), _empty_texture_state(), 0.005,
        )
        loud, _ = _texture_offset(
            features(0.2, 0.0), tactile(0.0), _empty_texture_state(), 0.005,
        )
        self.assertLess(quiet, -0.4)
        self.assertAlmostEqual(loud, 0.0)
        # A steady sound builds the sustain drop; a new hit restarts it.
        state = _empty_texture_state()
        for _ in range(200):
            steady, state = _texture_offset(
                features(0.2, 1.0), tactile(0.0), state, 0.005,
            )
        self.assertAlmostEqual(state.sustain_age, 1.0)
        # Steady sound only sinks slightly.
        self.assertAlmostEqual(steady, -0.2, places=2)
        settled = state
        _, state = _texture_offset(
            features(0.2, 1.0), tactile(1.0), state, 0.005,
        )
        self.assertLess(state.sustain_age, 0.7)
        # A ring-out (5 ms envelope well under the 80 ms one) lowers it more.
        decay_state = settled
        for _ in range(20):
            decaying, decay_state = _texture_offset(
                features(0.2, 0.0, fast=0.1), tactile(0.0), decay_state,
                0.005,
            )
        self.assertLess(decaying, -0.5)
        # After a loud stretch, a level that is loud from silence is faint.
        fresh, _ = _texture_offset(
            features(0.04, 0.0), tactile(0.0), _empty_texture_state(), 0.005,
        )
        adapted, _ = _texture_offset(
            features(0.04, 0.0), tactile(0.0), settled, 0.005,
        )
        self.assertAlmostEqual(fresh, 0.0, places=2)
        self.assertLess(adapted, -0.3)
        # Silence adds no offset and lets both cues fade.
        offset, faded = _texture_offset(
            features(0.0, 0.0, valid=False), tactile(0.0), state, 0.1,
        )
        self.assertEqual(offset, 0.0)
        self.assertLess(faded.transient, state.transient)
        self.assertEqual(_texture_tilt(1.0, 1.0), 1.0)
        self.assertEqual(_texture_tilt(-1.0, -1.0), -1.0)

    def test_tilt_rises_faster_for_a_transient_and_falls_slower(self):
        calm = _follow_tilt(0.0, 1.0, 1.0, 0.005)
        urgent = _follow_tilt(0.0, 1.0, 1.0, 0.005, urgency=1.0)
        falling = _follow_tilt(1.0, 0.0, 1.0, 0.005)
        self.assertGreater(urgent, 2.0 * calm)
        self.assertLess(1.0 - falling, urgent)


if __name__ == "__main__":
    unittest.main()
