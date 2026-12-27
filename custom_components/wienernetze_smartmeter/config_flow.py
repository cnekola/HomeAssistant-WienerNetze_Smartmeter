"""Einrichtung über die Oberfläche."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.helpers import selector

from .api import ApiAuthError, ApiError, create_client
from .const import (
    AUTH_API,
    AUTH_PORTAL,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_BUSINESS_PARTNER,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_MANUAL_ZAEHLPUNKT,
    CONF_PASSWORD,
    CONF_PV_ENTITY,
    CONF_REFERENCE_ENTITY,
    CONF_USERNAME,
    CONF_ZAEHLPUNKT,
    DEFAULT_REFERENCE_ENTITY,
    DOMAIN,
)

_ENERGY_ENTITY = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor", device_class="energy")
)


_LOGGER = logging.getLogger(__name__)


class WnConfigFlow(ConfigFlow, domain=DOMAIN):
    """Schritt 1: Zugang. Schritt 2: Zählpunkt und Vergleichssensoren."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._meter_points: list[str] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user", menu_options=[AUTH_PORTAL, AUTH_API]
        )

    async def async_step_portal(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Anmeldung mit Benutzer und Passwort des Smart Meter-Webportals."""
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_BUSINESS_PARTNER, default=""): str,
                vol.Optional(CONF_MANUAL_ZAEHLPUNKT, default=""): str,
            }
        )
        return await self._async_try_connect(AUTH_PORTAL, "portal", schema, user_input)

    async def async_step_api(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Zugang über die offizielle API (Client-ID, Secret, API-Key)."""
        schema = vol.Schema(
            {
                vol.Required(CONF_CLIENT_ID): str,
                vol.Required(CONF_CLIENT_SECRET): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_API_KEY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return await self._async_try_connect(AUTH_API, "api", schema, user_input)

    async def _async_try_connect(
        self,
        mode: str,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = {CONF_AUTH_MODE: mode, **user_input}
            try:
                client = create_client(self.hass, self._data)
                points = await client.async_get_meter_points()
            except ApiAuthError as err:
                _LOGGER.warning("Wiener Netze: Anmeldung abgelehnt: %s", err)
                errors["base"] = "invalid_auth"
            except ApiError as err:
                _LOGGER.warning("Wiener Netze: Verbindung fehlgeschlagen: %s", err)
                errors["base"] = "cannot_connect"
            else:
                self._meter_points = [p.zaehlpunkt for p in points]
                if not self._meter_points:
                    errors["base"] = "no_meter_points"
                else:
                    return await self.async_step_meter()
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_meter(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            data = {**self._data, **user_input}
            await self.async_set_unique_id(data[CONF_ZAEHLPUNKT])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="Wiener Netze Smart Meter", data=data)

        schema = vol.Schema(
            {
                vol.Required(CONF_ZAEHLPUNKT, default=self._meter_points[0]): vol.In(
                    self._meter_points
                ),
                vol.Required(
                    CONF_REFERENCE_ENTITY, default=DEFAULT_REFERENCE_ENTITY
                ): _ENERGY_ENTITY,
                vol.Optional(CONF_PV_ENTITY): _ENERGY_ENTITY,
            }
        )
        return self.async_show_form(step_id="meter", data_schema=schema)

    @staticmethod
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return WnOptionsFlow()


class WnOptionsFlow(OptionsFlow):
    """Vergleichssensoren später ändern."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        data = {**self.config_entry.data, **self.config_entry.options}
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_REFERENCE_ENTITY,
                    default=data.get(CONF_REFERENCE_ENTITY, DEFAULT_REFERENCE_ENTITY),
                ): _ENERGY_ENTITY,
                vol.Optional(
                    CONF_PV_ENTITY,
                    description={"suggested_value": data.get(CONF_PV_ENTITY)},
                ): _ENERGY_ENTITY,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
