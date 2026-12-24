# LG-Wärmepumpe (Therma V über ThinQ)

Eingebunden über die offizielle Home-Assistant-Integration **LG ThinQ** (Token von connect-pat.lgthinq.com).
Gerät „Luft-Wasser-Wärmepumpe“ (`DEVICE_SYSTEM_BOILER`) mit 7 Entitäten: Heizkreis (climate), Warmwasser
(water_heater), Raum-, Vorlauf- und Rücklauftemperatur, Schalter „Power“ und „Wasser aufheizen“.
**Kein Stromverbrauch** über ThinQ – dafür wäre ein Zähler nötig (z.B. Shelly Pro 3EM im Wärmepumpen-Stromkreis).

| Datei | Zweck |
|---|---|
| `karte-waermepumpe.yaml` | Dashboard-Karte: Thermostat, aktuelle Werte, Verlauf 48 h, Tagesmittel 30 Tage |
| `automation-pv-warmwasser.yaml` | Warmwasser einmal täglich aufheizen, wenn ≥ 2 kW eingespeist werden und der Akku > 95 % hat |

In beiden Dateien oben die Platzhalter (`sensor.DEIN_…`) durch die eigenen Entitäts-IDs ersetzen.
Den Schalter „Power“ nicht für Assist freigeben und nicht auf Dashboards legen (Heizung versehentlich aus).
