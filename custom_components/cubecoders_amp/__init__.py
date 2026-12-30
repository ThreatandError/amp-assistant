"""The CubeCoders AMP integration."""

from __future__ import annotations

from homeassistant.const import (
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from .api import AmpClient
from .const import DOMAIN
from .coordinator import AmpConfigEntry, AmpCoordinator
from .entity import controller_device_info
from .services import async_setup_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AmpConfigEntry) -> bool:
    """Set up AMP from a config entry."""
    client = AmpClient(
        async_get_clientsession(hass, verify_ssl=entry.data[CONF_VERIFY_SSL]),
        entry.data[CONF_URL],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    entry.async_on_unload(client.close)
    coordinator = AmpCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    # Instance devices refer to the controller device, so it has to exist first.
    coordinator.controller_device_id = (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=entry.entry_id, **controller_device_info(entry)
        )
        .id
    )
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AmpConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: AmpConfigEntry, device: DeviceEntry
) -> bool:
    """Allow deleting devices of instances that no longer exist in AMP."""
    current = {entry.entry_id, *entry.runtime_data.data.instances}
    return not any(
        domain == DOMAIN and identifier in current
        for domain, identifier in device.identifiers
    )
