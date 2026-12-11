import configparser
import sys
import unittest
from pathlib import Path

import numpy as np

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import audio_sources  # noqa: E402
from audio_sources import (  # noqa: E402
    AudioSession,
    ProcessLoopbackMixer,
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
    def make_mixer(self, sessions, excluded=()):
        captures = {}

        def factory(pid, exe):
            capture = FakeCapture(pid, exe)
            captures[pid] = capture
            return capture

        mixer = ProcessLoopbackMixer(
            excluded,
            session_lister=lambda: list(sessions),
            capture_factory=factory,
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

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=refusing,
        )
        mixer.refresh()
        mixer.refresh()
        self.assertEqual(attempts, [7])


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


if __name__ == "__main__":
    unittest.main()
