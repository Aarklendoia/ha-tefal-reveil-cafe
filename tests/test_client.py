"""Client tests."""

import pytest
from bleak.exc import BleakError

from custom_components.tefal_reveil_cafe import protocol as p
from custom_components.tefal_reveil_cafe.client import (
    ReveilCafeClient,
    ReveilCafeError,
    ReveilCafeRejected,
)


async def test_refresh_start_stop(machine, device) -> None:
    client = ReveilCafeClient()
    await client.connect(device)
    await client.refresh()
    assert client.state.phase is p.Phase.STANDBY
    await client.start()
    await client.refresh()
    assert client.state.phase is p.Phase.BREWING
    await client.stop()
    await client.refresh()
    assert not client.state.is_on
    await client.disconnect()
    assert not client.connected


async def test_missing_ack_is_accepted(machine, device) -> None:
    machine.acks = False
    client = ReveilCafeClient()
    await client.connect(device)
    await client.start()
    assert machine.auto_off == 2400


async def test_nack(machine, device) -> None:
    machine.nack = True
    client = ReveilCafeClient()
    await client.connect(device)
    with pytest.raises(ReveilCafeRejected):
        await client.start()


async def test_silent_machine(machine, device) -> None:
    machine.silent = True
    client = ReveilCafeClient()
    await client.connect(device)
    with pytest.raises(ReveilCafeError):
        await client.refresh()


async def test_access_refused_closes_connection(machine, device) -> None:
    machine.refuse_access = True
    with pytest.raises(ReveilCafeError):
        await ReveilCafeClient().connect(device)
    assert not machine.clients[0].is_connected


@pytest.mark.parametrize("error", [BleakError("x"), NotImplementedError()])
async def test_pairing_error_is_not_fatal(machine, device, error) -> None:
    machine.pair_error = error
    client = ReveilCafeClient()
    await client.connect(device)
    assert client.connected


async def test_start_without_connection_sends_nothing(machine) -> None:
    with pytest.raises(ReveilCafeError):
        await ReveilCafeClient().start()
    assert machine.written == []


async def test_programs_and_garbage(machine, device) -> None:
    machine.programs[0] = bytes([7, 15]) + bytes([0xFF] * 12)
    machine.programs[1] = bytes([8, 0]) + bytes([0xFF] * 12)
    client = ReveilCafeClient()
    await client.connect(device)
    machine.clients[0].push(b"\x42\x00\x00")
    await client.refresh()
    await client.refresh()
    assert [(s.hour, s.minute) for s in client.programs] == [(7, 15), (8, 0)]
