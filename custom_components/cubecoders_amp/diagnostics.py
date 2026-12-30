"""Diagnostics for CubeCoders AMP."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import AmpConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AmpConfigEntry
) -> dict[str, Any]:
    """Return diagnostics without credentials, address or player names."""
    data = asdict(entry.runtime_data.data)
    for item in (data["controller"], *(i["status"] for i in data["instances"].values())):
        item["uptime"] = str(item["uptime"])
    return {
        "entry": async_redact_data(
            dict(entry.data), {CONF_URL, CONF_USERNAME, CONF_PASSWORD}
        ),
        "last_update_success": entry.runtime_data.last_update_success,
        "data": async_redact_data(data, {"player_names"}),
    }
