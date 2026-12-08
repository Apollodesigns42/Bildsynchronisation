"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .hub import Hub, Miner


def miner_device(miner: Miner) -> DeviceInfo:
    info = miner.info or {}
    return DeviceInfo(
        identifiers={(DOMAIN, miner.sid)},
        name=miner.name,
        manufacturer="AxeOS",
        model=str(info.get("ASICModel") or "Miner"),
        sw_version=str(info.get("version") or "") or None,
        configuration_url=f"http://{miner.host}/",
    )


def total_device(entry_id: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)}, name="Mining gesamt",
        manufacturer="Mining-Monitor", model="Summe",
    )


class MiningEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: Hub, key: str, device: DeviceInfo, unique_id: str) -> None:
        self._hub = hub
        self._attr_translation_key = key
        self._attr_device_info = device
        self._attr_unique_id = unique_id

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._hub.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()
