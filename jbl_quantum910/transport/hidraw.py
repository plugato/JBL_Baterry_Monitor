"""hidraw transport (least intrusive way to read the unsolicited reports)."""

from __future__ import annotations

import errno
import os
from typing import Optional

from ..protocol.constants import HID_INTERFACE, PRODUCT_ID, VENDOR_ID
from ..protocol.packets import BatterySample, MuteSample, parse_packets

HID_SYSFS_BASE = "/sys/bus/hid/devices"


def _read_uevent(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            key, sep, value = line.strip().partition("=")
            if sep:
                values[key] = value
    return values


def find_hidraw_device(base: str = HID_SYSFS_BASE, dev_dir: str = "/dev") -> Optional[str]:
    """
    Find the hidraw node of the JBL Quantum910 HID interface.

    HID devices in sysfs expose `uevent` with HID_ID=<bus>:<vendor>:<product>
    (no idVendor/idProduct files). The headset exposes several HID interfaces;
    the battery reports come from interface 3 (HID_PHYS ends with /input3),
    so that one is preferred. Never falls back to an unrelated device.
    """
    if not os.path.isdir(base):
        return None

    candidates: list[tuple[int, str]] = []
    for device_dir in sorted(os.listdir(base)):
        full = os.path.join(base, device_dir)
        try:
            uevent = _read_uevent(os.path.join(full, "uevent"))
            parts = uevent.get("HID_ID", "").lower().split(":")
            if len(parts) != 3 or int(parts[1], 16) != VENDOR_ID or int(parts[2], 16) != PRODUCT_ID:
                continue
            hidraw_path = os.path.join(full, "hidraw")
            if not os.path.isdir(hidraw_path):
                continue
            preferred = uevent.get("HID_PHYS", "").endswith(f"/input{HID_INTERFACE}")
            for entry in sorted(os.listdir(hidraw_path)):
                if entry.startswith("hidraw"):
                    candidates.append((0 if preferred else 1, os.path.join(dev_dir, entry)))
        except (OSError, ValueError):
            continue

    for _, dev in sorted(candidates):
        if os.path.exists(dev):
            return dev
    return None


class HidrawBatteryReader:
    MAX_PACKETS = 32

    def __init__(self, path: str):
        self.path = path
        self._fd: Optional[int] = None
        self.last_error: Optional[str] = None

    def close(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
        self._fd = None

    def poll_all(self) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
        """Drain pending packets (non-blocking) and return the latest battery/mute samples."""
        try:
            if self._fd is None:
                self._fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            self.last_error = f"{self.path}: {e.strerror}"
            self.close()
            return None, None

        packets = []
        for _ in range(self.MAX_PACKETS):
            try:
                data = os.read(self._fd, 64)
            except OSError as e:
                if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                # Device went away / permission error / etc. Reopen next time.
                self.last_error = f"{self.path}: {e.strerror}"
                self.close()
                break
            if not data:
                break
            packets.append(data)

        if packets:
            self.last_error = None
        return parse_packets(packets, f"hidraw:{self.path}")
