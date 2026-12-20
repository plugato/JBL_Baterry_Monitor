"""pyusb transport: claims interface 3 and reads the interrupt IN endpoint."""

from __future__ import annotations

import errno
from typing import Optional

from ..protocol.constants import HID_INTERFACE, PRODUCT_ID, VENDOR_ID
from ..protocol.packets import BatterySample, MuteSample, parse_packets


class PyUsbBatteryReader:
    """
    PyUSB reader mirroring the known-good logic from `jbl_battery_simple.py`:
    - find device by VID/PID
    - (best-effort) detach kernel driver on interface 3
    - claim interface 3
    - read endpoint device[0][(3,0)][0]

    Reads use short timeouts because they run inside the GTK main loop.
    The kernel driver is re-attached on close().
    """

    MAX_PACKETS = 8

    def __init__(self, timeout_ms: int = 200, drain_timeout_ms: int = 20):
        self.timeout_ms = timeout_ms
        self.drain_timeout_ms = drain_timeout_ms
        self._usb_core = None
        self._usb_util = None
        self._device = None
        self._endpoint = None
        self._claimed = False
        self._detached = False
        self.last_error: Optional[str] = None

    def close(self) -> None:
        dev = self._device
        if dev is not None and self._usb_util is not None:
            if self._claimed:
                try:
                    self._usb_util.release_interface(dev, HID_INTERFACE)
                except Exception:
                    pass
            if self._detached:
                try:
                    dev.attach_kernel_driver(HID_INTERFACE)
                except Exception:
                    pass
            try:
                self._usb_util.dispose_resources(dev)
            except Exception:
                pass
        self._device = None
        self._endpoint = None
        self._claimed = False
        self._detached = False

    def _ensure_ready(self) -> bool:
        if self._device is not None and self._endpoint is not None:
            return True
        try:
            import usb.core  # type: ignore
            import usb.util  # type: ignore
        except ImportError:
            self.last_error = "pyusb não instalado (sudo apt install python3-usb)"
            return False

        self._usb_core, self._usb_util = usb.core, usb.util
        try:
            dev = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
            if dev is None:
                self.last_error = "Dispositivo não encontrado"
                return False
            self._device = dev

            try:
                if dev.is_kernel_driver_active(HID_INTERFACE):
                    dev.detach_kernel_driver(HID_INTERFACE)
                    self._detached = True
            except Exception:
                pass

            try:
                usb.util.claim_interface(dev, HID_INTERFACE)
            except Exception as e:
                self.last_error = f"Erro ao reivindicar interface {HID_INTERFACE}: {e}"
                self.close()
                return False
            self._claimed = True

            self._endpoint = dev[0][(HID_INTERFACE, 0)][0]
            self.last_error = None
            return True
        except Exception as e:
            self.last_error = f"Falha ao inicializar pyusb: {e}"
            self.close()
            return False

    def _is_timeout(self, e: Exception) -> bool:
        timeout_cls = getattr(self._usb_core, "USBTimeoutError", None)
        if timeout_cls is not None and isinstance(e, timeout_cls):
            return True
        return getattr(e, "errno", None) == errno.ETIMEDOUT

    def poll_all(self) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
        """Read pending packets until a timeout and return the latest battery/mute samples."""
        if not self._ensure_ready():
            return None, None

        dev, ep = self._device, self._endpoint
        packets = []
        for i in range(self.MAX_PACKETS):
            timeout_ms = self.timeout_ms if i == 0 else self.drain_timeout_ms
            try:
                data = dev.read(ep.bEndpointAddress, ep.wMaxPacketSize, timeout_ms)
            except Exception as e:
                if not self._is_timeout(e):
                    # Device unplugged / reset: re-init next time.
                    self.last_error = str(e)
                    self.close()
                break
            packets.append(bytes(data))

        return parse_packets(packets, "pyusb")
