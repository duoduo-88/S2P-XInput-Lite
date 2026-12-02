"""Keep the Switch 2 Pro Controller's own audio endpoints disabled.

Over USB the controller also shows up as a sound device (its headphone jack
and microphone), and Windows often makes it the default playback device.
Sound played to it while rumble is being written makes the controller fail
one rumble report (Windows error 0x1F) and then refuse every later one until
the cable is replugged; input keeps working. Disabling the two endpoints, as
the Sound control panel's "Disable" does, prevents it.

The endpoints are found through the MMDevices registry and disabled through
IPolicyConfig::SetEndpointVisibility, which needs no administrator rights.
Every function is best effort and never raises.
"""

import os

CONTROLLER_HARDWARE_ID = "VID_057E&PID_2069"
MMDEVICES_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
# PKEY_Device_InstanceId: the endpoint's USB audio interface instance.
INSTANCE_ID_PROPERTY = "{b3f8fa53-0004-438e-9003-51a46e139bfc},2"
DEVICE_STATE_ACTIVE = 0x00000001
# Set on the stored DeviceState when the endpoint is disabled by the user.
DEVICE_STATE_USER_DISABLED = 0x10000000
FLOWS = (
    ("render", "Render", "{0.0.0.00000000}"),
    ("capture", "Capture", "{0.0.1.00000000}"),
)

CLSID_POLICY_CONFIG_CLIENT = "870af99c-171d-4f9e-af0d-e63df40c2bc9"
IID_POLICY_CONFIG = "f8679f50-850a-41cf-9c72-430f290290c8"
SET_ENDPOINT_VISIBILITY_SLOT = 14
CLSCTX_ALL = 0x17
COINIT_APARTMENTTHREADED = 0x2


def endpoint_enabled(state):
    """Return whether a stored DeviceState is an enabled, present endpoint."""
    state = int(state)
    return bool(
        state & DEVICE_STATE_ACTIVE and not state & DEVICE_STATE_USER_DISABLED
    )


def controller_audio_endpoints():
    """Return [(flow, endpoint_id, enabled)] for the controller's endpoints."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for flow, key_name, prefix in FLOWS:
        try:
            root = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, MMDEVICES_KEY + "\\" + key_name
            )
        except OSError:
            continue
        with root:
            index = 0
            while True:
                try:
                    endpoint = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(root, endpoint + r"\Properties") as props:
                        instance = str(
                            winreg.QueryValueEx(props, INSTANCE_ID_PROPERTY)[0]
                        )
                    with winreg.OpenKey(root, endpoint) as endpoint_key:
                        state = winreg.QueryValueEx(endpoint_key, "DeviceState")[0]
                except (OSError, ValueError):
                    continue
                if CONTROLLER_HARDWARE_ID not in instance.upper():
                    continue
                found.append(
                    (flow, f"{prefix}.{endpoint}", endpoint_enabled(state))
                )
    return found


def _set_endpoint_visibility(endpoint_id, visible):
    import ctypes
    import uuid

    def guid(text):
        return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    ole32 = ctypes.OleDLL("ole32")
    initialized = False
    try:
        ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        initialized = True
    except OSError:
        # The thread already uses another apartment model; COM still works.
        pass
    try:
        policy = ctypes.c_void_p()
        ole32.CoCreateInstance(
            ctypes.byref(guid(CLSID_POLICY_CONFIG_CLIENT)),
            None,
            CLSCTX_ALL,
            ctypes.byref(guid(IID_POLICY_CONFIG)),
            ctypes.byref(policy),
        )
        vtable = ctypes.cast(
            policy, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        ).contents
        try:
            set_visibility = ctypes.WINFUNCTYPE(
                ctypes.HRESULT, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
            )(vtable[SET_ENDPOINT_VISIBILITY_SLOT])
            set_visibility(policy, endpoint_id, 1 if visible else 0)
        finally:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(policy)
    finally:
        if initialized:
            ole32.CoUninitialize()


def disable_controller_audio():
    """Disable the controller's enabled audio endpoints.

    Returns (disabled_flows, error): the flows ("render"/"capture") this call
    disabled, and the first error text or None.
    """
    disabled = []
    error = None
    try:
        endpoints = controller_audio_endpoints()
    except Exception as exc:
        return [], repr(exc)
    for flow, endpoint_id, enabled in endpoints:
        if not enabled:
            continue
        try:
            _set_endpoint_visibility(endpoint_id, False)
            disabled.append(flow)
        except Exception as exc:
            if error is None:
                error = repr(exc)
    return disabled, error


def audio_disabled_notice(language="zh"):
    """Console line after the controller's audio endpoints were disabled."""
    if language == "en":
        return (
            "Disabled the controller's headphone and microphone in Windows "
            "Sound settings: sound playing through the controller makes it "
            "refuse rumble until it is replugged."
        )
    return (
        "已在 Windows 音效設定停用手把的耳機與麥克風：聲音經由手把播放時，"
        "手把會拒收震動，直到重新拔插。"
    )


def audio_disable_failed_notice(error, language="zh"):
    """Console line when the endpoints could not be disabled."""
    if language == "en":
        return (
            f"Could not disable the controller's headphone and microphone ({error}). "
            "If rumble stops, open mmsys.cpl and disable \"Switch 2 Pro "
            "Controller\" on the Playback and Recording tabs."
        )
    return (
        f"無法停用手把的耳機與麥克風（{error}）。若震動停止，請執行 mmsys.cpl，"
        "在「播放」與「錄製」分頁停用「Switch 2 Pro Controller」。"
    )
