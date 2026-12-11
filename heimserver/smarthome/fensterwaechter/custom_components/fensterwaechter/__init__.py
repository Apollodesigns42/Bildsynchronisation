"""Fensterwächter: Heizung und Klimaanlage bei offenem Fenster pausieren."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import CoreState, Event, HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .room import Manager

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SWITCH]

type FensterConfigEntry = ConfigEntry[Manager]


async def async_setup_entry(hass: HomeAssistant, entry: FensterConfigEntry) -> bool:
    manager = Manager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if hass.state is CoreState.running:
        manager.async_start()
    else:
        # Erst starten, wenn alle Geräte geladen sind
        async def _started(_event: Event) -> None:
            manager.async_start()

        entry.async_on_unload(hass.bus.async_listen_once("homeassistant_started", _started))

    async def _on_stop(_event: Event) -> None:
        await manager.async_stop()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _on_stop))
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: FensterConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FensterConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: FensterConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
