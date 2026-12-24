"""Tefal Réveil Café BLE protocol. Standard library only, no I/O.

Request/response frame: 00 <length> <type> <data...> <CRC16 big-endian>
where <length> covers the type byte and the data. See docs/PROTOCOL.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

LOCAL_NAME = "CoffeeConnect"  # Advertised name, seen on a real machine.
SERVICE_UUID = "86aeb3e0-5849-11e3-86a9-0002a5d5c51b"
TRANSFER_UUID = "8f8d35e0-5849-11e3-aaf2-0002a5d5c51b"
RECEIVE_UUID = "99c183e0-5849-11e3-a1d4-0002a5d5c51b"
ACCESS_UUID = "672b49c0-d053-11e3-ad6e-0002a5d5c51b"

# Fixed value shared by every machine, not a per-user secret.
ACCESS_CODE = b"SEBCoffeeConnect"

FRAME_DATA = 0x00
FRAME_ACK = 0x06
FRAME_NACK = 0x15

CMD_STATE = 0x01
CMD_START = 0x02
CMD_STOP = 0x03
CMD_SET_CLOCK = 0x04
CMD_GET_PROGRAM_1 = 0x06
CMD_GET_PROGRAM_2 = 0x08
CMD_RESET_DESCALING = 0x0A

MSG_STATE = 0x81
MSG_PROGRAM_1 = 0x85
MSG_PROGRAM_2 = 0x87

STATE_STANDBY = 0
STATE_HEATING = 1
STATE_PAIRING = 2

# The machine turns itself off 40 min after starting. The original app shows
# "brewing" for the first 7 min, then "coffee ready": 2400 - 420 = 1980 s.
BREWING_ABOVE_SECONDS = 1980

SLOT_EMPTY = 0xFF
ONE_SHOT_FLAG = 0x20


class ProtocolError(Exception):
    """A frame could not be decoded."""


class Phase(StrEnum):
    """What the machine is doing."""

    STANDBY = "standby"
    BREWING = "brewing"
    KEEP_WARM = "keep_warm"
    PAIRING = "pairing"


@dataclass(frozen=True, slots=True)
class MachineState:
    """Decoded state message."""

    raw_state: int
    auto_off_seconds: int
    weekday: int  # Monday is 0
    hour: int
    minute: int
    second: int
    has_program: bool
    cycles_since_descaling: int
    total_cycles: int

    @property
    def clock_set(self) -> bool:
        """Return False after a power cut, when the machine reports FF."""
        return self.weekday < 7 and self.hour < 24 and self.minute < 60

    def clock_drift(self, now: datetime) -> float | None:
        """Return the gap in seconds with local time `now`, within a week."""
        if not self.clock_set:
            return None
        week = 7 * 24 * 3600
        machine = ((self.weekday * 24 + self.hour) * 60 + self.minute) * 60
        machine += min(self.second, 59)
        local = ((now.weekday() * 24 + now.hour) * 60 + now.minute) * 60
        gap = abs(machine - local - now.second) % week
        return min(gap, week - gap)

    @property
    def is_on(self) -> bool:
        """Return whether the machine is brewing or keeping warm."""
        return self.raw_state == STATE_HEATING or self.auto_off_seconds > 0

    @property
    def phase(self) -> Phase:
        """Return the current phase."""
        if self.raw_state == STATE_PAIRING:
            return Phase.PAIRING
        if not self.is_on:
            return Phase.STANDBY
        if self.auto_off_seconds >= BREWING_ABOVE_SECONDS:
            return Phase.BREWING
        return Phase.KEEP_WARM


@dataclass(frozen=True, slots=True)
class ProgramSlot:
    """One programmed start stored in the machine."""

    weekday: int  # Monday is 0
    hour: int
    minute: int
    one_shot: bool


@dataclass(frozen=True, slots=True)
class Frame:
    """A received frame, with its CRC removed."""

    kind: int
    message: int | None
    data: bytes
    crc_ok: bool


def crc16(data: bytes) -> int:
    """CRC-16/XMODEM (polynomial 0x1021, initial value 0)."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def build_frame(command: int, data: bytes = b"") -> bytes:
    """Build a request."""
    body = bytes((FRAME_DATA, len(data) + 1, command)) + data
    return body + crc16(body).to_bytes(2, "big")


def build_clock_frame(now: datetime) -> bytes:
    """Build the request that sets the machine clock to local time `now`."""
    return build_frame(
        CMD_SET_CLOCK, bytes((now.weekday(), now.hour, now.minute, now.second))
    )


def parse_frame(raw: bytes) -> Frame:
    """Split a notification into its parts."""
    if not raw:
        raise ProtocolError("empty frame")
    if raw[0] in (FRAME_ACK, FRAME_NACK):
        # A single byte, without CRC.
        return Frame(raw[0], None, b"", True)
    crc_ok = len(raw) >= 3 and crc16(raw) == 0
    if len(raw) < 3:
        raise ProtocolError(f"unexpected frame {raw.hex()}")
    # Seen on a real machine right after connecting: 01 02 01 01 + CRC.
    # Same layout as a data frame, with another first byte.
    length = raw[1]
    if length < 1 or len(raw) < 2 + length:
        raise ProtocolError(f"truncated frame {raw.hex()}")
    return Frame(raw[0], raw[2], bytes(raw[3 : 2 + length]), crc_ok)


def parse_state(data: bytes) -> MachineState:
    """Decode the data of a MSG_STATE frame."""
    if len(data) < 11:
        raise ProtocolError(f"state message too short: {data.hex()}")
    return MachineState(
        raw_state=data[0],
        auto_off_seconds=int.from_bytes(data[1:3], "big"),
        weekday=data[3],
        hour=data[4],
        minute=data[5],
        second=data[6],
        has_program=data[7] == 1,
        cycles_since_descaling=data[8],
        total_cycles=int.from_bytes(data[9:11], "big"),
    )


def parse_program(data: bytes) -> tuple[ProgramSlot, ...]:
    """Decode a program message: one (hour, minute) pair per weekday."""
    if len(data) < 14:
        raise ProtocolError(f"program message too short: {data.hex()}")
    slots = []
    for weekday in range(7):
        hour, minute = data[weekday * 2], data[weekday * 2 + 1]
        if hour == SLOT_EMPTY:
            continue
        one_shot = bool(hour & ONE_SHOT_FLAG)
        hour &= ~ONE_SHOT_FLAG
        if hour > 23 or minute > 59:
            raise ProtocolError(f"invalid time in program: {data.hex()}")
        slots.append(ProgramSlot(weekday, hour, minute, one_shot))
    return tuple(slots)


def next_start(slots: tuple[ProgramSlot, ...], now: datetime) -> datetime | None:
    """Return the next programmed start after `now` (local time)."""
    candidates = []
    for slot in slots:
        start = (now + timedelta(days=(slot.weekday - now.weekday()) % 7)).replace(
            hour=slot.hour, minute=slot.minute, second=0, microsecond=0
        )
        if start <= now:
            start += timedelta(days=7)
        candidates.append(start)
    return min(candidates, default=None)
