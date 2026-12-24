"""Config flow for the Tefal Réveil Café integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .client import ReveilCafeClient, ReveilCafeError
from .const import DOMAIN
from .protocol import LOCAL_NAME, SERVICE_UUID

_LOGGER = logging.getLogger(__name__)
TITLE = "Réveil Café"


class ReveilCafeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Finds the machine over Bluetooth and bonds with it."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the flow."""
        self._address: str | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a machine found by Home Assistant."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self.context["title_placeholders"] = {"name": TITLE}
        return await self.async_step_pair()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick a machine."""
        if user_input is not None:
            self._address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(self._address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self.async_step_pair()

        configured = self._async_current_ids(include_ignore=False)
        found = {
            info.address: f"{info.name} ({info.address})"
            for info in async_discovered_service_info(self.hass, connectable=True)
            if (SERVICE_UUID in info.service_uuids or info.name == LOCAL_NAME)
            and info.address not in configured
        }
        if not found:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(found)}),
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the pairing steps, then check that the machine answers."""
        errors: dict[str, str] = {}
        if user_input is not None:
            assert self._address is not None
            try:
                await self._async_test(self._address)
            except ReveilCafeError as err:
                _LOGGER.debug("Pairing failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=TITLE, data={CONF_ADDRESS: self._address}
                )
        return self.async_show_form(step_id="pair", errors=errors)

    async def _async_test(self, address: str) -> None:
        device = async_ble_device_from_address(self.hass, address, connectable=True)
        if device is None:
            raise ReveilCafeError("machine not in range of a Bluetooth adapter")
        client = ReveilCafeClient()
        try:
            await client.connect(device)
            await client.refresh()
        finally:
            await client.disconnect()
