"""hidraw transport (least intrusive)."""

from __future__ import annotations

import errno
import os
import time
from typing import Optional

from ..protocol import (
    BatterySample,
    MuteSample,
    parse_battery_from_packet,
    parse_mute_from_packet,
)
from ..protocol.constants import PRODUCT_ID_HEX, VENDOR_ID_HEX


def find_hidraw_device() -> Optional[str]:
    """Find the first hidraw device matching JBL Quantum910 vendor/product."""
    # Look through /sys/bus/hid/devices/*/{idVendor,idProduct}/hidraw/hidraw*
    base = "/sys/bus/hid/devices"
    if os.path.isdir(base):
        for device_dir in sorted(os.listdir(base)):
            full = os.path.join(base, device_dir)
            vendor_file = os.path.join(full, "idVendor")
            product_file = os.path.join(full, "idProduct")
            if not (os.path.exists(vendor_file) and os.path.exists(product_file)):
                continue
            try:
                with open(vendor_file, "r", encoding="utf-8") as f:
                    vendor = f.read().strip().lower()
                with open(product_file, "r", encoding="utf-8") as f:
                    product = f.read().strip().lower()
                if vendor != VENDOR_ID_HEX or product != PRODUCT_ID_HEX:
                    continue
                hidraw_path = os.path.join(full, "hidraw")
                if not os.path.isdir(hidraw_path):
                    continue
                for entry in sorted(os.listdir(hidraw_path)):
                    if entry.startswith("hidraw"):
                        dev = f"/dev/{entry}"
                        if os.path.exists(dev):
                            return dev
            except Exception:
                continue

    # Fallback: first existing hidraw (best-effort)
    for i in range(0, 32):
        dev = f"/dev/hidraw{i}"
        if os.path.exists(dev):
            return dev
    return None


class HidrawBatteryReader:
    def __init__(self, path: str):
        self.path = path
        self._fd: Optional[int] = None

    def close(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except Exception:
                pass
        self._fd = None

    def _ensure_open(self) -> None:
        if self._fd is not None:
            return
        self._fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)

    def poll(self) -> Optional[BatterySample]:
        """Poll for battery updates. Also checks for mute in the same read."""
        try:
            self._ensure_open()
        except Exception:
            self.close()
            return None

        last_battery: Optional[BatterySample] = None
        # Drain available packets (non-blocking) to get the latest updates.
        for _ in range(32):
            try:
                data = os.read(self._fd, 64)  # type: ignore[arg-type]
                if not data:
                    break
                # Check for battery
                percent = parse_battery_from_packet(data)
                if percent is not None:
                    last_battery = BatterySample(
                        percent=percent,
                        source=f"hidraw:{self.path}",
                        raw_hex=" ".join(f"{b:02x}" for b in data[:8]),
                        ts=time.time(),
                    )
                # Also check for mute (but don't return it here, handled separately)
            except OSError as e:
                if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                # Device went away / permission error / etc. Reopen next time.
                self.close()
                return None
            except Exception:
                self.close()
                return None

        return last_battery

    def poll_all(self) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
        """Poll for both battery and mute updates in a single read pass."""
        try:
            self._ensure_open()
        except Exception:
            self.close()
            return None, None

        last_battery: Optional[BatterySample] = None
        last_mute: Optional[MuteSample] = None
        # Drain available packets (non-blocking) to get the latest updates.
        for _ in range(32):
            try:
                data = os.read(self._fd, 64)  # type: ignore[arg-type]
                if not data:
                    break
                # Check for battery
                percent = parse_battery_from_packet(data)
                if percent is not None:
                    last_battery = BatterySample(
                        percent=percent,
                        source=f"hidraw:{self.path}",
                        raw_hex=" ".join(f"{b:02x}" for b in data[:8]),
                        ts=time.time(),
                    )
                # Check for mute
                mute_info = parse_mute_from_packet(data)
                if mute_info is not None:
                    is_toggle, is_muted = mute_info
                    last_mute = MuteSample(
                        is_toggle=is_toggle,
                        muted=is_muted,
                        source=f"hidraw:{self.path}",
                        raw_hex=" ".join(f"{b:02x}" for b in data[:8]),
                        ts=time.time(),
                    )
            except OSError as e:
                if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                self.close()
                return None, None
            except Exception:
                self.close()
                return None, None

        return last_battery, last_mute
