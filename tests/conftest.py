"""Fixtures: a fake machine behind the real client."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError

from custom_components.tefal_reveil_cafe import client as client_module
from custom_components.tefal_reveil_cafe import protocol as p

ADDRESS = "AA:BB:CC:DD:EE:FF"


def reply(kind: int, data: bytes) -> bytes:
    """Build a frame sent by the machine."""
    return p.build_frame(kind, data)


class FakeMachine:
    """Behaves as described in docs/PROTOCOL.md."""

    def __init__(self) -> None:
        self.auto_off = 0
        self.cycles = 41
        self.programs = [bytes([0xFF] * 14), bytes([0xFF] * 14)]
        self.clock = bytes([0xFF] * 4)
        self.written: list[bytes] = []
        self.acks = True
        self.nack = False
        self.silent = False
        self.refuse_access = False
        self.pair_error: Exception | None = None
        self.clients: list[FakeClient] = []

    def state(self) -> bytes:
        has_program = any(byte != 0xFF for prog in self.programs for byte in prog)
        return reply(
            p.MSG_STATE,
            bytes([1 if self.auto_off else 0])
            + self.auto_off.to_bytes(2, "big")
            + self.clock
            + bytes([has_program, self.cycles])
            + (321).to_bytes(2, "big"),
        )

    def handle(self, frame: bytes) -> list[bytes]:
        self.written.append(frame)
        assert p.crc16(frame) == 0
        command = frame[2]
        if self.silent:
            return []
        if command == p.CMD_STATE:
            return [bytes.fromhex("010201013bc4"), self.state()]
        if command == p.CMD_GET_PROGRAM_1:
            return [reply(p.MSG_PROGRAM_1, self.programs[0])]
        if command == p.CMD_GET_PROGRAM_2:
            return [reply(p.MSG_PROGRAM_2, self.programs[1])]
        if self.nack:
            return [b"\x15"]
        if command == p.CMD_STOP and not self.auto_off:
            return [b"\x15"]
        if command == p.CMD_START:
            self.auto_off = 2400
        elif command == p.CMD_STOP:
            self.auto_off = 0
        elif command == p.CMD_SET_CLOCK:
            self.clock = frame[3:7]
        elif command == p.CMD_RESET_DESCALING:
            self.cycles = 0
        return [b"\x06"] if self.acks else []


class FakeClient:
    """Stands in for BleakClientWithServiceCache."""

    def __init__(self, machine: FakeMachine, disconnected) -> None:
        self.machine = machine
        self.is_connected = True
        self._disconnected = disconnected
        self._notify = None
        self.unlocked = False
        self.services = SimpleNamespace(
            get_characteristic=lambda uuid: SimpleNamespace(
                uuid=uuid, properties=["write"]
            )
        )
        machine.clients.append(self)

    async def pair(self) -> None:
        if self.machine.pair_error:
            raise self.machine.pair_error

    async def write_gatt_char(self, char, data, response=None) -> None:
        if char == p.ACCESS_UUID:
            if self.machine.refuse_access:
                raise BleakError("Insufficient authentication")
            assert data == b"SEBCoffeeConnect"
            self.unlocked = True
            return
        assert self.unlocked and self._notify
        for frame in self.machine.handle(bytes(data)):
            self._notify(None, bytearray(frame))

    async def start_notify(self, _uuid, callback) -> None:
        self._notify = callback

    def push(self, frame: bytes) -> None:
        self._notify(None, bytearray(frame))

    async def disconnect(self) -> None:
        self.drop()

    def drop(self) -> None:
        if self.is_connected:
            self.is_connected = False
            self._disconnected(self)


@pytest.fixture
def machine():
    """Patch the connection so the client talks to the fake machine."""
    fake = FakeMachine()

    async def connect(_cls, _device, _name, disconnected_callback=None, **_kwargs):
        return FakeClient(fake, disconnected_callback)

    with (
        patch.object(client_module, "establish_connection", connect),
        patch.object(client_module, "ACCESS_DELAY", 0),
        patch.object(client_module, "ACK_TIMEOUT", 0.05),
        patch.object(client_module, "REPLY_TIMEOUT", 0.05),
    ):
        yield fake


@pytest.fixture
def device() -> BLEDevice:
    """Return a discovered device."""
    return BLEDevice(ADDRESS, "FCM", None)


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Let Home Assistant load the integration."""
