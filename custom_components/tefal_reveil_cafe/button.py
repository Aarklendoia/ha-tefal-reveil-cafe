"""Maintenance buttons."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .client import ReveilCafeClient
from .coordinator import ReveilCafeConfigEntry
from .entity import ReveilCafeEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class ReveilCafeButtonDescription(ButtonEntityDescription):
    """Describes a button."""

    press_fn: Callable[[ReveilCafeClient], Awaitable[None]]


BUTTONS = (
    ReveilCafeButtonDescription(
        key="sync_clock",
        translation_key="sync_clock",
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda client: client.set_clock(dt_util.now()),
    ),
    ReveilCafeButtonDescription(
        key="reset_descaling",
        translation_key="reset_descaling",
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda client: client.reset_descaling(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ReveilCafeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    async_add_entities(ReveilCafeButton(entry.runtime_data, item) for item in BUTTONS)


class ReveilCafeButton(ReveilCafeEntity, ButtonEntity):
    """A maintenance button."""

    entity_description: ReveilCafeButtonDescription

    async def async_press(self) -> None:
        """Send the command."""
        client = self.coordinator.client
        await self.coordinator.async_execute(
            lambda: self.entity_description.press_fn(client)
        )
