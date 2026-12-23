"""Base entity for the Tefal Réveil Café integration."""

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import ReveilCafeCoordinator


class ReveilCafeEntity(CoordinatorEntity[ReveilCafeCoordinator]):
    """Common device information."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ReveilCafeCoordinator, description: EntityDescription
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            manufacturer="Tefal",
            model="Réveil Café",
            name=coordinator.config_entry.title,
        )
