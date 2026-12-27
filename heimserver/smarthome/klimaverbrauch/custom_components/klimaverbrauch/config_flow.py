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
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_CLIMATE,
    CONF_COOL_BASE,
    CONF_CURRENT,
    CONF_DEFROST,
    CONF_FEED_IN,
    CONF_GRID,
    CONF_GRID_SIGN,
    CONF_HOUSE,
    CONF_PV,
    CONF_ENERGY,
    CONF_HEAT_BASE,
    CONF_INDOOR_TEMP,
    CONF_MULTISPLIT,
    CONF_OUTDOOR,
    CONF_POWER_FACTOR,
    CONF_PRICE,
    CONF_PUMP,
    CONF_ROOM_TEMP,
    CONF_SYSTEM_CURRENT,
    CONF_SYSTEM_ENERGY,
    CONF_VOLTAGE,
    DEFAULT_COOL_BASE,
    DEFAULT_FEED_IN,
    GRID_EXPORT_POSITIVE,
    GRID_IMPORT_POSITIVE,
    DEFAULT_HEAT_BASE,
    DEFAULT_INDOOR_TEMP,
    DEFAULT_POWER_FACTOR,
    DEFAULT_PRICE,
    DEFAULT_VOLTAGE,
    DOMAIN,
    SUBENTRY_TYPE,
)


def _number(minimum: float, maximum: float, step: float, unit: str | None = None) -> NumberSelector:
    config = NumberSelectorConfig(min=minimum, max=maximum, step=step, mode=NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


def _optional_entity(key: str, values: dict[str, Any]) -> vol.Optional:
    value = values.get(key)
    return vol.Optional(key, description={"suggested_value": value} if value else None)


def _settings_schema(values: dict[str, Any]) -> vol.Schema:
    outdoor = values.get(CONF_OUTDOOR)
    power = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="power"))
    return vol.Schema(
        {
            vol.Optional(
                CONF_OUTDOOR, description={"suggested_value": outdoor} if outdoor else None
            ): EntitySelector(EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Required(
                CONF_MULTISPLIT, default=values.get(CONF_MULTISPLIT, False)
            ): BooleanSelector(),
            _optional_entity(CONF_SYSTEM_ENERGY, values): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="energy")
            ),
            _optional_entity(CONF_SYSTEM_CURRENT, values): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="current")
            ),
            vol.Required(CONF_PRICE, default=values.get(CONF_PRICE, DEFAULT_PRICE)): _number(
                0, 5, 0.001, "€/kWh"
            ),
            vol.Required(
                CONF_HEAT_BASE, default=values.get(CONF_HEAT_BASE, DEFAULT_HEAT_BASE)
            ): _number(0, 25, 0.5, "°C"),
            vol.Required(
                CONF_COOL_BASE, default=values.get(CONF_COOL_BASE, DEFAULT_COOL_BASE)
            ): _number(15, 35, 0.5, "°C"),
            vol.Required(
                CONF_INDOOR_TEMP, default=values.get(CONF_INDOOR_TEMP, DEFAULT_INDOOR_TEMP)
            ): _number(15, 30, 0.5, "°C"),
            vol.Required(
                CONF_VOLTAGE, default=values.get(CONF_VOLTAGE, DEFAULT_VOLTAGE)
            ): _number(100, 400, 1, "V"),
            vol.Required(
                CONF_POWER_FACTOR, default=values.get(CONF_POWER_FACTOR, DEFAULT_POWER_FACTOR)
            ): _number(0.5, 1, 0.01),
            _optional_entity(CONF_DEFROST, values): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor")
            ),
            _optional_entity(CONF_GRID, values): power,
            vol.Required(
                CONF_GRID_SIGN, default=values.get(CONF_GRID_SIGN, GRID_IMPORT_POSITIVE)
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[GRID_IMPORT_POSITIVE, GRID_EXPORT_POSITIVE],
                    translation_key=CONF_GRID_SIGN,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            _optional_entity(CONF_HOUSE, values): power,
            _optional_entity(CONF_PV, values): power,
            vol.Required(CONF_FEED_IN, default=values.get(CONF_FEED_IN, DEFAULT_FEED_IN)): _number(
                0, 1, 0.001, "€/kWh"
            ),
        }
    )


def _unit_schema(values: dict[str, Any]) -> vol.Schema:
    current = values.get(CONF_CURRENT)
    climate = values.get(CONF_CLIMATE)
    room = values.get(CONF_ROOM_TEMP)
    pump = values.get(CONF_PUMP)
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=values.get(CONF_NAME, "")): TextSelector(),
            _optional_entity(CONF_ENERGY, values): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="energy")
            ),
            vol.Optional(
                CONF_CURRENT, description={"suggested_value": current} if current else None
            ): EntitySelector(EntitySelectorConfig(domain="sensor", device_class="current")),
            vol.Optional(
                CONF_CLIMATE, description={"suggested_value": climate} if climate else None
            ): EntitySelector(EntitySelectorConfig(domain="climate")),
            vol.Optional(
                CONF_ROOM_TEMP, description={"suggested_value": room} if room else None
            ): EntitySelector(EntitySelectorConfig(domain="sensor", device_class="temperature")),
            vol.Optional(
                CONF_PUMP, description={"suggested_value": pump} if pump else None
            ): EntitySelector(EntitySelectorConfig(domain=["sensor", "binary_sensor", "switch"])),
        }
    )


class KlimaverbrauchConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Klima-Verbrauch", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_settings_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return KlimaverbrauchOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE: KlimaanlageSubentryFlow}


class KlimaverbrauchOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_settings_schema(dict(self.config_entry.options))
        )


class KlimaanlageSubentryFlow(ConfigSubentryFlow):
    def _errors(self, user_input: dict[str, Any]) -> dict[str, str]:
        # Ohne Zähler des Außengeräts braucht jede Anlage ihren eigenen Energiezähler.
        if not user_input.get(CONF_ENERGY) and not self._get_entry().options.get(CONF_SYSTEM_ENERGY):
            return {CONF_ENERGY: "energy_required"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._errors(user_input)
            if not errors:
                name = user_input.pop(CONF_NAME).strip() or "Klimaanlage"
                return self.async_create_entry(title=name, data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=_unit_schema(user_input or {}), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._errors(user_input)
            if not errors:
                name = user_input.pop(CONF_NAME).strip() or subentry.title
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=name, data=user_input
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_unit_schema(user_input or {CONF_NAME: subentry.title, **subentry.data}),
            errors=errors,
        )
