"""Sensors for CubeCoders AMP."""

from __future__ import annotations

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
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import APP_STATES, STATE_OFFLINE, AmpInstance
from .coordinator import CONTROLLER, AmpConfigEntry, AmpCoordinator
from .entity import AmpControllerEntity, AmpInstanceEntity, add_instance_entities

PARALLEL_UPDATES = 0

type Value = str | int | float | datetime | None


@dataclass(frozen=True, kw_only=True)
class AmpControllerSensorDescription(SensorEntityDescription):
    """Describes a sensor of the controller."""

    value_fn: Callable[[AmpCoordinator], Value]


@dataclass(frozen=True, kw_only=True)
class AmpInstanceSensorDescription(SensorEntityDescription):
    """Describes a sensor of an instance."""

    value_fn: Callable[[AmpCoordinator, AmpInstance], Value]
    exists_fn: Callable[[AmpInstance], bool] = lambda _: True


CPU = {
    "key": "cpu",
    "translation_key": "cpu",
    "native_unit_of_measurement": PERCENTAGE,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
MEMORY = {
    "key": "memory",
    "translation_key": "memory",
    "device_class": SensorDeviceClass.DATA_SIZE,
    "native_unit_of_measurement": UnitOfInformation.MEBIBYTES,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
UPTIME = {
    "key": "uptime",
    "translation_key": "uptime",
    "device_class": SensorDeviceClass.TIMESTAMP,
}

CONTROLLER_SENSORS = (
    AmpControllerSensorDescription(
        **CPU, value_fn=lambda coordinator: coordinator.data.controller.cpu
    ),
    AmpControllerSensorDescription(
        **MEMORY, value_fn=lambda coordinator: coordinator.data.controller.memory_mb
    ),
    AmpControllerSensorDescription(
        **UPTIME, value_fn=lambda coordinator: coordinator.started_at.get(CONTROLLER)
    ),
    AmpControllerSensorDescription(
        key="total_players",
        translation_key="total_players",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator: sum(
            item.status.players or 0 for item in coordinator.data.instances.values()
        ),
    ),
    AmpControllerSensorDescription(
        key="servers_running",
        translation_key="servers_running",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator: sum(
            item.status.state == "ready"
            for item in coordinator.data.instances.values()
        ),
    ),
)

PLAYERS = AmpInstanceSensorDescription(
    key="players",
    translation_key="players",
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda _, instance: instance.status.players,
)

INSTANCE_SENSORS = (
    AmpInstanceSensorDescription(
        key="state",
        translation_key="state",
        device_class=SensorDeviceClass.ENUM,
        options=[STATE_OFFLINE, *APP_STATES.values()],
        value_fn=lambda _, instance: instance.status.state,
    ),
    AmpInstanceSensorDescription(
        key="max_players",
        translation_key="max_players",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _, instance: instance.status.max_players,
    ),
    AmpInstanceSensorDescription(
        **CPU, value_fn=lambda _, instance: instance.status.cpu
    ),
    AmpInstanceSensorDescription(
        **MEMORY, value_fn=lambda _, instance: instance.status.memory_mb
    ),
    AmpInstanceSensorDescription(
        **UPTIME,
        value_fn=lambda coordinator, instance: coordinator.started_at.get(instance.id),
    ),
    AmpInstanceSensorDescription(
        key="tps",
        translation_key="tps",
        native_unit_of_measurement="TPS",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda _, instance: instance.status.tps,
        # Only some applications report this.
        exists_fn=lambda instance: instance.status.tps is not None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AmpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        AmpControllerSensor(coordinator, description)
        for description in CONTROLLER_SENSORS
    )

    def create(instance: AmpInstance) -> list[AmpInstanceSensor]:
        return [
            AmpPlayersSensor(coordinator, PLAYERS, instance),
            *(
                AmpInstanceSensor(coordinator, description, instance)
                for description in INSTANCE_SENSORS
                if description.exists_fn(instance)
            ),
        ]

    add_instance_entities(entry, async_add_entities, create)


class AmpControllerSensor(AmpControllerEntity, SensorEntity):
    """A sensor of the AMP controller."""

    entity_description: AmpControllerSensorDescription

    @property
    def native_value(self) -> Value:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator)


class AmpInstanceSensor(AmpInstanceEntity, SensorEntity):
    """A sensor of an AMP instance."""

    entity_description: AmpInstanceSensorDescription

    @property
    def native_value(self) -> Value:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator, self.instance)


class AmpPlayersSensor(AmpInstanceSensor):
    """The number of connected players, with their names as an attribute."""

    _unrecorded_attributes = frozenset({"players"})

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the player names, when AMP lets us see them."""
        if self.instance.player_names is None:
            return None
        return {"players": self.instance.player_names}
