"""Binary sensors for CubeCoders AMP."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AmpConfigEntry
from .entity import AmpInstanceEntity, add_instance_entities

PARALLEL_UPDATES = 0

RUNNING = BinarySensorEntityDescription(
    key="running", device_class=BinarySensorDeviceClass.RUNNING
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AmpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    add_instance_entities(
        entry,
        async_add_entities,
        lambda instance: [AmpRunningSensor(entry.runtime_data, RUNNING, instance)],
    )


class AmpRunningSensor(AmpInstanceEntity, BinarySensorEntity):
    """Whether the application in an instance is up and ready."""

    @property
    def is_on(self) -> bool:
        """Return if the application is ready."""
        return self.instance.status.state == "ready"
