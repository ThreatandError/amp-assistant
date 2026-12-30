"""Config flow for CubeCoders AMP."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import (
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    AmpAuthError,
    AmpCertificateError,
    AmpClient,
    AmpConnectionError,
    AmpError,
    AmpPermissionError,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
CREDENTIALS = {
    vol.Required(CONF_USERNAME): str,
    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
}
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): str,
        **CREDENTIALS,
        vol.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)
REAUTH_SCHEMA = vol.Schema(CREDENTIALS)


def normalize_url(value: str) -> str:
    """Reduce user input to scheme, host, port and path. Raises ValueError."""
    value = value.strip()
    if "://" not in value:
        value = f"http://{value}"
    url = URL(value)
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("Not an HTTP URL")
    return str(url.with_user(None).with_query(None).with_fragment(None)).rstrip("/")


class AmpConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for AMP."""

    VERSION = 1

    async def _validate(self, data: Mapping[str, Any]) -> dict[str, str]:
        client = AmpClient(
            async_get_clientsession(self.hass, verify_ssl=data[CONF_VERIFY_SSL]),
            data[CONF_URL],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
        )
        try:
            await client.list_instances()
        except AmpAuthError:
            return {"base": "invalid_auth"}
        except AmpCertificateError:
            return {"base": "invalid_certificate"}
        except AmpConnectionError as err:
            _LOGGER.debug("Cannot connect to AMP: %s", err)
            return {"base": "cannot_connect"}
        except AmpPermissionError:
            return {"base": "missing_permission"}
        except AmpError as err:
            _LOGGER.warning("Unexpected answer from AMP: %s", err)
            return {"base": "not_a_controller"}
        finally:
            await client.close()
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the server and credentials."""
        return await self._async_server_step("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the server or credentials."""
        return await self._async_server_step("reconfigure", user_input)

    async def _async_server_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry() if step_id == "reconfigure" else None
        if user_input is not None:
            try:
                data = {**user_input, CONF_URL: normalize_url(user_input[CONF_URL])}
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                if entry is None or data[CONF_URL] != entry.data[CONF_URL]:
                    self._async_abort_entries_match({CONF_URL: data[CONF_URL]})
                errors = await self._validate(data)
                if not errors and entry:
                    return self.async_update_reload_and_abort(entry, data=data)
                if not errors:
                    return self.async_create_entry(
                        title=f"AMP ({URL(data[CONF_URL]).host})", data=data
                    )
        suggested = dict(user_input or (entry.data if entry else {}))
        suggested.pop(CONF_PASSWORD, None)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, suggested),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle rejected credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for new credentials."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            errors = await self._validate({**entry.data, **user_input})
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                REAUTH_SCHEMA, {CONF_USERNAME: entry.data[CONF_USERNAME]}
            ),
            errors=errors,
        )
