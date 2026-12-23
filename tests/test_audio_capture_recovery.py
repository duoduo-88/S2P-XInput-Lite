import configparser
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import audio_haptics  # noqa: E402
import console_i18n  # noqa: E402
from audio_haptics import AudioHaptics  # noqa: E402


def _fake_pyaudio(open_error=None):
    """A pyaudiowpatch stand-in whose stream delivers nothing."""

    class Stream:
        def get_read_available(self):
            return 0

        def is_active(self):
            return True

        def stop_stream(self):
            pass

        def close(self):
            pass

    class PyAudio:
        def get_host_api_info_by_type(self, _api):
            return {"defaultOutputDevice": 0}

        def get_device_info_by_index(self, _index):
            return {
                "index": 0, "name": "Speakers", "isLoopbackDevice": True,
                "defaultSampleRate": 48000, "maxInputChannels": 2,
            }

        def open(self, **_kwargs):
            if open_error is not None:
                raise open_error
            return Stream()

        def terminate(self):
            pass

    return types.SimpleNamespace(
        PyAudio=PyAudio, paWASAPI=13, paFloat32=1,
    )


class AudioCaptureRecoveryTests(unittest.TestCase):
    def _audio(self):
        config = configparser.ConfigParser()
        self.assertTrue(config.read(
            ROOT / "src" / "profiles" / "System Default.ini", encoding="utf-8"
        ))
        audio = AudioHaptics(config, lambda *_levels: None)
        audio.mode = "AUDIO"
        return audio

    def _run_capture_once(self, audio, pyaudio):
        """Run one capture pass on this thread, as the capture thread."""
        audio._generation = 1
        audio._thread = threading.current_thread()
        audio._running = True
        stop_event = threading.Event()
        audio._stop_event = stop_event
        restart = Mock(return_value=True)
        with patch.dict(sys.modules, {"pyaudiowpatch": pyaudio}), patch.object(
            audio, "start", restart
        ):
            audio._capture_loop(1, stop_event)
        return restart

    def test_capture_follows_a_new_default_playback_device(self):
        audio = self._audio()
        endpoints = iter(("speakers", "speakers", "virtual-cable"))
        with patch.object(
            audio_haptics, "_default_render_endpoint_id",
            side_effect=lambda: next(endpoints),
        ), patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0):
            restart = self._run_capture_once(audio, _fake_pyaudio())
        # The stale capture ends and a fresh one starts on the new device.
        restart.assert_called_once_with()

    def test_unsupported_process_loopback_restarts_with_all_sound(self):
        audio = self._audio()
        audio.excluded_sources = ("spotify.exe",)
        mixer = Mock(sample_rate=48000, channels=2)
        mixer.get_read_available.return_value = 0
        mixer.unsupported = audio_haptics.ProcessLoopbackUnsupported("E_NOTIMPL")
        # A refresh without a default device does not hide the reason.
        mixer.refresh.side_effect = OSError("no default device")
        with patch.object(
            audio_haptics.ProcessLoopbackMixer, "open", return_value=mixer
        ), patch.object(
            audio_haptics, "process_loopback_supported", return_value=True
        ), patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value="speakers"
        ), patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0), patch(
            "builtins.print"
        ) as printed:
            restart = self._run_capture_once(audio, _fake_pyaudio())
            self.assertFalse(audio._wants_source_filter())
        restart.assert_called_once_with()
        mixer.close.assert_called_once_with()
        lines = [" ".join(map(str, call.args)) for call in printed.call_args_list]
        self.assertTrue(any("E_NOTIMPL" in line for line in lines), lines)

    def test_sources_that_cannot_be_updated_are_reported_then_restart(self):
        audio = self._audio()
        audio.excluded_sources = ("spotify.exe",)
        mixer = Mock(sample_rate=48000, channels=2)
        mixer.get_read_available.return_value = 0
        mixer.unsupported = None
        mixer.refresh.side_effect = OSError("process list unavailable")
        with patch.object(
            audio_haptics.ProcessLoopbackMixer, "open", return_value=mixer
        ), patch.object(
            audio_haptics, "process_loopback_supported", return_value=True
        ), patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value="speakers"
        ), patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0), patch.object(
            AudioHaptics, "SOURCE_REFRESH_GIVE_UP_SECONDS", 0.05
        ), patch.object(AudioHaptics, "CAPTURE_RETRY_SECONDS", 0.0), patch(
            "builtins.print"
        ) as printed:
            restart = self._run_capture_once(audio, _fake_pyaudio())
        self.assertGreater(mixer.refresh.call_count, 1)
        lines = [" ".join(map(str, call.args)) for call in printed.call_args_list]
        reports = [line for line in lines if "process list unavailable" in line]
        self.assertEqual(len(reports), 1, lines)
        # Capture starts over, still hearing only the applications left on.
        restart.assert_called_once_with()
        mixer.close.assert_called_once_with()
        self.assertTrue(audio._wants_source_filter())

    def test_a_stopped_stream_waits_before_reopening_and_reports_once(self):
        audio = self._audio()
        pyaudio = _fake_pyaudio()
        stream_type = type(pyaudio.PyAudio().open())
        waits = []
        original_wait = threading.Event.wait

        def recorded_wait(event, timeout=None):
            waits.append(timeout)
            return original_wait(event, 0)

        with patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value="speakers"
        ), patch.object(stream_type, "is_active", lambda _self: False), patch.object(
            AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0
        ), patch.object(threading.Event, "wait", recorded_wait), patch(
            "builtins.print"
        ) as printed:
            first = self._run_capture_once(audio, pyaudio)
            second = self._run_capture_once(audio, pyaudio)
        first.assert_called_once_with()
        second.assert_called_once_with()
        # Each reopen waits like a failed open, instead of cycling PortAudio
        # as fast as the stream stops.
        self.assertEqual(waits.count(AudioHaptics.CAPTURE_RETRY_SECONDS), 2)
        lines = [" ".join(map(str, call.args)) for call in printed.call_args_list]
        self.assertFalse(any("播放裝置已變更" in line for line in lines), lines)
        self.assertEqual(sum("擷取中斷" in line for line in lines), 1, lines)

    def test_a_new_default_device_reopens_without_waiting(self):
        audio = self._audio()
        endpoints = iter(("speakers", "speakers", "virtual-cable"))
        waits = []
        original_wait = threading.Event.wait

        def recorded_wait(event, timeout=None):
            waits.append(timeout)
            return original_wait(event, 0)

        with patch.object(
            audio_haptics, "_default_render_endpoint_id",
            side_effect=lambda: next(endpoints),
        ), patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0), patch.object(
            threading.Event, "wait", recorded_wait
        ), patch("builtins.print"):
            restart = self._run_capture_once(audio, _fake_pyaudio())
        restart.assert_called_once_with()
        self.assertNotIn(AudioHaptics.CAPTURE_RETRY_SECONDS, waits)

    def test_capture_keeps_running_while_the_device_is_unchanged(self):
        audio = self._audio()
        checks = []

        def endpoint():
            checks.append(1)
            if len(checks) > 5:
                audio._stop_event.set()
            return "speakers"

        with patch.object(
            audio_haptics, "_default_render_endpoint_id", side_effect=endpoint
        ), patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0):
            restart = self._run_capture_once(audio, _fake_pyaudio())
        self.assertGreater(len(checks), 5)
        restart.assert_not_called()

    def test_failed_capture_retries_instead_of_waiting_for_a_reconnect(self):
        audio = self._audio()
        with patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value=None
        ), patch.object(AudioHaptics, "CAPTURE_RETRY_SECONDS", 0.01):
            restart = self._run_capture_once(
                audio, _fake_pyaudio(open_error=OSError("device invalidated"))
            )
        restart.assert_called_once_with()
        self.assertTrue(audio._capture_failure_reported)

    def test_closing_during_the_retry_wait_does_not_restart(self):
        audio = self._audio()
        original_wait = threading.Event.wait

        def close_while_waiting(event, timeout=None):
            event.set()
            return original_wait(event, 0)

        with patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value=None
        ), patch.object(threading.Event, "wait", close_while_waiting):
            restart = self._run_capture_once(
                audio, _fake_pyaudio(open_error=OSError("no device"))
            )
        restart.assert_not_called()

    def test_closing_while_a_failed_capture_is_torn_down_does_not_restart(self):
        audio = self._audio()
        audio.excluded_sources = ("spotify.exe",)
        tearing_down, resume = threading.Event(), threading.Event()
        opened = []

        class FailingMixer:
            sample_rate = 48000
            channels = 2

            def get_read_available(self):
                raise OSError("device invalidated")

            def stop_stream(self):
                tearing_down.set()
                resume.wait(5)

            def close(self):
                pass

        def open_mixer(_excluded):
            opened.append(1)
            return FailingMixer()

        with patch.object(
            audio_haptics.ProcessLoopbackMixer, "open", side_effect=open_mixer
        ), patch.object(
            audio_haptics, "process_loopback_supported", return_value=True
        ), patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value=None
        ), patch.object(AudioHaptics, "CAPTURE_RETRY_SECONDS", 0.0), patch(
            "builtins.print"
        ):
            self.assertTrue(audio.start())
            capture = audio._thread
            self.assertTrue(tearing_down.wait(5))
            # The retry is already decided; only the teardown is left.
            closing = threading.Event()
            audio._level_callback = lambda *_levels: closing.set()
            closed = []
            closer = threading.Thread(target=lambda: closed.append(audio.close()))
            closer.start()
            self.assertTrue(closing.wait(5))
            resume.set()
            closer.join(5)
            capture.join(5)
            self.assertEqual(closed, [True])
            self.assertEqual(len(opened), 1)
            self.assertIsNone(audio._thread)
            self.assertFalse(audio._running)

    def test_starting_again_after_close_restarts_once_teardown_ends(self):
        audio = self._audio()
        worker = Mock()
        worker.is_alive.return_value = True
        audio._thread = worker
        self.assertFalse(audio.close())
        self.assertFalse(audio._restart_after_exit)
        self.assertFalse(audio.start())
        self.assertTrue(audio._restart_after_exit)

    def test_english_start_message_keeps_source_names(self):
        audio = self._audio()
        audio.excluded_sources = ("關閉.exe", "spotify.exe")
        mixer = Mock(sample_rate=48000, channels=2)
        mixer.get_read_available.return_value = 0
        previous = console_i18n.current_language()
        self.addCleanup(console_i18n.set_current_language, previous)
        console_i18n.set_current_language("en")
        with patch.object(
            audio_haptics.ProcessLoopbackMixer, "open", return_value=mixer
        ), patch.object(
            audio_haptics, "process_loopback_supported", return_value=True
        ), patch.object(
            audio_haptics, "_default_render_endpoint_id", return_value=None
        ), patch.object(
            AudioHaptics, "_process_stream", return_value="stopped"
        ), patch("builtins.print") as printed:
            self._run_capture_once(audio, _fake_pyaudio())
        lines = [" ".join(map(str, call.args)) for call in printed.call_args_list]
        self.assertIn(
            'Audio haptics started: excluding "關閉.exe", "spotify.exe"', lines
        )

    def test_process_stream_reports_a_stale_capture(self):
        audio = self._audio()
        audio._running = True
        frames = np.zeros((240, 1), dtype=np.float32).tobytes()

        class Stream:
            def get_read_available(self):
                return 240

            def read(self, *_args, **_kwargs):
                return frames

        calls = []

        def device_check():
            calls.append(1)
            return len(calls) >= 3

        with patch.object(AudioHaptics, "DEVICE_CHECK_SECONDS", 0.0):
            result = audio._process_stream(
                48000, 1, 240, 960, stream=Stream(),
                stop_event=threading.Event(), device_check=device_check,
            )
        self.assertEqual(result, "restart")
        self.assertEqual(len(calls), 3)

    def _levels_for(self, hops):
        """Levels reported while a stream delivers ``hops`` in turn."""
        audio = self._audio()
        audio._running = True
        audio.low_cut_hz = 60.0
        levels, stop_event = [], threading.Event()
        audio._level_callback = lambda *values: levels.append(values)
        pending = [hop.astype(np.float32).tobytes() for hop in hops]

        class Stream:
            def get_read_available(self):
                return 240

            def read(self, *_args, **_kwargs):
                data = pending.pop(0)
                if not pending:
                    stop_event.set()
                return data

        audio._process_stream(
            48000, 1, 240, 960, stream=Stream(), stop_event=stop_event,
        )
        return levels

    def test_one_invalid_sample_does_not_silence_the_rest_of_the_stream(self):
        tone = 0.5 * np.sin(2 * np.pi * 80.0 * np.arange(240 * 60) / 48000)
        hops = list(tone.reshape(60, 240, 1))
        expected = self._levels_for(hops)
        self.assertTrue(expected)
        for value in (np.nan, np.inf):
            with self.subTest(value=value):
                broken = [hop.copy() for hop in hops]
                broken[2][10] = value
                levels = self._levels_for(broken)
                self.assertEqual(len(levels), len(expected))
                for actual, wanted in zip(levels[-1][:2], expected[-1][:2]):
                    self.assertGreater(wanted, 0)
                    self.assertAlmostEqual(actual, wanted, delta=0.05 * wanted)

    @unittest.skipUnless(sys.platform == "win32", "Windows Core Audio")
    def test_default_playback_device_id_is_readable(self):
        # Either an endpoint ID or None (no playback device); never a crash.
        endpoint = audio_haptics._default_render_endpoint_id()
        self.assertTrue(endpoint is None or endpoint.startswith("{"))


if __name__ == "__main__":
    unittest.main()
