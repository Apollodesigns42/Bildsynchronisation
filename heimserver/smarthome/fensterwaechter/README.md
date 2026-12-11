# Fensterwächter

Eine eigene Home-Assistant-Integration als Ersatz für die automatische Fenster-offen-Funktion aus dem Tado-Abo (Auto-Assist). Steht in einem Raum ein Fenster offen, schaltet sie die **Thermostate und Klimageräte dieses Raums aus**. Ist es wieder zu, stellt sie den **vorherigen Zustand** wieder her: Betriebsart, also auch den Tado-Zeitplan („auto“), und die Solltemperatur.

## Erkennung

| Art | Wie | Wann sinnvoll |
|---|---|---|
| **Fensterkontakt** | ein Binärsensor (Tür/Fenster) meldet „offen“ länger als 60 s | am zuverlässigsten, erkennt auch gekippte Fenster |
| **Temperatursturz** | die Raumtemperatur fällt um ≥ 1 K innerhalb von 10 min, während geheizt wird | ohne Kontakte, wie bei Tado. Als Fühler eignet sich der X-Sense im Raum oder das Thermostat selbst |

Bei der Temperatur-Erkennung läuft die Heizung wieder, sobald die Temperatur um 0,3 K steigt, spätestens nach 30 Minuten. Danach gibt es 30 Minuten Pause, damit die abgekühlte Luft nicht gleich wieder auslöst. Alle Werte lassen sich unter *Konfigurieren* ändern.

**Sicherheiten:**
- Schaltet jemand ein Gerät während der Pause selbst wieder ein, wird es danach **nicht überschrieben**.
- Ein Raum lässt sich mit dem Schalter **„Aktiv“** abschalten, z. B. beim Stoßlüften mit Absicht. Dabei laufen pausierte Geräte sofort wieder.
- Der Zustand übersteht Neustarts. War bei einem Neustart pausiert und das Fenster ist inzwischen zu, läuft die Heizung wieder.

**Tado ohne Abo:** Die Thermostate lassen sich über HomeKit lokal weiter schalten, das ist von den Cloud-Grenzen nicht betroffen. Die Fenster-offen-Meldung von Tado selbst kommt dagegen aus der Cloud, die ohne Abo nur noch selten abgefragt werden darf, und hatte im Büro auch Fehlmeldungen. Deshalb wertet der Fensterwächter die Temperatur selbst und lokal aus.

## Installation

```bash
cd ~/bildsynchronisation && git pull
sudo cp -r heimserver/smarthome/fensterwaechter/custom_components/fensterwaechter heimserver/smarthome/config/custom_components/
docker restart homeassistant
```

1. *Integration hinzufügen → „Fensterwächter“*. Die Standardwerte passen in der Regel.
2. Pro Raum **„Raum hinzufügen“**:
   - **Thermostate und Klimageräte:** z. B. das Tado-Thermostat und die Klimaanlage des Raums
   - **Fensterkontakte:** falls vorhanden
   - **Raumtemperatur:** X-Sense, sonst die Temperatur des Thermostats
   - **Auch per Temperatursturz erkennen:** an
3. Optional die Automatisierungen einfügen:
   - `automation-benachrichtigung.yaml`: Push-Nachricht beim Pausieren und Fortsetzen
   - `automation-abwesenheit.yaml`: Ersatz für das Tado-Geofencing

**Je Raum entstehen:**
- `binary_sensor.fensterwachter_<raum>_fenster_offen`, mit Quelle, Dauer, pausierten Geräten und der letzten Erkennung
- `switch.fensterwachter_<raum>_aktiv`

## Fensterkontakte nachrüsten (empfohlen)

Die Temperatur-Erkennung reagiert erst nach einigen Minuten und erkennt gekippte Fenster schlecht. Echte Kontakte sind besser, z. B. **Shelly BLU Door/Window**: per Bluetooth, batteriebetrieben, lokal. Sie laufen über den vorhandenen ESP32-Bluetooth-Proxy, ein Zigbee-Stick ist nicht nötig.
