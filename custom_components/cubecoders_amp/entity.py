"""Shared entity code for CubeCoders AMP."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.const import CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import AmpInstance
from .const import DOMAIN
from .coordinator import AmpConfigEntry, AmpCoordinator


def controller_device_info(entry: AmpConfigEntry) -> DeviceInfo:
    """Describe the controller device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        entry_type=DeviceEntryType.SERVICE,
        manufacturer="CubeCoders",
        model="AMP controller",
        name="AMP",
        configuration_url=entry.data[CONF_URL],
    )


class AmpControllerEntity(CoordinatorEntity[AmpCoordinator]):
    """An entity of the AMP controller."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: AmpCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = controller_device_info(entry)


class AmpInstanceEntity(CoordinatorEntity[AmpCoordinator]):
    """An entity of one AMP instance."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: AmpCoordinator,
        description: EntityDescription,
        instance: AmpInstance,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._instance_id = instance.id
        self._attr_unique_id = f"{instance.id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, instance.id)},
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="CubeCoders",
            model=instance.module,
            name=instance.name,
            sw_version=instance.version,
            configuration_url=entry.data[CONF_URL],
            via_device_id=coordinator.controller_device_id,
        )

    @property
    def instance(self) -> AmpInstance:
        """Return the current data of the instance."""
        return self.coordinator.data.instances[self._instance_id]

    @property
    def available(self) -> bool:
        """Return if the instance still exists in AMP."""
        return (
            super().available and self._instance_id in self.coordinator.data.instances
        )


@callback
def add_instance_entities(
    entry: AmpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[AmpInstance], Iterable[Entity]],
) -> None:
    """Add entities now, and later for new instances and new readings."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = [
            entity
            for instance in coordinator.data.instances.values()
            for entity in create(instance)
            if entity.unique_id not in known
        ]
        if new:
            known.update(entity.unique_id for entity in new if entity.unique_id)
            async_add_entities(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
