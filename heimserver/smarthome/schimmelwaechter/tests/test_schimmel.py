"""Schimmelwächter: Physik, kritische Stunden, Lüften, Tageswechsel."""
from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.schimmelwaechter import physics

DOMAIN = "schimmelwaechter"
T, H, W = "sensor.sz_temp", "sensor.sz_feuchte", "binary_sensor.sz_fenster"
OT, OH = "sensor.aussen_temp", "sensor.aussen_feuchte"


def test_physics():
    # 20 °C / 0 °C draußen, fRsi 0,75 → Ecke 15 °C
    assert physics.surface_temp(20, 0, 0.75) == 15
    # 20 °C, 60 % → an einer 15 °C kalten Wand etwa 82 %
    assert 81 < physics.rh_at(20, 60, 15) < 83
    assert 10.6 < physics.dew_point(20, 55) < 10.8
    assert 9.4 < physics.absolute_g_m3(20, 55) < 9.6
    # Außenluft 0 °C / 90 % entspricht bei 20 °C etwa 24 %
    assert 23 < physics.rh_at(0, 90, 20) < 25


async def _set(hass, entity, value):
    hass.states.async_set(entity, value)
    await hass.async_block_till_done()


async def _setup(hass, windows=True):
    hass.config.language = "de"
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="Schimmelwächter", data={},
        options={"outdoor_temp": OT, "outdoor_humidity": OH},
        subentries_data=[ConfigSubentryData(
            data={"temp_sensor": T, "humidity_sensor": H, "frsi": 0.75,
                  **({"window_sensors": [W]} if windows else {})},
            subentry_type="raum", title="Schlafzimmer", unique_id=None)],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, next(iter(entry.runtime_data.rooms.values()))


async def _tick(hass, freezer, minutes):
    for _ in range(minutes):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def test_critical_hours_and_sensors(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    freezer.move_to(dt_util.start_of_local_day() + timedelta(hours=8))
    for e, v in ((T, "20"), (H, "65"), (OT, "0"), (OH, "90"), (W, "off")):
        await _set(hass, e, v)
    _entry, room = await _setup(hass)
    assert room.wall_temp() == 15.0 and room.wall_rh() >= 80
    await _tick(hass, freezer, 120)
    assert room.crit_hours_today() == 2.0
    # trockener → nicht mehr kritisch
    await _set(hass, H, "50")
    await _tick(hass, freezer, 60)
    assert room.crit_hours_today() == 2.0
    st = hass.states.get("sensor.schimmelwachter_schlafzimmer_schimmelrisiko")
    assert st is not None and st.state == "gering"
    assert st.attributes["kritische_stunden_heute"] == 2.0
    assert hass.states.get("sensor.schimmelwachter_schlafzimmer_feuchte_an_der_wand") is not None
    rh20 = hass.states.get("sensor.schimmelwachter_aussenluft_entspricht_bei_20_degc")
    assert rh20 is not None and 23 <= float(rh20.state) <= 25


async def test_ventilation_effect(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    freezer.move_to(dt_util.start_of_local_day() + timedelta(hours=8))
    for e, v in ((T, "20"), (H, "65"), (OT, "0"), (OH, "90"), (W, "off")):
        await _set(hass, e, v)
    _entry, room = await _setup(hass)
    await _set(hass, W, "on")
    await _tick(hass, freezer, 5)
    await _set(hass, H, "50")
    await _set(hass, W, "off")
    assert room.state["vents"] == 1
    assert room.state["vent_secs"] == pytest.approx(300, abs=61)
    await _tick(hass, freezer, 16)
    assert room.state["last_effect"] > 2  # g/m³ weniger Feuchte
    st = hass.states.get("sensor.schimmelwachter_schlafzimmer_luftungen_heute")
    assert st is not None and st.state == "1"


async def test_rollover_and_risk(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    freezer.move_to(dt_util.start_of_local_day() + timedelta(hours=1))
    for e, v in ((T, "20"), (H, "70"), (OT, "0"), (OH, "90")):
        await _set(hass, e, v)
    _entry, room = await _setup(hass, windows=False)
    # 3 Tage dauerhaft kritisch
    for _ in range(3):
        await _tick(hass, freezer, 24 * 60)
    days = room.recent(7)
    assert len(days) == 3
    assert days[0]["krit_h"] == pytest.approx(23.0, abs=0.1)  # Start 1 Uhr
    assert days[1]["krit_h"] == pytest.approx(24.0, abs=0.1)
    assert room.risk() == "hoch"
    assert any("Möbel" in h for h in room.hints())


async def test_restart_keeps_counts(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    freezer.move_to(dt_util.start_of_local_day() + timedelta(hours=8))
    for e, v in ((T, "20"), (H, "70"), (OT, "0")):
        await _set(hass, e, v)
    entry, room = await _setup(hass, windows=False)
    await _tick(hass, freezer, 60)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    room = next(iter(entry.runtime_data.rooms.values()))
    assert room.crit_hours_today() == 1.0
    await _tick(hass, freezer, 30)
    assert room.crit_hours_today() == 1.5


async def test_lueften_card_outdoor_line(hass: HomeAssistant):
    import yaml
    card = yaml.safe_load(open(__file__.rsplit("/", 3)[0] + "/lueftung/karte-lueftung.yaml"))
    content = card["cards"][1]["content"]
    hass.states.async_set("sensor.aussen_thermo_hygrometer_5_temperatur", "6.6")
    hass.states.async_set("sensor.aussen_thermo_hygrometer_5_luftfeuchtigkeit", "85")
    out = Template(content, hass).async_render(parse_result=False)
    assert "6.6 °C · 85 %" in out and "35 % bei 20 °C" in out and "6.4 g/m³" in out
    assert "| Raum |" in out


async def test_schimmel_card(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    import yaml
    freezer.move_to(dt_util.start_of_local_day() + timedelta(hours=8))
    for e, v in ((T, "20"), (H, "70"), (OT, "0"), (W, "off")):
        await _set(hass, e, v)
    await _setup(hass)
    card = yaml.safe_load(open(__file__.rsplit("/", 2)[0] + "/karte-schimmel.yaml"))
    out = Template(card["content"], hass).async_render(parse_result=False)
    assert "| Schlafzimmer | 🟢 gering |" in out
    assert "jetzt 5–10 min stoßlüften" in out
