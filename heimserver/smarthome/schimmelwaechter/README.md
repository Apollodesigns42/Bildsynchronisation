# Schimmelwächter

Schätzt je Raum das **Schimmelrisiko** aus Raumtemperatur, Luftfeuchte und Außentemperatur – und wertet das Lüften aus.

## So wird gerechnet
- **Wandtemperatur Ecke:** Die kälteste Stelle (Außenecke) ist kälter als der Raum:
  `außen + fRsi × (innen − außen)` (DIN 4108-2). Bei 20 °C innen und 0 °C außen mit fRsi 0,75 → 15 °C.
- **Feuchte an der Wand:** dieselbe Raumluft, abgekühlt auf die Wandtemperatur. 60 % im Raum werden an einer
  15 °C kalten Ecke zu rund 82 %.
- **Kritische Stunden:** Zeit, in der die Wand über **80 %** liegt – ab dann kann Schimmel wachsen, wenn es lange anhält.
- **Schimmelrisiko** (aus den letzten 7 Tagen):
  - 🔴 **hoch:** im Schnitt ≥ 12 kritische Stunden pro Tag oder an 3 Tagen ≥ 12 h
  - 🟡 **erhöht:** im Schnitt ≥ 6 h, oder heute bzw. an einem der letzten 3 Tage ≥ 12 h
  - 🟢 **gering:** sonst
- **Lüften** (mit Fenstersensoren): Anzahl und Dauer pro Tag; 15 Minuten nach dem Schließen wird gemessen, wie viel
  Feuchte (g/m³) das Lüften herausgebracht hat.

Kurze Spitzen (z. B. Duschen im Bad) sind normal und zählen nur mit ihrer Dauer. Es ist eine Abschätzung, keine
Messung an der Wand – Möbel vor Außenwänden machen die Ecke dahinter kälter (dann fRsi kleiner wählen, z. B. 0,65).

## Einstellungen
| | |
|---|---|
| Außentemperatur | Pflicht (X-Sense draußen) |
| Außen-Luftfeuchte | optional – ergibt „Außenluft: Absolute Feuchte“ und „Entspricht bei 20 °C“ |
| je Raum | Temperatur, Luftfeuchte, optional Fenster (Kontakte oder „Fenster offen“ des Fensterwächters), fRsi |

**fRsi:** Haus ab etwa 2000 mit Poroton-Mauerwerk: **0,75** (Vorgabe). DIN-Mindeststandard 0,70, Altbau ungedämmt 0,60.

## Installation (NUC)
```bash
cd ~/bildsynchronisation && git pull
sudo cp -r heimserver/smarthome/schimmelwaechter/custom_components/schimmelwaechter heimserver/smarthome/config/custom_components/
docker restart homeassistant
```
Dann *Einstellungen → Geräte & Dienste → Integration hinzufügen → „Schimmelwächter“*, Außensensoren wählen, danach
über **„Raum hinzufügen“** Schlafzimmer, Kinderzimmer und Bad anlegen.

| Datei | Zweck |
|---|---|
| `karte-schimmel.yaml` | Dashboard-Karte mit Ampel, Wandfeuchte, kritischen Stunden, Lüftungen und Hinweisen |
| `automation-warnung.yaml` | Push-Nachricht, wenn ein Raum auf „hoch“ steigt |

Tests: `python -m pytest tests` (mit `pytest-homeassistant-custom-component`).
