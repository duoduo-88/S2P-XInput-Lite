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
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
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

_SEPARATORS = re.compile(r"[,;|\r\n]+")
_NAME_CHARS = re.compile(r"^[^\\/:*?\"<>]+$")


def parse_source_list(text):
    """Return the excluded executable names in ``text``, lowercased and sorted.

    Names are compared case-insensitively, so ``Discord.exe`` and
    ``discord.exe`` are one entry.  Anything that cannot be a file name is
    dropped.
    """
    if text is None:
        return ()
    if isinstance(text, (list, tuple, set, frozenset)):
        items = text
    else:
        items = _SEPARATORS.split(str(text))
    names = set()
    for item in items:
        name = str(item).strip().lower()
        if name and _NAME_CHARS.match(name):
            names.add(name)
    return tuple(sorted(names))


def format_source_list(names):
    return ", ".join(parse_source_list(names))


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
VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK = "VAD\\Process_Loopback"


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
                # GetProcessId fails with AUDCLNT_S_NO_SINGLE_PROCESS for a
                # session shared by several processes; skip those.
                result = _vcall(
                    control2, 14, (ctypes.POINTER(wintypes.DWORD),),
                    ctypes.byref(pid), restype=ctypes.c_long,
                )
                if result != 0 or pid.value == 0:
                    continue
                exe = _process_exe(pid.value)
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

    The Python object owns the COM object's memory, so it must outlive the
    activation; Release never frees anything.
    """

    def __init__(self):
        self.done = threading.Event()

        def query_interface(this, riid, out):
            iid = riid.contents
            if (
                iid.same(IID_IUnknown)
                or iid.same(IID_IAgileObject)
                or iid.same(IID_IActivateAudioInterfaceCompletionHandler)
            ):
                out[0] = this
                return 0
            out[0] = None
            return E_NOINTERFACE

        def add_ref(_this):
            return 1

        def activate_completed(_this, _operation):
            self.done.set()
            return 0

        self._vtbl = _HandlerVtbl(
            _QueryInterface(query_interface),
            _AddRefRelease(add_ref),
            _AddRefRelease(add_ref),
            _ActivateCompleted(activate_completed),
        )
        self._object = _HandlerObject(ctypes.pointer(self._vtbl))

    @property
    def pointer(self):
        return ctypes.addressof(self._object)


def _activate_process_loopback(pid, timeout=2.0):
    """Return an IAudioClient that hears process ``pid`` and its children."""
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
    operation = ctypes.c_void_p()
    activate = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
    activate.restype = ctypes.HRESULT
    activate.argtypes = (
        wintypes.LPCWSTR, ctypes.POINTER(GUID), ctypes.c_void_p,
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    )
    activate(
        VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, ctypes.byref(IID_IAudioClient),
        ctypes.addressof(variant), handler.pointer, ctypes.byref(operation),
    )
    try:
        if not handler.done.wait(timeout):
            raise OSError("process loopback activation timed out")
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
            raise OSError(activate_result.value, "process loopback refused")
        return client
    finally:
        _release(operation)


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
    that thread, which must be in a COM apartment (see :meth:`open`).
    """

    sample_rate = SAMPLE_RATE
    channels = CHANNELS

    def __init__(self, excluded=(), *, session_lister=None, capture_factory=None):
        self.excluded = parse_source_list(excluded)
        self._session_lister = session_lister or _default_render_sessions
        self._capture_factory = capture_factory or _ProcessCapture
        self._captures = {}
        self._refused = set()
        self._max_frames = int(SAMPLE_RATE * MAX_BUFFER_SECONDS)
        self._lag_frames = int(SAMPLE_RATE * LAG_SECONDS)
        self._apartment = None

    @classmethod
    def open(cls, excluded=()):
        mixer = cls(excluded)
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

    def refresh(self):
        """Capture each current session whose application is not excluded."""
        sessions = self._session_lister()
        wanted = {}
        for session in sessions:
            if session.exe not in self.excluded:
                wanted.setdefault(session.pid, session.exe)
        for pid in list(self._captures):
            capture = self._captures[pid]
            if pid not in wanted or capture.failed:
                capture.close()
                del self._captures[pid]
        # A process that refused once is tried again only after it leaves.
        self._refused &= set(wanted)
        for pid, exe in wanted.items():
            if pid in self._captures or pid in self._refused:
                continue
            try:
                self._captures[pid] = self._capture_factory(pid, exe)
            except OSError:
                self._refused.add(pid)

    def get_read_available(self):
        """Frames every client has delivered, so the sum stays in step.

        Each client delivers a packet every 10 ms, silence included, so the
        clients advance together.  One that falls more than ``LAG_SECONDS``
        behind (a process that is ending) no longer holds the others back;
        its missing audio reads as silence.
        """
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
        for capture in self._captures.values():
            capture.close()
        self._captures.clear()
        apartment, self._apartment = self._apartment, None
        if apartment is not None:
            apartment.__exit__(None, None, None)
