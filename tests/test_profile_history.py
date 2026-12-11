import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import profile_history
from profile_history import (
    HISTORY_LIMIT,
    archive_before_save,
    delete_history,
    finish_restored_version,
    history_dir_for,
    list_versions,
    rename_history,
    store_version,
    undo_restored_version,
    write_restored_version,
)


class ProfileHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profiles = self.root / "profiles"
        self.profiles.mkdir()
        self.history = history_dir_for(self.profiles)
        self.clock = datetime(2026, 12, 6, 12, 0, 0)

    def write_profile(self, name, data):
        """Write a profile file as if it was saved one minute after the last."""
        self.clock += timedelta(minutes=1)
        path = self.profiles / f"{name}.ini"
        path.write_bytes(data)
        stamp = self.clock.timestamp()
        os.utime(path, (stamp, stamp))
        return self.clock

    def save(self, name, data):
        """What a GUI save does: keep the old file, then write the new one."""
        archive_before_save(name, data, self.profiles, self.history)
        return self.write_profile(name, data)

    def test_history_folder_sits_beside_the_profiles_folder(self):
        self.assertEqual(self.history, self.root / "profile_history")
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        self.assertTrue((self.history / "Mine").is_dir())
        self.assertEqual(sorted(path.name for path in self.profiles.iterdir()), ["Mine.ini"])

    def test_versions_are_labelled_with_the_time_they_were_saved(self):
        first_saved = self.save("Mine", b"one")
        self.save("Mine", b"two")
        self.save("Mine", b"three")
        versions = list_versions("Mine", self.history)
        self.assertEqual([version.read_bytes() for version in versions], [b"two", b"one"])
        self.assertEqual(versions[-1].saved_at, first_saved)

    def test_saving_unchanged_content_keeps_no_version(self):
        self.save("Mine", b"one")
        self.save("Mine", b"one")
        self.assertEqual(list_versions("Mine", self.history), [])

    def test_only_the_newest_versions_are_kept(self):
        for index in range(HISTORY_LIMIT + 3):
            self.save("Mine", f"version {index}".encode())
        versions = list_versions("Mine", self.history)
        self.assertEqual(len(versions), HISTORY_LIMIT)
        # The file holds the last save; the list starts with the one before.
        self.assertEqual(versions[0].read_bytes(), f"version {HISTORY_LIMIT + 1}".encode())
        self.assertEqual(versions[-1].read_bytes(), b"version 2")
        self.assertEqual(len(list((self.history / "Mine").iterdir())), HISTORY_LIMIT)

    def test_restore_keeps_the_replaced_version_and_can_step_back_again(self):
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        self.save("Mine", b"three")
        path = self.profiles / "Mine.ini"

        two = list_versions("Mine", self.history)[0]
        undo = write_restored_version("Mine", two, self.profiles, self.history)
        finish_restored_version("Mine", self.history, undo)
        self.assertEqual(path.read_bytes(), b"two")
        self.assertEqual(datetime.fromtimestamp(path.stat().st_mtime), two.saved_at)
        self.assertEqual(
            [version.read_bytes() for version in list_versions("Mine", self.history)],
            [b"three", b"one"],
        )

        one = list_versions("Mine", self.history)[1]
        undo = write_restored_version("Mine", one, self.profiles, self.history)
        finish_restored_version("Mine", self.history, undo)
        self.assertEqual(path.read_bytes(), b"one")
        self.assertEqual(
            [version.read_bytes() for version in list_versions("Mine", self.history)],
            [b"three", b"two"],
        )

    def fill_history(self, name):
        """Save until the history is full; return the oldest kept version."""
        for index in range(HISTORY_LIMIT + 1):
            self.save(name, f"version {index}".encode())
        versions = list_versions(name, self.history)
        self.assertEqual(len(versions), HISTORY_LIMIT)
        return versions[-1]

    def test_saving_over_a_restored_oldest_version_still_keeps_it(self):
        oldest = self.fill_history("Mine")
        undo = write_restored_version("Mine", oldest, self.profiles, self.history)
        finish_restored_version("Mine", self.history, undo)
        path = self.profiles / "Mine.ini"
        self.assertEqual(path.read_bytes(), b"version 0")

        # The restored file carries the oldest save time, older than every
        # kept version.  Saving over it must keep it, not prune it at once.
        kept = archive_before_save("Mine", b"edited", self.profiles, self.history)
        path.write_bytes(b"edited")

        self.assertIsNotNone(kept)
        self.assertTrue(kept.path.is_file())
        contents = [version.read_bytes() for version in list_versions("Mine", self.history)]
        self.assertEqual(len(contents), HISTORY_LIMIT)
        self.assertIn(b"version 0", contents)
        # The oldest of the other versions made room instead.
        self.assertNotIn(b"version 1", contents)

    def test_restoring_away_from_a_restored_oldest_version_keeps_it(self):
        oldest = self.fill_history("Mine")
        undo = write_restored_version("Mine", oldest, self.profiles, self.history)
        finish_restored_version("Mine", self.history, undo)

        newest = list_versions("Mine", self.history)[0]
        undo = write_restored_version("Mine", newest, self.profiles, self.history)
        finish_restored_version("Mine", self.history, undo)

        self.assertEqual((self.profiles / "Mine.ini").read_bytes(), b"version 10")
        contents = [version.read_bytes() for version in list_versions("Mine", self.history)]
        self.assertLessEqual(len(contents), HISTORY_LIMIT)
        self.assertIn(b"version 0", contents)
        self.assertNotIn(b"version 10", contents)

    def test_content_saved_again_later_moves_up_to_its_newer_save_time(self):
        self.save("Mine", b"A")
        for index in range(HISTORY_LIMIT - 1):
            self.save("Mine", f"version {index}".encode())
        saved_again = self.save("Mine", b"A")
        self.save("Mine", b"C")

        versions = list_versions("Mine", self.history)
        self.assertEqual(versions[0].read_bytes(), b"A")
        self.assertEqual(versions[0].saved_at, saved_again)
        self.assertEqual(
            [version.read_bytes() for version in versions].count(b"A"), 1
        )

        # One more save must not prune the version that was live before C.
        self.save("Mine", b"D")
        contents = [version.read_bytes() for version in list_versions("Mine", self.history)]
        self.assertEqual(contents[:2], [b"C", b"A"])

    def test_a_kept_copy_that_cannot_move_does_not_block_the_save(self):
        self.save("Mine", b"A")
        self.save("Mine", b"B")
        # The profile holds A again; A is already kept with an older time.
        self.save("Mine", b"A")
        with mock.patch.object(Path, "rename", side_effect=PermissionError("locked")):
            kept = archive_before_save("Mine", b"D", self.profiles, self.history)
        self.assertIsNone(kept)
        self.assertEqual(
            sorted(version.read_bytes() for version in list_versions("Mine", self.history)),
            [b"A", b"B"],
        )

    def test_failed_restore_puts_everything_back(self):
        self.save("Mine", b"one")
        saved = self.save("Mine", b"two")
        path = self.profiles / "Mine.ini"
        one = list_versions("Mine", self.history)[0]
        undo = write_restored_version("Mine", one, self.profiles, self.history)
        undo_restored_version("Mine", self.profiles, undo)
        self.assertEqual(path.read_bytes(), b"two")
        self.assertEqual(datetime.fromtimestamp(path.stat().st_mtime), saved)
        self.assertEqual(
            [version.read_bytes() for version in list_versions("Mine", self.history)],
            [b"one"],
        )

    def test_a_locked_restored_version_does_not_fail_the_finished_restore(self):
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        one = list_versions("Mine", self.history)[0]
        undo = write_restored_version("Mine", one, self.profiles, self.history)
        real_unlink = Path.unlink

        def locked_unlink(path, *args, **kwargs):
            if path == one.path:
                raise PermissionError("locked by a scanner")
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", locked_unlink):
            finish_restored_version("Mine", self.history, undo)
        self.assertEqual((self.profiles / "Mine.ini").read_bytes(), b"one")
        # The locked copy only stays listed; the replaced file is kept too.
        self.assertEqual(
            sorted(version.read_bytes() for version in list_versions("Mine", self.history)),
            [b"one", b"two"],
        )

    def test_discarding_a_locked_version_reports_it_instead_of_raising(self):
        self.save("Mine", b"one")
        kept = self.save_kept("Mine", b"two")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")):
            self.assertFalse(profile_history.discard_version(kept))
        self.assertTrue(kept.path.is_file())
        self.assertTrue(profile_history.discard_version(kept))
        self.assertTrue(profile_history.discard_version(kept))
        self.assertTrue(profile_history.discard_version(None))

    def save_kept(self, name, data):
        kept = archive_before_save(name, data, self.profiles, self.history)
        self.write_profile(name, data)
        return kept

    def test_new_versions_are_named_by_their_utc_save_time(self):
        self.save("Mine", b"one")
        kept = self.save_kept("Mine", b"two")
        utc = datetime.fromtimestamp(kept.saved_at.timestamp(), timezone.utc)
        self.assertEqual(kept.path.name, utc.strftime("%Y%m%d-%H%M%S-%f") + "Z.ini")
        listed = list_versions("Mine", self.history)[0]
        self.assertEqual(listed.path, kept.path)
        self.assertEqual(listed.saved_at, kept.saved_at)

    def test_versions_named_in_local_time_by_older_builds_still_list_in_order(self):
        folder = self.history / "Mine"
        folder.mkdir(parents=True)
        oldest = datetime(2026, 12, 1, 9, 0, 0)
        (folder / (oldest.strftime("%Y%m%d-%H%M%S-%f") + ".ini")).write_bytes(b"legacy")
        newer = datetime(2026, 12, 1, 10, 0, 0)
        (folder / (newer.strftime("%Y%m%d-%H%M%S-%f") + "-2.ini")).write_bytes(b"legacy 2")
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        self.assertEqual(
            [version.read_bytes() for version in list_versions("Mine", self.history)],
            [b"one", b"legacy 2", b"legacy"],
        )
        self.assertEqual(list_versions("Mine", self.history)[-1].saved_at, oldest)

    def test_same_second_saves_get_numbered_utc_names(self):
        saved_at = datetime(2026, 12, 6, 12, 0, 0)
        first = store_version("Mine", b"one", saved_at, self.history)
        second = store_version("Mine", b"two", saved_at, self.history)
        self.assertTrue(second.path.name.endswith("Z-2.ini"))
        self.assertEqual(
            [version.path for version in list_versions("Mine", self.history)],
            [second.path, first.path],
        )

    def test_newer_compares_instants_not_wall_clock_fields(self):
        earlier = datetime(2026, 12, 6, 12, 0, 0)
        later = earlier + timedelta(seconds=1)
        self.assertTrue(profile_history.is_newer(later, earlier))
        self.assertFalse(profile_history.is_newer(earlier, later))
        self.assertFalse(profile_history.is_newer(earlier, earlier))

    def test_protected_profile_keeps_no_history(self):
        self.write_profile("System Default", b"defaults")
        self.assertIsNone(
            archive_before_save("System Default", b"edited", self.profiles, self.history)
        )
        self.assertIsNone(
            store_version("System Default", b"edited", self.clock, self.history)
        )
        self.assertFalse(self.history.exists())
        self.assertEqual(list_versions("System Default", self.history), [])
        version = profile_history.ProfileVersion(self.root / "any.ini", self.clock)
        with self.assertRaises(PermissionError):
            write_restored_version("System Default", version, self.profiles, self.history)

    def test_rename_moves_versions_and_delete_removes_them(self):
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        rename_history("Mine", "Renamed", self.history)
        self.assertEqual(list_versions("Mine", self.history), [])
        self.assertEqual(
            [version.read_bytes() for version in list_versions("Renamed", self.history)],
            [b"one"],
        )
        # A case-only rename keeps the versions.
        rename_history("Renamed", "RENAMED", self.history)
        self.assertEqual(
            [version.read_bytes() for version in list_versions("RENAMED", self.history)],
            [b"one"],
        )
        self.assertEqual([path.name for path in self.history.iterdir()], ["RENAMED"])
        delete_history("RENAMED", self.history)
        self.assertEqual(list_versions("RENAMED", self.history), [])
        self.assertFalse((self.history / "RENAMED").exists())

    def test_unrelated_files_in_the_history_folder_are_ignored(self):
        self.save("Mine", b"one")
        self.save("Mine", b"two")
        (self.history / "Mine" / "notes.txt").write_text("x")
        (self.history / "Mine" / "Mine.ini.123.tmp").write_text("x")
        self.assertEqual(len(list_versions("Mine", self.history)), 1)


if __name__ == "__main__":
    unittest.main()
