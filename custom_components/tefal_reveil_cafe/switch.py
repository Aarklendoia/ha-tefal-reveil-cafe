"""Switch that starts and stops the machine."""

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ReveilCafeConfigEntry
from .entity import ReveilCafeEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ReveilCafeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch."""
    async_add_entities(
        [
            ReveilCafeSwitch(
                entry.runtime_data,
                SwitchEntityDescription(key="coffee", translation_key="coffee"),
            )
        ]
    )


class ReveilCafeSwitch(ReveilCafeEntity, SwitchEntity):
    """Brewing or keeping warm is on."""

    @property
    def is_on(self) -> bool:
        """Return the state reported by the machine."""
        return self.coordinator.data.state.is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start brewing."""
        await self.coordinator.async_execute(self.coordinator.client.start)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the machine, unless it already stopped by itself."""
        if not self.is_on:
            return
        await self.coordinator.async_execute(
            self.coordinator.client.stop, accept_refusal_if_off=True
        )
