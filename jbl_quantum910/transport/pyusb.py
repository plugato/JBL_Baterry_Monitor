"""pyusb transport (claims interface 3, mirrors jbl_battery_simple.py)."""

from __future__ import annotations

import time
from typing import Optional

from ..protocol import (
    BatterySample,
    MuteSample,
    parse_battery_from_packet,
    parse_mute_from_packet,
)
from ..protocol.constants import HID_INTERFACE, PRODUCT_ID, VENDOR_ID


class PyUsbBatteryReader:
    """
    PyUSB reader intentionally mirrors the known-good logic from `jbl_battery_simple.py`:
    - find device by VID/PID
    - (best-effort) detach kernel driver on the HID interface (3)
    - claim the HID interface (3)
    - read endpoint device[0][(HID_INTERFACE,0)][0] with timeout
    """

    def __init__(self, timeout_ms: int = 1000):
        self.timeout_ms = timeout_ms
        self._usb = None
        self._device = None
        self._endpoint = None
        self._claimed = False
        self.last_error: Optional[str] = None

    def close(self) -> None:
        if self._usb is not None and self._device is not None and self._claimed:
            try:
                self._usb.util.release_interface(self._device, HID_INTERFACE)
            except Exception:
                pass
        self._usb = None
        self._device = None
        self._endpoint = None
        self._claimed = False
        self.last_error = None

    def _ensure_ready(self) -> bool:
        if self._device is not None and self._endpoint is not None:
            return True
        try:
            import usb.core  # type: ignore
            import usb.util  # type: ignore

            self._usb = type("USB", (), {"core": usb.core, "util": usb.util})
            dev = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
            if dev is None:
                self.last_error = "Dispositivo não encontrado"
                return False

            try:
                # Mirror `jbl_battery_simple.py`: best-effort detach if active.
                if dev.is_kernel_driver_active(HID_INTERFACE):
                    dev.detach_kernel_driver(HID_INTERFACE)
            except Exception:
                pass

            # Mirror `jbl_battery_simple.py`: must claim the HID interface.
            try:
                usb.util.claim_interface(dev, HID_INTERFACE)
            except Exception as e:
                self.last_error = f"Erro ao reivindicar interface {HID_INTERFACE}: {e}"
                self._claimed = False
                return False

            self._claimed = True

            endpoint = dev[0][(HID_INTERFACE, 0)][0]
            self._device = dev
            self._endpoint = endpoint
            self.last_error = None
            return True
        except Exception:
            self.last_error = "Falha ao inicializar pyusb"
            self.close()
            return False

    def poll(self) -> Optional[BatterySample]:
        if not self._ensure_ready():
            return None

        try:
            dev = self._device
            ep = self._endpoint
            if dev is None or ep is None:
                return None
            data = dev.read(ep.bEndpointAddress, ep.wMaxPacketSize, self.timeout_ms)
            data_bytes = bytes(data)
            percent = parse_battery_from_packet(data_bytes)
            if percent is None:
                return None
            return BatterySample(
                percent=percent,
                source="pyusb",
                raw_hex=" ".join(f"{b:02x}" for b in data_bytes[:8]),
                ts=time.time(),
            )
        except Exception as e:
            # Treat timeouts like "no new data yet", and reset on other errors.
            try:
                if hasattr(e, "errno") and e.errno == 110:  # ETIMEDOUT in PyUSB
                    return None
            except Exception:
                pass
            # Re-init next time.
            self.last_error = str(e)
            self.close()
            return None

    def poll_all(self) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
        """Poll for both battery and mute updates, draining multiple packets like hidraw."""
        try:
            if not self._ensure_ready():
                return None, None

            last_battery: Optional[BatterySample] = None
            last_mute: Optional[MuteSample] = None
            
            # Drain multiple packets (non-blocking) to get the latest updates
            # Similar to hidraw implementation, but with reasonable timeout
            # Read a few packets with short timeout, then one with longer timeout
            for i in range(5):
                try:
                    dev = self._device
                    ep = self._endpoint
                    if dev is None or ep is None:
                        break
                    # Use shorter timeout for first few reads (non-blocking)
                    timeout_ms = 50 if i < 4 else self.timeout_ms
                    data = dev.read(ep.bEndpointAddress, ep.wMaxPacketSize, timeout_ms)
                    data_bytes = bytes(data)
                    
                    # Check for battery
                    percent = parse_battery_from_packet(data_bytes)
                    if percent is not None:
                        last_battery = BatterySample(
                            percent=percent,
                            source="pyusb",
                            raw_hex=" ".join(f"{b:02x}" for b in data_bytes[:8]),
                            ts=time.time(),
                        )
                    
                    # Check for mute
                    mute_info = parse_mute_from_packet(data_bytes)
                    if mute_info is not None:
                        is_toggle, is_muted = mute_info
                        last_mute = MuteSample(
                            is_toggle=is_toggle,
                            muted=is_muted,
                            source="pyusb",
                            raw_hex=" ".join(f"{b:02x}" for b in data_bytes[:8]),
                            ts=time.time(),
                        )
                except Exception as e:
                    # Timeout is expected when no more data
                    try:
                        if hasattr(e, "errno") and e.errno == 110:  # ETIMEDOUT
                            # On timeout, return what we have so far
                            if last_battery is not None or last_mute is not None:
                                return last_battery, last_mute
                            # If no data yet and it's the last read, break
                            if i >= 4:
                                break
                            # Otherwise continue to next read
                            continue
                    except Exception:
                        pass
                    # Other errors - stop reading and return what we have
                    break
            
            return last_battery, last_mute
        except Exception as e:
            try:
                if hasattr(e, "errno") and e.errno == 110:  # ETIMEDOUT
                    return None, None
            except Exception:
                pass
            self.last_error = str(e)
            self.close()
            return None, None
