import pytest

from jbl_quantum910.protocol.race import (
    RACE_CMD_GET_BATTERY_INFO,
    build_get_battery_info,
    build_race_command,
    parse_get_battery_info_response,
)


def test_battery_request_header_matches_decompiled_serializer():
    pkt = build_get_battery_info()
    assert pkt[:6] == bytes([0x05, 0x5A, 0x02, 0x00, 0xD6, 0x0C])
    assert len(pkt) == 0x3E and not any(pkt[6:])


def test_payload_is_counted_in_length():
    pkt = build_race_command(0x1234, b"\xaa\xbb\xcc")
    assert pkt[2:4] == (5).to_bytes(2, "little")
    assert pkt[4:9] == bytes([0x34, 0x12, 0xAA, 0xBB, 0xCC])


def test_cmd_id_range():
    with pytest.raises(ValueError):
        build_race_command(0x10000)


def test_response_parse_requires_matching_cmd_and_role():
    cmd = RACE_CMD_GET_BATTERY_INFO.to_bytes(2, "little")
    ok = bytes([5, 0x5D, 4, 0]) + cmd + bytes([0, 1, 77])
    assert parse_get_battery_info_response(ok, role=1) == 77
    assert parse_get_battery_info_response(ok, role=0) is None
    assert parse_get_battery_info_response(b"\x05\x5d", role=1) is None
