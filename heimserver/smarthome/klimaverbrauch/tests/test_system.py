"""Klima-Verbrauch 1.8: Zähler und Betriebsstrom des Außengeräts."""
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "klimaverbrauch"
SZ, KZ = "climate.schlafzimmer", "climate.kinderzimmer"


def _entry(options, units):
    return MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="Klima-Verbrauch", data={}, options=options,
        subentries_data=[
            ConfigSubentryData(data=d, subentry_type="klimaanlage", title=t, unique_id=None)
            for t, d in units
        ],
    )


async def _setup(hass, entry):
    hass.config.language = "de"
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def _sid(tracker, name):
    return next(s for s, u in tracker.units.items() if u["name"] == name)


async def _set(hass, entity, value, attrs=None):
    hass.states.async_set(entity, value, attrs or {})
    await hass.async_block_till_done()


SYSTEM_OPTS = {
    "multisplit": True, "price": 0.3, "heat_base": 15, "cool_base": 22, "indoor_temp": 21,
    "voltage": 230, "power_factor": 0.95, "grid_sign": "import_positive", "feed_in": 0.08,
    "system_energy_sensor": "sensor.aussen_energy_total",
    "system_current_sensor": "sensor.aussen_operating_current",
}
UNITS = [("Schlafzimmer", {"climate_entity": SZ}), ("Kinderzimmer", {"climate_entity": KZ})]


async def test_system_meter_split_and_once(hass: HomeAssistant):
    await _set(hass, SZ, "heat")
    await _set(hass, KZ, "heat")
    await _set(hass, "sensor.aussen_energy_total", "100.0")
    t = await _setup(hass, _entry(SYSTEM_OPTS, UNITS))
    sz, kz = _sid(t, "Schlafzimmer"), _sid(t, "Kinderzimmer")
    await _set(hass, "sensor.aussen_energy_total", "101.0")
    assert t.energy(None, "day") == 1.0
    assert t.energy(sz, "day") == 0.5 and t.energy(kz, "day") == 0.5
    # nur Kinderzimmer läuft
    await _set(hass, SZ, "off")
    await _set(hass, "sensor.aussen_energy_total", "102.0")
    assert t.energy(kz, "day") == 1.5 and t.energy(sz, "day") == 0.5
    # beide aus: Nachlauf geht an das zuletzt laufende
    await _set(hass, KZ, "off")
    await _set(hass, "sensor.aussen_energy_total", "102.25")
    assert t.energy(kz, "day") == 1.75
    assert t.counter() == 2.25


async def test_system_meter_reset_rebases(hass: HomeAssistant):
    await _set(hass, SZ, "heat")
    await _set(hass, KZ, "off")
    await _set(hass, "sensor.aussen_energy_total", "50.0")
    t = await _setup(hass, _entry(SYSTEM_OPTS, UNITS))
    await _set(hass, "sensor.aussen_energy_total", "0.0")   # neuer Zähler beginnt bei 0
    assert t.energy(None, "day") == 0.0
    await _set(hass, "sensor.aussen_energy_total", "0.5")
    assert t.energy(None, "day") == 0.5
    await _set(hass, "sensor.aussen_energy_total", "unavailable")
    await _set(hass, "sensor.aussen_energy_total", "0.75")
    assert t.energy(None, "day") == 0.75


async def test_system_current_power_and_compressor(hass: HomeAssistant):
    await _set(hass, SZ, "heat")
    await _set(hass, KZ, "heat")
    await _set(hass, "sensor.aussen_operating_current", "0.0")
    t = await _setup(hass, _entry(SYSTEM_OPTS, UNITS))
    sz = _sid(t, "Schlafzimmer")
    assert t.has_power and t.unit_has_power(sz)
    assert list(t.compressor_systems()) == ["gesamt"]
    await _set(hass, "sensor.aussen_operating_current", "4.0")
    assert t.total_power() == round(4 * 230 * 0.95, 1)
    assert t.power(sz) == round(4 * 230 * 0.95 / 2, 1)
    assert t.compressor(None)["starts"] == 1
    await _set(hass, "sensor.aussen_operating_current", "0.1")
    await _set(hass, "sensor.aussen_operating_current", "3.0")
    assert t.compressor(None)["starts"] == 2
    # Sensoren werden angelegt
    assert hass.states.get("sensor.klimaanlagen_gesamt_leistung") is not None


async def test_indoor_meters_still_counted_once(hass: HomeAssistant):
    opts = {k: v for k, v in SYSTEM_OPTS.items() if not k.startswith("system_")}
    units = [("Schlafzimmer", {"climate_entity": SZ, "energy_sensor": "sensor.sz_total"}),
             ("Kinderzimmer", {"climate_entity": KZ, "energy_sensor": "sensor.kz_total"})]
    await _set(hass, SZ, "heat")
    await _set(hass, KZ, "heat")
    await _set(hass, "sensor.sz_total", "10")
    await _set(hass, "sensor.kz_total", "10")
    t = await _setup(hass, _entry(opts, units))
    await _set(hass, "sensor.sz_total", "11")
    await _set(hass, "sensor.kz_total", "11")
    assert t.energy(None, "day") == 1.0


async def test_switch_keeps_totals(hass: HomeAssistant):
    """Wechsel von Innengerät-Zählern auf den Außengerät-Zähler: Werte bleiben, keine Doppelzählung."""
    opts = {k: v for k, v in SYSTEM_OPTS.items() if not k.startswith("system_")}
    units = [("Schlafzimmer", {"climate_entity": SZ, "energy_sensor": "sensor.sz_total"}),
             ("Kinderzimmer", {"climate_entity": KZ, "energy_sensor": "sensor.kz_total"})]
    await _set(hass, SZ, "heat")
    await _set(hass, KZ, "off")
    await _set(hass, "sensor.sz_total", "10")
    await _set(hass, "sensor.kz_total", "10")
    entry = _entry(opts, units)
    t = await _setup(hass, entry)
    await _set(hass, "sensor.sz_total", "12")
    assert t.energy(None, "day") == 2.0
    # Außengerät eingerichtet: Zähler beginnt bei 0, Innengeräte-Zähler laufen nicht mehr
    await _set(hass, "sensor.aussen_energy_total", "0.0")
    hass.config_entries.async_update_entry(entry, options=SYSTEM_OPTS)
    await hass.async_block_till_done()
    t = entry.runtime_data
    assert t.energy(None, "day") == 2.0
    await _set(hass, "sensor.sz_total", "15")      # wird ignoriert
    await _set(hass, "sensor.aussen_energy_total", "0.5")
    assert t.energy(None, "day") == 2.5


async def test_subentry_requires_meter_without_system(hass: HomeAssistant):
    opts = {k: v for k, v in SYSTEM_OPTS.items() if not k.startswith("system_")}
    entry = _entry(opts, [])
    await _setup(hass, entry)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "klimaanlage"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Test", "climate_entity": SZ})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"energy_sensor": "energy_required"}


async def test_subentry_without_meter_with_system(hass: HomeAssistant):
    entry = _entry(SYSTEM_OPTS, [])
    await _setup(hass, entry)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "klimaanlage"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Test", "climate_entity": SZ})
    assert result["type"] is FlowResultType.CREATE_ENTRY
