import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path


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
