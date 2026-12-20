"""High-level Quantum910 API on top of HIDV1 Feature reports."""

from __future__ import annotations

import time
from typing import Any

from .protocol.hidv1 import PROPS, Prop, check_settable
from .transport.usbhid import HidV1Link


class Quantum910:
    def __init__(self, link: HidV1Link):
        self.link = link

    def read_raw(self, name: str) -> bytes:
        p = PROPS[name]
        return self.link.get_feature(p.get_id, p.size)

    def get(self, name: str) -> Any:
        p = PROPS[name]
        return p.decode(self.link.get_feature(p.get_id, p.size))

    def set(self, name: str, value: Any) -> Any:
        """Write a property (only if it has a set ID and is not forbidden); returns the value read back."""
        p: Prop = PROPS[name]
        set_id = check_settable(p)
        if p.encode is None:
            raise PermissionError(f"'{name}' não tem codificador")
        self.link.set_feature(set_id, p.encode(value))
        return self._settled(name)

    def _settled(self, name: str, quiet: float = 0.5, timeout: float = 3.0) -> Any:
        """The headset passes through transient values (e.g. ANC 1 -> 0 -> 1). Wait until stable."""
        p = PROPS[name]
        end = time.monotonic() + timeout
        last = self.link.get_feature(p.get_id, p.size)
        stable_since = time.monotonic()
        while time.monotonic() < end:
            time.sleep(0.15)
            cur = self.link.get_feature(p.get_id, p.size)
            if cur != last:
                last, stable_since = cur, time.monotonic()
            elif time.monotonic() - stable_since >= quiet:
                break
        return p.decode(last)

    def snapshot(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name in PROPS:
            try:
                out[name] = self.get(name)
            except Exception as e:  # noqa: BLE001
                out[name] = f"ERR {e}"
        return out

    # Convenience wrappers
    def battery(self) -> int:
        return int(self.get("battery"))
