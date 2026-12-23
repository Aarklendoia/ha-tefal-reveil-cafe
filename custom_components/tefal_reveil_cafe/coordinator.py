"""Coordinator for the Tefal Réveil Café integration."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import ReveilCafeClient, ReveilCafeError, ReveilCafeRejected
from .const import DOMAIN, MAX_CLOCK_DRIFT_SECONDS, POLL_INTERVAL
from .protocol import MachineState, ProgramSlot

_LOGGER = logging.getLogger(__name__)

type ReveilCafeConfigEntry = ConfigEntry[ReveilCafeCoordinator]


@dataclass(frozen=True, slots=True)
class ReveilCafeData:
    """Snapshot shared with the entities."""

    state: MachineState
    programs: tuple[ProgramSlot, ...]


class ReveilCafeCoordinator(DataUpdateCoordinator[ReveilCafeData]):
    """Receives pushed states and polls as a safety net."""

    config_entry: ReveilCafeConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ReveilCafeConfigEntry) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=POLL_INTERVAL,
        )
        self.address: str = entry.data[CONF_ADDRESS]
        self._closing = False
        self.client = ReveilCafeClient(self._handle_push, self._handle_disconnect)

    async def _async_update_data(self) -> ReveilCafeData:
        try:
            await self._async_connect()
            await self.client.refresh()
            await self._async_keep_clock()
        except ReveilCafeError as err:
            await self.client.disconnect()
            raise UpdateFailed(str(err)) from err
        return self._snapshot()

    async def _async_keep_clock(self) -> None:
        """Set the clock like the original app does, so programs run on time."""
        now = dt_util.now()
        drift = self.client.state.clock_drift(now)
        if drift is not None and drift <= MAX_CLOCK_DRIFT_SECONDS:
            return
        _LOGGER.debug("Setting the machine clock (drift: %s s)", drift)
        await self.client.set_clock(now)
        await self.client.refresh()

    async def _async_connect(self) -> None:
        if self.client.connected:
            return
        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            raise ReveilCafeError("machine not in range of a Bluetooth adapter")
        await self.client.connect(device)

    def _snapshot(self) -> ReveilCafeData:
        assert self.client.state is not None
        return ReveilCafeData(self.client.state, self.client.programs)

    @callback
    def _handle_push(self) -> None:
        self.async_set_updated_data(self._snapshot())

    @callback
    def _handle_disconnect(self) -> None:
        if not self._closing:
            self.config_entry.async_create_background_task(
                self.hass, self.async_request_refresh(), f"{DOMAIN} reconnect"
            )

    async def async_execute(
        self,
        command: Callable[[], Awaitable[None]],
        accept_refusal_if_off: bool = False,
    ) -> None:
        """Run a user command once, then read the resulting state."""
        try:
            await self._async_connect()
            await command()
        except ReveilCafeRejected as err:
            # The machine refuses to stop when it is already off, for
            # instance when the 40-minute auto-off came first.
            await self.async_refresh()
            if accept_refusal_if_off and self.data and not self.data.state.is_on:
                return
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except ReveilCafeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        await self.async_refresh()

    async def async_close(self) -> None:
        """Disconnect for good."""
        self._closing = True
        await self.client.disconnect()
