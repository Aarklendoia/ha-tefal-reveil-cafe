"""BLE client. No Home Assistant import, so tools/probe.py runs the same code."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from . import protocol as p

_LOGGER = logging.getLogger(__name__)

ACCESS_DELAY = 1.5  # The original app waits this long before the access code.
REPLY_TIMEOUT = 5.0
ACK_TIMEOUT = 2.0
PAIR_TIMEOUT = 20.0


class ReveilCafeError(Exception):
    """Communication with the machine failed."""


class ReveilCafeRejected(ReveilCafeError):
    """The machine refused a command."""


class ReveilCafeClient:
    """Keeps one connection to the machine and decodes what it sends."""

    def __init__(
        self,
        on_update: Callable[[], None] | None = None,
        on_disconnect: Callable[[], None] | None = None,
    ) -> None:
        """Initialise the client."""
        self.state: p.MachineState | None = None
        self.programs: tuple[p.ProgramSlot, ...] = ()
        self._on_update = on_update
        self._on_disconnect = on_disconnect
        self._client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._waiters: dict[int, asyncio.Future[bytes]] = {}
        self._ack: asyncio.Future[bool] | None = None
        self._program_1: tuple[p.ProgramSlot, ...] = ()

    @property
    def connected(self) -> bool:
        """Return whether the machine is connected and unlocked."""
        return self._client is not None and self._client.is_connected

    async def connect(self, device: BLEDevice) -> None:
        """Connect, bond, unlock and subscribe."""
        async with self._lock:
            if self.connected:
                return
            client: BleakClientWithServiceCache | None = None
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    device.name or device.address,
                    disconnected_callback=self._handle_disconnect,
                )
                await self._bond(client)
                await asyncio.sleep(ACCESS_DELAY)
                await client.write_gatt_char(
                    p.ACCESS_UUID, p.ACCESS_CODE, response=True
                )
                await client.start_notify(p.RECEIVE_UUID, self._handle_notification)
            except (BleakError, TimeoutError, EOFError) as err:
                if client is not None:
                    await self._close(client)
                raise ReveilCafeError(f"connection failed: {err}") from err
            except BaseException:
                if client is not None:
                    await self._close(client)
                raise
            self._client = client

    @staticmethod
    async def _bond(client: BleakClientWithServiceCache) -> None:
        """Bond if needed. The access code write decides if it was required."""
        try:
            async with asyncio.timeout(PAIR_TIMEOUT):
                await client.pair()
        except (BleakError, TimeoutError, NotImplementedError) as err:
            _LOGGER.debug("Bonding did not complete: %s", err)

    @staticmethod
    async def _close(client: BleakClientWithServiceCache) -> None:
        try:
            await client.disconnect()
        except (BleakError, TimeoutError, EOFError) as err:
            _LOGGER.debug("Error while disconnecting: %s", err)

    async def disconnect(self) -> None:
        """Close the connection."""
        async with self._lock:
            client, self._client = self._client, None
            if client is not None:
                await self._close(client)

    async def refresh(self) -> None:
        """Read the state, and the programs when there are any."""
        async with self._lock:
            await self._request(p.CMD_STATE, p.MSG_STATE)
            if self.state is None:
                raise ReveilCafeError("the machine sent an unreadable state")
            if not self.state.has_program:
                self.programs = ()
                return
            try:
                await self._request(p.CMD_GET_PROGRAM_1, p.MSG_PROGRAM_1)
                await self._request(p.CMD_GET_PROGRAM_2, p.MSG_PROGRAM_2)
            except ReveilCafeError as err:
                if not self.connected:
                    raise
                _LOGGER.debug("Could not read the programs: %s", err)

    async def start(self) -> None:
        """Start brewing. Never retried, so it cannot run later by surprise."""
        await self._command(p.build_frame(p.CMD_START))

    async def stop(self) -> None:
        """Stop the machine."""
        await self._command(p.build_frame(p.CMD_STOP))

    async def set_clock(self, now: datetime) -> None:
        """Set the machine clock to local time."""
        await self._command(p.build_clock_frame(now))

    async def reset_descaling(self) -> None:
        """Reset the descaling counter."""
        await self._command(p.build_frame(p.CMD_RESET_DESCALING))

    async def _command(self, frame: bytes) -> None:
        async with self._lock:
            self._ack = asyncio.get_running_loop().create_future()
            try:
                await self._write(frame)
                async with asyncio.timeout(ACK_TIMEOUT):
                    accepted = await self._ack
            except TimeoutError:
                # The app never waits for an acknowledgement either.
                _LOGGER.debug("No acknowledgement for %s", frame.hex())
                accepted = True
            finally:
                self._ack = None
            if not accepted:
                raise ReveilCafeRejected("the machine refused the command")

    async def _request(self, command: int, reply: int) -> None:
        waiter = asyncio.get_running_loop().create_future()
        self._waiters[reply] = waiter
        try:
            await self._write(p.build_frame(command))
            async with asyncio.timeout(REPLY_TIMEOUT):
                await waiter
        except TimeoutError as err:
            raise ReveilCafeError(f"no reply to command {command:#04x}") from err
        finally:
            self._waiters.pop(reply, None)

    async def _write(self, frame: bytes) -> None:
        client = self._client
        if client is None or not client.is_connected:
            raise ReveilCafeError("not connected")
        characteristic = client.services.get_characteristic(p.TRANSFER_UUID)
        if characteristic is None:
            raise ReveilCafeError("command characteristic not found")
        _LOGGER.debug("Sending %s", frame.hex())
        try:
            await client.write_gatt_char(
                characteristic, frame, response="write" in characteristic.properties
            )
        except (BleakError, TimeoutError, EOFError) as err:
            raise ReveilCafeError(f"write failed: {err}") from err

    def _handle_disconnect(self, client: BleakClientWithServiceCache) -> None:
        if client is not self._client:
            return
        self._client = None
        error = ReveilCafeError("the machine disconnected")
        for future in (*self._waiters.values(), self._ack):
            if future is not None and not future.done():
                future.set_exception(error)
        if self._on_disconnect:
            self._on_disconnect()

    def _handle_notification(self, _sender: object, raw: bytearray) -> None:
        _LOGGER.debug("Received %s", raw.hex())
        try:
            frame = p.parse_frame(bytes(raw))
            if not frame.crc_ok:
                # Same tolerance as the original app.
                _LOGGER.debug("Unexpected CRC in %s", raw.hex())
            if frame.kind in (p.FRAME_ACK, p.FRAME_NACK):
                if self._ack and not self._ack.done():
                    self._ack.set_result(frame.kind == p.FRAME_ACK)
                return
            if frame.kind != p.FRAME_DATA:
                _LOGGER.debug("Unknown frame kind %#04x: %s", frame.kind, raw.hex())
                return
            if frame.message == p.MSG_STATE:
                self.state = p.parse_state(frame.data)
            elif frame.message == p.MSG_PROGRAM_1:
                self._program_1 = p.parse_program(frame.data)
            elif frame.message == p.MSG_PROGRAM_2:
                self.programs = self._program_1 + p.parse_program(frame.data)
        except p.ProtocolError as err:
            _LOGGER.warning("Ignored a message from the machine: %s", err)
            return
        waiter = self._waiters.get(frame.message)
        if waiter and not waiter.done():
            waiter.set_result(frame.data)
        elif self._on_update and frame.message == p.MSG_STATE:
            self._on_update()
