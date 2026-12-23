"""Optional hardware keyboard/mouse output through the ESP32 Bridge.

S2P normally emits mapped keys with ``keybd_event``/``mouse_event``; Windows
marks those events as injected.  When the ESP32 firmware exposes its optional
USB keyboard and mouse (``bridge_hid on``), the same output can instead leave
the ESP32 as real USB HID reports, and Windows generates key repeat itself.

``DesktopOutputManager`` keeps talking to one backend object with the user32
call shape.  ``SwitchableDesktopBackend`` sits in that slot, forwards to the
current target and remembers what is held, so a switch releases every held
key on the old target and presses it again on the new one.
"""

from __future__ import annotations

import threading
import time

from desktop_output import (
    EXTENDED_VK_KEYS,
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    MOUSE_BUTTON_FLAGS,
    MOUSEEVENTF_HWHEEL,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_WHEEL,
)

# Must match bridge_hid_output.h in the firmware.
HID_KEEPALIVE_SECONDS = 0.2
HID_MAX_KEYS = 6
HID_COMMAND_DELTA_LIMIT = 32767
WHEEL_DELTA = 120

MODIFIER_BITS = {
    0x11: 0x01,  # CTRL  -> left control
    0x10: 0x02,  # SHIFT -> left shift
    0x12: 0x04,  # ALT   -> left alt
    0x5B: 0x08,  # WIN   -> left GUI
}

# Windows virtual-key code -> USB HID keyboard usage (page 0x07).
VK_TO_HID = {
    **{0x41 + index: 0x04 + index for index in range(26)},   # A-Z
    **{0x31 + index: 0x1E + index for index in range(9)},    # 1-9
    0x30: 0x27,                                              # 0
    0x0D: 0x28,  # ENTER
    0x1B: 0x29,  # ESC
    0x08: 0x2A,  # BACKSPACE
    0x09: 0x2B,  # TAB
    0x20: 0x2C,  # SPACE
    **{0x70 + index: 0x3A + index for index in range(12)},   # F1-F12
    0x2D: 0x49,  # INSERT
    0x24: 0x4A,  # HOME
    0x21: 0x4B,  # PAGEUP
    0x2E: 0x4C,  # DELETE
    0x23: 0x4D,  # END
    0x22: 0x4E,  # PAGEDOWN
    0x27: 0x4F,  # RIGHT
    0x25: 0x50,  # LEFT
    0x28: 0x51,  # DOWN
    0x26: 0x52,  # UP
}

# MOUSE_BUTTON_FLAGS name -> HID button bit.
MOUSE_BUTTON_BITS = {"LEFT": 0x01, "RIGHT": 0x02, "MIDDLE": 0x04}
_MOUSE_DOWN = {flags[0]: name for name, flags in MOUSE_BUTTON_FLAGS.items()}
_MOUSE_UP = {flags[1]: name for name, flags in MOUSE_BUTTON_FLAGS.items()}


def hardware_supports_vk(vk_code):
    """True when the key leaves the ESP32 instead of being injected."""
    return vk_code in VK_TO_HID or vk_code in MODIFIER_BITS


def _number(value):
    return int(getattr(value, "value", value))


def _extended(vk_code):
    return KEYEVENTF_EXTENDEDKEY if vk_code in EXTENDED_VK_KEYS else 0


class SwitchableDesktopBackend:
    """user32-shaped backend that can move held input between targets."""

    def __init__(self, target):
        self._lock = threading.RLock()
        self._target = target
        self._keys = []          # held virtual keys, press order
        self._buttons = []       # held mouse button names, press order

    @property
    def target(self):
        return self._target

    def keybd_event(self, vk_code, scan, flags, extra):
        with self._lock:
            self._target.keybd_event(vk_code, scan, flags, extra)
            if flags & KEYEVENTF_KEYUP:
                if vk_code in self._keys:
                    self._keys.remove(vk_code)
            elif vk_code not in self._keys:
                self._keys.append(vk_code)

    def mouse_event(self, flags, dx, dy, data, extra):
        with self._lock:
            self._target.mouse_event(flags, dx, dy, data, extra)
            if flags in _MOUSE_DOWN and _MOUSE_DOWN[flags] not in self._buttons:
                self._buttons.append(_MOUSE_DOWN[flags])
            elif flags in _MOUSE_UP and _MOUSE_UP[flags] in self._buttons:
                self._buttons.remove(_MOUSE_UP[flags])

    def switch_to(self, target):
        """Release everything held on the old target, press it on the new."""
        with self._lock:
            old = self._target
            if target is old:
                return
            for vk_code in reversed(self._keys):
                old.keybd_event(vk_code, 0, KEYEVENTF_KEYUP | _extended(vk_code), 0)
            for name in reversed(self._buttons):
                old.mouse_event(MOUSE_BUTTON_FLAGS[name][1], 0, 0, 0, 0)
            self._target = target
            for vk_code in self._keys:
                target.keybd_event(vk_code, 0, _extended(vk_code), 0)
            for name in self._buttons:
                target.mouse_event(MOUSE_BUTTON_FLAGS[name][0], 0, 0, 0, 0)


class Esp32HidKeyboardMouse:
    """user32-shaped target that sends full HID state lines to the ESP32.

    Keys without a USB keyboard usage (media and volume keys) still go to
    ``fallback`` so every existing mapping keeps working.
    """

    def __init__(self, send_line, fallback, clock=time.monotonic):
        self._send_line = send_line
        self._fallback = fallback
        self._clock = clock
        self._lock = threading.Lock()
        self._modifiers = 0
        # Every held usage in press order. A USB report carries the first
        # HID_MAX_KEYS; later ones move up when an earlier key is released.
        self._keys = []
        self._buttons = 0
        self._wheel_residual = [0, 0]
        self._last_sent = 0.0
        self.send_failures = 0
        self.dropped_keys = 0

    # -- user32 call shape ---------------------------------------------------

    def keybd_event(self, vk_code, scan, flags, extra):
        if not hardware_supports_vk(vk_code):
            self._fallback.keybd_event(vk_code, scan, flags, extra)
            return
        released = bool(flags & KEYEVENTF_KEYUP)
        with self._lock:
            modifiers, keys = self._modifiers, list(self._keys)
            bit = MODIFIER_BITS.get(vk_code)
            if bit is not None:
                modifiers = modifiers & ~bit if released else modifiers | bit
            else:
                usage = VK_TO_HID[vk_code]
                if released:
                    if usage in keys:
                        keys.remove(usage)
                elif usage not in keys:
                    keys.append(usage)
                    if len(keys) > HID_MAX_KEYS:
                        self.dropped_keys += 1
            changed = (modifiers, keys[:HID_MAX_KEYS]) != (
                self._modifiers, self._keys[:HID_MAX_KEYS]
            )
            self._modifiers, self._keys = modifiers, keys
            if changed:
                self._send_keyboard_locked()

    def mouse_event(self, flags, dx, dy, data, extra):
        del extra
        with self._lock:
            buttons = self._buttons
            if flags in _MOUSE_DOWN:
                buttons |= MOUSE_BUTTON_BITS[_MOUSE_DOWN[flags]]
            elif flags in _MOUSE_UP:
                buttons &= ~MOUSE_BUTTON_BITS[_MOUSE_UP[flags]]
            move_x = move_y = wheel = pan = 0
            if flags & MOUSEEVENTF_MOVE:
                move_x, move_y = _number(dx), _number(dy)
            if flags & (MOUSEEVENTF_WHEEL | MOUSEEVENTF_HWHEEL):
                index = 1 if flags & MOUSEEVENTF_HWHEEL else 0
                self._wheel_residual[index] += _number(data)
                detents = int(self._wheel_residual[index] / WHEEL_DELTA)
                self._wheel_residual[index] -= detents * WHEEL_DELTA
                if index:
                    pan = detents
                else:
                    wheel = detents
            if buttons == self._buttons and not (move_x or move_y or wheel or pan):
                return
            self._buttons = buttons
            self._send_mouse_locked(move_x, move_y, wheel, pan)

    # -- lifecycle -----------------------------------------------------------

    @property
    def holding(self):
        return bool(self._modifiers or self._keys or self._buttons)

    def keepalive(self):
        """Resend held state so the firmware's 0.5 s hold timeout never fires."""
        with self._lock:
            if not self.holding:
                return
            if self._clock() - self._last_sent < HID_KEEPALIVE_SECONDS:
                return
            self._send_keyboard_locked()
            self._send_mouse_locked(0, 0, 0, 0)

    def release_all(self):
        with self._lock:
            self._modifiers = 0
            self._keys = []
            self._buttons = 0
            self._wheel_residual = [0, 0]
            self._send_locked("hid release")

    # -- encoding ------------------------------------------------------------

    def _send_locked(self, line):
        if self._send_line(line):
            self._last_sent = self._clock()
            return True
        self.send_failures += 1
        return False

    def _send_keyboard_locked(self):
        keys = (self._keys + [0] * HID_MAX_KEYS)[:HID_MAX_KEYS]
        self._send_locked("hid kb " + "".join(f"{value:02x}" for value in [self._modifiers, *keys]))

    def _send_mouse_locked(self, move_x, move_y, wheel, pan):
        while True:
            step_x = max(-HID_COMMAND_DELTA_LIMIT, min(HID_COMMAND_DELTA_LIMIT, move_x))
            step_y = max(-HID_COMMAND_DELTA_LIMIT, min(HID_COMMAND_DELTA_LIMIT, move_y))
            step_wheel = max(-127, min(127, wheel))
            step_pan = max(-127, min(127, pan))
            self._send_locked(
                f"hid ms {self._buttons:x} {step_x} {step_y} {step_wheel} {step_pan}"
            )
            move_x -= step_x
            move_y -= step_y
            wheel -= step_wheel
            pan -= step_pan
            if not (move_x or move_y or wheel or pan):
                return


class HardwareOutputError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class HardwareOutputController:
    """Owns the switch between injected and ESP32 hardware output.

    ``transport`` is the ESP32 bridge (``send_hid_line`` and
    ``bridge_hid_command``) or ``None`` for USB-wired/BLE connections, where
    no ESP32 is in use and hardware output is unavailable.
    """

    def __init__(self, backend, transport=None, *, keepalive_interval=0.1,
                 clock=time.monotonic, start_threads=True, log=None):
        self._backend = backend
        # log(active, reason): called after every switch, for the console.
        self._log = log or (lambda active, reason: None)
        self._software = backend.target
        self._transport = transport
        self._clock = clock
        self._interval = keepalive_interval
        self._start_threads = start_threads
        self._lock = threading.Lock()
        self._hardware = None
        self._owner = None
        self._reason = "" if transport is not None else "no_esp32"
        self._stop = threading.Event()
        self._thread = None

    # -- firmware ------------------------------------------------------------

    def _firmware(self, argument="status"):
        transport = self._transport
        if transport is None:
            return None
        try:
            return transport.bridge_hid_command(argument)
        except (OSError, ValueError, AttributeError):
            return None

    def status(self, owner=None, firmware=None):
        if firmware is None:
            firmware = self._firmware()
        with self._lock:
            active = self._hardware is not None
            reason = self._reason
            current_owner = self._owner
        supported = bool(firmware and firmware.get("ok"))
        if self._transport is None:
            reason = "no_esp32"
        elif not supported and not active:
            reason = reason or "firmware_unsupported"
        return {
            "available": supported and bool(firmware.get("bridge_hid_active")),
            "firmware_supported": supported,
            "firmware_enabled": bool(supported and firmware.get("bridge_hid_enabled")),
            "firmware_active": bool(supported and firmware.get("bridge_hid_active")),
            "restart_required": bool(supported and firmware.get("restart_required")),
            "active": active,
            "owned": active and owner is not None and current_owner == owner,
            "reason": reason,
            # Diagnostics: keys the ESP32 released because S2P went silent.
            "timeout_releases": int(firmware.get("timeout_releases", 0)) if supported else 0,
            "invalid_commands": int(firmware.get("invalid_commands", 0)) if supported else 0,
        }

    def set_firmware(self, enabled, owner=None):
        if self._transport is None:
            raise HardwareOutputError("no_esp32")
        response = self._firmware("on" if enabled else "off")
        if not response:
            raise HardwareOutputError("firmware_unsupported")
        if not response.get("ok"):
            raise HardwareOutputError("firmware_write_failed")
        return self.status(owner, firmware=response)

    # -- switching -----------------------------------------------------------

    def enable(self, owner):
        firmware = self._firmware()
        if self._transport is None:
            raise HardwareOutputError("no_esp32")
        if not firmware or not firmware.get("ok"):
            raise HardwareOutputError("firmware_unsupported")
        if not firmware.get("bridge_hid_active"):
            raise HardwareOutputError(
                "restart_required" if firmware.get("bridge_hid_enabled") else "firmware_disabled"
            )
        with self._lock:
            if self._hardware is not None:
                if self._owner != owner:
                    raise HardwareOutputError("in_use")
                return self._status_after(owner, firmware)
            hardware = Esp32HidKeyboardMouse(
                self._transport.send_hid_line, self._software, clock=self._clock
            )
            self._hardware = hardware
            self._owner = owner
            self._reason = ""
            # A fresh stop event per switch: a keepalive thread of an earlier
            # switch can never keep running for (or act on) this one.
            self._stop = threading.Event()
            self._backend.switch_to(hardware)
            if self._start_threads:
                self._thread = threading.Thread(
                    target=self._keepalive_loop, args=(hardware, self._stop),
                    daemon=True, name="HardwareOutputKeepalive",
                )
                self._thread.start()
        self._log(True, "")
        return self.status(owner, firmware)

    def _status_after(self, owner, firmware):
        """Status for an already-active owner, built while holding the lock."""
        return {
            "available": True, "firmware_supported": True,
            "firmware_enabled": bool(firmware.get("bridge_hid_enabled")),
            "firmware_active": True,
            "restart_required": bool(firmware.get("restart_required")),
            "active": True, "owned": self._owner == owner, "reason": "",
            "timeout_releases": int(firmware.get("timeout_releases", 0)),
            "invalid_commands": int(firmware.get("invalid_commands", 0)),
        }

    def disable(self, owner=None, reason="", expected=None):
        """Return to injected output. ``owner=None`` forces it.

        ``expected`` limits it to that hardware target, so a check made on an
        older target cannot turn off a newer one.
        """
        with self._lock:
            hardware = self._hardware
            if hardware is None or (owner is not None and self._owner != owner):
                return False
            if expected is not None and hardware is not expected:
                return False
            self._hardware = None
            self._owner = None
            self._reason = reason
            self._stop.set()
            thread, self._thread = self._thread, None
            # Held keys move back to injected output, then the ESP32 is told
            # to release everything in case a line was lost.
            self._backend.switch_to(self._software)
            hardware.release_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._log(False, reason or "disabled")
        return True

    def keepalive_once(self, hardware=None):
        with self._lock:
            current = self._hardware
        hardware = hardware or current
        if hardware is None or hardware is not current:
            return  # an older target: it has nothing left to keep alive
        hardware.keepalive()
        if hardware.send_failures:
            self.disable(None, reason="transport_failed", expected=hardware)

    def _keepalive_loop(self, hardware, stop):
        while not stop.wait(self._interval):
            try:
                self.keepalive_once(hardware)
            except Exception:  # never let a surprise end the keepalive
                self.disable(None, reason="keepalive_failed", expected=hardware)
                return
            with self._lock:
                if self._hardware is not hardware:
                    return

    def transport_lost(self):
        self.disable(None, reason="transport_lost")

    def close(self):
        self.disable(None, reason="closed")
