import configparser
import sys
import threading
import time
import unittest
from pathlib import Path

import numpy as np

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import audio_sources  # noqa: E402
from audio_sources import (  # noqa: E402
    AUDCLNT_S_NO_SINGLE_PROCESS,
    AudioSession,
    ProcessLoopbackMixer,
    ProcessLoopbackUnsupported,
    format_source_list,
    parse_source_list,
)
from gui_sections.audio_haptics import audio_source_choices  # noqa: E402
from settings_schema import normalize_section_values  # noqa: E402
from unsaved_changes import describe_settings_changes  # noqa: E402


class FakeCapture:
    """Delivers queued chunks as a process loopback client would."""

    def __init__(self, pid, exe):
        self.pid = pid
        self.exe = exe
        self.queue = []
        self.pending = []
        self.pending_frames = 0
        self.failed = False
        self.closed = False

    def deliver(self, value, frames=480):
        self.queue.append(np.full((frames, 2), value, dtype=np.float32))

    def poll(self, max_frames):
        for chunk in self.queue:
            self.pending.append(chunk)
            self.pending_frames += len(chunk)
        self.queue.clear()
        while self.pending_frames > max_frames:
            self.pending_frames -= len(self.pending.pop(0))

    take = audio_sources._ProcessCapture.take

    def close(self):
        self.closed = True


class SourceListTests(unittest.TestCase):
    def test_names_are_lowercased_sorted_and_deduplicated(self):
        self.assertEqual(
            parse_source_list("Spotify.exe; discord.exe,, spotify.EXE\n"),
            ("discord.exe", "spotify.exe"),
        )
        self.assertEqual(
            format_source_list(["B.exe", "a.exe"]), "a.exe, b.exe"
        )
        self.assertEqual(parse_source_list(""), ())
        self.assertEqual(parse_source_list(None), ())

    def test_text_that_cannot_be_a_file_name_is_dropped(self):
        self.assertEqual(
            parse_source_list(r"c:\games\x.exe, ok.exe, a*b"), ("ok.exe",)
        )

    def test_names_the_settings_file_cannot_store_are_dropped(self):
        # configparser interpolation would fail to write or read a '%'.
        self.assertEqual(parse_source_list("50%off.exe, ok.exe"), ("ok.exe",))
        config = configparser.ConfigParser()
        config["audio_haptics"] = {}
        config.set(
            "audio_haptics", "excluded_sources",
            format_source_list("50%off.exe, ok.exe"),
        )
        self.assertEqual(config.get("audio_haptics", "excluded_sources"), "ok.exe")


class SessionPidTests(unittest.TestCase):
    def test_a_session_of_several_processes_names_its_first_process(self):
        self.assertTrue(audio_sources._usable_session_pid(0, 1200))
        self.assertTrue(audio_sources._usable_session_pid(
            AUDCLNT_S_NO_SINGLE_PROCESS, 1200
        ))
        self.assertFalse(audio_sources._usable_session_pid(0, 0))
        self.assertFalse(audio_sources._usable_session_pid(-2147024809, 1200))

    def test_schema_reads_and_writes_the_list(self):
        values = normalize_section_values(
            "audio_haptics",
            {"excluded_sources": "Spotify.exe, discord.exe"},
            strict=True,
        )
        self.assertEqual(
            values["excluded_sources"], ("discord.exe", "spotify.exe")
        )
        defaults = normalize_section_values("audio_haptics", {}, strict=True)
        self.assertEqual(defaults["excluded_sources"], ())

    def test_unsaved_changes_list_the_applications(self):
        def snapshot(value):
            return {"sections": {"audio_haptics": {"excluded_sources": value}}}

        changes = describe_settings_changes(
            snapshot(()), snapshot(("spotify.exe",)), language="en"
        )
        self.assertIn("none → spotify.exe", changes[0].text())


class SourceChoiceTests(unittest.TestCase):
    def test_playing_first_and_excluded_kept(self):
        sessions = [
            AudioSession(1, "steam.exe", False),
            AudioSession(2, "spotify.exe", True),
            AudioSession(3, "chrome.exe", False),
            AudioSession(4, "chrome.exe", True),
        ]
        self.assertEqual(
            audio_source_choices(sessions, "discord.exe, steam.exe"),
            [
                ("chrome.exe", True, True),
                ("spotify.exe", True, True),
                ("discord.exe", False, False),
                ("steam.exe", False, False),
            ],
        )


class MixerTests(unittest.TestCase):
    def make_mixer(self, sessions, excluded=(), parents=None):
        captures = {}

        def factory(pid, exe):
            capture = FakeCapture(pid, exe)
            captures[pid] = capture
            return capture

        mixer = ProcessLoopbackMixer(
            excluded,
            session_lister=lambda: list(sessions),
            capture_factory=factory,
            process_parents=lambda _pids: dict(parents or {}),
        )
        mixer.refresh()
        return mixer, captures

    def test_excluded_applications_are_not_captured(self):
        sessions = [
            AudioSession(1, "game.exe", True),
            AudioSession(2, "discord.exe", True),
        ]
        mixer, captures = self.make_mixer(sessions, "Discord.exe")
        self.assertEqual(set(captures), {1})
        self.assertEqual(mixer.sources, ("game.exe",))

    def test_streams_are_summed_in_step(self):
        sessions = [AudioSession(1, "a.exe", True), AudioSession(2, "b.exe", True)]
        mixer, captures = self.make_mixer(sessions)
        captures[1].deliver(0.25)
        captures[1].deliver(0.25)
        # b.exe is one packet behind: only the frames both delivered count.
        captures[2].deliver(0.5)
        self.assertEqual(mixer.get_read_available(), 480)
        out = np.frombuffer(mixer.read(480), dtype=np.float32)
        np.testing.assert_allclose(out, 0.75)
        self.assertEqual(mixer.get_read_available(), 0)

    def test_a_stalled_application_does_not_hold_the_others(self):
        sessions = [AudioSession(1, "a.exe", True), AudioSession(2, "b.exe", True)]
        mixer, captures = self.make_mixer(sessions)
        for _ in range(6):
            captures[1].deliver(0.25)
        self.assertEqual(mixer.get_read_available(), 6 * 480)
        out = np.frombuffer(mixer.read(480), dtype=np.float32)
        np.testing.assert_allclose(out, 0.25)

    def test_refresh_follows_sessions_and_new_exclusions(self):
        sessions = [AudioSession(1, "a.exe", True)]
        mixer, captures = self.make_mixer(sessions)
        sessions.append(AudioSession(2, "b.exe", True))
        mixer.refresh()
        self.assertEqual(mixer.sources, ("a.exe", "b.exe"))
        mixer.set_excluded("a.exe")
        mixer.refresh()
        self.assertTrue(captures[1].closed)
        self.assertEqual(mixer.sources, ("b.exe",))
        sessions.clear()
        mixer.refresh()
        self.assertTrue(captures[2].closed)
        self.assertEqual(mixer.get_read_available(), 0)

    def test_a_process_that_refuses_is_not_retried_every_refresh(self):
        attempts = []

        def refusing(pid, exe):
            attempts.append(pid)
            raise OSError("refused")

        now = [100.0]
        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=refusing,
            process_parents=lambda _pids: {},
            clock=lambda: now[0],
        )
        mixer.refresh()
        mixer.refresh()
        self.assertEqual(attempts, [7])
        # A refusal can be passing (a slow activation): it is tried again.
        now[0] += audio_sources.REFUSED_RETRY_SECONDS
        mixer.refresh()
        self.assertEqual(attempts, [7, 7])
        self.assertFalse(mixer.unsupported)

    def test_unsupported_process_loopback_is_reported(self):
        def unsupported(pid, exe):
            raise ProcessLoopbackUnsupported("no process loopback")

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=unsupported,
            process_parents=lambda _pids: {},
        )
        mixer.refresh()
        self.assertTrue(mixer.unsupported)

    def test_a_child_of_a_captured_process_is_not_captured_twice(self):
        # steam.exe started game.exe; capturing Steam's tree hears the game.
        sessions = [
            AudioSession(10, "steam.exe", True),
            AudioSession(20, "game.exe", True),
            AudioSession(30, "spotify.exe", True),
        ]
        mixer, captures = self.make_mixer(sessions, parents={20: 10})
        self.assertEqual(set(captures), {10, 30})

    def test_an_excluded_child_keeps_its_parent_out(self):
        # Capturing Steam would hear the excluded game through Steam's tree;
        # Steam's other child is captured on its own instead.
        sessions = [
            AudioSession(10, "steam.exe", True),
            AudioSession(20, "game.exe", True),
            AudioSession(21, "overlay.exe", True),
            AudioSession(30, "spotify.exe", True),
        ]
        mixer, captures = self.make_mixer(
            sessions, "game.exe", parents={20: 10, 21: 10}
        )
        self.assertEqual(set(captures), {21, 30})
        self.assertEqual(mixer.sources, ("overlay.exe", "spotify.exe"))

    def test_a_grandchild_exclusion_keeps_every_ancestor_out(self):
        sessions = [
            AudioSession(1, "launcher.exe", True),
            AudioSession(2, "client.exe", True),
            AudioSession(3, "game.exe", True),
        ]
        mixer, captures = self.make_mixer(
            sessions, "game.exe", parents={3: 2, 2: 1}
        )
        self.assertEqual(set(captures), set())

    def test_parent_lookup_failure_captures_each_session(self):
        def failing(_pids):
            raise OSError("snapshot failed")

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [
                AudioSession(1, "a.exe", True), AudioSession(2, "b.exe", True),
            ],
            capture_factory=FakeCapture,
            process_parents=failing,
        )
        mixer.refresh()
        self.assertEqual(mixer.sources, ("a.exe", "b.exe"))

    def test_background_open_does_not_block_and_is_collected(self):
        release = threading.Event()

        def slow(pid, exe):
            release.wait(5)
            return FakeCapture(pid, exe)

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=slow,
            process_parents=lambda _pids: {},
            background_open=True,
        )
        started = time.monotonic()
        mixer.refresh()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(mixer.sources, ())
        release.set()
        deadline = time.monotonic() + 5
        while not mixer.sources and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.refresh()
        self.assertEqual(mixer.sources, ("x.exe",))
        mixer.close()

    def test_a_capture_opened_after_close_is_closed(self):
        release = threading.Event()
        made = []

        def slow(pid, exe):
            release.wait(5)
            capture = FakeCapture(pid, exe)
            made.append(capture)
            return capture

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=slow,
            process_parents=lambda _pids: {},
            background_open=True,
        )
        mixer.refresh()
        mixer.close()
        release.set()
        deadline = time.monotonic() + 5
        while not made and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.05)
        self.assertTrue(made and made[0].closed)


class ActivationLifetimeTests(unittest.TestCase):
    def test_a_handler_is_kept_until_windows_releases_it(self):
        handler = audio_sources._CompletionHandler()
        # Windows takes a reference with the call and one more meanwhile.
        add_ref = handler._vtbl.AddRef
        add_ref(None)
        add_ref(None)
        handler.release()  # our own reference
        handler.release()
        self.assertFalse(handler.finished(1e9, 0))
        handler.release()  # Windows' last Release
        released_at = handler.released_at
        self.assertIsNotNone(released_at)
        self.assertFalse(handler.finished(released_at + 1, 5))
        self.assertTrue(handler.finished(released_at + 5, 5))

    def test_finished_activations_are_freed_later(self):
        handler = audio_sources._CompletionHandler()
        record = audio_sources._Activation(None, None, handler)
        with audio_sources._ACTIVATIONS_LOCK:
            audio_sources._ACTIVATIONS.append(record)
        self.addCleanup(
            lambda: record in audio_sources._ACTIVATIONS
            and audio_sources._ACTIVATIONS.remove(record)
        )
        audio_sources._reap_activations()
        self.assertIn(record, audio_sources._ACTIVATIONS)
        handler.release()
        audio_sources._reap_activations(
            handler.released_at + audio_sources.ACTIVATION_GRACE_SECONDS
        )
        self.assertNotIn(record, audio_sources._ACTIVATIONS)


class CaptureChoiceTests(unittest.TestCase):
    def make_audio(self, excluded, supported=True):
        import audio_haptics

        config = configparser.ConfigParser()
        config.read_dict({"audio_haptics": {
            "mode": "AUDIO", "excluded_sources": excluded,
        }})
        audio = audio_haptics.AudioHaptics(config, lambda *args: None)
        self.addCleanup(
            setattr, audio_haptics, "process_loopback_supported",
            audio_haptics.process_loopback_supported,
        )
        audio_haptics.process_loopback_supported = lambda: supported
        return audio

    def test_all_sources_use_the_device_capture(self):
        self.assertFalse(self.make_audio("")._wants_source_filter())

    def test_excluded_sources_use_per_application_capture(self):
        audio = self.make_audio("spotify.exe")
        self.assertEqual(audio.excluded_sources, ("spotify.exe",))
        self.assertTrue(audio._wants_source_filter())

    def test_older_windows_hears_everything(self):
        audio = self.make_audio("spotify.exe", supported=False)
        self.assertFalse(audio._wants_source_filter())
        self.assertIsNone(audio._open_source_mixer())

    def patch_open(self, error):
        import audio_haptics

        def failing(_excluded):
            raise error

        original = audio_haptics.ProcessLoopbackMixer.open
        self.addCleanup(
            setattr, audio_haptics.ProcessLoopbackMixer, "open", original
        )
        audio_haptics.ProcessLoopbackMixer.open = staticmethod(failing)

    def test_a_passing_failure_keeps_the_exclusions(self):
        # No default device for a moment: retry, and keep excluding after.
        audio = self.make_audio("spotify.exe")
        self.patch_open(OSError("no default device"))
        with self.assertRaises(OSError):
            audio._open_source_mixer()
        self.assertTrue(audio._wants_source_filter())

    def test_unsupported_process_loopback_hears_everything(self):
        audio = self.make_audio("spotify.exe")
        self.patch_open(ProcessLoopbackUnsupported("not supported"))
        self.assertIsNone(audio._open_source_mixer())
        self.assertFalse(audio._wants_source_filter())


if __name__ == "__main__":
    unittest.main()
