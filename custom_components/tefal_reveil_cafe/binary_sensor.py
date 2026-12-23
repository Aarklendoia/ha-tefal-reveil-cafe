"""Binary sensor telling when descaling is due."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DESCALING_AFTER_CYCLES
from .coordinator import ReveilCafeConfigEntry
from .entity import ReveilCafeEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ReveilCafeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensor."""
    async_add_entities(
        [
            ReveilCafeDescalingSensor(
                entry.runtime_data,
                BinarySensorEntityDescription(
                    key="descaling",
                    translation_key="descaling",
                    device_class=BinarySensorDeviceClass.PROBLEM,
                ),
            )
        ]
    )


class ReveilCafeDescalingSensor(ReveilCafeEntity, BinarySensorEntity):
    """On when the counter exceeds the threshold of the original app."""

    @property
    def is_on(self) -> bool:
        """Return whether descaling is due."""
        cycles = self.coordinator.data.state.cycles_since_descaling
        return cycles > DESCALING_AFTER_CYCLES
