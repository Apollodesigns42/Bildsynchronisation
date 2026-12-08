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
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ADDRESS,
    CONF_HOST,
    CONF_POOL_API,
    CONF_PRICE,
    DEFAULT_POOL_API,
    DEFAULT_PRICE,
    DOMAIN,
    SUBENTRY_TYPE,
)


def _settings(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_POOL_API, default=values.get(CONF_POOL_API, DEFAULT_POOL_API)): TextSelector(),
            vol.Optional(CONF_ADDRESS, default=values.get(CONF_ADDRESS, "")): TextSelector(),
            vol.Required(CONF_PRICE, default=values.get(CONF_PRICE, DEFAULT_PRICE)): NumberSelector(
                NumberSelectorConfig(min=0, max=5, step=0.001, mode=NumberSelectorMode.BOX,
                                     unit_of_measurement="€/kWh")
            ),
        }
    )


def _miner(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=values.get(CONF_NAME, "")): TextSelector(),
            vol.Required(CONF_HOST, default=values.get(CONF_HOST, "")): TextSelector(),
        }
    )


class MiningConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Mining-Monitor", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_settings({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MiningOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE: MinerSubentryFlow}


class MiningOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_settings(dict(self.config_entry.options)))


class MinerSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or user_input[CONF_HOST]
            return self.async_create_entry(title=name, data=user_input)
        return self.async_show_form(step_id="user", data_schema=_miner({}))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            name = user_input.pop(CONF_NAME).strip() or subentry.title
            return self.async_update_and_abort(self._get_entry(), subentry, title=name, data=user_input)
        return self.async_show_form(
            step_id="reconfigure", data_schema=_miner({CONF_NAME: subentry.title, **subentry.data})
        )
