"""AVISO: NÃO É O CAMINHO DO Q910. O dongle aceita estes comandos e nunca responde;
usar jbl_quantum910.protocol.hidv1. Mantido só como referência (ver docs/PROTOCOLO.md §5).

Airoha RACE command framing, as used by the official JBL Quantum ENGINE 2.9.4.

PURE and OFFLINE: this module only builds/parses bytes. Nothing here talks to
the headset, and the tray does not use it yet.

Evidence (see docs/PROTOCOLO.md):
  [app]       derived from static analysis of AirohaHidCoreLib.dll
              (serializer FUN_1800839c0, GetBatteryInfoCmd ctor 0x1800a6b80,
              HidD_SetOutputReport path 0x1800766a0).
  [inferido]  NOT confirmed on hardware.
"""

from __future__ import annotations

from typing import Optional

# [app] First byte of the buffer handed to HidD_SetOutputReport: `[obj+0x89] | 5`
# with +0x89 == 0 by default, i.e. HID report ID 5.
RACE_REPORT_ID = 0x05
# [app] Second byte written by the serializer for a command.
RACE_TYPE_COMMAND = 0x5A
# [app] The send path zero-pads the buffer to at least 0x3e bytes.
RACE_MIN_REPORT_SIZE = 0x3E

# [app] GetBatteryInfoCmd ctor stores 0x0cd6 at +0xb4, which the serializer
# writes as a little-endian 16-bit field right after the length.
RACE_CMD_GET_BATTERY_INFO = 0x0CD6

# [app] GetBatteryInfoCmd sets the response-type word (+0x3a) to 0x5d5a, versus
# the 0x5b5a default of BaseRacePacket. [inferido] it is the expected reply type.
RACE_TYPE_RESPONSE_EXPECTED = 0x5D


def build_race_command(
    cmd_id: int,
    payload: bytes = b"",
    *,
    report_id: int = RACE_REPORT_ID,
    pad_to: int = RACE_MIN_REPORT_SIZE,
) -> bytes:
    """Frame: [report_id, 0x5A, len_lo, len_hi, cmd_lo, cmd_hi, payload..., 0-padding].

    `len` counts the 2 command-id bytes plus the payload (serializer: size + 2).
    """
    if not 0 <= cmd_id <= 0xFFFF:
        raise ValueError("cmd_id must fit in 16 bits")
    length = len(payload) + 2
    frame = bytes([report_id, RACE_TYPE_COMMAND]) + length.to_bytes(2, "little")
    frame += cmd_id.to_bytes(2, "little") + bytes(payload)
    return frame + bytes(max(0, pad_to - len(frame)))


def build_get_battery_info() -> bytes:
    """[app] The battery request carries no payload: 05 5a 02 00 d6 0c + zeros."""
    return build_race_command(RACE_CMD_GET_BATTERY_INFO)


def parse_get_battery_info_response(report: bytes, role: int) -> Optional[int]:
    """[inferido] Extract the battery byte from a reply to GetBatteryInfo.

    Layout deduced from the response handlers (0x1800a6f00, 0x180095090):
      [4:6]  command id (0x0cd6 LE)   [7] role echo (must equal `role`)   [8] value
    Whether [8] is a percentage, and what [6] means, is still [desconhecido].
    Returns None when the frame does not match.
    """
    if len(report) < 9:
        return None
    if int.from_bytes(report[4:6], "little") != RACE_CMD_GET_BATTERY_INFO:
        return None
    if report[7] != role:
        return None
    return report[8]
