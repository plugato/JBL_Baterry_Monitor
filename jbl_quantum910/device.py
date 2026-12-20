"""High-level Quantum910 API on top of HIDV1 Feature reports."""

from __future__ import annotations

import time
from typing import Any

from .protocol.hidv1 import (
    DEFAULT_LED_GROUPS,
    DEFAULT_LED_SPEED,
    LIGHTING_ANIMATION_ID,
    LIGHTING_KEYFRAME_ID,
    LightingEffect,
    PROPS,
    Prop,
    check_settable,
    encode_led_animation,
    encode_led_keyframe,
)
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

    def get_led(self) -> dict:
        """Last LED key frame written ({'group', 'rgb', 'effect', 'speed'})."""
        led = dict(self.get("lighting_keyframe"))
        anim = self.read_raw("lighting_animation")
        led["speed"] = anim[1]
        return led

    def set_led(self, rgb, effect=LightingEffect.SOLID, speed: int = DEFAULT_LED_SPEED,
                groups=DEFAULT_LED_GROUPS, interval: float = 0.1) -> dict:
        """Set colour/effect of the LED groups, following the official app's sequence.

        Turns the lighting on (0x4b=1), writes animation (0x4c) then key frame (0x4d) per group,
        and leaves the lighting on. Returns the key frame read back.
        """
        effect = LightingEffect(effect)
        frames = [(encode_led_animation(g, speed), encode_led_keyframe(g, rgb, effect)) for g in groups]
        self.link.set_feature(PROPS["lighting_state"].set_id, b"\x01")
        time.sleep(interval)
        for anim, frame in frames:
            self.link.set_feature(LIGHTING_ANIMATION_ID, anim)
            time.sleep(interval)
            self.link.set_feature(LIGHTING_KEYFRAME_ID, frame)
            time.sleep(interval)
        time.sleep(interval * 3)
        return self.get_led()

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
