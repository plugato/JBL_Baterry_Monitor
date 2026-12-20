from jbl_quantum910.protocol import parse_battery_from_packet, parse_mute_from_packet


def test_battery_known_pattern():
    assert parse_battery_from_packet(bytes([0x08, 0x1E])) == 30


def test_battery_bounds_and_other_reports():
    assert parse_battery_from_packet(bytes([0x08, 0x00])) == 0
    assert parse_battery_from_packet(bytes([0x08, 0x64])) == 100
    assert parse_battery_from_packet(bytes([0x08, 0x65])) is None
    assert parse_battery_from_packet(bytes([0x09, 0x1E])) is None
    assert parse_battery_from_packet(b"\x08") is None


def test_mute_reports():
    assert parse_mute_from_packet(bytes([0x2F, 0x02])) == (True, True)
    assert parse_mute_from_packet(bytes([0x2F, 0x00])) == (False, False)
    assert parse_mute_from_packet(bytes([0x2F, 0x05])) is None
    assert parse_mute_from_packet(bytes([0x08, 0x02])) is None
