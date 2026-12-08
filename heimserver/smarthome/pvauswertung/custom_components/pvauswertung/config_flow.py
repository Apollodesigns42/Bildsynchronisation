"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import (
    CONF_CAPACITY,
    CONF_CHARGE,
    CONF_DISCHARGE,
    CONF_EXPORT,
    CONF_FEED_IN,
    CONF_IMPORT,
    CONF_KWP1,
    CONF_KWP2,
    CONF_PRICE,
    CONF_PRODUCTION,
    CONF_SOC,
    CONF_STRING1,
    CONF_STRING2,
    DEFAULT_CAPACITY,
    DEFAULT_FEED_IN,
    DEFAULT_KWP,
    DEFAULT_PRICE,
    DOMAIN,
)


def _number(minimum: float, maximum: float, step: float, unit: str) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum, max=maximum, step=step, mode=NumberSelectorMode.BOX,
            unit_of_measurement=unit,
        )
    )


def _entity(key: str, values: dict[str, Any], required: bool = False) -> vol.Marker:
    value = values.get(key)
    if required:
        return vol.Required(key, default=value) if value else vol.Required(key)
    return vol.Optional(key, description={"suggested_value": value} if value else None)


def _schema(values: dict[str, Any]) -> vol.Schema:
    energy = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="energy"))
    power = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="power"))
    soc = EntitySelector(EntitySelectorConfig(domain="sensor"))
    return vol.Schema(
        {
            _entity(CONF_PRODUCTION, values, True): energy,
            _entity(CONF_IMPORT, values, True): energy,
            _entity(CONF_EXPORT, values, True): energy,
            _entity(CONF_CHARGE, values): energy,
            _entity(CONF_DISCHARGE, values): energy,
            _entity(CONF_SOC, values): soc,
            vol.Required(
                CONF_CAPACITY, default=values.get(CONF_CAPACITY, DEFAULT_CAPACITY)
            ): _number(0.5, 200, 0.1, "kWh"),
            _entity(CONF_STRING1, values): power,
            vol.Required(CONF_KWP1, default=values.get(CONF_KWP1, DEFAULT_KWP)): _number(
                0.1, 100, 0.01, "kWp"
            ),
            _entity(CONF_STRING2, values): power,
            vol.Required(CONF_KWP2, default=values.get(CONF_KWP2, DEFAULT_KWP)): _number(
                0.1, 100, 0.01, "kWp"
            ),
            vol.Required(CONF_PRICE, default=values.get(CONF_PRICE, DEFAULT_PRICE)): _number(
                0, 5, 0.001, "€/kWh"
            ),
            vol.Required(CONF_FEED_IN, default=values.get(CONF_FEED_IN, DEFAULT_FEED_IN)): _number(
                0, 1, 0.001, "€/kWh"
            ),
        }
    )


class PvAuswertungConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="PV-Auswertung", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PvAuswertungOptionsFlow()


class PvAuswertungOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema(dict(self.config_entry.options))
        )
