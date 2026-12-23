"""Protocol tests."""

import binascii
from datetime import datetime

import pytest

from custom_components.tefal_reveil_cafe import protocol as p


def test_crc_matches_reference() -> None:
    assert p.crc16(b"123456789") == 0x31C3
    assert p.crc16(b"SEBCoffeeConnect") == binascii.crc_hqx(b"SEBCoffeeConnect", 0)


@pytest.mark.parametrize(
    ("command", "body"),
    [
        (p.CMD_STATE, "000101"),
        (p.CMD_START, "000102"),
        (p.CMD_STOP, "000103"),
        (p.CMD_GET_PROGRAM_1, "000106"),
        (p.CMD_GET_PROGRAM_2, "000108"),
        (p.CMD_RESET_DESCALING, "00010a"),
    ],
)
def test_frames_match_app(command: int, body: str) -> None:
    frame = p.build_frame(command)
    assert frame[:-2].hex() == body
    assert p.crc16(frame) == 0


def test_clock_frame() -> None:
    # 21 December 2026 is a Monday, sent as 0.
    frame = p.build_clock_frame(datetime(2026, 12, 21, 13, 20, 7))
    assert frame[:-2].hex() == "000504000d1407"


def test_state_positions() -> None:
    raw = p.build_frame(p.MSG_STATE, bytes([1, 0x09, 0x60, 6, 7, 8, 9, 1, 12, 1, 2]))
    frame = p.parse_frame(raw)
    assert frame.crc_ok and frame.message == p.MSG_STATE
    state = p.parse_state(frame.data)
    assert state == p.MachineState(1, 2400, 6, 7, 8, 9, True, 12, 258)


@pytest.mark.parametrize(
    ("raw", "seconds", "phase", "on"),
    [
        (0, 0, "standby", False),
        (1, 2400, "brewing", True),
        (1, 1980, "brewing", True),
        (1, 1979, "keep_warm", True),
        (0, 60, "keep_warm", True),
        (2, 0, "pairing", False),
    ],
)
def test_phase(raw: int, seconds: int, phase: str, on: bool) -> None:
    state = p.MachineState(raw, seconds, 0, 0, 0, 0, False, 0, 0)
    assert state.phase == phase
    assert state.is_on is on


def test_programs() -> None:
    data = bytearray([0xFF] * 14)
    data[0:2] = bytes([7, 15])
    data[12:14] = bytes([9 | 0x20, 0])
    slots = p.parse_program(bytes(data))
    assert slots == (p.ProgramSlot(0, 7, 15, False), p.ProgramSlot(6, 9, 0, True))
    monday = datetime(2026, 12, 21, 7, 15)
    assert p.next_start(slots, monday) == datetime(2026, 12, 27, 9, 0)
    assert p.next_start(slots[:1], monday) == datetime(2026, 12, 28, 7, 15)
    assert p.next_start((), monday) is None


@pytest.mark.parametrize("raw", ["", "00", "0005", "000c8101"])
def test_bad_frames(raw: str) -> None:
    with pytest.raises(p.ProtocolError):
        p.parse_frame(bytes.fromhex(raw))


def test_real_frames() -> None:
    """Frames captured on Edouard's machine, 23 December 2026."""
    odd = p.parse_frame(bytes.fromhex("010201013bc4"))
    assert odd.crc_ok and odd.kind == 0x01 and odd.message == 0x01
    frame = p.parse_frame(bytes.fromhex("000c81020000ffffffff004e005064e7"))
    assert frame.crc_ok and frame.message == p.MSG_STATE
    state = p.parse_state(frame.data)
    assert state.phase is p.Phase.PAIRING
    assert not state.clock_set and state.clock_drift(datetime(2026, 12, 23)) is None
    assert (state.cycles_since_descaling, state.total_cycles) == (78, 80)


def test_clock_drift() -> None:
    state = p.MachineState(0, 0, 6, 23, 59, 30, False, 0, 0)
    assert state.clock_drift(datetime(2026, 12, 21, 0, 0, 30)) == 60
    assert state.clock_drift(datetime(2026, 12, 27, 23, 59, 30)) == 0


def test_ack_nack_without_crc() -> None:
    assert p.parse_frame(b"\x06").crc_ok
    assert p.parse_frame(b"\x15").kind == p.FRAME_NACK
