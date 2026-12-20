"""Pure packet parsing and sample types."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from .constants import REPORT_BATTERY, REPORT_MUTE


@dataclass
class BatterySample:
    percent: int
    source: str
    raw_hex: str
    ts: float


@dataclass
class MuteSample:
    muted: bool  # True se mutado, False se desmutado
    source: str
    raw_hex: str
    ts: float


def parse_battery_from_packet(packet: bytes) -> Optional[int]:
    """Parse battery percent from a single packet (strict known pattern)."""
    if len(packet) >= 2 and packet[0] == REPORT_BATTERY:
        b = packet[1]
        if 0 <= b <= 100:
            return int(b)
    return None


def parse_mute_from_packet(packet: bytes) -> Optional[bool]:
    """
    Parse the microphone mute state (Report ID 0x06): 0x06 0x01 = muted, 0x06 0x00 = unmuted.

    The headset also sends it in the status burst on connect, so it's an absolute state.
    Report 0x2f is only the button press/release (0x2f 0x02 then 0x2f 0x00 on every press),
    not the mute state, so it is ignored.
    """
    if len(packet) >= 2 and packet[0] == REPORT_MUTE and packet[1] in (0x00, 0x01):
        return packet[1] == 0x01
    return None


def hex_bytes(data: bytes) -> str:
    return " ".join(f"{b:02x}" for b in data[:8])


def parse_packets(packets, source: str) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
    """Return the latest battery and mute samples found in a sequence of packets."""
    last_battery: Optional[BatterySample] = None
    last_mute: Optional[MuteSample] = None
    for data in packets:
        percent = parse_battery_from_packet(data)
        if percent is not None:
            last_battery = BatterySample(percent=percent, source=source, raw_hex=hex_bytes(data), ts=time.time())
        muted = parse_mute_from_packet(data)
        if muted is not None:
            last_mute = MuteSample(muted=muted, source=source, raw_hex=hex_bytes(data), ts=time.time())
    return last_battery, last_mute
