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
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_CLIMATES,
    CONF_CLOSE_DELAY,
    CONF_DROP,
    CONF_DROP_MINUTES,
    CONF_MAX_PAUSE,
    CONF_OPEN_DELAY,
    CONF_TEMPERATURE,
    CONF_USE_TEMPERATURE,
    CONF_WINDOWS,
    DEFAULT_CLOSE_DELAY,
    DEFAULT_DROP,
    DEFAULT_DROP_MINUTES,
    DEFAULT_MAX_PAUSE,
    DEFAULT_OPEN_DELAY,
    DOMAIN,
    SUBENTRY_TYPE,
)


def _number(minimum: float, maximum: float, step: float, unit: str) -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=minimum, max=maximum, step=step,
                                               mode=NumberSelectorMode.BOX, unit_of_measurement=unit))


def _settings(v: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_OPEN_DELAY, default=v.get(CONF_OPEN_DELAY, DEFAULT_OPEN_DELAY)): _number(0, 900, 5, "s"),
        vol.Required(CONF_CLOSE_DELAY, default=v.get(CONF_CLOSE_DELAY, DEFAULT_CLOSE_DELAY)): _number(0, 600, 5, "s"),
        vol.Required(CONF_DROP, default=v.get(CONF_DROP, DEFAULT_DROP)): _number(0.3, 5, 0.1, "K"),
        vol.Required(CONF_DROP_MINUTES, default=v.get(CONF_DROP_MINUTES, DEFAULT_DROP_MINUTES)): _number(2, 30, 1, "min"),
        vol.Required(CONF_MAX_PAUSE, default=v.get(CONF_MAX_PAUSE, DEFAULT_MAX_PAUSE)): _number(5, 180, 5, "min"),
    })


def _room(v: dict[str, Any]) -> vol.Schema:
    temp = v.get(CONF_TEMPERATURE)
    return vol.Schema({
        vol.Required(CONF_NAME, default=v.get(CONF_NAME, "")): TextSelector(),
        vol.Required(CONF_CLIMATES, default=v.get(CONF_CLIMATES, [])): EntitySelector(
            EntitySelectorConfig(domain="climate", multiple=True)
        ),
        vol.Optional(CONF_WINDOWS, default=v.get(CONF_WINDOWS, [])): EntitySelector(
            EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
        vol.Optional(CONF_TEMPERATURE, description={"suggested_value": temp} if temp else None): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="temperature")
        ),
        vol.Required(CONF_USE_TEMPERATURE, default=v.get(CONF_USE_TEMPERATURE, True)): BooleanSelector(),
    })


class FensterConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Fensterwächter", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_settings({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FensterOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE: RaumSubentryFlow}


class FensterOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_settings(dict(self.config_entry.options)))


class RaumSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or "Raum"
            return self.async_create_entry(title=name, data=user_input)
        return self.async_show_form(step_id="user", data_schema=_room({}))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        sub = self._get_reconfigure_subentry()
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or sub.title
            return self.async_update_and_abort(self._get_entry(), sub, title=name, data=user_input)
        return self.async_show_form(step_id="reconfigure", data_schema=_room({CONF_NAME: sub.title, **sub.data}))
