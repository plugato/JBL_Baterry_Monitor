"""Pure packet parsing and sample types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .constants import MUTE_OFF, MUTE_TOGGLE, REPORT_BATTERY, REPORT_MUTE


@dataclass
class BatterySample:
    percent: int
    source: str
    raw_hex: str
    ts: float


@dataclass
class MuteSample:
    is_toggle: bool  # True se é toggle (0x02), False se é estado (0x00)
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


def parse_mute_from_packet(packet: bytes) -> Optional[tuple[bool, bool]]:
    """
    Parse mute status from a packet (Report ID 0x2f).
    - 0x2f 0x02 = toggle mute (botão pressionado) -> retorna (True, True) = toggle
    - 0x2f 0x00 = estado desmutado -> retorna (False, False) = desmutado
    Returns (is_toggle, is_muted) or None if not a mute packet.
    """
    if len(packet) >= 2 and packet[0] == REPORT_MUTE:
        if packet[1] == MUTE_TOGGLE:
            return (True, True)  # Toggle - precisa alternar estado
        elif packet[1] == MUTE_OFF:
            return (False, False)  # Estado desmutado
    return None
