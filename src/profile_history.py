"""Keep the versions a profile save overwrites, so a save can be undone.

Each save that changes a profile's file first copies the file it replaces into
``profile_history/<profile name>/`` beside the profiles folder.  A copy is
named after the time its content was saved (the replaced file's modification
time), so the list reads "the version saved at ...".  Restoring a version puts
it back as the profile file and keeps the version it replaces, so a restore can
itself be undone, and stepping back several saves only means picking an older
entry.

At most ``HISTORY_LIMIT`` versions are kept per profile.  A profile file is
about 3 KB, so ten versions stay around 30 KB, and ten covers a normal tuning
session of save, try in game, adjust, save again, while the menu that lists
them stays short enough to read at a glance.  The oldest version is dropped
first, except the version a save or restore has just kept: a restored version
carries its old save time, so it can be the oldest, and saving over it must
still keep it.  Protected profiles (System Default) cannot be saved, so they
have no history.  Mapping layers are global, not part of a profile, and are not kept.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil

from config_utils import (
    _config_bytes,
    atomic_write_bytes,
    build_profile,
    is_protected_profile,
    profile_path,
    validate_profile_name,
)


HISTORY_LIMIT = 10
HISTORY_DIR_NAME = "profile_history"
_STAMP_FORMAT = "%Y%m%d-%H%M%S-%f"
# New versions are named in UTC and marked "Z".  Older ones were named in
# local time, which repeats an hour when daylight saving ends, so the two
# saves in that hour could be listed, and pruned, in the wrong order.
_VERSION_NAME = re.compile(
    r"^(\d{8}-\d{6}-\d{6})(Z)?(?:-(\d+))?\.ini$"
)


@dataclass(frozen=True)
class ProfileVersion:
    """One earlier saved version of a profile."""

    path: Path
    saved_at: datetime

    def read_bytes(self):
        return self.path.read_bytes()


def profile_bytes(config):
    """Return the bytes ``save_profile`` would write for ``config``."""
    return _config_bytes(build_profile(config))


def history_dir_for(profile_dir):
    """Return the history folder kept beside a profiles folder."""
    return Path(profile_dir).parent / HISTORY_DIR_NAME


def _profile_history_folder(name, history_dir):
    return Path(history_dir) / validate_profile_name(name)


def list_versions(name, history_dir):
    """Return a profile's kept versions, newest saved first."""
    if is_protected_profile(name):
        return []
    folder = _profile_history_folder(name, history_dir)
    try:
        paths = tuple(folder.iterdir())
    except OSError:
        return []
    versions = []
    for path in paths:
        match = _VERSION_NAME.match(path.name)
        if match is None or not path.is_file():
            continue
        try:
            stamp = datetime.strptime(match.group(1), _STAMP_FORMAT)
            if match.group(2):
                epoch = stamp.replace(tzinfo=timezone.utc).timestamp()
                # Local time, with ``fold`` set for a repeated hour.
                saved_at = datetime.fromtimestamp(epoch)
            else:
                saved_at = stamp
                epoch = stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            continue
        versions.append((epoch, int(match.group(3) or 1), saved_at, path))
    versions.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [
        ProfileVersion(path, saved_at)
        for _epoch, _index, saved_at, path in versions
    ]


def _set_saved_time(path, saved_at):
    timestamp = saved_at.timestamp()
    os.utime(path, (timestamp, timestamp))


def _version_stamp(saved_at):
    """Name a version by its UTC save time, which never repeats."""
    utc = datetime.fromtimestamp(saved_at.timestamp(), timezone.utc)
    return utc.strftime(_STAMP_FORMAT) + "Z"


def is_newer(first, second):
    """Whether local time ``first`` is later than ``second``.

    Compares the instants: plain ``>`` ignores ``fold`` and so gets the
    repeated hour at the end of daylight saving wrong.
    """
    return first.timestamp() > second.timestamp()


def _free_version_path(name, saved_at, history_dir):
    folder = _profile_history_folder(name, history_dir)
    stamp = _version_stamp(saved_at)
    target = folder / f"{stamp}.ini"
    index = 2
    while target.exists():
        target = folder / f"{stamp}-{index}.ini"
        index += 1
    return target


def _move_to_saved_time(version, saved_at, history_dir, name):
    """Rename a kept version to a newer save time."""
    target = _free_version_path(name, saved_at, history_dir)
    version.path.rename(target)
    _set_saved_time(target, saved_at)


def store_version(name, data, saved_at, history_dir, *, limit=HISTORY_LIMIT):
    """Keep ``data`` as the version of ``name`` saved at ``saved_at``.

    Returns the stored version, or ``None`` when the same bytes are already
    kept (nothing new is written then).  A kept copy with an older save time
    takes the newer one: the content was saved again later, and keeping the
    old time would list it, and prune it, as one of the oldest versions.
    """
    if is_protected_profile(name):
        return None
    existing = list_versions(name, history_dir)
    for version in existing:
        try:
            if version.read_bytes() == data:
                if is_newer(saved_at, version.saved_at):
                    try:
                        _move_to_saved_time(version, saved_at, history_dir, name)
                    except OSError:
                        # Only the list order suffers; never block the save.
                        pass
                return None
        except OSError:
            continue
    target = _free_version_path(name, saved_at, history_dir)
    atomic_write_bytes(data, target)
    _set_saved_time(target, saved_at)
    stored = ProfileVersion(target, saved_at)
    prune_versions(name, history_dir, limit=limit, keep=(stored,))
    return stored


def prune_versions(name, history_dir, *, limit=HISTORY_LIMIT, keep=()):
    """Delete the oldest versions beyond ``limit``.

    Versions in ``keep`` are never deleted and count toward ``limit``; the
    oldest of the others go instead.
    """
    kept_paths = {
        os.path.normcase(str(version.path)) for version in keep
        if version is not None
    }
    versions = list_versions(name, history_dir)
    excess = len(versions) - max(0, int(limit))
    for version in reversed(versions):
        if excess <= 0:
            break
        if os.path.normcase(str(version.path)) in kept_paths:
            continue
        try:
            version.path.unlink()
        except OSError:
            pass
        excess -= 1


def archive_before_save(
    name, new_data, profile_dir, history_dir, *, limit=HISTORY_LIMIT,
):
    """Keep the file a save is about to replace, if the save changes it.

    Returns the stored version so a failed save can drop it again.
    """
    if is_protected_profile(name):
        return None
    path = profile_path(name, profile_dir)
    try:
        current = path.read_bytes()
        saved_at = datetime.fromtimestamp(path.stat().st_mtime)
    except FileNotFoundError:
        return None
    if new_data is not None and current == new_data:
        return None
    return store_version(name, current, saved_at, history_dir, limit=limit)


def discard_version(version):
    """Remove one kept version, if it can be removed.

    Best effort: callers use it to tidy up after a save or restore that has
    already succeeded, or while rolling back a failed one.  A file that is
    locked (an antivirus scan, a preview pane) only leaves an extra entry in
    the list, so it must not fail the save or hide the error being rolled
    back.  Returns whether the version is gone.
    """
    if version is None:
        return True
    try:
        version.path.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def write_restored_version(
    name, version, profile_dir, history_dir, *, limit=HISTORY_LIMIT,
):
    """Put ``version`` back as the profile file.

    The file it replaces is kept as a version first.  Returns an undo record
    ``(previous_bytes, previous_mtime, kept_version, restored_bytes)``; pass it
    to ``undo_restored_version`` if applying the restored file fails, or to
    ``finish_restored_version`` once it is applied.
    """
    if is_protected_profile(name):
        raise PermissionError("System Default 是唯讀方案，不能還原。")
    data = version.read_bytes()
    path = profile_path(name, profile_dir)
    try:
        previous = path.read_bytes()
        previous_mtime = path.stat().st_mtime
    except FileNotFoundError:
        previous = None
        previous_mtime = None
    kept = None
    if previous is not None and previous != data:
        kept = store_version(
            name,
            previous,
            datetime.fromtimestamp(previous_mtime),
            history_dir,
            # One extra slot: the restored version leaves the list below.
            limit=limit + 1,
        )
    atomic_write_bytes(data, path)
    _set_saved_time(path, version.saved_at)
    return previous, previous_mtime, kept, version


def undo_restored_version(name, profile_dir, undo):
    """Put the profile file back as it was before ``write_restored_version``."""
    previous, previous_mtime, kept, _version = undo
    path = profile_path(name, profile_dir)
    if previous is None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    else:
        atomic_write_bytes(previous, path)
        os.utime(path, (previous_mtime, previous_mtime))
    discard_version(kept)


def finish_restored_version(name, history_dir, undo, *, limit=HISTORY_LIMIT):
    """Drop the restored version from the list: it is the profile file now."""
    discard_version(undo[3])
    prune_versions(name, history_dir, limit=limit, keep=(undo[2],))


def rename_history(old_name, new_name, history_dir):
    """Move a profile's versions along with a rename."""
    if is_protected_profile(old_name) or is_protected_profile(new_name):
        return
    source = _profile_history_folder(old_name, history_dir)
    target = _profile_history_folder(new_name, history_dir)
    if not source.is_dir() or source.name == target.name:
        return
    # A case-only rename names the same folder on Windows: just re-case it.
    if source.name.casefold() != target.name.casefold() and target.exists():
        # Versions left by an earlier profile of the new name do not belong
        # to the renamed profile.
        shutil.rmtree(target, ignore_errors=True)
    temp = source.with_name(f".{source.name}.{os.getpid()}.rename")
    source.rename(temp)
    temp.rename(target)


def delete_history(name, history_dir):
    """Remove a deleted profile's versions so a new profile starts clean."""
    if is_protected_profile(name):
        return
    shutil.rmtree(_profile_history_folder(name, history_dir), ignore_errors=True)
