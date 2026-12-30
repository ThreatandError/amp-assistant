"""Polling coordinator for CubeCoders AMP."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AmpAuthError, AmpClient, AmpData, AmpError, AmpInstance
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)
CONTROLLER = "controller"
# Uptime is relative, so the computed start time wobbles between polls.
START_TOLERANCE = timedelta(seconds=30)

type AmpConfigEntry = ConfigEntry[AmpCoordinator]


class AmpCoordinator(DataUpdateCoordinator[AmpData]):
    """Fetches all AMP data in one go."""

    config_entry: AmpConfigEntry
    # Set during setup, before any entity is created.
    controller_device_id: str

    def __init__(
        self, hass: HomeAssistant, entry: AmpConfigEntry, client: AmpClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        # Start times, by instance ID or CONTROLLER.
        self.started_at: dict[str, datetime] = {}

    async def async_command(
        self,
        instance: AmpInstance,
        command: Callable[[AmpInstance], Awaitable[None]],
    ) -> None:
        """Run a command on an instance, then refresh its state."""
        try:
            await command(instance)
        except AmpAuthError as err:
            raise HomeAssistantError(
                f"{instance.name}: this AMP user may not log in to the instance"
            ) from err
        except AmpError as err:
            raise HomeAssistantError(f"{instance.name}: {err}") from err
        finally:
            await self.async_request_refresh()

    async def _async_update_data(self) -> AmpData:
        try:
            data = await self.client.fetch()
        except AmpAuthError as err:
            raise ConfigEntryAuthFailed("AMP rejected the login") from err
        except AmpError as err:
            raise UpdateFailed(f"Could not update from AMP: {err}") from err

        uptimes = {key: item.status.uptime for key, item in data.instances.items()}
        uptimes[CONTROLLER] = data.controller.uptime
        now = dt_util.utcnow().replace(microsecond=0)
        started_at = {}
        for key, uptime in uptimes.items():
            if uptime is None:
                continue
            start = now - uptime
            previous = self.started_at.get(key)
            if previous and abs(start - previous) <= START_TOLERANCE:
                start = previous
            started_at[key] = start
        self.started_at = started_at
        return data
