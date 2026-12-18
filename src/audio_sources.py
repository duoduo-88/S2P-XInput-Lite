"""Per-application audio sources for audio rumble.

Audio rumble normally captures everything the default Windows playback device
plays.  The user can turn individual applications off; then each remaining
application that has an audio session on that device is captured on its own
with WASAPI process loopback and the streams are summed.

Process loopback (``AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK``) needs
Windows 10 build 20348 or Windows 11.  Everything here uses raw COM through
``ctypes`` because the bundled runtime has no COM package.

The setting is stored as the executable names that are turned off, so a new
application is heard by default and an empty list means "all sounds".

Process loopback always includes the target's child processes.  A process
whose ancestor is already captured is therefore not captured again, and an
application that started an excluded one (Steam and the games it launches)
is left out while the excluded one runs, whichever device it plays to.  When
a launcher starts or stops using sound, the old capture runs until the one
that takes over is open.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
import time
import uuid
from ctypes import wintypes
from dataclasses import dataclass

import numpy as np


SAMPLE_RATE = 48000
CHANNELS = 2
# A client that falls this far behind the others loses its oldest audio
# instead of drifting further out of step.
MAX_BUFFER_SECONDS = 0.2
# A client this far behind the newest one is read as silence for the gap.
LAG_SECONDS = 0.05
PROCESS_LOOPBACK_MIN_BUILD = 20348
# A process whose capture could not be opened is tried again this often.
REFUSED_RETRY_SECONDS = 15.0
# How long an activation may take before capture goes on without it.
ACTIVATION_TIMEOUT_SECONDS = 2.0
# A look at the sessions taking this long counts as failing.
SURVEY_TIMEOUT_SECONDS = 5.0
# Shown in the console after a translated prefix; localization's PHRASES
# hold the English for this and the other messages raised here.
SURVEY_TIMEOUT_MESSAGE = "列出聲音來源逾時"

_SEPARATORS = re.compile(r"[,;|\r\n]+")
_NAME_CHARS = re.compile(r"^[^\\/:*?\"<>]+$")
# File names may hold the list's own separators, and '%', which configparser
# interpolation cannot store.  They are written as '?' and two hex digits:
# '?' itself is never part of a file name.
_ESCAPED_CHARS = re.compile(r"[%,;]")
_ESCAPES = re.compile(r"\?(25|2c|3b)")


def parse_source_list(text):
    """Return the excluded executable names in ``text``, lowercased and sorted.

    Names are compared case-insensitively, so ``Discord.exe`` and
    ``discord.exe`` are one entry.  Anything that cannot be a file name is
    dropped.  ``text`` is the settings text, or any iterable of names, a
    generator included.
    """
    if text is None:
        return ()
    if isinstance(text, (str, bytes)) or not hasattr(text, "__iter__"):
        items = _SEPARATORS.split(str(text))
    else:
        items = text
    names = set()
    for item in items:
        name = _ESCAPES.sub(
            lambda match: chr(int(match.group(1), 16)),
            str(item).strip().lower(),
        )
        if name and _NAME_CHARS.match(name):
            names.add(name)
    return tuple(sorted(names))


def format_source_list(names):
    """Text for the settings file that :func:`parse_source_list` reads back."""
    return ", ".join(
        _ESCAPED_CHARS.sub(lambda match: f"?{ord(match.group()):02x}", name)
        for name in parse_source_list(names)
    )


@dataclass(frozen=True)
class AudioSession:
    pid: int
    exe: str
    active: bool


def process_loopback_supported():
    if sys.platform != "win32":
        return False
    try:
        return sys.getwindowsversion().build >= PROCESS_LOOPBACK_MIN_BUILD
    except AttributeError:
        return False


# ---------------------------------------------------------------- COM basics

class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def from_text(cls, text):
        guid = cls()
        ctypes.memmove(guid.bytes, uuid.UUID(text).bytes_le, 16)
        return guid

    def same(self, other):
        return bytes(self.bytes) == bytes(other.bytes)


CLSID_MMDeviceEnumerator = GUID.from_text("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = GUID.from_text("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAudioSessionManager2 = GUID.from_text("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_IAudioSessionControl2 = GUID.from_text("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
IID_IAudioClient = GUID.from_text("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
IID_IAudioCaptureClient = GUID.from_text("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
IID_IUnknown = GUID.from_text("00000000-0000-0000-C000-000000000046")
IID_IAgileObject = GUID.from_text("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")
IID_IActivateAudioInterfaceCompletionHandler = GUID.from_text(
    "41D949AB-9862-444A-80F6-C261334DA5EB"
)

CLSCTX_ALL = 0x17
COINIT_MULTITHREADED = 0x0
RPC_E_CHANGED_MODE = -2147417850
E_NOINTERFACE = -2147467262
E_NOTIMPL = -2147467263
REGDB_E_CLASSNOTREG = -2147221164
# GetProcessId's success code for a session shared by several processes; the
# id it returns is the process that started the session.
AUDCLNT_S_NO_SINGLE_PROCESS = 0x0889000D
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_STREAMFLAGS_EVENTCALLBACK = 0x00040000
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2
AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK = 1
PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE = 0
VT_BLOB = 65
WAVE_FORMAT_IEEE_FLOAT = 3
AudioSessionStateExpired = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK = "VAD\\Process_Loopback"

# Activation failures that mean this Windows cannot do process loopback at
# all, as opposed to one process or one moment refusing.
_UNSUPPORTED_RESULTS = frozenset((E_NOTIMPL, E_NOINTERFACE, REGDB_E_CLASSNOTREG))


class ProcessLoopbackUnsupported(OSError):
    """Process loopback is not available on this system."""


def _hresult(exc):
    value = getattr(exc, "winerror", None)
    if value is None and exc.args and isinstance(exc.args[0], int):
        value = exc.args[0]
    if isinstance(value, int) and value > 0x7FFFFFFF:
        value -= 1 << 32
    return value


def _vcall(obj, index, argtypes=(), *args, restype=ctypes.HRESULT):
    """Call method ``index`` of COM interface pointer ``obj``.

    With the default ``HRESULT`` result a failure raises ``OSError``.
    """
    vtable = ctypes.cast(
        obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    ).contents
    prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return prototype(vtable[index])(obj, *args)


def _release(obj):
    if obj:
        try:
            _vcall(obj, 2, restype=ctypes.c_ulong)
        except OSError:
            pass


def _query(obj, iid):
    out = ctypes.c_void_p()
    _vcall(
        obj, 0, (ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)),
        ctypes.byref(iid), ctypes.byref(out),
    )
    return out


class _ComApartment:
    """CoInitializeEx for the calling thread, undone on exit if it was done."""

    def __enter__(self):
        ole32 = ctypes.windll.ole32
        result = ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        # S_OK and S_FALSE need a matching CoUninitialize; a thread that is
        # already in another apartment can still make these calls.
        self._initialized = result in (0, 1)
        if result < 0 and result != RPC_E_CHANGED_MODE:
            raise OSError(result, "CoInitializeEx failed")
        return self

    def __exit__(self, *_exc):
        if self._initialized:
            ctypes.windll.ole32.CoUninitialize()
        return False


def _process_exe(pid):
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(
            handle, 0, buffer, ctypes.byref(size)
        ):
            return ""
        return os.path.basename(buffer.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def _usable_session_pid(result, pid):
    """Whether GetProcessId's ``result`` and ``pid`` name a process."""
    return result in (0, AUDCLNT_S_NO_SINGLE_PROCESS) and pid != 0


def _instance_exe(identifier):
    """The executable named in a session instance identifier, or None.

    The identifier looks like ``{device}.{guid}|\\Device\\...\\app.exe%b{guid}
    |1%b1234``; the system sounds session has ``#`` instead of a path.
    """
    try:
        path = str(identifier).split("|")[1].split("%b")[0]
    except IndexError:
        return None
    name = path.replace("/", "\\").rsplit("\\", 1)[-1].strip().lower()
    return name if "\\" in path and name else None


def _session_instance_exe(control2):
    """:func:`_instance_exe` of an IAudioSessionControl2, or None."""
    text = ctypes.c_void_p()
    try:
        # IAudioSessionControl2::GetSessionInstanceIdentifier
        _vcall(
            control2, 13, (ctypes.POINTER(ctypes.c_void_p),),
            ctypes.byref(text),
        )
    except OSError:
        return None
    try:
        return _instance_exe(ctypes.wstring_at(text.value)) if text.value else None
    finally:
        if text.value:
            ctypes.windll.ole32.CoTaskMemFree(text)


def _default_render_sessions():
    """Sessions of the default playback device, for a thread in COM."""
    enumerator = ctypes.c_void_p()
    device = ctypes.c_void_p()
    manager = ctypes.c_void_p()
    session_list = ctypes.c_void_p()
    sessions = []
    try:
        ctypes.windll.ole32.CoCreateInstance.restype = ctypes.HRESULT
        ctypes.windll.ole32.CoCreateInstance(
            ctypes.byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
            ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(enumerator),
        )
        # GetDefaultAudioEndpoint(eRender, eConsole)
        _vcall(
            enumerator, 4,
            (ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
            0, 0, ctypes.byref(device),
        )
        # IMMDevice::Activate
        _vcall(
            device, 3,
            (ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p,
             ctypes.POINTER(ctypes.c_void_p)),
            ctypes.byref(IID_IAudioSessionManager2), CLSCTX_ALL, None,
            ctypes.byref(manager),
        )
        # IAudioSessionManager2::GetSessionEnumerator
        _vcall(
            manager, 5, (ctypes.POINTER(ctypes.c_void_p),),
            ctypes.byref(session_list),
        )
        count = ctypes.c_int()
        _vcall(session_list, 3, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(count))
        for index in range(count.value):
            control = ctypes.c_void_p()
            control2 = ctypes.c_void_p()
            try:
                _vcall(
                    session_list, 4,
                    (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
                    index, ctypes.byref(control),
                )
                state = ctypes.c_int()
                _vcall(control, 3, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(state))
                if state.value == AudioSessionStateExpired:
                    continue
                control2 = _query(control, IID_IAudioSessionControl2)
                pid = wintypes.DWORD()
                # A session shared by several processes reports the
                # process that started it, with AUDCLNT_S_NO_SINGLE_PROCESS.
                result = _vcall(
                    control2, 14, (ctypes.POINTER(wintypes.DWORD),),
                    ctypes.byref(pid), restype=ctypes.c_long,
                )
                if not _usable_session_pid(result, pid.value):
                    continue
                exe = _process_exe(pid.value)
                if result == AUDCLNT_S_NO_SINGLE_PROCESS:
                    # The process that started a shared session may have
                    # ended and its id gone to an unrelated program.
                    started_by = _session_instance_exe(control2)
                    if started_by and started_by != exe:
                        continue
                if exe:
                    sessions.append(
                        AudioSession(pid.value, exe, state.value == 1)
                    )
            except OSError:
                continue
            finally:
                _release(control2)
                _release(control)
    finally:
        _release(session_list)
        _release(manager)
        _release(device)
        _release(enumerator)
    return sessions


class _ProcessEntry32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.Process32FirstW.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32),
    )
    kernel32.Process32NextW.argtypes = kernel32.Process32FirstW.argtypes
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetProcessTimes.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong), ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    )
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel32


def _creation_time(kernel32, pid):
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        created, ended, kernel, user = (ctypes.c_ulonglong() for _ in range(4))
        if not kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(ended),
            ctypes.byref(kernel), ctypes.byref(user),
        ):
            return None
        return created.value
    finally:
        kernel32.CloseHandle(handle)


def _process_tree(pids, names=()):
    """Return ``(parents, named)`` from one look at the running processes.

    ``named`` holds the processes whose executable is in ``names``, whether
    or not they play sound.  ``parents`` has the parent of each process on
    the ancestor chains of ``pids`` and ``named``.

    A parent id can belong to a newer, unrelated process once the real parent
    has exited, so a link is kept only when the parent started first.

    Raises ``OSError`` when Windows does not give the list.
    """
    if sys.platform != "win32" or not (pids or names):
        return {}, set()
    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    all_parents = {}
    named = set()
    try:
        entry = _ProcessEntry32()
        entry.dwSize = ctypes.sizeof(entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            all_parents[entry.th32ProcessID] = entry.th32ParentProcessID
            if names and entry.szExeFile.lower() in names:
                named.add(entry.th32ProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    if not all_parents:
        raise OSError("Windows 沒有傳回程式清單")
    created = {}

    def started(pid):
        if pid not in created:
            created[pid] = _creation_time(kernel32, pid)
        return created[pid]

    parents = {}
    for pid in named.union(pids):
        child = pid
        for _ in range(64):
            parent = all_parents.get(child)
            if not parent or parent == child or child in parents:
                break
            child_start, parent_start = started(child), started(parent)
            if (
                child_start is not None
                and parent_start is not None
                and parent_start > child_start
            ):
                break
            parents[child] = parent
            child = parent
    return parents, named


def list_audio_sessions(timeout=2.0):
    """Applications with an audio session on the default playback device.

    Runs on its own thread so the caller's COM apartment (Tk's, for one)
    does not matter.  Returns an empty list when it cannot tell.
    """
    if sys.platform != "win32":
        return []
    result = {"sessions": []}

    def run():
        try:
            with _ComApartment():
                result["sessions"] = _default_render_sessions()
        except OSError:
            pass

    worker = threading.Thread(target=run, name="AudioSessionList", daemon=True)
    worker.start()
    worker.join(timeout)
    return list(result["sessions"])


# ------------------------------------------------------- process loopback

class _BlobPropVariant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved1", ctypes.c_ushort),
        ("reserved2", ctypes.c_ushort),
        ("reserved3", ctypes.c_ushort),
        ("cbSize", ctypes.c_ulong),
        ("pBlobData", ctypes.c_void_p),
    ]


class _ProcessLoopbackParams(ctypes.Structure):
    _fields_ = [
        ("ActivationType", ctypes.c_int),
        ("TargetProcessId", wintypes.DWORD),
        ("ProcessLoopbackMode", ctypes.c_int),
    ]


class _WaveFormatEx(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


_QueryInterface = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
)
_AddRefRelease = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
_ActivateCompleted = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)


class _HandlerVtbl(ctypes.Structure):
    _fields_ = [
        ("QueryInterface", _QueryInterface),
        ("AddRef", _AddRefRelease),
        ("Release", _AddRefRelease),
        ("ActivateCompleted", _ActivateCompleted),
    ]


class _HandlerObject(ctypes.Structure):
    _fields_ = [("lpVtbl", ctypes.POINTER(_HandlerVtbl))]


class _CompletionHandler:
    """IActivateAudioInterfaceCompletionHandler that sets an event.

    The Python object owns the COM object's memory and callback thunks, so it
    is kept in ``_ACTIVATIONS`` until Windows has released its last reference
    and a little longer, since that last Release is still running when the
    count reaches zero.
    """

    def __init__(self):
        self.done = threading.Event()
        # Our own reference, dropped once this side is done with it.
        self.refs = 1
        self.released_at = None
        self._refs_lock = threading.Lock()

        def query_interface(this, riid, out):
            iid = riid.contents
            if (
                iid.same(IID_IUnknown)
                or iid.same(IID_IAgileObject)
                or iid.same(IID_IActivateAudioInterfaceCompletionHandler)
            ):
                out[0] = this
                add_ref(this)
                return 0
            out[0] = None
            return E_NOINTERFACE

        def add_ref(_this):
            with self._refs_lock:
                self.refs += 1
                # In use again: the grace starts over at the next zero.
                self.released_at = None
                return self.refs

        def activate_completed(_this, _operation):
            self.done.set()
            return 0

        self._vtbl = _HandlerVtbl(
            _QueryInterface(query_interface),
            _AddRefRelease(add_ref),
            _AddRefRelease(self.release),
            _ActivateCompleted(activate_completed),
        )
        self._object = _HandlerObject(ctypes.pointer(self._vtbl))

    def release(self, _this=None):
        with self._refs_lock:
            if self.refs > 0:
                self.refs -= 1
                if self.refs == 0:
                    self.released_at = time.monotonic()
            return self.refs

    def finished(self, now, grace):
        with self._refs_lock:
            return (
                self.refs == 0
                and self.released_at is not None
                and now - self.released_at >= grace
            )

    @property
    def pointer(self):
        return ctypes.addressof(self._object)


class _Activation:
    """Everything Windows may still touch after an activation call returns."""

    def __init__(self, params, variant, handler):
        self.params = params
        self.variant = variant
        self.handler = handler
        # Kept when the wait gave up, to collect the late result.
        self.operation = None


_ACTIVATIONS = []
_ACTIVATIONS_LOCK = threading.Lock()
# Time after Windows' last Release before a handler's memory may go.
ACTIVATION_GRACE_SECONDS = 5.0


def _reap_activations(now=None):
    """Free finished activations and release late results.

    Called from a thread in a COM apartment.
    """
    now = time.monotonic() if now is None else now
    with _ACTIVATIONS_LOCK:
        records = list(_ACTIVATIONS)
    finished = []
    for record in records:
        operation = None
        if record.handler.done.is_set():
            # Several threads reap; only one may take the late result.
            with _ACTIVATIONS_LOCK:
                operation, record.operation = record.operation, None
        if operation is not None:
            activate_result = ctypes.c_long()
            client = ctypes.c_void_p()
            try:
                _vcall(
                    operation, 3,
                    (ctypes.POINTER(ctypes.c_long),
                     ctypes.POINTER(ctypes.c_void_p)),
                    ctypes.byref(activate_result), ctypes.byref(client),
                )
            except OSError:
                pass
            _release(client)
            _release(operation)
            record.handler.release()
        if record.handler.finished(now, ACTIVATION_GRACE_SECONDS):
            finished.append(record)
    if finished:
        with _ACTIVATIONS_LOCK:
            for record in finished:
                if record in _ACTIVATIONS:
                    _ACTIVATIONS.remove(record)


def _activate_process_loopback(pid, timeout=ACTIVATION_TIMEOUT_SECONDS):
    """Return an IAudioClient that hears process ``pid`` and its children."""
    _reap_activations()
    params = _ProcessLoopbackParams(
        AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK,
        pid,
        PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE,
    )
    variant = _BlobPropVariant()
    variant.vt = VT_BLOB
    variant.cbSize = ctypes.sizeof(params)
    variant.pBlobData = ctypes.addressof(params)
    handler = _CompletionHandler()
    record = _Activation(params, variant, handler)
    with _ACTIVATIONS_LOCK:
        _ACTIVATIONS.append(record)
    operation = ctypes.c_void_p()
    try:
        activate = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
    except (OSError, AttributeError) as exc:
        handler.release()
        raise ProcessLoopbackUnsupported(
            "ActivateAudioInterfaceAsync is not available"
        ) from exc
    activate.restype = ctypes.HRESULT
    activate.argtypes = (
        wintypes.LPCWSTR, ctypes.POINTER(GUID), ctypes.c_void_p,
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    )
    try:
        activate(
            VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, ctypes.byref(IID_IAudioClient),
            ctypes.addressof(variant), handler.pointer, ctypes.byref(operation),
        )
    except OSError as exc:
        handler.release()
        if _hresult(exc) in _UNSUPPORTED_RESULTS:
            raise ProcessLoopbackUnsupported(*exc.args) from exc
        raise
    if not handler.done.wait(timeout):
        # Windows still owns the handler and will finish later; keep the
        # operation so the late client is released instead of leaked.
        record.operation = operation
        raise OSError("process loopback activation timed out")
    try:
        activate_result = ctypes.c_long()
        client = ctypes.c_void_p()
        # IActivateAudioInterfaceAsyncOperation::GetActivateResult
        _vcall(
            operation, 3,
            (ctypes.POINTER(ctypes.c_long), ctypes.POINTER(ctypes.c_void_p)),
            ctypes.byref(activate_result), ctypes.byref(client),
        )
        if activate_result.value < 0:
            _release(client)
            if activate_result.value in _UNSUPPORTED_RESULTS:
                raise ProcessLoopbackUnsupported(
                    activate_result.value, "process loopback is not supported"
                )
            raise OSError(activate_result.value, "process loopback refused")
        return client
    finally:
        _release(operation)
        handler.release()


class _ProcessCapture:
    """One process loopback client and the audio it has delivered."""

    def __init__(self, pid, exe):
        self.pid = pid
        self.exe = exe
        self.client = None
        self.capture = None
        self.event = None
        self.pending = []
        self.pending_frames = 0
        self.failed = False
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _open(self):
        self.client = _activate_process_loopback(self.pid)
        wave = _WaveFormatEx(
            WAVE_FORMAT_IEEE_FLOAT, CHANNELS, SAMPLE_RATE,
            SAMPLE_RATE * CHANNELS * 4, CHANNELS * 4, 32, 0,
        )
        # Initialize(shared, loopback | event | autoconvert, 20 ms, 0, format)
        _vcall(
            self.client, 3,
            (ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong,
             ctypes.POINTER(_WaveFormatEx), ctypes.c_void_p),
            AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_LOOPBACK
            | AUDCLNT_STREAMFLAGS_EVENTCALLBACK
            | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
            200000, 0, ctypes.byref(wave), None,
        )
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateEventW.restype = wintypes.HANDLE
        self.event = kernel32.CreateEventW(None, False, False, None)
        # Event-driven clients need a handle even though capture polls.
        _vcall(self.client, 13, (wintypes.HANDLE,), self.event)
        capture = ctypes.c_void_p()
        _vcall(
            self.client, 14,
            (ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)),
            ctypes.byref(IID_IAudioCaptureClient), ctypes.byref(capture),
        )
        self.capture = capture
        _vcall(self.client, 10)  # Start

    def poll(self, max_frames):
        """Move every delivered packet into ``pending``."""
        if self.failed:
            return
        try:
            while True:
                packet = ctypes.c_uint32()
                _vcall(
                    self.capture, 5, (ctypes.POINTER(ctypes.c_uint32),),
                    ctypes.byref(packet),
                )
                if packet.value == 0:
                    break
                data = ctypes.c_void_p()
                frames = ctypes.c_uint32()
                flags = wintypes.DWORD()
                _vcall(
                    self.capture, 3,
                    (ctypes.POINTER(ctypes.c_void_p),
                     ctypes.POINTER(ctypes.c_uint32),
                     ctypes.POINTER(wintypes.DWORD),
                     ctypes.c_void_p, ctypes.c_void_p),
                    ctypes.byref(data), ctypes.byref(frames),
                    ctypes.byref(flags), None, None,
                )
                count = frames.value
                try:
                    if count:
                        if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data.value:
                            chunk = np.zeros((count, CHANNELS), dtype=np.float32)
                        else:
                            chunk = np.frombuffer(
                                ctypes.string_at(data.value, count * CHANNELS * 4),
                                dtype=np.float32,
                            ).reshape(count, CHANNELS)
                        self.pending.append(chunk)
                        self.pending_frames += count
                finally:
                    _vcall(self.capture, 4, (ctypes.c_uint32,), count)
        except OSError:
            # The process ended or the device went away; the next refresh
            # drops this client.
            self.failed = True
        while self.pending_frames > max_frames and self.pending:
            dropped = self.pending.pop(0)
            self.pending_frames -= len(dropped)

    def take(self, frames, out):
        """Add up to ``frames`` frames into ``out`` from the front."""
        filled = 0
        while filled < frames and self.pending:
            chunk = self.pending[0]
            used = min(frames - filled, len(chunk))
            out[filled:filled + used] += chunk[:used]
            filled += used
            if used == len(chunk):
                self.pending.pop(0)
            else:
                self.pending[0] = chunk[used:]
        self.pending_frames -= filled

    def discard(self, max_frames):
        """Drop what was delivered so far; return how many frames it was."""
        self.poll(max_frames)
        dropped, self.pending_frames = self.pending_frames, 0
        self.pending.clear()
        return dropped

    def close(self):
        if self.client:
            try:
                _vcall(self.client, 11)  # Stop
            except OSError:
                pass
        _release(self.capture)
        _release(self.client)
        self.capture = None
        self.client = None
        if self.event:
            ctypes.windll.kernel32.CloseHandle(self.event)
            self.event = None


class ProcessLoopbackMixer:
    """A PyAudio-like input stream of every audio app except excluded ones.

    Call :meth:`refresh` about once a second, from the thread that reads, to
    follow applications that start or stop playing.  All COM calls happen on
    that thread, which must be in a COM apartment (see :meth:`open`), or on
    the helper threads that list the sessions and open new captures.
    """

    sample_rate = SAMPLE_RATE
    channels = CHANNELS

    def __init__(
        self,
        excluded=(),
        *,
        session_lister=None,
        capture_factory=None,
        process_tree=None,
        background_open=False,
        clock=time.monotonic,
    ):
        self.excluded = parse_source_list(excluded)
        self._session_lister = session_lister or _default_render_sessions
        self._capture_factory = capture_factory or _ProcessCapture
        self._process_tree = process_tree or _process_tree
        # Opening a capture can wait for Windows; off the reading thread it
        # cannot stall the rumble.
        self._background_open = background_open
        self._clock = clock
        self._captures = {}
        # pid -> time it may be tried again
        self._refused = {}
        self._targets = {}
        # Processes whose capture is being opened or waits to join.
        self._opening = set()
        # Results of the opens, handed over by the helper threads.
        self._opened = {}
        # Opened captures that have not joined the sum yet.
        self._ready = {}
        # Captures kept until the ones that replace them can join:
        # pid -> pids of the replacements.
        self._held = {}
        self._open_lock = threading.Lock()
        self._closed = False
        # The look at sessions and processes behind each refresh: whether
        # one has been applied, one runs, and the result handed over.
        self._surveyed_once = False
        self._surveying = False
        self._survey_started = None
        # Set when the running look has handed over its result.
        self._survey_done = None
        self._surveyed = None
        # The last look's error, raised by each refresh until one succeeds.
        self._survey_error = None
        # The error that says Windows cannot do process loopback at all.
        self.unsupported = None
        self._max_frames = int(SAMPLE_RATE * MAX_BUFFER_SECONDS)
        self._lag_frames = int(SAMPLE_RATE * LAG_SECONDS)
        self._apartment = None

    @classmethod
    def open(cls, excluded=()):
        mixer = cls(excluded, background_open=True)
        mixer._apartment = _ComApartment().__enter__()
        try:
            mixer.refresh()
        except Exception:
            mixer.close()
            raise
        return mixer

    def set_excluded(self, excluded):
        self.excluded = parse_source_list(excluded)

    @property
    def sources(self):
        return tuple(sorted({capture.exe for capture in self._captures.values()}))

    def _survey(self, captured, excluded):
        """The sessions and process tree a plan needs: ``(sessions, parents,
        running)``.

        This is the slow part of a refresh (a process snapshot takes several
        milliseconds), so after the first refresh it runs on a helper thread.
        Without the process list nothing can be decided, so its error ends
        the refresh and the current captures stay.
        """
        sessions = self._session_lister()
        if all(session.exe in excluded for session in sessions):
            return sessions, {}, set()
        # An excluded process may play to another device, or not play yet;
        # capturing its parent would hear it all the same.
        parents, running = self._process_tree(
            {session.pid for session in sessions} | set(captured), excluded,
        )
        return sessions, parents, running

    def _plan(self, sessions, parents, running):
        """What to capture, as ``(targets, held)``.

        ``targets`` is ``{pid: exe}``.  A process inside a captured process's
        tree is already heard through it, unless capturing that ancestor was
        refused; and a process that started an excluded one is left out,
        since capturing it would hear the excluded application too.

        ``held`` names the current captures that are no longer targets but
        still carry the sound of targets that are not captured yet, with
        those targets.
        """
        excluded_pids = set()
        wanted = {}
        for session in sessions:
            if session.exe in self.excluded:
                excluded_pids.add(session.pid)
            else:
                wanted.setdefault(session.pid, session.exe)
        if not wanted:
            return {}, {}
        excluded_pids |= running

        def ancestors(pid):
            seen = set()
            parent = parents.get(pid)
            while parent and parent not in seen and len(seen) < 64:
                seen.add(parent)
                yield parent
                parent = parents.get(parent)

        blocked = set(excluded_pids)
        for pid in excluded_pids:
            blocked.update(ancestors(pid))
        candidates = {
            pid: exe for pid, exe in wanted.items() if pid not in blocked
        }
        # A refused process stays a target, to be tried again, but does not
        # stand in for its children.
        covering = set(candidates) - set(self._refused)
        targets = {
            pid: exe for pid, exe in candidates.items()
            if covering.isdisjoint(ancestors(pid))
        }
        held = {}
        for pid, capture in self._captures.items():
            if (
                pid in targets
                or pid in blocked
                or capture.exe in self.excluded
            ):
                continue
            above = set(ancestors(pid))
            replacements = {
                target for target in targets
                if target not in self._captures
                and target not in self._refused
                and (target in above or pid in ancestors(target))
            }
            if replacements:
                held[pid] = replacements
        return targets, held

    def refresh(self):
        """Capture each current session whose application is not excluded.

        The first refresh waits for its look at the sessions.  With background
        opening that look runs on a helper thread too, and a look that does
        not finish within ``SURVEY_TIMEOUT_SECONDS`` raises instead of
        holding up the caller.  Later refreshes start the look and apply the
        result as soon as it is in (see :meth:`get_read_available`); an error
        it ran into is raised here, at the next refresh.

        Until a look succeeds again, every refresh raises that error, so a
        look still under way does not count as a success; and a look that
        takes longer than ``SURVEY_TIMEOUT_SECONDS`` raises too, without
        starting another beside it.
        """
        self._collect_opened()
        if not self._background_open:
            self._apply_survey(self._survey(set(self._captures), self.excluded))
            self._surveyed_once = True
            return
        if not self._surveyed_once:
            self._apply_survey(self._first_survey())
            self._surveyed_once = True
            return
        result = self._take_survey()
        if (
            result is None
            and self._surveying
            and self._clock() - self._survey_started >= SURVEY_TIMEOUT_SECONDS
        ):
            result = OSError(SURVEY_TIMEOUT_MESSAGE)
        else:
            self._start_survey()
        if isinstance(result, BaseException):
            self._survey_error = result
        elif result is not None:
            self._apply_survey(result)
        if self._survey_error is not None:
            # The same error again: a fresh traceback each time, not one that
            # grows with every raise.
            raise self._survey_error.with_traceback(None)

    def _first_survey(self):
        """The first look, on a helper thread so a hang cannot keep the
        caller waiting for ever; raises its error, or ``OSError`` after
        ``SURVEY_TIMEOUT_SECONDS``."""
        self._start_survey()
        done = self._survey_done
        if done is None or not done.wait(SURVEY_TIMEOUT_SECONDS):
            raise OSError(SURVEY_TIMEOUT_MESSAGE)
        result = self._take_survey()
        if isinstance(result, BaseException):
            raise result
        return result

    def _start_survey(self):
        if self._surveying or self._closed:
            return
        self._surveying = True
        self._survey_started = self._clock()
        captured, excluded = set(self._captures), self.excluded
        done = self._survey_done = threading.Event()

        def run():
            try:
                with _ComApartment():
                    try:
                        result = self._survey(captured, excluded)
                    except Exception as exc:
                        result = exc
            except OSError as exc:
                result = exc
            with self._open_lock:
                self._surveyed = result
            done.set()

        threading.Thread(
            target=run, name="AudioSourceSurvey", daemon=True
        ).start()

    def _take_survey(self, errors=True):
        """The finished survey, if any; errors stay for the next refresh
        unless ``errors``."""
        with self._open_lock:
            result = self._surveyed
            if result is None or (
                not errors and isinstance(result, BaseException)
            ):
                return None
            self._surveyed = None
        self._surveying = False
        if not isinstance(result, BaseException):
            self._survey_error = None
        return result

    def _apply_survey(self, survey):
        sessions, parents, running = survey
        # A process that refused is tried again after a while, or at once
        # once it has left and come back.
        now = self._clock()
        self._refused = {
            pid: retry_at for pid, retry_at in self._refused.items()
            if now < retry_at
        }
        targets, held = self._plan(sessions, parents, running)
        self._targets = targets
        self._held = held
        self._refused = {
            pid: retry_at for pid, retry_at in self._refused.items()
            if pid in targets
        }
        for pid in list(self._captures):
            if (
                self._captures[pid].failed
                or (pid not in targets and pid not in held)
            ):
                self._close_capture(pid)
        for pid, exe in targets.items():
            if (
                pid not in self._captures
                and pid not in self._opening
                and pid not in self._refused
            ):
                self._start_open(pid, exe)
        self._collect_opened()

    def _close_capture(self, pid):
        self._held.pop(pid, None)
        self._captures.pop(pid).close()

    def _refuse(self, pid, exc):
        if isinstance(exc, ProcessLoopbackUnsupported):
            self.unsupported = exc
        self._refused[pid] = self._clock() + REFUSED_RETRY_SECONDS

    def _start_open(self, pid, exe):
        self._opening.add(pid)
        if not self._background_open:
            try:
                self._opened[pid] = self._capture_factory(pid, exe)
            except Exception as exc:
                self._opened[pid] = exc
            return

        def deliver(result):
            with self._open_lock:
                if not self._closed:
                    self._opened[pid] = result
                    return
            if not isinstance(result, BaseException):
                result.close()

        def run():
            try:
                with _ComApartment():
                    try:
                        result = self._capture_factory(pid, exe)
                    except Exception as exc:
                        # Whatever it was, report it: the process would
                        # otherwise count as opening for ever.
                        result = exc
                    # Inside the apartment: a mixer that closed meanwhile has
                    # left its own, and the capture may only be released
                    # while this thread still holds COM open.
                    deliver(result)
            except OSError as exc:
                # No COM apartment, so nothing was opened.
                deliver(exc)

        threading.Thread(
            target=run, name=f"AudioSourceOpen-{pid}", daemon=True
        ).start()

    def _collect_opened(self):
        """Let captures that finished opening join the sum."""
        with self._open_lock:
            opened, self._opened = self._opened, {}
        for pid, result in opened.items():
            if isinstance(result, BaseException):
                self._opening.discard(pid)
                self._refuse(pid, result)
            else:
                self._ready[pid] = result
        for pid in list(self._ready):
            if pid not in self._targets:
                self._opening.discard(pid)
                self._ready.pop(pid).close()
        # Swap a held capture for its replacements in one step, so their
        # sound is neither missing nor counted twice.  If one of them is
        # refused, the next refresh decides again.
        for pid, replacements in list(self._held.items()):
            if all(
                new in self._ready or new in self._captures
                for new in replacements
            ):
                self._close_capture(pid)
        waiting = set().union(*self._held.values())
        joining = [pid for pid in self._ready if pid not in waiting]
        for pid in joining:
            self._opening.discard(pid)
            self._captures[pid] = self._ready.pop(pid)
        # A difference in backlog would stay for good and delay the captures
        # that are ahead, so all start again together: a pass that finds
        # nothing new means no packet arrived between two of them.
        while joining and sum([
            capture.discard(self._max_frames)
            for capture in self._captures.values()
        ]):
            pass

    def get_read_available(self):
        """Frames every client has delivered, so the sum stays in step.

        Each client delivers a packet every 10 ms, silence included, so the
        clients advance together.  One that falls more than ``LAG_SECONDS``
        behind (a process that is ending) no longer holds the others back;
        its missing audio reads as silence.

        Also applies a finished look at the sessions, and lets captures join
        as soon as they are open, instead of at the next :meth:`refresh`.
        """
        if self._surveyed is not None:
            survey = self._take_survey(errors=False)
            if survey is not None:
                self._apply_survey(survey)
        if self._opened:
            self._collect_opened()
        if not self._captures:
            return 0
        for capture in self._captures.values():
            capture.poll(self._max_frames)
        pending = [capture.pending_frames for capture in self._captures.values()]
        newest = max(pending)
        in_step = [
            frames for frames in pending
            if newest - frames <= self._lag_frames
        ]
        return min(in_step)

    def read(self, frames, exception_on_overflow=False):
        out = np.zeros((int(frames), CHANNELS), dtype=np.float32)
        for capture in self._captures.values():
            capture.take(int(frames), out)
        return out.tobytes()

    def is_active(self):
        return True

    def stop_stream(self):
        pass

    def close(self):
        with self._open_lock:
            self._closed = True
            opened, self._opened = self._opened, {}
        for result in (*opened.values(), *self._ready.values()):
            if not isinstance(result, BaseException):
                result.close()
        self._ready.clear()
        self._held.clear()
        for capture in self._captures.values():
            capture.close()
        self._captures.clear()
        apartment, self._apartment = self._apartment, None
        if apartment is not None:
            apartment.__exit__(None, None, None)
