"""HIDV1: the protocol the official JBL Quantum ENGINE 2.9.4 uses for the Quantum910.

PURE (no I/O). Evidence is in docs/PROTOCOLO.md:
  [app]       IDs and value tables extracted from QuantumServer.dll / JBLQuantumControl.dll
  [hardware]  GET confirmed on a real headset
  [inferido]  decoded layout not confirmed

Wire format (HID interface 3, control endpoint):
  GET  GET_REPORT(type=Feature, id=<get_id>)  -> [id, data...]
  SET  SET_REPORT(type=Feature, id=<set_id>, payload=[id, data...])
  Input reports on the interrupt IN endpoint: [id, data...]  (0x08 battery, 0x2f mute)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Optional


class AncMode(IntEnum):  # [app] QECommon.ANCState; [hardware] 0x45 read = 1
    OFF = 0
    ANC = 1
    TALK_THROUGH = 2
    AMBIENT_AWARE = 3  # [hardware] NÃO suportado no Q910: o headset volta para 2 sozinho


ANC_SETTABLE = (AncMode.OFF, AncMode.ANC, AncMode.TALK_THROUGH)


class SidetoneLevel(IntEnum):  # [app] QECommon.SidetoneLevel (OFF..HIGH=3)
    OFF = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class BluetoothState(IntEnum):  # [app] QECommon.BluetoothState
    IDLE = 0
    CONNECTED = 1
    PAIRING = 2


# [app] UI list in Q910Series ProductUI: value is in 5-minute units.
AUTO_POWER_OFF_UNIT_MIN = 5
AUTO_POWER_OFF_CHOICES = {"off": 0, "30min": 6, "1h": 12, "2h": 24}

class LedGroup(IntEnum):  # [app] QECommon.LEDGroup
    LOGO = 0x00      # DEFAULT_LOGO
    RING = 0x01      # DEFAULT_RING
    NOTCH = 0x02     # DEFAULT_NOTCH
    # Other groups (mute/volume/VU meter indicators, 0x10..0x1b) exist in the app but are not used here.


DEFAULT_LED_GROUPS = (LedGroup.LOGO, LedGroup.RING, LedGroup.NOTCH)


class LightingEffect(IntEnum):  # [app] QECommon.LightingEffect
    BREATHING = 0
    SOLID = 1
    WAVE = 2
    GLITCH = 3
    SPIN_CLOCKWISE = 4
    SPIN_COUNTER_CLOCKWISE = 5
    RISE = 6


# [app] QECommon.LIGHTING_ANIMATION.LIGHTING_SPEED_RANGE = {100, 75, 50, 25} (steps of 25); the Q910 preset uses 100.
# Whether a lower value is faster or slower is [desconhecido] (no label in the app code): compare on the LED.
LED_SPEEDS = (100, 75, 50, 25)
DEFAULT_LED_SPEED = 100

LIGHTING_ANIMATION_ID = 0x4C  # [hardware] 3 B: group, speed, key frame count
LIGHTING_KEYFRAME_ID = 0x4D   # [hardware] 7 B: group, key frame id, R, G, B, effect, start segment


def encode_led_animation(group: int, speed: int = DEFAULT_LED_SPEED, key_frames: int = 1) -> bytes:
    if not 0 <= speed <= 255:
        raise ValueError("velocidade deve estar entre 0 e 255")
    return bytes([int(group), speed, key_frames])


def encode_led_keyframe(group: int, rgb: tuple, effect: int = LightingEffect.SOLID, frame_id: int = 0, start: int = 0) -> bytes:
    r, g, b = (int(c) for c in rgb)
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise ValueError("cada canal de cor deve estar entre 0 e 255")
    return bytes([int(group), frame_id, r, g, b, int(LightingEffect(effect)), start])


LED_COLORS = {
    "roxo": (124, 19, 255), "vermelho": (255, 0, 0), "verde": (0, 200, 60), "azul": (0, 90, 255),
    "branco": (255, 255, 255), "laranja": (255, 120, 0), "ciano": (0, 220, 220), "rosa": (255, 60, 160),
}


def parse_color(text: str) -> tuple:
    """'#rrggbb', 'rrggbb' or one of LED_COLORS."""
    s = text.strip().lower()
    if s in LED_COLORS:
        return LED_COLORS[s]
    s = s.lstrip("#")
    if len(s) != 6:
        raise ValueError(f"cor inválida: {text!r}")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def decode_led_keyframe(b: bytes) -> dict:
    """[hardware] GET 0x4d returns the last key frame written (group, id, R, G, B, effect, start)."""
    try:
        effect = LightingEffect(b[5])
    except ValueError:
        effect = b[5]
    return {"group": b[0], "rgb": (b[2], b[3], b[4]), "effect": effect}


# IDs that must never be written by this library (reboot, factory reset, firmware update).
FORBIDDEN_SET_IDS = frozenset({0x53, 0x54, 0x55, 0x57, 0x58, 0x59, 0x60})


@dataclass(frozen=True)
class Prop:
    name: str
    get_id: int
    size: int                      # data bytes after the report ID (from the HID descriptor)
    set_id: Optional[int] = None   # None => read-only
    notify_id: Optional[int] = None
    decode: Callable[[bytes], object] = lambda b: b.hex()
    encode: Optional[Callable[[object], bytes]] = None
    evidence: str = "app"          # app | hardware | raw
    doc: str = ""


def _u8(b: bytes) -> int:
    return b[0]


def _enum(cls):
    def dec(b: bytes):
        try:
            return cls(b[0])
        except ValueError:
            return b[0]
    return dec


def _fw(b: bytes) -> str:
    # [app] FIRMWARE_VERSION = 4 x (Build, Minor, Major) in declaration order. [inferido] byte order.
    parts = []
    for i in range(0, 12, 3):
        build, minor, major = b[i], b[i + 1], b[i + 2]
        parts.append(f"{major}.{minor}.{build}")
    return "/".join(parts)


def _auto_off(b: bytes) -> dict:
    return {"raw": b[0], "minutes": b[0] * AUTO_POWER_OFF_UNIT_MIN}


def _enc_apo(v: object) -> bytes:
    if isinstance(v, str):
        v = AUTO_POWER_OFF_CHOICES[v.lower()]
    if int(v) not in AUTO_POWER_OFF_CHOICES.values():  # type: ignore[arg-type]
        raise ValueError(f"valores válidos: {sorted(AUTO_POWER_OFF_CHOICES.values())}")
    return bytes([int(v)])  # type: ignore[arg-type]


def _enc_u8(v: object) -> bytes:
    return bytes([int(v) & 0xFF])  # type: ignore[arg-type]


def _enc_enum(cls, allowed=None):
    def enc(v: object) -> bytes:
        if isinstance(v, str):
            v = cls[v.upper()]
        m = cls(int(v))  # type: ignore[arg-type]
        if allowed is not None and m not in allowed:
            raise ValueError(f"{m.name} não é suportado neste headset")
        return bytes([int(m)])
    return enc


def _enc_bool(v: object) -> bytes:
    if isinstance(v, str):
        v = {"on": 1, "off": 0, "1": 1, "0": 0, "true": 1, "false": 0}[v.lower()]
    return bytes([1 if int(v) else 0])  # type: ignore[arg-type]


PROPS: dict[str, Prop] = {p.name: p for p in [
    Prop("anc", 0x45, 1, 0x46, decode=_enum(AncMode), encode=_enc_enum(AncMode, ANC_SETTABLE), evidence="hardware",
         doc="Modo de ruído: off/anc/talk_through (ambient_aware não é suportado)"),
    Prop("bluetooth_state", 0x47, 1, decode=_enum(BluetoothState), evidence="hardware"),
    Prop("battery", 0x49, 1, notify_id=0x08, decode=_u8, evidence="hardware",
         doc="Bateria em % (0..100); o headset também envia o report 0x08"),
    Prop("lighting_state", 0x4A, 1, 0x4B, decode=_u8, encode=_enc_bool, evidence="hardware",
         doc="Iluminação: 0/1 (escrita confirmada; efeito visual não verificado)"),
    Prop("lighting_animation", LIGHTING_ANIMATION_ID, 3, LIGHTING_ANIMATION_ID, decode=lambda b: b.hex(), evidence="hardware",
         doc="LED: [grupo, velocidade, nº de quadros]; escreva via Quantum910.set_led()"),
    Prop("lighting_keyframe", LIGHTING_KEYFRAME_ID, 7, LIGHTING_KEYFRAME_ID, decode=decode_led_keyframe, evidence="hardware",
         doc="LED: último quadro de cor escrito [grupo, id, R, G, B, efeito, segmento]; use Quantum910.set_led()"),
    Prop("hardware_version", 0x50, 2, decode=lambda b: f"{b[1]}.{b[0]}", doc="[Minor, Major]"),
    Prop("firmware_version", 0x51, 12, decode=_fw, evidence="hardware"),
    Prop("serial_number", 0x61, 16, decode=lambda b: b.rstrip(b"\0").decode("ascii", "replace"),
         evidence="hardware"),
    Prop("sidetone", 0x5C, 1, 0x5D, decode=_enum(SidetoneLevel),
         encode=_enc_enum(SidetoneLevel), evidence="hardware"),
    Prop("game_chat_balance", 0x62, 1, decode=_u8, evidence="hardware",
         doc="Somente leitura no Q910 (botão físico)"),
    Prop("mic_noise_reduction", 0x63, 1, decode=_u8, evidence="hardware",
         doc="Somente leitura: o SET (0x64) é aceito mas não altera nada no Q910"),
    Prop("mic_agc", 0x65, 1, decode=_u8, evidence="hardware",
         doc="Somente leitura: o SET (0x66) é aceito mas não altera nada no Q910"),
    Prop("mic_state", 0x67, 1, decode=_u8, evidence="hardware",
         doc="Estado do mic, somente leitura (SET dá STALL): 1 = ativo, 0 = MUTADO (inverso do report 0x06)"),
    Prop("wireless_connection", 0x68, 1, decode=_u8, evidence="hardware",
         doc="1 = headset conectado ao dongle"),
    Prop("auto_power_off", 0x75, 1, 0x75, notify_id=0x75, decode=_auto_off, encode=_enc_apo,
         evidence="hardware", doc="Unidades de 5 min: 0=off, 6=30min, 12=1h, 24=2h"),
    Prop("gesture_control", 0x29, 63, decode=lambda b: b.hex(), evidence="raw",
         doc="Mapa de gestos/botões (63 bytes, não decodificado)"),
]}

BY_GET_ID = {p.get_id: p for p in PROPS.values()}


def feature_frame(report_id: int, data: bytes) -> bytes:
    return bytes([report_id]) + bytes(data)


def parse_feature(report_id: int, raw: bytes, size: int) -> bytes:
    """Validate a GET_REPORT answer: first byte must echo the report ID."""
    if len(raw) < 1 or raw[0] != report_id:
        raise ValueError(f"resposta inesperada para {report_id:#04x}: {raw.hex()}")
    return bytes(raw[1:1 + size]).ljust(size, b"\0")


def check_settable(prop: Prop) -> int:
    if prop.set_id is None:
        raise PermissionError(f"'{prop.name}' é somente leitura")
    if prop.set_id in FORBIDDEN_SET_IDS or prop.get_id in FORBIDDEN_SET_IDS:
        raise PermissionError(f"escrita em {prop.name} é proibida")
    return prop.set_id
