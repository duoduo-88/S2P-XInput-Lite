"""Describe where a wired controller sits in the Windows USB device tree.

Used only for support logs: the chain from the HID interface up to the USB
host controller (and any external hub on the way), plus the filter drivers on
those devices and on the HID/USB device classes. A filter driver or an unusual
host controller can stall HID output reports, so these lines let a support log
answer "what is different on this PC" without asking the user to dig through
Device Manager.

Every function is best effort and never raises.
"""

import os
import re

# Device setup classes whose class-wide filters sit on every HID / USB device.
HID_CLASS_GUID = "{745a17a0-74d3-11d0-b6fe-00a0c90f57da}"
USB_CLASS_GUID = "{36fc9e60-c465-11cf-8056-444553540000}"

CM_DRP_DEVICEDESC = 0x01
CM_DRP_SERVICE = 0x05
CM_DRP_FRIENDLYNAME = 0x0D
CM_DRP_UPPERFILTERS = 0x12
CM_DRP_LOWERFILTERS = 0x13
CR_SUCCESS = 0
REG_MULTI_SZ = 7
MAX_CHAIN = 8


def instance_id_from_path(path):
    """Turn a HID interface path into its device instance ID."""
    text = path.decode("utf-8", "ignore") if isinstance(path, bytes) else str(path)
    # Drop the "\\?\" (or "\\.\") device-namespace prefix.
    text = re.sub(r"^[\\?.]+", "", text)
    text = re.sub(r"#\{[0-9A-Fa-f-]+\}$", "", text)
    parts = text.split("#")
    if len(parts) < 3:
        return None
    return "\\".join(parts).upper()


def release_label(release_number):
    """Format a HID release number (bcdDevice) like Windows' REV_xxxx."""
    try:
        return f"REV_{int(release_number):04X}"
    except (TypeError, ValueError):
        return "REV_unknown"


def _multi_sz(raw):
    return [item for item in raw.split("\x00") if item]


def _cfgmgr():
    import ctypes
    from ctypes import wintypes

    cfg = ctypes.WinDLL("cfgmgr32")
    cfg.CM_Locate_DevNodeW.argtypes = [
        ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG
    ]
    cfg.CM_Locate_DevNodeW.restype = wintypes.DWORD
    cfg.CM_Get_Parent.argtypes = [
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.ULONG
    ]
    cfg.CM_Get_Parent.restype = wintypes.DWORD
    cfg.CM_Get_Device_IDW.argtypes = [
        wintypes.DWORD, wintypes.LPWSTR, wintypes.ULONG, wintypes.ULONG
    ]
    cfg.CM_Get_Device_IDW.restype = wintypes.DWORD
    cfg.CM_Get_DevNode_Registry_PropertyW.argtypes = [
        wintypes.DWORD,
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.ULONG),
        wintypes.ULONG,
    ]
    cfg.CM_Get_DevNode_Registry_PropertyW.restype = wintypes.DWORD
    return ctypes, wintypes, cfg


def _property(ctypes, wintypes, cfg, devinst, prop):
    reg_type = wintypes.ULONG(0)
    size = wintypes.ULONG(0)
    cfg.CM_Get_DevNode_Registry_PropertyW(
        devinst, prop, ctypes.byref(reg_type), None, ctypes.byref(size), 0
    )
    if size.value == 0:
        return None
    buffer = ctypes.create_unicode_buffer(size.value // 2 + 1)
    result = cfg.CM_Get_DevNode_Registry_PropertyW(
        devinst, prop, ctypes.byref(reg_type), buffer, ctypes.byref(size), 0
    )
    if result != CR_SUCCESS:
        return None
    if reg_type.value == REG_MULTI_SZ:
        raw = ctypes.wstring_at(ctypes.addressof(buffer), size.value // 2)
        return _multi_sz(raw)
    return buffer.value


def device_chain(instance_id):
    """Return [{id, name, service, upper, lower}] from the device to the host."""
    if os.name != "nt" or not instance_id:
        return []
    ctypes, wintypes, cfg = _cfgmgr()
    devinst = wintypes.DWORD(0)
    if cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), instance_id, 0) != CR_SUCCESS:
        return []
    chain = []
    for _ in range(MAX_CHAIN):
        id_buffer = ctypes.create_unicode_buffer(512)
        if cfg.CM_Get_Device_IDW(devinst.value, id_buffer, 512, 0) != CR_SUCCESS:
            break
        device_id = id_buffer.value
        name = (
            _property(ctypes, wintypes, cfg, devinst.value, CM_DRP_FRIENDLYNAME)
            or _property(ctypes, wintypes, cfg, devinst.value, CM_DRP_DEVICEDESC)
            or ""
        )
        chain.append({
            "id": device_id,
            "name": name,
            "service": _property(
                ctypes, wintypes, cfg, devinst.value, CM_DRP_SERVICE
            ) or "",
            "upper": _property(
                ctypes, wintypes, cfg, devinst.value, CM_DRP_UPPERFILTERS
            ) or [],
            "lower": _property(
                ctypes, wintypes, cfg, devinst.value, CM_DRP_LOWERFILTERS
            ) or [],
        })
        upper_id = device_id.upper()
        # The host controller sits on PCI (or ACPI); nothing above it helps.
        if upper_id.startswith(("PCI\\", "ACPI\\")):
            break
        parent = wintypes.DWORD(0)
        if cfg.CM_Get_Parent(ctypes.byref(parent), devinst.value, 0) != CR_SUCCESS:
            break
        devinst = parent
    return chain


def class_filters(class_guid):
    """Return (upper, lower) filter drivers installed for a device class."""
    if os.name != "nt":
        return [], []
    import winreg

    result = []
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            rf"SYSTEM\CurrentControlSet\Control\Class\{class_guid}",
        )
    except OSError:
        return [], []
    with key:
        for name in ("UpperFilters", "LowerFilters"):
            try:
                value, _ = winreg.QueryValueEx(key, name)
            except OSError:
                value = []
            if isinstance(value, str):
                value = [value] if value else []
            result.append([str(item) for item in value if item])
    return result[0], result[1]


def describe_usb_environment(path):
    """Collect the device chain and class filters for one HID path."""
    try:
        chain = device_chain(instance_id_from_path(path))
    except Exception:
        chain = []
    try:
        hid_upper, hid_lower = class_filters(HID_CLASS_GUID)
        usb_upper, usb_lower = class_filters(USB_CLASS_GUID)
    except Exception:
        hid_upper = hid_lower = usb_upper = usb_lower = []
    return {
        "chain": chain,
        "hid_class_upper": hid_upper,
        "hid_class_lower": hid_lower,
        "usb_class_upper": usb_upper,
        "usb_class_lower": usb_lower,
    }


def _short_id(device_id):
    """Keep the hardware part of an instance ID (drop the instance suffix)."""
    parts = device_id.split("\\")
    if parts and parts[0].upper() == "PCI":
        match = re.match(r"(VEN_[0-9A-F]{4}&DEV_[0-9A-F]{4})", parts[1].upper()) if len(parts) > 1 else None
        return "PCI\\" + (match.group(1) if match else parts[1] if len(parts) > 1 else "")
    return "\\".join(parts[:2])


def format_usb_environment(info, language="zh"):
    """Return console lines: connection path and filter drivers."""
    chain = info.get("chain") or []
    lines = []
    # Skip the controller's own HID and USB interface nodes in the path.
    hops = [
        node for node in chain
        if not node["id"].upper().startswith(("HID\\", "USB\\VID_057E&PID_2069"))
    ]
    if hops:
        path_text = " → ".join(
            f"{node['name'] or '?'} [{_short_id(node['id'])}]" for node in hops
        )
    else:
        path_text = "unknown" if language == "en" else "無法讀取"
    hubs = [
        node for node in hops
        if node["id"].upper().startswith("USB\\VID_")
    ]
    if language == "en":
        lines.append(f"USB path: controller → {path_text}")
        if hubs:
            lines.append(
                f"USB path: the controller goes through {len(hubs)} external "
                "hub(s); if rumble stalls, try a port directly on the PC."
            )
    else:
        lines.append(f"USB 連接路徑：手把 → {path_text}")
        if hubs:
            lines.append(
                f"USB 連接路徑：手把經過 {len(hubs)} 個外接集線器；"
                "若震動異常，請改接電腦本體的 USB 插槽。"
            )

    device_filters = []
    for node in chain:
        for kind, names in (("upper", node["upper"]), ("lower", node["lower"])):
            for name in names:
                device_filters.append(f"{name}({kind}@{_short_id(node['id'])})")
    none = "none" if language == "en" else "無"

    def joined(names):
        return ", ".join(names) if names else none

    if language == "en":
        lines.append(
            "Filter drivers: HID class upper "
            f"{joined(info.get('hid_class_upper'))} / lower "
            f"{joined(info.get('hid_class_lower'))}; USB class upper "
            f"{joined(info.get('usb_class_upper'))} / lower "
            f"{joined(info.get('usb_class_lower'))}; devices "
            f"{joined(device_filters)}"
        )
    else:
        lines.append(
            "過濾驅動：HID 類別 上層 "
            f"{joined(info.get('hid_class_upper'))}／下層 "
            f"{joined(info.get('hid_class_lower'))}；USB 類別 上層 "
            f"{joined(info.get('usb_class_upper'))}／下層 "
            f"{joined(info.get('usb_class_lower'))}；裝置 "
            f"{joined(device_filters)}"
        )
    return lines
