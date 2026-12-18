import configparser
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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
    discard = audio_sources._ProcessCapture.discard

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

    def test_names_with_special_characters_survive_the_settings_file(self):
        # configparser interpolation fails on '%', and ',' and ';' separate.
        names = ("50%off.exe", "a,b.exe", "c;d.exe", "ok.exe")
        config = configparser.ConfigParser()
        config["audio_haptics"] = {}
        config.set(
            "audio_haptics", "excluded_sources", format_source_list(names)
        )
        stored = config.get("audio_haptics", "excluded_sources")
        self.assertEqual(parse_source_list(stored), names)
        self.assertEqual(format_source_list(stored), stored)

    def test_any_iterable_of_names_is_a_list(self):
        # The source dialog passes the unchecked rows as a generator.
        unchecked = {"Spotify.exe": False, "game.exe": True, "a,b.exe": False}
        self.assertEqual(
            format_source_list(
                name for name, checked in unchecked.items() if not checked
            ),
            "a?2cb.exe, spotify.exe",
        )
        self.assertEqual(
            parse_source_list(iter(["X.exe"])), ("x.exe",)
        )
        self.assertEqual(parse_source_list({"y.exe": 1}.keys()), ("y.exe",))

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


class SessionPidTests(unittest.TestCase):
    def test_a_session_of_several_processes_names_its_first_process(self):
        self.assertTrue(audio_sources._usable_session_pid(0, 1200))
        self.assertTrue(audio_sources._usable_session_pid(
            AUDCLNT_S_NO_SINGLE_PROCESS, 1200
        ))
        self.assertFalse(audio_sources._usable_session_pid(0, 0))
        self.assertFalse(audio_sources._usable_session_pid(-2147024809, 1200))

    def test_the_instance_identifier_names_the_starting_program(self):
        # A shared session's process id may have gone to another program;
        # its identifier still names the one that started it.
        self.assertEqual(
            audio_sources._instance_exe(
                "{0.0.0.00000000}.{5176d64a-3f29-40b6-a367-58c8941573d9}"
                "|\\Device\\HarddiskVolume4\\Games\\Launcher.EXE"
                "%b{00000000-0000-0000-0000-000000000000}|1%b18052"
            ),
            "launcher.exe",
        )
        # System sounds and anything unexpected name nothing.
        self.assertIsNone(audio_sources._instance_exe(
            "{0.0.0.00000000}.{5176d64a}|#%b{A9EF3FD9}|1%b#"
        ))
        self.assertIsNone(audio_sources._instance_exe("garbage"))


class CompletionHandlerTests(unittest.TestCase):
    def test_the_grace_starts_at_the_last_release(self):
        handler = audio_sources._CompletionHandler()
        with mock.patch.object(audio_sources.time, "monotonic", return_value=10.0):
            handler.release()
        self.assertEqual(handler.released_at, 10.0)
        # Windows takes a reference again, then lets go much later.
        handler._vtbl.AddRef(handler.pointer)
        self.assertIsNone(handler.released_at)
        self.assertFalse(handler.finished(20.0, 5.0))
        with mock.patch.object(audio_sources.time, "monotonic", return_value=30.0):
            handler.release()
        self.assertFalse(handler.finished(32.0, 5.0))
        self.assertTrue(handler.finished(35.0, 5.0))
        # A stray Release never takes the count below zero.
        handler.release()
        self.assertEqual(handler.refs, 0)
        self.assertEqual(handler.released_at, 30.0)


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
            process_tree=lambda _pids, _names: (dict(parents or {}), set()),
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
            process_tree=lambda _pids, _names: ({}, set()),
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
            process_tree=lambda _pids, _names: ({}, set()),
        )
        mixer.refresh()
        self.assertIn("no process loopback", str(mixer.unsupported))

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

    def test_background_open_does_not_block_and_is_collected(self):
        release = threading.Event()

        def slow(pid, exe):
            release.wait(5)
            return FakeCapture(pid, exe)

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=slow,
            process_tree=lambda _pids, _names: ({}, set()),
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
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        mixer.refresh()
        mixer.close()
        release.set()
        deadline = time.monotonic() + 5
        while not (made and made[0].closed) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(made and made[0].closed)

    def test_later_looks_at_the_sessions_do_not_hold_up_reading(self):
        sessions = [AudioSession(7, "x.exe", True)]
        listed_on = []
        slow = threading.Event()
        slow.set()

        def lister():
            listed_on.append(threading.current_thread())
            slow.wait(5)
            return list(sessions)

        trees = []

        def tree(pids, names):
            trees.append(threading.current_thread())
            return {}, set()

        mixer = ProcessLoopbackMixer(
            ("muted.exe",),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=tree,
            background_open=True,
        )
        # The first look is made before refresh returns, so capture can
        # start, but on a helper thread so a hang cannot hold the caller.
        mixer.refresh()
        self.assertEqual(len(listed_on), 1)
        self.assertIsNot(listed_on[0], threading.current_thread())
        deadline = time.monotonic() + 5
        while not mixer.sources and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.get_read_available()
        self.assertEqual(mixer.sources, ("x.exe",))

        # Later looks, process snapshot included, run on a helper thread.
        slow.clear()
        sessions.append(AudioSession(8, "y.exe", True))
        started = time.monotonic()
        mixer.refresh()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(mixer.sources, ("x.exe",))
        slow.set()
        deadline = time.monotonic() + 5
        while len(mixer.sources) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.get_read_available()
        self.assertEqual(mixer.sources, ("x.exe", "y.exe"))
        self.assertNotIn(threading.current_thread(), listed_on[1:])
        self.assertNotIn(threading.current_thread(), trees[1:])
        mixer.close()

    def test_an_error_of_a_later_look_reaches_the_next_refresh(self):
        failing = []

        def lister():
            if failing:
                raise OSError("no default device")
            return [AudioSession(7, "x.exe", True)]

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        mixer.refresh()
        failing.append(True)
        mixer.refresh()
        deadline = time.monotonic() + 5
        while mixer._surveyed is None and time.monotonic() < deadline:
            time.sleep(0.01)
        mixer.get_read_available()
        with self.assertRaisesRegex(OSError, "no default device"):
            mixer.refresh()
        # What was captured stays.
        deadline = time.monotonic() + 5
        while not mixer.sources and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.get_read_available()
        self.assertEqual(mixer.sources, ("x.exe",))
        mixer.close()

    def test_a_look_under_way_does_not_end_a_run_of_errors(self):
        state = {"fail": False}
        gate = threading.Event()
        gate.set()

        def lister():
            gate.wait(5)
            if state["fail"]:
                raise OSError("no default device")
            return [AudioSession(7, "x.exe", True)]

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        self.addCleanup(mixer.close)
        self.addCleanup(gate.set)
        mixer.refresh()
        state["fail"] = True
        mixer.refresh()
        deadline = time.monotonic() + 5
        while mixer._surveyed is None and time.monotonic() < deadline:
            time.sleep(0.01)
        # The next look waits; until one succeeds, every refresh fails.
        gate.clear()
        with self.assertRaisesRegex(OSError, "no default device"):
            mixer.refresh()
        with self.assertRaisesRegex(OSError, "no default device"):
            mixer.refresh()
        state["fail"] = False
        gate.set()
        deadline = time.monotonic() + 5
        while mixer._survey_error is not None and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.get_read_available()
        mixer.refresh()

    def test_a_look_that_does_not_finish_counts_as_failing(self):
        now = [100.0]
        calls = []
        stuck = threading.Event()

        def lister():
            calls.append(True)
            if len(calls) > 1:
                stuck.wait(5)
            return [AudioSession(7, "x.exe", True)]

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
            clock=lambda: now[0],
        )
        self.addCleanup(mixer.close)
        self.addCleanup(stuck.set)
        mixer.refresh()
        mixer.refresh()
        deadline = time.monotonic() + 5
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        now[0] += audio_sources.SURVEY_TIMEOUT_SECONDS - 1
        mixer.refresh()
        now[0] += 1
        for _ in range(2):
            with self.assertRaisesRegex(
                OSError, audio_sources.SURVEY_TIMEOUT_MESSAGE
            ):
                mixer.refresh()
        # No second look is started beside the one that hangs.
        self.assertEqual(len(calls), 2)
        stuck.set()
        deadline = time.monotonic() + 5
        while mixer._surveyed is None and time.monotonic() < deadline:
            time.sleep(0.01)
        mixer.refresh()

    def test_a_first_look_that_does_not_finish_fails_the_open(self):
        # Capture starts over after a look hangs; the first look of the new
        # mixer must not then keep the capture thread waiting for ever.
        stuck = threading.Event()
        self.addCleanup(stuck.set)

        def lister():
            stuck.wait(5)
            return [AudioSession(7, "x.exe", True)]

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        self.addCleanup(mixer.close)
        started = time.monotonic()
        with mock.patch.object(audio_sources, "SURVEY_TIMEOUT_SECONDS", 0.05):
            with self.assertRaisesRegex(
                OSError, audio_sources.SURVEY_TIMEOUT_MESSAGE
            ):
                mixer.refresh()
        self.assertLess(time.monotonic() - started, 2)
        self.assertFalse(mixer._surveyed_once)

    def test_a_first_look_with_background_opening_applies_its_result(self):
        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        self.addCleanup(mixer.close)
        mixer.refresh()
        self.assertTrue(mixer._surveyed_once)
        self.assertEqual(mixer._targets, {7: "x.exe"})

    def test_a_first_look_error_is_raised(self):
        def lister():
            raise OSError("no default device")

        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lister,
            capture_factory=FakeCapture,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        self.addCleanup(mixer.close)
        with self.assertRaisesRegex(OSError, "no default device"):
            mixer.refresh()


class HandoverTests(unittest.TestCase):
    """Opening, joining and swapping captures, one open at a time."""

    GAME = AudioSession(20, "game.exe", True)
    STEAM = AudioSession(10, "steam.exe", True)
    OVERLAY = AudioSession(21, "overlay.exe", True)

    def setUp(self):
        self.sessions = []
        self.now = 100.0
        self.parents = {20: 10, 21: 10}
        # Running processes by name, with or without an audio session.
        self.running = {}
        self.made = []
        self.refusing = set()
        self.mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: list(self.sessions),
            capture_factory=self.make,
            process_tree=self.process_tree,
            clock=lambda: self.now,
        )
        # Opens finish when the test says so, as on the helper threads.
        self.started = []
        self.mixer._start_open = self.start_open

    def process_tree(self, _pids, names):
        named = {pid for pid, exe in self.running.items() if exe in names}
        return dict(self.parents), named

    def make(self, pid, exe):
        if pid in self.refusing:
            raise OSError("refused")
        capture = FakeCapture(pid, exe)
        self.made.append(capture)
        return capture

    def start_open(self, pid, exe):
        self.mixer._opening.add(pid)
        self.started.append((pid, exe))

    def finish(self, *pids):
        for pid, exe in [item for item in self.started if item[0] in pids]:
            self.started.remove((pid, exe))
            try:
                self.mixer._opened[pid] = self.make(pid, exe)
            except OSError as exc:
                self.mixer._opened[pid] = exc
        self.mixer.get_read_available()

    def capture(self, *sessions):
        self.sessions[:] = sessions
        self.mixer.refresh()
        self.finish(*[session.pid for session in sessions])

    def test_an_opened_capture_joins_without_waiting_for_a_refresh(self):
        self.sessions[:] = [self.GAME]
        self.mixer.refresh()
        self.assertEqual(self.mixer.sources, ())
        self.finish(20)
        self.assertEqual(self.mixer.sources, ("game.exe",))

    def test_sound_recorded_before_joining_is_dropped(self):
        self.capture(AudioSession(30, "spotify.exe", True))
        self.sessions.append(self.GAME)
        self.mixer.refresh()
        self.started.clear()
        late = FakeCapture(20, "game.exe")
        for _ in range(3):
            late.deliver(0.5)
        self.mixer._opened[20] = late
        self.assertEqual(self.mixer.get_read_available(), 0)
        self.made[0].deliver(0.25)
        late.deliver(0.125)
        self.assertEqual(self.mixer.get_read_available(), 480)
        out = np.frombuffer(self.mixer.read(480), dtype=np.float32)
        np.testing.assert_allclose(out, 0.375)
        self.assertEqual(late.pending_frames, 0)

    def test_joining_does_not_leave_the_others_behind(self):
        self.capture(AudioSession(30, "spotify.exe", True))
        early = self.made[0]
        self.sessions.append(self.GAME)
        self.mixer.refresh()
        # Both deliver the same packet just before the game joins.
        early.deliver(0.25)
        self.started.clear()
        late = FakeCapture(20, "game.exe")
        late.deliver(0.5)
        self.mixer._opened[20] = late
        self.mixer.get_read_available()
        self.assertEqual(early.pending_frames, late.pending_frames)

    def test_a_failed_process_list_keeps_the_exclusion(self):
        self.running = {20: "game.exe"}
        self.mixer.set_excluded("game.exe")
        self.capture(self.STEAM, self.OVERLAY)
        self.assertEqual(self.mixer.sources, ("overlay.exe",))

        def failing(_pids, _names):
            raise OSError("snapshot failed")

        with mock.patch.object(self.mixer, "_process_tree", failing):
            with self.assertRaises(OSError):
                self.mixer.refresh()
        self.assertEqual(self.started, [])
        self.assertEqual(self.mixer.sources, ("overlay.exe",))

    def test_a_refused_parent_leaves_its_child_captured(self):
        self.refusing.add(10)
        self.capture(self.STEAM, self.GAME)
        self.assertEqual(self.mixer.sources, ())
        self.mixer.refresh()
        self.finish(20)
        self.assertEqual(self.mixer.sources, ("game.exe",))
        # Trying the parent again must not interrupt the child.
        self.now += audio_sources.REFUSED_RETRY_SECONDS
        self.mixer.refresh()
        self.assertEqual([pid for pid, _exe in self.started], [10])
        self.finish(10)
        self.mixer.refresh()
        self.assertEqual(self.mixer.sources, ("game.exe",))
        self.assertFalse(self.made[0].closed)
        # Once it does open, it takes over.
        self.refusing.clear()
        self.now += audio_sources.REFUSED_RETRY_SECONDS
        self.mixer.refresh()
        self.finish(10)
        self.assertEqual(self.mixer.sources, ("steam.exe",))
        self.assertTrue(self.made[0].closed)

    def test_a_child_is_heard_until_its_parent_takes_over(self):
        self.capture(self.GAME)
        self.sessions.append(self.STEAM)
        self.mixer.refresh()
        self.mixer.refresh()
        self.assertEqual(self.mixer.sources, ("game.exe",))
        self.finish(10)
        self.assertEqual(self.mixer.sources, ("steam.exe",))
        self.assertTrue(self.made[0].closed)

    def test_a_parent_is_heard_until_all_its_children_take_over(self):
        self.capture(self.STEAM)
        self.sessions[:] = [self.GAME, self.OVERLAY]
        self.mixer.refresh()
        self.finish(20)
        # Joining now would count the game twice.
        self.assertEqual(self.mixer.sources, ("steam.exe",))
        self.finish(21)
        self.assertEqual(self.mixer.sources, ("game.exe", "overlay.exe"))
        self.assertTrue(self.made[0].closed)

    def test_a_refused_child_does_not_hold_the_handover(self):
        self.capture(self.STEAM)
        self.refusing.add(21)
        self.sessions[:] = [self.GAME, self.OVERLAY]
        self.mixer.refresh()
        self.finish(20, 21)
        self.mixer.refresh()
        self.assertEqual(self.mixer.sources, ("game.exe",))

    def test_an_exclusion_closes_the_parent_at_once(self):
        self.capture(self.STEAM)
        self.sessions[:] = [self.GAME, self.OVERLAY]
        self.mixer.set_excluded("game.exe")
        self.mixer.refresh()
        self.assertTrue(self.made[0].closed)
        self.finish(21)
        self.assertEqual(self.mixer.sources, ("overlay.exe",))

    def test_an_excluded_child_without_a_session_keeps_its_parent_out(self):
        # The game plays to another device, so the default one has no session
        # of it, but capturing Steam's tree would still hear it.
        self.running = {20: "game.exe"}
        self.mixer.set_excluded("game.exe")
        self.capture(self.STEAM, self.OVERLAY)
        self.mixer.refresh()
        self.finish(21)
        self.assertEqual(self.mixer.sources, ("overlay.exe",))
        # With the game gone, Steam's tree is safe to hear again.
        self.running.clear()
        self.mixer.refresh()
        self.finish(10)
        self.assertEqual(self.mixer.sources, ("steam.exe",))

    def test_an_excluded_child_that_starts_closes_the_parent(self):
        self.mixer.set_excluded("game.exe")
        self.capture(self.STEAM)
        self.assertEqual(self.mixer.sources, ("steam.exe",))
        self.running = {20: "game.exe"}
        self.mixer.refresh()
        self.assertTrue(self.made[0].closed)
        self.assertEqual(self.mixer.sources, ())

    def test_close_also_closes_captures_waiting_to_join(self):
        self.capture(self.STEAM)
        self.sessions[:] = [self.GAME, self.OVERLAY]
        self.mixer.refresh()
        self.finish(20)
        self.mixer.close()
        self.assertEqual([c.closed for c in self.made], [True, True])


class BackgroundOpenTests(unittest.TestCase):
    def open_in_background(self, factory):
        mixer = ProcessLoopbackMixer(
            (),
            session_lister=lambda: [AudioSession(7, "x.exe", True)],
            capture_factory=factory,
            process_tree=lambda _pids, _names: ({}, set()),
            background_open=True,
        )
        mixer.refresh()
        return mixer

    def test_a_late_capture_is_released_before_com_is_left(self):
        events = []
        left = threading.Event()

        class Apartment:
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                # Only the thread that opens the capture; the one that
                # looks at the sessions leaves COM too.
                if threading.current_thread().name.startswith(
                    "AudioSourceOpen"
                ):
                    events.append("left COM")
                    left.set()
                return False

        release = threading.Event()

        def slow(pid, exe):
            release.wait(5)
            capture = FakeCapture(pid, exe)
            capture.close = lambda: events.append("closed")
            return capture

        with mock.patch.object(audio_sources, "_ComApartment", Apartment):
            mixer = self.open_in_background(slow)
            mixer.close()
            release.set()
            self.assertTrue(left.wait(5))
        self.assertEqual(events, ["closed", "left COM"])

    def test_an_unexpected_error_counts_as_a_refusal(self):
        def broken(_pid, _exe):
            raise ValueError("NULL pointer access")

        mixer = self.open_in_background(broken)
        deadline = time.monotonic() + 5
        while not mixer._refused and time.monotonic() < deadline:
            time.sleep(0.01)
            mixer.get_read_available()
        self.assertIn(7, mixer._refused)
        self.assertNotIn(7, mixer._opening)
        mixer.close()


@unittest.skipUnless(sys.platform == "win32", "Windows process list")
class ProcessTreeTests(unittest.TestCase):
    def test_a_running_process_is_found_by_name_with_its_parents(self):
        # A silent child of this process, as an excluded game would be.
        child = subprocess.Popen(
            [sys.executable, "-c", "input()"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            name = Path(sys.executable).name.lower()
            parents, named = audio_sources._process_tree((), (name,))
            self.assertIn(child.pid, named)
            self.assertIn(os.getpid(), named)
            ancestors = []
            pid = child.pid
            while pid in parents and len(ancestors) < 64:
                pid = parents[pid]
                ancestors.append(pid)
            self.assertIn(os.getpid(), ancestors)
            _parents, named = audio_sources._process_tree((child.pid,))
            self.assertEqual(named, set())
        finally:
            child.communicate(b"\n", timeout=10)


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
