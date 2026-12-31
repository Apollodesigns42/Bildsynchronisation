"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_FRSI,
    CONF_HUMIDITY,
    CONF_OUTDOOR_HUMIDITY,
    CONF_OUTDOOR_TEMP,
    CONF_TEMP,
    CONF_WINDOWS,
    DEFAULT_FRSI,
    DOMAIN,
    SUBENTRY_TYPE,
)


def _sensor(device_class: str) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(domain="sensor", device_class=device_class))


def _settings_schema(values: dict[str, Any]) -> vol.Schema:
    hum = values.get(CONF_OUTDOOR_HUMIDITY)
    return vol.Schema({
        vol.Required(CONF_OUTDOOR_TEMP, default=values.get(CONF_OUTDOOR_TEMP, vol.UNDEFINED)):
            _sensor("temperature"),
        vol.Optional(CONF_OUTDOOR_HUMIDITY, description={"suggested_value": hum} if hum else None):
            _sensor("humidity"),
    })


def _room_schema(values: dict[str, Any]) -> vol.Schema:
    windows = values.get(CONF_WINDOWS)
    return vol.Schema({
        vol.Required(CONF_NAME, default=values.get(CONF_NAME, "")): TextSelector(),
        vol.Required(CONF_TEMP, default=values.get(CONF_TEMP, vol.UNDEFINED)): _sensor("temperature"),
        vol.Required(CONF_HUMIDITY, default=values.get(CONF_HUMIDITY, vol.UNDEFINED)): _sensor("humidity"),
        vol.Optional(CONF_WINDOWS, description={"suggested_value": windows} if windows else None):
            EntitySelector(EntitySelectorConfig(domain="binary_sensor", multiple=True)),
        vol.Required(CONF_FRSI, default=values.get(CONF_FRSI, DEFAULT_FRSI)): NumberSelector(
            NumberSelectorConfig(min=0.5, max=0.95, step=0.01, mode=NumberSelectorMode.BOX)
        ),
    })


class SchimmelConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Schimmelwächter", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_settings_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SchimmelOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE: RaumSubentryFlow}


class SchimmelOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_settings_schema(dict(self.config_entry.options))
        )


class RaumSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or "Raum"
            return self.async_create_entry(title=name, data=user_input)
        return self.async_show_form(step_id="user", data_schema=_room_schema({}))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or subentry.title
            return self.async_update_and_abort(self._get_entry(), subentry, title=name, data=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_room_schema({CONF_NAME: subentry.title, **subentry.data}),
        )
