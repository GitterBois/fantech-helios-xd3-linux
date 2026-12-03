#!/usr/bin/env python3
"""
Fantech Helios XD3 (VID 0x25A7, PID 0xFA55 / 0xFA56) Linux configuration tool.

Protocol reverse-engineered from Helios_XD3_Software_V1.0_23110600.exe
(OemDrv.exe / Lowerdev.dll / Cfg.ini).

Uses Linux hidraw ioctls directly with only Python standard library modules.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import glob
import os
import random
import re
import select
import sys
import time
from typing import Iterable, Optional, Tuple

VENDOR_ID = 0x25A7
PRODUCT_IDS = (0xFA55, 0xFA56)  # 0xFA55 = wireless/secondary, 0xFA56 = wired/primary

REPORT_ID_CMD = 0x08
REPORT_ID_NOTIFY = 0x09
REPORT_LEN = 17  # 1-byte Report ID + 16-byte payload

CMD_AUTH = 0x01
CMD_DRV_STATUS = 0x02
CMD_ONLINE_STATUS = 0x03
CMD_BATTERY_STATUS = 0x04
CMD_WRITE_EEPROM = 0x07
CMD_READ_EEPROM = 0x08
CMD_HW_EVENT = 0x0A

PSD_KEY = (0x09, 0x00, 0x00, 0x00)  # PSD=0x09,0,0,0 from Cfg.ini

ADDR_POLLING_RATE = 0x0000
ADDR_DPI_COUNT = 0x0002
ADDR_DPI_ACTIVE = 0x0004
ADDR_DPI_STAGES = 0x000C
ADDR_DPI_COLORS = 0x002C
ADDR_DPI_LED = 0x004C
ADDR_BUTTONS = 0x0060
ADDR_MAIN_LED = 0x00A0
ADDR_KEY_SEQ_BASE = 0x0100

# Physical button -> 0-based matrix slot in EEPROM 0x0060 (from Cfg.ini K1_1..K6_1)
BUTTON_SLOTS = {
    "left": 0,      # K1_1 (MatrixInx 1)
    "right": 1,     # K2_1 (MatrixInx 2)
    "middle": 2,    # K3_1 (MatrixInx 3)
    "back": 3,      # K5_1 (MatrixInx 4, Side Rear)
    "forward": 4,   # K4_1 (MatrixInx 5, Side Front)
    "dpi": 7,       # K6_1 (MatrixInx 8, Top DPI)
}

# Built-in 3-byte button actions (b0, b1, b2) from OemDrv.exe 0x40b140 / 0x40a8e0
BUTTON_ACTIONS: dict[str, Tuple[int, int, int]] = {
    "left": (0x01, 0x01, 0x00),
    "right": (0x01, 0x02, 0x00),
    "middle": (0x01, 0x04, 0x00),
    "back": (0x01, 0x08, 0x00),
    "forward": (0x01, 0x10, 0x00),
    "double_click": (0x04, 0x32, 0x02),
    "triple_click": (0x04, 0x32, 0x03),
    "fire": (0x04, 0x32, 0x03),
    "dpi_cycle": (0x02, 0x01, 0x00),
    "dpi_plus": (0x02, 0x02, 0x00),
    "dpi_minus": (0x02, 0x03, 0x00),
    "polling_switch": (0x07, 0x00, 0x00),
    "rgb_toggle": (0x08, 0x00, 0x00),
    "rgb_mode": (0x09, 0x00, 0x00),
    "disabled": (0x00, 0x00, 0x00),
}
BUTTON_ACTIONS_INV: dict[Tuple[int, int, int], str] = {
    v: k for k, v in BUTTON_ACTIONS.items() if k != "fire"
}

# USB Consumer Page media usages from OemDrv.exe 0x40b2e0
MEDIA_KEYS: dict[str, int] = {
    "play_pause": 0x00CD,
    "stop": 0x00B7,
    "prev_track": 0x00B6,
    "next_track": 0x00B5,
    "vol_up": 0x00E9,
    "vol_down": 0x00EA,
    "mute": 0x00E2,
    "media_player": 0x0183,
    "mail": 0x018A,
    "calculator": 0x0192,
    "explorer": 0x0194,
    "browser_search": 0x0221,
    "browser_home": 0x0223,
}
MEDIA_KEYS_INV: dict[int, str] = {v: k for k, v in MEDIA_KEYS.items()}

# Modifier bitmasks used in 0x05 keyboard sequence packets (0x40b3e4)
MODIFIER_MASKS: dict[str, int] = {
    "ctrl": 0x01,
    "shift": 0x02,
    "alt": 0x04,
    "win": 0x08,
    "super": 0x08,
}

# USB HID Keyboard Usage Page 0x07 key names (matching OemDrv.exe 0x59f558)
HID_KEY_USAGES: dict[str, int] = {
    **{chr(ord("a") + i): 0x04 + i for i in range(26)},
    **{str(i): 0x1D + i for i in range(1, 10)},
    "0": 0x27,
    "enter": 0x28,
    "esc": 0x29,
    "backspace": 0x2A,
    "tab": 0x2B,
    "space": 0x2C,
    "minus": 0x2D,
    "equal": 0x2E,
    "lbracket": 0x2F,
    "rbracket": 0x30,
    "backslash": 0x31,
    "semicolon": 0x33,
    "quote": 0x34,
    "grave": 0x35,
    "comma": 0x36,
    "period": 0x37,
    "slash": 0x38,
    "capslock": 0x39,
    **{f"f{i}": 0x39 + i for i in range(1, 13)},
    "printscreen": 0x46,
    "scrolllock": 0x47,
    "pause": 0x48,
    "insert": 0x49,
    "home": 0x4A,
    "pageup": 0x4B,
    "delete": 0x4C,
    "end": 0x4D,
    "pagedown": 0x4E,
    "right": 0x4F,
    "left": 0x50,
    "down": 0x51,
    "up": 0x52,
}
HID_KEY_USAGES_INV: dict[int, str] = {v: k for k, v in HID_KEY_USAGES.items()}

# PAW3335 sensor (0x3335): DPI values 100..16000 (step 100) -> raw EEPROM register byte
PAW3335_CODES = (
    0, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 22, 23,
    24, 25, 26, 27, 29, 30, 31, 32, 33, 35, 37, 38, 39, 40, 41, 42, 44, 45, 46, 47,
    48, 50, 51, 52, 53, 54, 56, 57, 58, 59, 60, 62, 63, 64, 65, 66, 68, 69, 70, 71,
    72, 74, 75, 76, 77, 78, 80, 81, 82, 83, 84, 86, 87, 88, 89, 90, 92, 93, 94, 95,
    96, 98, 99, 100, 101, 102, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114, 116, 117, 118, 119,
    120, 122, 123, 124, 125, 126, 128, 129, 130, 131, 132, 134, 135, 136, 137, 138, 140, 141, 142, 143,
    144, 146, 147, 148, 149, 150, 152, 153, 154, 155, 156, 158, 159, 160, 161, 162, 164, 165, 166, 167,
    168, 170, 171, 172, 173, 174, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189,
)
PAW3335_CODE_TO_DPI = {code: (idx + 1) * 100 for idx, code in enumerate(PAW3335_CODES)}

# Polling rate (Hz) -> EEPROM byte at 0x0000
POLLING_RATES = {
    1000: 0x01,
    500: 0x02,
    250: 0x04,
    125: 0x08,
}
POLLING_RATES_INV = {v: k for k, v in POLLING_RATES.items()}

# Main LED mode name -> (ui_id, eeprom_mode_byte)
MAIN_LED_MODES = {
    "off": 0x04,
    "steady": 0x02,
    "breathing": 0x01,
    "streaming": 0x00,
}
MAIN_LED_MODES_INV = {v: k for k, v in MAIN_LED_MODES.items()}

# DPI LED mode name -> eeprom_mode_byte
DPI_LED_MODES = {
    "off": 0x00,
    "steady": 0x01,
    "breathing": 0x02,
}
DPI_LED_MODES_INV = {v: k for k, v in DPI_LED_MODES.items()}

# Lookup tables (1-indexed levels 1..10, index 0 is 0) from OemDrv.exe .data
MAIN_BRIGHTNESS_TABLE = [0, 25, 50, 75, 100, 125, 150, 175, 200, 225, 255]
BREATHING_SPEED_TABLE = [0, 255, 230, 210, 190, 170, 150, 130, 110, 70, 40]
STREAMING_SPEED_TABLE = [0, 45, 40, 35, 30, 25, 19, 15, 10, 5, 3]
DPI_BRIGHTNESS_TABLE = [0, 1, 30, 60, 90, 128, 150, 180, 210, 230, 255]

NAMED_COLORS = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "yellow": (255, 255, 0),
    "white": (255, 255, 255),
    "orange": (255, 128, 0),
    "purple": (128, 0, 255),
    "pink": (255, 64, 160),
    "off": (0, 0, 0),
}

# Linux <linux/hidraw.h> ioctls: _IOC(_IOC_READ|_IOC_WRITE, 'H', nr, size)
_IOC_WRITE = 1
_IOC_READ = 2


def _ioc(direction: int, ioc_type: str, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord(ioc_type) << 8) | nr


def HIDIOCSFEATURE(length: int) -> int:
    return _ioc(_IOC_READ | _IOC_WRITE, "H", 0x06, length)


def HIDIOCGFEATURE(length: int) -> int:
    return _ioc(_IOC_READ | _IOC_WRITE, "H", 0x07, length)


def checksum_byte(data: Iterable[int]) -> int:
    """Compute the Compx/Sinowealth 0x55-complement checksum byte."""
    return (0x55 - sum(data)) & 0xFF


def parse_hardware_event(data: bytes) -> Optional[dict]:
    """
    Parse an unsolicited HID Input Report 0x09 / cmd 0x0A pushed by the mouse
    when hardware buttons (DPI cycle, profile switch, RGB toggle) are pressed.
    """
    if len(data) < 9 or data[0] != REPORT_ID_NOTIFY or data[1] != CMD_HW_EVENT:
        return None
    flags = data[6]
    event: dict = {"flags": flags}
    if flags & 0x01:
        # Firmware sends 0-based stage index in data[7]
        event["dpi_stage"] = max(1, min(6, (data[7] & 0x0F) + 1))
    if flags & 0x02:
        event["profile"] = data[8] & 0x0F
    if flags & 0x04:
        event["rgb_toggled"] = True
    return event


def encode_key_sequence(spec: str) -> bytes:
    """
    Encode a media key ('media:vol_up' / 'vol_up') or keyboard shortcut ('ctrl+c', 'f5', 'space')
    into an EEPROM 0x0100+slot*0x20 sequence payload (with trailing checksum).
    """
    s = spec.strip().lower()
    if s.startswith("media:"):
        s = s[6:].strip()
    if s in MEDIA_KEYS:
        usage = MEDIA_KEYS[s]
        lo, hi = usage & 0xFF, (usage >> 8) & 0xFF
        body = [0x02, 0x82, lo, hi, 0x42, lo, hi]
        return bytes(body + [checksum_byte(body)])

    if s.startswith("key:"):
        s = s[4:].strip()

    tokens = [t.strip() for t in s.split("+") if t.strip()]
    if not tokens:
        raise ValueError(f"Empty key specification {spec!r}")

    mods = 0
    keys: list[int] = []
    for tok in tokens:
        if tok in MODIFIER_MASKS:
            mods |= MODIFIER_MASKS[tok]
        elif tok in HID_KEY_USAGES:
            keys.append(HID_KEY_USAGES[tok])
        else:
            raise ValueError(
                f"Unknown key/action {spec!r}. Use a mouse action ({', '.join(BUTTON_ACTIONS)}), "
                f"media key ({', '.join(MEDIA_KEYS)}), or keyboard combo like 'ctrl+c' / 'f5'."
            )
    if len(keys) > 3 or (mods == 0 and not keys):
        raise ValueError("Keyboard shortcut supports modifiers (ctrl/shift/alt/win) + up to 3 keys.")

    seq: list[int] = []
    ev_count = 0
    for bit in (0x01, 0x02, 0x04, 0x08):
        if mods & bit:
            seq.extend([0x80, bit, 0x00])
            ev_count += 1
    for k in keys:
        seq.extend([0x81, k, 0x00])
        ev_count += 1
    for bit in (0x01, 0x02, 0x04, 0x08):
        if mods & bit:
            seq.extend([0x40, bit, 0x00])
            ev_count += 1
    for k in keys:
        seq.extend([0x41, k, 0x00])
        ev_count += 1

    body = [ev_count] + seq
    return bytes(body + [checksum_byte(body)])


def decode_key_sequence(raw: bytes) -> str:
    """Decode an EEPROM 0x0100+slot*0x20 sequence back into a human-readable string."""
    if not raw or raw[0] == 0:
        return "key:unknown"
    ev_count = raw[0]
    if ev_count == 2 and len(raw) >= 7 and raw[1] == 0x82:
        usage = raw[2] | (raw[3] << 8)
        name = MEDIA_KEYS_INV.get(usage)
        return f"media:{name}" if name else f"media:0x{usage:04X}"

    mods: list[str] = []
    keys: list[str] = []
    pos = 1
    for _ in range(ev_count):
        if pos + 3 > len(raw):
            break
        op, code = raw[pos], raw[pos + 1]
        pos += 3
        if op == 0x80:
            for mname, mask in (("ctrl", 1), ("shift", 2), ("alt", 4), ("win", 8)):
                if code & mask:
                    mods.append(mname)
        elif op == 0x81:
            keys.append(HID_KEY_USAGES_INV.get(code, f"0x{code:02X}"))
    if mods or keys:
        return "key:" + "+".join(mods + keys)
    return "key:unknown"


def parse_color(value: str) -> Tuple[int, int, int]:
    """Parse color from name ('red'), hex ('#ff00aa' / 'ff00aa'), or 'R,G,B'."""
    s = value.strip().lower()
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    if s.startswith("#"):
        s = s[1:]
    if re.fullmatch(r"[0-9a-f]{6}", s):
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    parts = [p.strip() for p in s.split(",")]
    if len(parts) == 3:
        rgb = tuple(int(p, 0) for p in parts)
        if all(0 <= c <= 255 for c in rgb):
            return rgb  # type: ignore[return-value]
    raise ValueError(
        f"Invalid color {value!r}. Use #RRGGBB, R,G,B (0-255), or a name "
        f"({', '.join(NAMED_COLORS)})."
    )


def _lookup_level(table: list[int], raw_val: int) -> Optional[int]:
    for idx in range(1, len(table)):
        if table[idx] == raw_val:
            return idx
    return None


def _has_config_descriptor(desc: bytes) -> bool:
    """
    Match the vendor configuration interface descriptor:
    Usage Page 0xFF02 (06 02 ff), Report ID 0x08 (85 08), Feature (b1 02).
    """
    return (
        b"\x06\x02\xff\x09\x02" in desc
        and b"\x85\x08" in desc
        and b"\x85\x09" in desc
    )


def find_hidraw_device() -> str:
    """Locate the /dev/hidraw* node for the Fantech Helios XD3 vendor interface."""
    candidates: list[str] = []
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(sys_path, "device", "uevent")
        desc_path = os.path.join(sys_path, "device", "report_descriptor")
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="ignore") as f:
                uevent = f.read()
        except OSError:
            continue

        m = re.search(r"HID_ID=([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+)", uevent)
        if not m:
            continue
        vid = int(m.group(2), 16)
        pid = int(m.group(3), 16)
        if vid != VENDOR_ID or pid not in PRODUCT_IDS:
            continue

        dev_node = "/dev/" + os.path.basename(sys_path)
        try:
            with open(desc_path, "rb") as f:
                desc = f.read()
            if _has_config_descriptor(desc):
                return dev_node
        except OSError:
            pass
        candidates.append(dev_node)

    if candidates:
        return candidates[-1]
    raise FileNotFoundError(
        "Fantech Helios XD3 (VID 0x25A7, PID 0xFA55/0xFA56) not found in /sys/class/hidraw."
    )


class HeliosXD3:
    """Low-level HID interface to the Fantech Helios XD3 mouse."""

    def __init__(
        self,
        device_path: Optional[str] = None,
        timeout: float = 1.5,
        wait_wake: float = 0.0,
    ) -> None:
        self.device_path = device_path or find_hidraw_device()
        self.timeout = timeout
        self.wait_wake = wait_wake
        self.fd: Optional[int] = None
        self._ready = False

    def __enter__(self) -> "HeliosXD3":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def open(self) -> None:
        if self.fd is not None:
            return
        try:
            self.fd = os.open(self.device_path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as exc:
            raise PermissionError(
                f"Permission denied opening {self.device_path}.\n"
                f"Run with sudo, or install a udev rule, e.g.:\n"
                f'  echo \'SUBSYSTEM=="hidraw", ATTRS{{idVendor}}=="25a7", '
                f'ATTRS{{idProduct}}=="fa55", MODE="0666"\' | '
                f"sudo tee /etc/udev/rules.d/99-fantech-helios-xd3.rules\n"
                f'  echo \'SUBSYSTEM=="hidraw", ATTRS{{idVendor}}=="25a7", '
                f'ATTRS{{idProduct}}=="fa56", MODE="0666"\' | '
                f"sudo tee -a /etc/udev/rules.d/99-fantech-helios-xd3.rules\n"
                f"  sudo udevadm control --reload-rules && sudo udevadm trigger"
            ) from exc

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
            self._ready = False

    def _drain_input(self) -> None:
        assert self.fd is not None
        while True:
            r, _, _ = select.select([self.fd], [], [], 0.0)
            if not r:
                break
            try:
                os.read(self.fd, 64)
            except BlockingIOError:
                break

    def _send_feature(self, payload15: bytes) -> None:
        assert self.fd is not None
        if len(payload15) > 15:
            raise ValueError("Command payload must be <= 15 bytes")
        pkt = bytearray(REPORT_LEN)
        pkt[0] = REPORT_ID_CMD
        pkt[1 : 1 + len(payload15)] = payload15
        pkt[16] = checksum_byte(pkt[:16])

        buf = (ctypes.c_ubyte * REPORT_LEN).from_buffer(pkt)
        last_err: Optional[OSError] = None
        for _ in range(3):
            try:
                fcntl.ioctl(self.fd, HIDIOCSFEATURE(REPORT_LEN), buf, True)
                return
            except OSError as exc:
                last_err = exc
                time.sleep(0.1)
        assert last_err is not None
        raise last_err

    def _wait_notify(self, expected_cmd: int) -> Optional[bytes]:
        assert self.fd is not None
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            remaining = max(0.01, deadline - time.monotonic())
            r, _, _ = select.select([self.fd], [], [], min(0.05, remaining))
            if not r:
                continue
            try:
                data = os.read(self.fd, 64)
            except BlockingIOError:
                continue
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EINTR):
                    continue
                raise
            # Report ID 0x09 + 16-byte payload: resp[1] == cmd_id, resp[2] == status (0 = OK)
            if len(data) >= 3 and data[0] == REPORT_ID_NOTIFY and data[1] == expected_cmd:
                return data[1:]
        return None

    def _command(self, payload15: bytes, expected_cmd: int) -> Optional[bytes]:
        self._drain_input()
        self._send_feature(payload15)
        return self._wait_notify(expected_cmd)

    def tell_driver_status(self, active: bool) -> bool:
        """Notify mouse/dongle that host configuration driver is active (cmd 0x02)."""
        resp = self._command(bytes([CMD_DRV_STATUS, 0, 0, 0, 0x01, 0x01 if active else 0x00]), CMD_DRV_STATUS)
        return resp is not None and resp[1] == 0x00

    def is_online(self) -> bool:
        """Check whether the mouse is awake and connected to the receiver (cmd 0x03)."""
        resp = self._command(bytes([CMD_ONLINE_STATUS]), CMD_ONLINE_STATUS)
        return resp is not None and resp[1] == 0x00 and len(resp) >= 6 and resp[5] == 0x01

    def get_battery(self) -> Optional[Tuple[int, bool]]:
        """Query cached battery level (1..10) and online bit from dongle (cmd 0x04)."""
        resp = self._command(bytes([CMD_BATTERY_STATUS]), CMD_BATTERY_STATUS)
        if resp is None or resp[1] != 0x00 or len(resp) < 7:
            return None
        return (resp[5], bool(resp[6]))

    def auth_handshake(self) -> bool:
        """Perform challenge-response handshake using PSD key (cmd 0x01)."""
        r0, r1, r2, r3 = (random.randint(1, 100) for _ in range(4))
        p0, p1, p2, p3 = PSD_KEY
        expected = bytes(
            [
                (p0 + r1 + r0) & 0xFF,
                (2 * r1 + p1 + r2) & 0xFF,
                (3 * r2 + p2 + r3) & 0xFF,
                (4 * r3 + p3 + r0) & 0xFF,
            ]
        )
        resp = self._command(bytes([CMD_AUTH, 0, 0, 0, 0x04, r0, r1, r2, r3]), CMD_AUTH)
        return resp is not None and resp[1] == 0x00 and len(resp) >= 9 and resp[5:9] == expected

    def ensure_ready(self) -> None:
        """Wait for mouse wake if requested and verify auth handshake."""
        if self._ready:
            return
        deadline = time.monotonic() + max(0.0, self.wait_wake)
        online = self.is_online()
        if not online and self.wait_wake > 0:
            print(
                f"Mouse sleeping (cmd 0x03=0). Move or click the mouse within {self.wait_wake:.0f}s...",
                file=sys.stderr,
                flush=True,
            )
        while not online and time.monotonic() < deadline:
            time.sleep(0.2)
            online = self.is_online()
        if not online:
            raise RuntimeError(
                f"Mouse is offline/sleeping on {self.device_path} (cmd 0x03 returned 0). "
                "Move or click the wireless mouse (or pass --wait 15 and wiggle it), then retry."
            )
        if not self.auth_handshake():
            raise RuntimeError("Device authentication handshake (cmd 0x01) failed.")
        self._ready = True

    def write_eeprom(self, addr: int, data: bytes, chunk_size: int = 10) -> None:
        """Write arbitrary bytes to mouse EEPROM using cmd 0x07."""
        self.ensure_ready()
        if not (1 <= chunk_size <= 10):
            raise ValueError("chunk_size must be 1..10")
        offset = 0
        while offset < len(data):
            chunk = data[offset : offset + chunk_size]
            cur_addr = addr + offset
            payload = bytes(
                [
                    CMD_WRITE_EEPROM,
                    0x00,
                    (cur_addr >> 8) & 0xFF,
                    cur_addr & 0xFF,
                    len(chunk),
                ]
            ) + chunk

            resp = self._command(payload, CMD_WRITE_EEPROM)
            if resp is None:
                raise TimeoutError(
                    f"Timed out waiting for WriteEEPROM ACK at 0x{cur_addr:04X}. "
                    "If using wireless mode, move/wake the mouse and try again."
                )
            if resp[1] != 0x00:
                raise RuntimeError(
                    f"WriteEEPROM failed at 0x{cur_addr:04X} (status=0x{resp[1]:02X})"
                )
            offset += len(chunk)
            if offset < len(data):
                time.sleep(0.01)

    def read_eeprom(self, addr: int, length: int) -> bytes:
        """Read bytes from mouse EEPROM using cmd 0x08."""
        self.ensure_ready()
        out = bytearray()
        offset = 0
        while offset < length:
            chunk_len = min(10, length - offset)
            cur_addr = addr + offset
            payload = bytes(
                [
                    CMD_READ_EEPROM,
                    0x00,
                    (cur_addr >> 8) & 0xFF,
                    cur_addr & 0xFF,
                    chunk_len,
                ]
            )

            resp = self._command(payload, CMD_READ_EEPROM)
            if resp is None:
                raise TimeoutError(
                    f"Timed out waiting for ReadEEPROM response at 0x{cur_addr:04X}. "
                    "If using wireless mode, move/wake the mouse and try again."
                )
            if resp[1] != 0x00:
                raise RuntimeError(
                    f"ReadEEPROM failed at 0x{cur_addr:04X} (status=0x{resp[1]:02X})"
                )
            out.extend(resp[5 : 5 + chunk_len])
            offset += chunk_len
            if offset < length:
                time.sleep(0.01)
        return bytes(out)

    # ---- High-level configuration functions ----

    def set_polling_rate(self, rate_hz: int) -> None:
        """Set USB polling rate (125, 250, 500, or 1000 Hz)."""
        if rate_hz not in POLLING_RATES:
            raise ValueError(f"Unsupported polling rate {rate_hz}; choose from 125, 250, 500, 1000.")
        val = POLLING_RATES[rate_hz]
        self.write_eeprom(ADDR_POLLING_RATE, bytes([val, checksum_byte([val])]))

    def get_polling_rate(self) -> Optional[int]:
        """Read current USB polling rate (Hz) from EEPROM."""
        raw = self.read_eeprom(ADDR_POLLING_RATE, 2)
        return POLLING_RATES_INV.get(raw[0])

    def set_main_led(
        self,
        mode: str,
        color: Tuple[int, int, int] = (255, 0, 0),
        brightness: int = 10,
        speed: int = 5,
    ) -> None:
        """
        Configure the main RGB LED.

        mode: 'steady', 'breathing', 'streaming', or 'off'
        color: (R, G, B) tuple (0..255 each), used by 'steady' and 'breathing'
        brightness: 1..10
        speed: 1..10, used by 'breathing' and 'streaming'
        """
        mode_key = mode.strip().lower()
        if mode_key not in MAIN_LED_MODES:
            raise ValueError(f"Unknown LED mode {mode!r}; choose from {', '.join(MAIN_LED_MODES)}.")
        if not (1 <= brightness <= 10):
            raise ValueError("brightness must be between 1 and 10.")
        if not (1 <= speed <= 10):
            raise ValueError("speed must be between 1 and 10.")
        r, g, b = color
        if not all(0 <= c <= 255 for c in (r, g, b)):
            raise ValueError("RGB values must be between 0 and 255.")

        mode_byte = MAIN_LED_MODES[mode_key]
        if mode_key == "off":
            param_speed = 0
            param_bright = 0
        elif mode_key == "steady":
            param_speed = 0
            param_bright = MAIN_BRIGHTNESS_TABLE[brightness]
        elif mode_key == "breathing":
            param_speed = BREATHING_SPEED_TABLE[speed]
            param_bright = MAIN_BRIGHTNESS_TABLE[brightness]
        else:  # streaming
            param_speed = STREAMING_SPEED_TABLE[speed]
            param_bright = MAIN_BRIGHTNESS_TABLE[brightness]

        body = [mode_byte, r, g, b, param_speed, param_bright]
        payload = bytes(body + [checksum_byte(body)])
        self.write_eeprom(ADDR_MAIN_LED, payload)

    def get_main_led(self) -> dict:
        """Read current main RGB LED settings from EEPROM."""
        raw = self.read_eeprom(ADDR_MAIN_LED, 7)
        mode_byte = raw[0]
        mode_name = MAIN_LED_MODES_INV.get(mode_byte, f"unknown(0x{mode_byte:02X})")
        r, g, b = raw[1], raw[2], raw[3]
        raw_speed, raw_bright = raw[4], raw[5]

        brightness = _lookup_level(MAIN_BRIGHTNESS_TABLE, raw_bright)
        speed = None
        if mode_name == "breathing":
            speed = _lookup_level(BREATHING_SPEED_TABLE, raw_speed)
        elif mode_name == "streaming":
            speed = _lookup_level(STREAMING_SPEED_TABLE, raw_speed)

        return {
            "mode": mode_name,
            "color": (r, g, b),
            "brightness": brightness,
            "brightness_raw": raw_bright,
            "speed": speed,
            "speed_raw": raw_speed,
        }

    def set_dpi_led(self, mode: str, brightness: int = 10, speed: int = 3) -> None:
        """Configure the DPI indicator LED ('steady', 'breathing', or 'off')."""
        mode_key = mode.strip().lower()
        if mode_key not in DPI_LED_MODES:
            raise ValueError(f"Unknown DPI LED mode {mode!r}; choose from {', '.join(DPI_LED_MODES)}.")
        if not (1 <= brightness <= 10):
            raise ValueError("brightness must be between 1 and 10.")
        if not (1 <= speed <= 10):
            raise ValueError("speed must be between 1 and 10.")

        m = DPI_LED_MODES[mode_key]
        br = DPI_BRIGHTNESS_TABLE[brightness]
        sp = speed
        payload = bytes(
            [
                m,
                checksum_byte([m]),
                br,
                checksum_byte([br]),
                sp,
                checksum_byte([sp]),
            ]
        )
        self.write_eeprom(ADDR_DPI_LED, payload)

    def get_dpi_led(self) -> dict:
        """Read current DPI indicator LED settings from EEPROM."""
        raw = self.read_eeprom(ADDR_DPI_LED, 6)
        mode_name = DPI_LED_MODES_INV.get(raw[0], f"unknown(0x{raw[0]:02X})")
        return {
            "mode": mode_name,
            "brightness": _lookup_level(DPI_BRIGHTNESS_TABLE, raw[2]),
            "brightness_raw": raw[2],
            "speed": raw[4],
        }

    def set_dpi_color(self, stage: int, color: Tuple[int, int, int]) -> None:
        """Set the RGB color for a DPI stage (1..6)."""
        if not (1 <= stage <= 6):
            raise ValueError("stage must be between 1 and 6.")
        r, g, b = color
        if not all(0 <= c <= 255 for c in (r, g, b)):
            raise ValueError("RGB values must be between 0 and 255.")
        addr = ADDR_DPI_COLORS + (stage - 1) * 4
        payload = bytes([r, g, b, checksum_byte([r, g, b])])
        self.write_eeprom(addr, payload)

    def get_dpi_colors(self, stages: int = 6) -> list[Tuple[int, int, int]]:
        """Read DPI stage RGB colors from EEPROM."""
        raw = self.read_eeprom(ADDR_DPI_COLORS, stages * 4)
        return [(raw[i * 4], raw[i * 4 + 1], raw[i * 4 + 2]) for i in range(stages)]

    @staticmethod
    def dpi_to_code(dpi: int) -> int:
        """Convert PAW3335 DPI (100..16000, step 100) to raw EEPROM register byte."""
        if not (100 <= dpi <= 16000) or dpi % 100 != 0:
            raise ValueError("DPI must be a multiple of 100 between 100 and 16000.")
        return PAW3335_CODES[(dpi // 100) - 1]

    @staticmethod
    def code_to_dpi(code: int) -> int:
        """Convert raw EEPROM register byte back to PAW3335 DPI (100..16000)."""
        if code in PAW3335_CODE_TO_DPI:
            return PAW3335_CODE_TO_DPI[code]
        # Nearest match fallback if firmware stored an intermediate step
        best_idx = min(range(len(PAW3335_CODES)), key=lambda i: abs(PAW3335_CODES[i] - code))
        return (best_idx + 1) * 100

    def get_dpi_stages(self) -> dict:
        """
        Read DPI configuration from EEPROM:
        returns {'count': int, 'active_stage': int (1..6), 'stages': [(dpi_x, dpi_y), ...]}.
        """
        hdr = self.read_eeprom(ADDR_DPI_COUNT, 4)
        count = max(1, min(6, hdr[0]))
        active_stage = max(1, min(6, hdr[2] + 1))
        raw = self.read_eeprom(ADDR_DPI_STAGES, 6 * 4)
        stages = [
            (self.code_to_dpi(raw[i * 4]), self.code_to_dpi(raw[i * 4 + 1]))
            for i in range(6)
        ]
        return {
            "count": count,
            "active_stage": active_stage,
            "stages": stages,
        }

    def set_dpi_stage(self, stage: int, dpi_x: int, dpi_y: Optional[int] = None) -> None:
        """Set DPI for a single stage (1..6)."""
        if not (1 <= stage <= 6):
            raise ValueError("stage must be between 1 and 6.")
        y_val = dpi_x if dpi_y is None else dpi_y
        cx = self.dpi_to_code(dpi_x)
        cy = self.dpi_to_code(y_val)
        addr = ADDR_DPI_STAGES + (stage - 1) * 4
        payload = bytes([cx, cy, 0x00, checksum_byte([cx, cy, 0x00])])
        self.write_eeprom(addr, payload)

    def set_dpi_stages(
        self,
        stages: list[Tuple[int, int]],
        enabled_count: Optional[int] = None,
    ) -> None:
        """Write all 6 DPI stages (or prefix) and optionally update enabled stage count (1..6)."""
        if not (1 <= len(stages) <= 6):
            raise ValueError("stages must contain 1 to 6 (dpi_x, dpi_y) pairs.")
        buf = bytearray()
        for dpi_x, dpi_y in stages:
            cx = self.dpi_to_code(dpi_x)
            cy = self.dpi_to_code(dpi_y)
            buf.extend([cx, cy, 0x00, checksum_byte([cx, cy, 0x00])])
        self.write_eeprom(ADDR_DPI_STAGES, bytes(buf))
        if enabled_count is not None:
            if not (1 <= enabled_count <= 6):
                raise ValueError("enabled_count must be between 1 and 6.")
            self.write_eeprom(ADDR_DPI_COUNT, bytes([enabled_count, checksum_byte([enabled_count])]))

    def get_buttons(self) -> dict[str, str]:
        """Read current action assignments for all physical mouse buttons from EEPROM."""
        raw = self.read_eeprom(ADDR_BUTTONS, 10 * 4)
        out: dict[str, str] = {}
        for name, slot in BUTTON_SLOTS.items():
            b0, b1, b2 = raw[slot * 4], raw[slot * 4 + 1], raw[slot * 4 + 2]
            if (b0, b1, b2) in BUTTON_ACTIONS_INV:
                out[name] = BUTTON_ACTIONS_INV[(b0, b1, b2)]
            elif b0 == 0x04:
                out[name] = f"fire:{b1},{b2}"
            elif b0 == 0x05:
                seq_raw = self.read_eeprom(ADDR_KEY_SEQ_BASE + slot * 0x20, 22)
                out[name] = decode_key_sequence(seq_raw)
            else:
                out[name] = f"raw:0x{b0:02X},0x{b1:02X},0x{b2:02X}"
        return out

    def set_button(self, button: str, action: str, allow_no_left: bool = False) -> None:
        """
        Remap a mouse button ('left', 'right', 'middle', 'back', 'forward', 'dpi')
        to a built-in action ('dpi_cycle', 'back', 'double_click', 'disabled', ...),
        a media key ('media:vol_up', 'play_pause', ...), or keyboard shortcut ('key:ctrl+c', 'f5').
        """
        btn_key = button.strip().lower()
        if btn_key not in BUTTON_SLOTS:
            raise ValueError(f"Unknown button {button!r}; choose from {', '.join(BUTTON_SLOTS)}.")
        slot = BUTTON_SLOTS[btn_key]
        act = action.strip().lower()

        if not allow_no_left and btn_key == "left" and act != "left":
            current = self.get_buttons()
            other_left = any(k != "left" and v == "left" for k, v in current.items())
            if not other_left:
                raise ValueError("Keep at least one button assigned to 'left' click (or pass allow_no_left=True).")

        if act in BUTTON_ACTIONS:
            b0, b1, b2 = BUTTON_ACTIONS[act]
            payload = bytes([b0, b1, b2, checksum_byte([b0, b1, b2])])
            self.write_eeprom(ADDR_BUTTONS + slot * 4, payload)
            return

        if act.startswith("fire:"):
            parts = [int(x.strip(), 0) for x in act[5:].split(",")]
            if len(parts) != 2 or not (1 <= parts[0] <= 255) or not (1 <= parts[1] <= 255):
                raise ValueError("Use 'fire:<interval_ms>,<count>' with values 1..255.")
            b0, b1, b2 = 0x04, parts[0], parts[1]
            self.write_eeprom(ADDR_BUTTONS + slot * 4, bytes([b0, b1, b2, checksum_byte([b0, b1, b2])]))
            return

        seq = encode_key_sequence(act)
        self.write_eeprom(ADDR_KEY_SEQ_BASE + slot * 0x20, seq)
        self.write_eeprom(ADDR_BUTTONS + slot * 4, bytes([0x05, 0x00, 0x00, checksum_byte([0x05, 0x00, 0x00])]))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Configure Fantech Helios XD3 wireless mouse (polling rate & LEDs) on Linux."
    )
    parser.add_argument(
        "-d",
        "--device",
        help="Explicit hidraw device path (e.g. /dev/hidraw1). Auto-detected by default.",
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=float,
        default=1.5,
        help="Response timeout in seconds (default: 1.5).",
    )
    parser.add_argument(
        "-w",
        "--wait",
        type=float,
        default=0.0,
        help="Wait up to N seconds for wireless mouse to wake up before failing (default: 0).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Read current polling rate and LED settings from mouse EEPROM.")

    p_poll = sub.add_parser("polling", help="Set USB polling rate (Hz).")
    p_poll.add_argument("rate", type=int, choices=[125, 250, 500, 1000], help="Polling rate in Hz.")

    p_led = sub.add_parser("led", help="Set main RGB LED mode, color, brightness, and speed.")
    p_led.add_argument(
        "mode",
        choices=["steady", "breathing", "streaming", "off"],
        help="LED effect mode.",
    )
    p_led.add_argument(
        "-c",
        "--color",
        default="#FF0000",
        help="RGB color as #RRGGBB, R,G,B, or name (default: #FF0000).",
    )
    p_led.add_argument(
        "-b",
        "--brightness",
        type=int,
        default=10,
        help="Brightness level 1-10 (default: 10).",
    )
    p_led.add_argument(
        "-s",
        "--speed",
        type=int,
        default=5,
        help="Effect speed 1-10 for breathing/streaming (default: 5).",
    )

    p_dled = sub.add_parser("dpi-led", help="Set DPI indicator LED effect.")
    p_dled.add_argument("mode", choices=["steady", "breathing", "off"], help="DPI LED mode.")
    p_dled.add_argument("-b", "--brightness", type=int, default=10, help="Brightness 1-10 (default: 10).")
    p_dled.add_argument("-s", "--speed", type=int, default=3, help="Speed 1-10 (default: 3).")

    p_dcol = sub.add_parser("dpi-color", help="Set RGB color for a DPI stage (1-6).")
    p_dcol.add_argument("stage", type=int, choices=range(1, 7), help="DPI stage (1-6).")
    p_dcol.add_argument("color", help="RGB color as #RRGGBB, R,G,B, or name.")

    p_dpi = sub.add_parser("dpi", help="Set DPI value (100-16000, step 100) for a stage (1-6).")
    p_dpi.add_argument("stage", type=int, choices=range(1, 7), help="DPI stage (1-6).")
    p_dpi.add_argument("dpi_x", type=int, help="X DPI (100..16000, step 100).")
    p_dpi.add_argument("dpi_y", type=int, nargs="?", help="Optional independent Y DPI.")
    p_dpi.add_argument("--count", type=int, choices=range(1, 7), help="Active DPI stage count (1-6).")

    p_btn = sub.add_parser("button", help="Remap a mouse button (left, right, middle, back, forward, dpi).")
    p_btn.add_argument("button", choices=list(BUTTON_SLOTS.keys()), help="Physical mouse button.")
    p_btn.add_argument(
        "action",
        help="Action name (e.g. back, forward, dpi_cycle, double_click, rgb_toggle, disabled, "
        "media:vol_up, key:ctrl+c, key:f5).",
    )
    p_btn.add_argument("--force", action="store_true", help="Allow unmapping the only left-click button.")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        with HeliosXD3(device_path=args.device, timeout=args.timeout, wait_wake=args.wait) as mouse:
            if args.command == "status":
                batt = mouse.get_battery()
                rate = mouse.get_polling_rate()
                dpi_info = mouse.get_dpi_stages()
                buttons = mouse.get_buttons()
                led = mouse.get_main_led()
                dpi_led = mouse.get_dpi_led()
                dpi_colors = mouse.get_dpi_colors()
                r, g, b = led["color"]
                print(f"Device       : {mouse.device_path}")
                if batt is not None:
                    print(f"Battery      : {batt[0] * 10}% (status={int(batt[1])})")
                print(f"Polling Rate : {rate if rate is not None else 'unknown'} Hz")
                dpi_str = " ".join(
                    f"S{i + 1}:{dx}" if dx == dy else f"S{i + 1}:{dx}x{dy}"
                    for i, (dx, dy) in enumerate(dpi_info["stages"])
                )
                print(
                    f"DPI Stages   : {dpi_str} "
                    f"(enabled={dpi_info['count']}/6, active=S{dpi_info['active_stage']})"
                )
                btn_str = ", ".join(f"{k}={v}" for k, v in buttons.items())
                print(f"Buttons      : {btn_str}")
                print(
                    f"Main LED     : mode={led['mode']}, "
                    f"color=#{r:02X}{g:02X}{b:02X} ({r},{g},{b}), "
                    f"brightness={led['brightness'] or led['brightness_raw']}/10, "
                    f"speed={led['speed'] if led['speed'] is not None else led['speed_raw']}/10"
                )
                print(
                    f"DPI LED      : mode={dpi_led['mode']}, "
                    f"brightness={dpi_led['brightness'] or dpi_led['brightness_raw']}/10, "
                    f"speed={dpi_led['speed']}"
                )
                cols = " ".join(f"#{cr:02X}{cg:02X}{cb:02X}" for cr, cg, cb in dpi_colors)
                print(f"DPI Colors   : {cols}")

            elif args.command == "polling":
                mouse.set_polling_rate(args.rate)
                print(f"Polling rate set to {args.rate} Hz ({mouse.device_path}).")

            elif args.command == "led":
                color = parse_color(args.color)
                mouse.set_main_led(
                    mode=args.mode,
                    color=color,
                    brightness=args.brightness,
                    speed=args.speed,
                )
                if args.mode == "off":
                    print(f"Main LED turned off ({mouse.device_path}).")
                else:
                    r, g, b = color
                    print(
                        f"Main LED set to mode={args.mode}, color=#{r:02X}{g:02X}{b:02X}, "
                        f"brightness={args.brightness}, speed={args.speed} ({mouse.device_path})."
                    )

            elif args.command == "dpi-led":
                mouse.set_dpi_led(mode=args.mode, brightness=args.brightness, speed=args.speed)
                print(
                    f"DPI LED set to mode={args.mode}, brightness={args.brightness}, "
                    f"speed={args.speed} ({mouse.device_path})."
                )

            elif args.command == "dpi-color":
                color = parse_color(args.color)
                mouse.set_dpi_color(stage=args.stage, color=color)
                r, g, b = color
                print(f"DPI stage {args.stage} color set to #{r:02X}{g:02X}{b:02X} ({mouse.device_path}).")

            elif args.command == "dpi":
                mouse.set_dpi_stage(stage=args.stage, dpi_x=args.dpi_x, dpi_y=args.dpi_y)
                if args.count is not None:
                    mouse.write_eeprom(
                        ADDR_DPI_COUNT, bytes([args.count, checksum_byte([args.count])])
                    )
                y_val = args.dpi_x if args.dpi_y is None else args.dpi_y
                print(f"DPI stage {args.stage} set to {args.dpi_x}x{y_val} ({mouse.device_path}).")

            elif args.command == "button":
                mouse.set_button(args.button, args.action, allow_no_left=args.force)
                print(f"Button '{args.button}' mapped to '{args.action}' ({mouse.device_path}).")

    except (ValueError, FileNotFoundError, PermissionError, TimeoutError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
