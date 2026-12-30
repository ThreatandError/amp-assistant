"""Actions for CubeCoders AMP."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.service import async_register_admin_service

from .api import AmpInstance
from .const import DOMAIN
from .coordinator import AmpCoordinator

SERVICE_SEND_CONSOLE_MESSAGE = "send_console_message"
ATTR_MESSAGE = "message"

SEND_CONSOLE_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): vol.All(
            cv.ensure_list, [cv.string], vol.Length(min=1)
        ),
        vol.Required(ATTR_MESSAGE): cv.string,
    }
)


@callback
def _find_instance(
    hass: HomeAssistant, device_id: str
) -> tuple[AmpCoordinator, AmpInstance]:
    device = dr.async_get(hass).async_get(device_id)
    if device is not None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            for instance in entry.runtime_data.data.instances.values():
                if (DOMAIN, instance.id) in device.identifiers:
                    return entry.runtime_data, instance
    raise ServiceValidationError(f"Device {device_id} is not an available AMP server")


async def _send_console_message(call: ServiceCall) -> None:
    message = call.data[ATTR_MESSAGE].strip()
    # A line break would smuggle in a second command.
    if len(message.splitlines()) != 1:
        raise ServiceValidationError("The message must be exactly one line of text")
    # Look all servers up first, so that a wrong one means nothing is sent.
    servers = [
        _find_instance(call.hass, device_id)
        for device_id in dict.fromkeys(call.data[ATTR_DEVICE_ID])
    ]
    errors = []
    for coordinator, instance in servers:
        try:
            await coordinator.async_command(
                instance,
                lambda item, client=coordinator.client: client.send_console_message(
                    item, message
                ),
            )
        except HomeAssistantError as err:
            errors.append(str(err))
    if errors:
        raise HomeAssistantError("; ".join(errors))


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    # Console access can be as powerful as being the server's operator.
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SEND_CONSOLE_MESSAGE,
        _send_console_message,
        SEND_CONSOLE_MESSAGE_SCHEMA,
    )
