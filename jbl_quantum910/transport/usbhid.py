"""pyusb transport for HIDV1 Feature reports on interface 3 (control endpoint)."""

from __future__ import annotations

import contextlib
import subprocess
import time
from typing import Iterator, Optional

from ..protocol.constants import HID_INTERFACE, PRODUCT_ID, VENDOR_ID
from ..protocol.hidv1 import feature_frame, parse_feature

HID_GET_REPORT = 0x01
HID_SET_REPORT = 0x09
REPORT_TYPE_INPUT = 0x01
REPORT_TYPE_OUTPUT = 0x02
REPORT_TYPE_FEATURE = 0x03
REQ_IN = 0xA1   # class | interface | device-to-host
REQ_OUT = 0x21  # class | interface | host-to-device

TRAY_SERVICE = "jbl-quantum910-tray.service"


class DeviceBusy(RuntimeError):
    """Interface 3 is claimed by another process (usually the tray service)."""


class HidV1Link:
    def __init__(self, timeout_ms: int = 1000):
        self.timeout_ms = timeout_ms
        self._dev = None
        self._usb = None
        self._detached = False
        self._claimed = False
        self._owned = True

    @classmethod
    def from_device(cls, dev, timeout_ms: int = 1000) -> "HidV1Link":
        """Wrap a pyusb device whose interface 3 is ALREADY claimed by the caller (e.g. the tray).

        close() does not release anything: the caller keeps ownership.
        """
        link = cls(timeout_ms)
        link._dev = dev
        link._owned = False
        return link

    # -- lifecycle -------------------------------------------------------
    def open(self) -> "HidV1Link":
        import usb.core  # type: ignore
        import usb.util  # type: ignore

        self._usb = usb
        dev = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
        if dev is None:
            raise FileNotFoundError("JBL Quantum910 (0ecb:2088) não encontrado")
        try:
            if dev.is_kernel_driver_active(HID_INTERFACE):
                dev.detach_kernel_driver(HID_INTERFACE)
                self._detached = True
        except Exception:  # noqa: BLE001 - best effort, claim below reports real failures
            pass
        try:
            usb.util.claim_interface(dev, HID_INTERFACE)
        except Exception as e:  # noqa: BLE001
            if getattr(e, "errno", None) == 16:
                raise DeviceBusy("interface 3 ocupada (pare o tray: use --stop-tray)") from e
            raise
        self._dev = dev
        self._claimed = True
        return self

    def close(self) -> None:
        if not self._owned:
            self._dev = None
            return
        if self._dev is not None and self._usb is not None:
            if self._claimed:
                with contextlib.suppress(Exception):
                    self._usb.util.release_interface(self._dev, HID_INTERFACE)
            with contextlib.suppress(Exception):
                self._usb.util.dispose_resources(self._dev)
            if self._detached:
                with contextlib.suppress(Exception):
                    self._dev.attach_kernel_driver(HID_INTERFACE)
        self._dev = None
        self._claimed = False
        self._detached = False

    def __enter__(self) -> "HidV1Link":
        return self.open()

    def __exit__(self, *exc) -> None:
        self.close()

    # -- HID access ------------------------------------------------------
    def get_feature(self, report_id: int, size: int) -> bytes:
        raw = bytes(self._dev.ctrl_transfer(  # type: ignore[union-attr]
            REQ_IN, HID_GET_REPORT, (REPORT_TYPE_FEATURE << 8) | report_id,
            HID_INTERFACE, size + 1, self.timeout_ms))
        return parse_feature(report_id, raw, size)

    def set_feature(self, report_id: int, data: bytes) -> int:
        frame = feature_frame(report_id, data)
        return int(self._dev.ctrl_transfer(  # type: ignore[union-attr]
            REQ_OUT, HID_SET_REPORT, (REPORT_TYPE_FEATURE << 8) | report_id,
            HID_INTERFACE, frame, self.timeout_ms))

    def read_input(self, timeout_ms: int = 200) -> Optional[bytes]:
        """Read one interrupt-IN report ([id, data...]) or None on timeout."""
        try:
            ep = self._dev[0][(HID_INTERFACE, 0)][0]  # type: ignore[index]
            return bytes(self._dev.read(ep.bEndpointAddress, ep.wMaxPacketSize, timeout_ms))  # type: ignore[union-attr]
        except Exception as e:  # noqa: BLE001
            if getattr(e, "errno", None) in (110, None):
                return None
            raise

    def report_descriptor(self) -> bytes:
        return bytes(self._dev.ctrl_transfer(  # type: ignore[union-attr]
            0x81, 0x06, 0x2200, HID_INTERFACE, 1024, self.timeout_ms))


@contextlib.contextmanager
def tray_stopped() -> Iterator[None]:
    """Stop the tray service while we own interface 3, and ALWAYS restart it if it was running."""
    was_active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", TRAY_SERVICE]).returncode == 0
    if was_active:
        subprocess.run(["systemctl", "--user", "stop", TRAY_SERVICE], check=False)
        time.sleep(0.8)
    try:
        yield
    finally:
        if was_active:
            subprocess.run(["systemctl", "--user", "start", TRAY_SERVICE], check=False)
