"""Record the sound of one program, using the process loopback of Windows.

Windows copies what a program and those it started directly are playing, before it is mixed
with other programs. PyAudio cannot ask for this, so the Windows interfaces are declared
here. The names and numbers come from audioclient.h, mmdeviceapi.h and
audioclientactivationparams.h in the Windows SDK.
"""

import ctypes
import threading
from collections.abc import Callable
from contextlib import suppress
from ctypes import POINTER, c_int, c_long, c_longlong, c_uint32, c_ushort, c_void_p, wintypes
from typing import Any

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, COMObject, IUnknown

from callnotes.models import CallNotesError

CHANNELS = 2
SAMPLE_RATE = 48_000
_FRAME_BYTES = CHANNELS * 2  # 16-bit samples
_BUFFER_100NS = 10_000_000  # 1 second, in the 100 nanosecond units of Windows
_WAIT_MS = 100
_CHECK_SECONDS = 0.5  # how often to check which process to record
_ACTIVATION_SECONDS = 10
_MAX_RETRIES = 10  # in one recording, before giving up

_VIRTUAL_DEVICE = "VAD\\Process_Loopback"
_ACTIVATE_PROCESS_LOOPBACK = 1
_INCLUDE_CHILD_PROCESSES = 0
_VT_BLOB = 65
_PCM = 1
_SHARED = 0
_LOOPBACK_WITH_EVENTS_AND_CONVERSION = 0x20000 | 0x40000 | 0x80000000
_BUFFER_IS_SILENT = 2


def _method(name: str, *arguments: tuple[Any, str]) -> Any:
    """Declare one method of a Windows interface."""
    return COMMETHOD([], HRESULT, name, *((["in"], kind, label) for kind, label in arguments))


class _IAgileObject(IUnknown):  # type: ignore[misc]
    """Marks an object that Windows may call from any thread."""

    _iid_ = GUID("{94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90}")
    _methods_: list[Any] = []


class _IActivateOperation(IUnknown):  # type: ignore[misc]
    """IActivateAudioInterfaceAsyncOperation: the result of asking for a recording."""

    _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
    _methods_ = [
        _method(
            "GetActivateResult",
            (POINTER(c_long), "result"),
            (POINTER(POINTER(IUnknown)), "interface"),
        )
    ]


class _ICompletionHandler(IUnknown):  # type: ignore[misc]
    """IActivateAudioInterfaceCompletionHandler: what Windows calls when it is ready."""

    _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
    _methods_ = [_method("ActivateCompleted", (POINTER(_IActivateOperation), "operation"))]


class _IAudioClient(IUnknown):  # type: ignore[misc]
    """One recording. The order matters, so methods we do not use are listed too."""

    _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
    _methods_ = [
        _method(
            "Initialize",
            (c_int, "mode"),
            (wintypes.DWORD, "flags"),
            (c_longlong, "buffer"),
            (c_longlong, "period"),
            (c_void_p, "format"),
            (c_void_p, "session"),
        ),
        _method("GetBufferSize", (c_void_p, "frames")),
        _method("GetStreamLatency", (c_void_p, "latency")),
        _method("GetCurrentPadding", (c_void_p, "frames")),
        _method("IsFormatSupported", (c_int, "mode"), (c_void_p, "a"), (c_void_p, "b")),
        _method("GetMixFormat", (c_void_p, "format")),
        _method("GetDevicePeriod", (c_void_p, "a"), (c_void_p, "b")),
        _method("Start"),
        _method("Stop"),
        _method("Reset"),
        _method("SetEventHandle", (wintypes.HANDLE, "event")),
        _method("GetService", (POINTER(GUID), "id"), (POINTER(c_void_p), "service")),
    ]


class _ICaptureClient(IUnknown):  # type: ignore[misc]
    """IAudioCaptureClient: hands out the recorded buffers."""

    _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
    _methods_ = [
        _method(
            "GetBuffer",
            (POINTER(c_void_p), "data"),
            (POINTER(c_uint32), "frames"),
            (POINTER(wintypes.DWORD), "flags"),
            (c_void_p, "position"),
            (c_void_p, "time"),
        ),
        _method("ReleaseBuffer", (c_uint32, "frames")),
        _method("GetNextPacketSize", (POINTER(c_uint32), "frames")),
    ]


class _ActivationParams(ctypes.Structure):
    """AUDIOCLIENT_ACTIVATION_PARAMS: which program to record."""

    _fields_ = [("type", c_int), ("process_id", wintypes.DWORD), ("mode", c_int)]


class _PropVariant(ctypes.Structure):
    """PROPVARIANT, in the form that carries a block of bytes."""

    _fields_ = [
        ("kind", c_ushort),
        ("reserved", c_ushort * 3),
        ("size", wintypes.ULONG),
        ("data", c_void_p),
    ]


class _WaveFormat(ctypes.Structure):
    """WAVEFORMATEX: the audio format we want to receive."""

    _pack_ = 1
    _fields_ = [
        ("tag", c_ushort),
        ("channels", c_ushort),
        ("sample_rate", c_uint32),
        ("bytes_per_second", c_uint32),
        ("frame_bytes", c_ushort),
        ("bits", c_ushort),
        ("extra", c_ushort),
    ]


class _CompletionHandler(COMObject):  # type: ignore[misc]
    """Waits until Windows has prepared the recording."""

    _com_interfaces_ = [_ICompletionHandler, _IAgileObject]

    def __init__(self) -> None:
        """Start in the not-ready state."""
        super().__init__()
        self.done = threading.Event()

    def ActivateCompleted(self, _this: object, _operation: object = None) -> int:
        """Called by Windows, on one of its own threads."""
        self.done.set()
        return 0


class AppStream:
    """Records one program on its own thread, and follows it when its process changes."""

    def __init__(
        self,
        find_process: Callable[[], int | None],
        on_audio: Callable[[bytes], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Connect to the program, without recording yet. Fails if Windows refuses.

        find_process returns the process to record now, or None while there is none.
        """
        self._find_process = find_process
        self._process_id: int | None = None
        self._on_audio = on_audio
        self._on_error = on_error
        self._connected = threading.Event()
        self._started = threading.Event()
        self._closing = threading.Event()
        self._failure: Exception | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._watcher = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()
        self._connected.wait()
        if self._failure:
            raise CallNotesError(
                f"Windows cannot record this app: {self._failure}. This needs Windows 11 or "
                "a recent Windows 10. Record the whole speaker with --speaker instead."
            ) from self._failure

    def start(self) -> None:
        """Begin recording."""
        self._started.set()

    def close(self) -> None:
        """Stop recording and wait until the last buffer was handed over."""
        self._closing.set()
        self._started.set()
        self._thread.join()
        self._watcher.join()

    def _run(self) -> None:
        """Record until close(). All Windows objects live and die on this thread."""
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        try:
            self._process_id = self._find_process()
            self._watcher.start()
            self._record_until_closed()
        except Exception as e:
            if self._connected.is_set():
                self._on_error(e)
            self._failure = e
            self._closing.set()  # also ends the watcher
        finally:
            self._connected.set()
            comtypes.CoUninitialize()

    def _watch(self) -> None:
        """Keep track of which process to record. Finding out takes a while, and audio is
        lost when nobody reads it in time, so this has its own thread."""
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        try:
            while not self._closing.wait(_CHECK_SECONDS):
                with suppress(OSError, comtypes.COMError):  # the next check may work
                    self._process_id = self._find_process()
        finally:
            comtypes.CoUninitialize()

    def _record_until_closed(self) -> None:
        """Record the program, moving on whenever another process must be recorded."""
        failures = 0
        while not self._closing.is_set():
            process_id = self._process_id
            if process_id is not None:
                try:
                    self._record_process(process_id)
                    continue
                except (OSError, comtypes.COMError, CallNotesError):
                    failures += 1
                    if not self._connected.is_set() or failures > _MAX_RETRIES:
                        raise
            elif not self._connected.is_set():
                raise CallNotesError("it is no longer running")
            self._closing.wait(_CHECK_SECONDS)

    def _record_process(self, process_id: int) -> None:
        """Hand over a process's audio until close(), or until another one is meant."""
        kernel32 = ctypes.windll.kernel32
        event = kernel32.CreateEventW(None, False, False, None)
        try:
            client, capture = _connect(process_id, event)
            self._connected.set()
            self._started.wait()
            client.Start()
            while not self._closing.is_set() and self._process_id == process_id:
                kernel32.WaitForSingleObject(wintypes.HANDLE(event), _WAIT_MS)
                self._read_buffers(capture)
            client.Stop()
            self._read_buffers(capture)
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(event))

    def _read_buffers(self, capture: Any) -> None:
        """Hand over everything that Windows has recorded so far."""
        waiting = c_uint32()
        capture.GetNextPacketSize(ctypes.byref(waiting))
        while waiting.value:
            data, frames, flags = c_void_p(), c_uint32(), wintypes.DWORD()
            capture.GetBuffer(
                ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None
            )
            size = frames.value * _FRAME_BYTES
            is_silent = flags.value & _BUFFER_IS_SILENT or not data.value
            self._on_audio(
                bytes(size) if is_silent else ctypes.string_at(data.value or 0, size)
            )
            capture.ReleaseBuffer(frames.value)
            capture.GetNextPacketSize(ctypes.byref(waiting))


def _connect(process_id: int, event: int) -> tuple[Any, Any]:
    """Ask Windows for a recording of one program. The event signals new audio."""
    client = _activate(process_id)
    audio_format = _WaveFormat(
        _PCM, CHANNELS, SAMPLE_RATE, SAMPLE_RATE * _FRAME_BYTES, _FRAME_BYTES, 16, 0
    )
    client.Initialize(
        _SHARED,
        _LOOPBACK_WITH_EVENTS_AND_CONVERSION,
        _BUFFER_100NS,
        0,
        ctypes.cast(ctypes.pointer(audio_format), c_void_p),
        None,
    )
    client.SetEventHandle(wintypes.HANDLE(event))
    capture = POINTER(_ICaptureClient)()
    client.GetService(
        ctypes.byref(_ICaptureClient._iid_),
        ctypes.cast(ctypes.pointer(capture), POINTER(c_void_p)),
    )
    return client, capture


def _activate(process_id: int) -> Any:
    """Get the audio client that represents one program and its child processes."""
    params = _ActivationParams(_ACTIVATE_PROCESS_LOOPBACK, process_id, _INCLUDE_CHILD_PROCESSES)
    variant = _PropVariant(
        kind=_VT_BLOB,
        size=ctypes.sizeof(params),
        data=ctypes.cast(ctypes.pointer(params), c_void_p),
    )
    activate = ctypes.WinDLL("Mmdevapi").ActivateAudioInterfaceAsync
    activate.restype = HRESULT  # makes ctypes raise OSError on failure
    activate.argtypes = [
        ctypes.c_wchar_p,
        POINTER(GUID),
        POINTER(_PropVariant),
        POINTER(_ICompletionHandler),
        POINTER(POINTER(_IActivateOperation)),
    ]
    handler = _CompletionHandler()
    operation: Any = POINTER(_IActivateOperation)()
    activate(
        _VIRTUAL_DEVICE,
        ctypes.byref(_IAudioClient._iid_),
        ctypes.byref(variant),
        handler.QueryInterface(_ICompletionHandler),
        ctypes.byref(operation),
    )
    if not handler.done.wait(_ACTIVATION_SECONDS):
        raise CallNotesError("Windows did not answer")
    result, interface = c_long(), POINTER(IUnknown)()
    operation.GetActivateResult(ctypes.byref(result), ctypes.byref(interface))
    if result.value < 0:
        raise ctypes.WinError(result.value)
    return interface.QueryInterface(_IAudioClient)
