"""Sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import ReveilCafeConfigEntry, ReveilCafeData
from .entity import ReveilCafeEntity
from .protocol import Phase, next_start

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ReveilCafeSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value_fn: Callable[[ReveilCafeData], str | int | datetime | None]
    attr_fn: Callable[[ReveilCafeData], dict[str, Any]] | None = None


def _programs(data: ReveilCafeData) -> dict[str, Any]:
    """List the programmed starts, for cards: weekday 0 is Monday."""
    slots = sorted(
        data.programs, key=lambda slot: (slot.weekday, slot.hour, slot.minute)
    )
    return {
        "programs": [
            {
                "weekday": slot.weekday,
                "time": f"{slot.hour:02d}:{slot.minute:02d}",
                "one_shot": slot.one_shot,
            }
            for slot in slots
        ]
    }


SENSORS = (
    ReveilCafeSensorDescription(
        key="phase",
        translation_key="phase",
        device_class=SensorDeviceClass.ENUM,
        options=[phase.value for phase in Phase],
        value_fn=lambda data: data.state.phase.value,
    ),
    ReveilCafeSensorDescription(
        key="auto_off",
        translation_key="auto_off",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda data: data.state.auto_off_seconds,
    ),
    ReveilCafeSensorDescription(
        key="next_program",
        translation_key="next_program",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data: next_start(data.programs, dt_util.now()),
        attr_fn=_programs,
    ),
    ReveilCafeSensorDescription(
        key="cycles_since_descaling",
        translation_key="cycles_since_descaling",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.state.cycles_since_descaling,
    ),
    ReveilCafeSensorDescription(
        key="total_cycles",
        translation_key="total_cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.state.total_cycles,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ReveilCafeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_entities(ReveilCafeSensor(entry.runtime_data, item) for item in SENSORS)


class ReveilCafeSensor(ReveilCafeEntity, SensorEntity):
    """A value reported by the machine."""

    entity_description: ReveilCafeSensorDescription

    @property
    def native_value(self) -> str | int | datetime | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes, if the sensor has any."""
        if self.entity_description.attr_fn is None:
            return None
        return self.entity_description.attr_fn(self.coordinator.data)
