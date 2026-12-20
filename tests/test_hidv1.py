import pytest

from jbl_quantum910.device import Quantum910
from jbl_quantum910.protocol import hidv1
from jbl_quantum910.protocol.hidv1 import AncMode, PROPS, SidetoneLevel, check_settable, parse_feature


class FakeLink:
    """Mimics the headset: GET returns [id, value], SET stores value on the *get* id."""

    def __init__(self):
        self.mem = {0x45: bytes([1]), 0x5C: bytes([0]), 0x75: bytes([6]), 0x49: bytes([40]),
                    0x51: bytes([0, 3, 3, 0, 0, 3, 0, 6, 2, 0, 3, 3]), 0x4A: bytes([0]), 0x4C: bytes([0, 100, 1]),
                    0x4D: bytes([0, 0, 124, 19, 255, 3, 0])}
        self.sets = []
        self._set_to_get = {p.set_id: p.get_id for p in PROPS.values() if p.set_id}

    def get_feature(self, rid, size):
        return parse_feature(rid, bytes([rid]) + self.mem[rid], size)

    def set_feature(self, rid, data):
        self.sets.append((rid, bytes(data)))
        self.mem[self._set_to_get[rid]] = bytes(data)
        return len(data) + 1


def dev():
    d = Quantum910(FakeLink())
    d._settled = lambda name, **k: d.get(name)  # no sleeping in unit tests
    return d


def test_read_props():
    d = dev()
    assert d.battery() == 40
    assert d.get("anc") == AncMode.ANC
    assert d.get("firmware_version") == "3.3.0/3.0.0/2.6.0/3.3.0"
    assert d.get("auto_power_off") == {"raw": 6, "minutes": 30}


def test_set_anc_and_sidetone_use_set_ids():
    d = dev()
    d.set("anc", "off")
    d.set("sidetone", 2)
    assert d.link.sets == [(0x46, b"\x00"), (0x5D, b"\x02")]
    assert d.get("sidetone") == SidetoneLevel.MEDIUM


def test_anc_ambient_aware_rejected_on_q910():
    with pytest.raises(ValueError):
        PROPS["anc"].encode(AncMode.AMBIENT_AWARE)


def test_auto_power_off_choices():
    d = dev()
    d.set("auto_power_off", "2h")
    assert d.link.sets[-1] == (0x75, bytes([24]))
    with pytest.raises(ValueError):
        PROPS["auto_power_off"].encode(7)


def test_read_only_and_forbidden():
    for name in ("battery", "mic_state", "firmware_version", "serial_number"):
        with pytest.raises(PermissionError):
            check_settable(PROPS[name])
    # no registered property may be able to write reboot / factory reset / FOTA IDs
    for p in PROPS.values():
        assert p.set_id not in hidv1.FORBIDDEN_SET_IDS and p.get_id not in hidv1.FORBIDDEN_SET_IDS


def test_parse_feature_validates_echo():
    with pytest.raises(ValueError):
        parse_feature(0x45, bytes([0x46, 1]), 1)


def test_set_led_sequence_and_encoding(monkeypatch):
    import jbl_quantum910.device as devmod
    from jbl_quantum910.protocol.hidv1 import LightingEffect, parse_color

    monkeypatch.setattr(devmod.time, "sleep", lambda s: None)
    d = dev()
    out = d.set_led(parse_color("#ff0000"), LightingEffect.SOLID)
    # lighting on, then (animation, key frame) per group logo/ring/notch
    assert d.link.sets[0] == (0x4B, b"\x01")
    assert d.link.sets[1:3] == [(0x4C, bytes([0, 100, 1])), (0x4D, bytes([0, 0, 255, 0, 0, 1, 0]))]
    assert [s[1][0] for s in d.link.sets[1:] if s[0] == 0x4D] == [0, 1, 2]
    assert out["rgb"] == (255, 0, 0) and out["effect"] == LightingEffect.SOLID


def test_led_validation_and_color_parsing():
    from jbl_quantum910.protocol.hidv1 import encode_led_keyframe, parse_color

    assert parse_color("roxo") == (124, 19, 255)
    assert parse_color("#0a0b0c") == (10, 11, 12)
    with pytest.raises(ValueError):
        parse_color("zzz")
    with pytest.raises(ValueError):
        encode_led_keyframe(0, (256, 0, 0))


def test_set_led_speed_is_sent_and_read_back(monkeypatch):
    import jbl_quantum910.device as devmod
    from jbl_quantum910.protocol.hidv1 import LightingEffect

    monkeypatch.setattr(devmod.time, "sleep", lambda s: None)
    d = dev()
    out = d.set_led((0, 200, 60), LightingEffect.WAVE, speed=50)
    assert (0x4C, bytes([0, 50, 1])) in d.link.sets
    assert out["speed"] == 50 or out["speed"] == d.link.mem[0x4C][1]
