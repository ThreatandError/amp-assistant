"""Buttons for CubeCoders AMP."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import AmpClient, AmpInstance
from .coordinator import AmpConfigEntry
from .entity import AmpInstanceEntity, add_instance_entities

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AmpButtonDescription(ButtonEntityDescription):
    """Describes a button of an instance."""

    press_fn: Callable[[AmpClient, AmpInstance], Awaitable[None]]
    needs_instance: bool = True


BUTTONS = (
    AmpButtonDescription(
        key="start",
        translation_key="start",
        press_fn=lambda client, instance: client.start(instance),
        # Also starts the AMP instance itself.
        needs_instance=False,
    ),
    AmpButtonDescription(
        key="stop",
        translation_key="stop",
        press_fn=lambda client, instance: client.stop(instance),
    ),
    AmpButtonDescription(
        key="restart",
        device_class=ButtonDeviceClass.RESTART,
        press_fn=lambda client, instance: client.restart(instance),
    ),
    AmpButtonDescription(
        key="update",
        translation_key="update",
        press_fn=lambda client, instance: client.update(instance),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AmpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    add_instance_entities(
        entry,
        async_add_entities,
        lambda instance: [
            AmpButton(entry.runtime_data, description, instance)
            for description in BUTTONS
        ],
    )


class AmpButton(AmpInstanceEntity, ButtonEntity):
    """A button that controls a game server."""

    entity_description: AmpButtonDescription

    @property
    def available(self) -> bool:
        """Return if AMP can carry out the command."""
        return super().available and (
            self.instance.running or not self.entity_description.needs_instance
        )

    async def async_press(self) -> None:
        """Send the command."""
        await self.coordinator.async_command(
            self.instance,
            lambda instance: self.entity_description.press_fn(
                self.coordinator.client, instance
            ),
        )
