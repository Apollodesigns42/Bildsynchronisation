# Klima-Verbrauch

Eine eigene Home-Assistant-Integration, die den Stromverbrauch der Klimaanlagen zeigt:
- **aktuell** in Watt
- **heute, gestern, diesen Monat, dieses Jahr** in kWh, dazu die Kosten
- im **Verhältnis zur Außentemperatur**: Tagesmittel, Heizgradtage und *Verbrauch je Gradtag*

Die Integration liest nur vorhandene Sensoren und schaltet nichts.

## Voraussetzungen (Mitsubishi WF-RAC)

Die Integration *Mitsubishi WF-RAC* liefert pro Klimaanlage diese Sensoren:

| Sensor | Wofür |
|---|---|
| **Energy Usage Total** (kWh) | Pflicht. Das ist der fortlaufende Zähler. |
| **Operating Current** (A) | Optional, für die Leistung in Watt. **Ist standardmäßig deaktiviert.** |

**Betriebsstrom aktivieren:** *Einstellungen → Geräte & Dienste → Mitsubishi WF-RAC → Gerät → „+ … deaktivierte Entitäten“ → Operating Current → Aktivieren.* Das für beide Anlagen machen.

Bei älteren Versionen ohne „Energy Usage Total“ geht auch „Energy Usage“. Dieser Zähler beginnt bei jedem Einschalten neu bei 0, das erkennt Klima-Verbrauch.

**Grenzen der Messung:**
- Die Anlage meldet den Verbrauch nur in Schritten von 0,25 kWh. Einzelne Tageswerte sind deshalb grob, über Wochen und Monate gleicht sich das aus.
- Pro Laufzeit gehen im Schnitt etwa 0,1 kWh verloren.
- Die Leistung in Watt wird aus Strom × Spannung × cos φ geschätzt.

## Installation

Auf dem NUC:

```bash
cd ~/bildsynchronisation && git pull
cp -r heimserver/smarthome/klimaverbrauch/custom_components/klimaverbrauch heimserver/smarthome/config/custom_components/
docker restart homeassistant
```

Dann in Home Assistant:

1. *Einstellungen → Geräte & Dienste → Integration hinzufügen → „Klima-Verbrauch“.*
2. Diese Einstellungen vornehmen (später änderbar unter *Konfigurieren*):
   - **Außentemperatur-Sensor:** dein X-Sense draußen
   - **Strompreis** in €/kWh
   - **Heizgrenze** 15 °C, **Kühlgrenze** 22 °C
   - **Spannung** 230 V, **cos φ** 0,95
3. Bei der Integration auf **„Klimaanlage hinzufügen“** klicken, je Anlage einmal:
   - **Name:** `Klima Schlafzimmer` bzw. `Klima Kinderzimmer`
   - **Energiezähler:** *Energy Usage Total* der Anlage
   - **Betriebsstrom:** *Operating Current* der Anlage

Gezählt wird ab der Einrichtung. Werte aus der Zeit davor gibt es nicht.

## Was entsteht

**Je Klimaanlage**, z. B. `sensor.klima_schlafzimmer_…`:
- `…_leistung` (W), nur wenn ein Betriebsstrom-Sensor eingetragen ist
- `…_energie_heute` (kWh), mit den Attributen `gestern_kwh` und `kosten_eur`
- `…_energie_diesen_monat` und `…_energie_dieses_jahr`

**Gesamt** (`sensor.klimaanlagen_gesamt_…`):
- dieselben Werte als Summe
- `…_kosten_heute`, `…_kosten_diesen_monat` und `…_kosten_dieses_jahr` (nur wenn ein Strompreis eingetragen ist)
- `…_aussentemperatur_tagesmittel`: Mittelwert seit Mitternacht
- `…_heizgradtage_heute` und `…_kuehlgradtage_heute`
- `…_verbrauch_je_gradtag`

### Was ist „Verbrauch je Gradtag“?

Ein **Heizgradtag** ist ein Tag, an dem es 1 °C kälter als die Heizgrenze war. Ein Tag mit durchschnittlich 5 °C hat bei 15 °C Heizgrenze also **10 Heizgradtage**.

*Verbrauch je Gradtag* teilt den Verbrauch der letzten 30 vollständigen Tage durch deren Gradtage. Gezählt werden nur Tage mit mindestens 0,5 Gradtagen. Das Ergebnis heißt z. B.: „pro Grad Kälte braucht die Heizung 0,5 kWh am Tag“.

So lassen sich Wochen mit unterschiedlichem Wetter vergleichen. Steigt der Wert bei ähnlichem Wetter, wird ineffizienter geheizt, etwa durch offene Fenster, verschmutzte Filter oder höhere Solltemperaturen. Das Attribut `verlauf` enthält die letzten 14 Tage mit Verbrauch, Ø-Temperatur und Gradtagen.

Im Sommer zählen die Kühlgradtage über 22 °C auf dieselbe Weise.

## Dashboard

- **`karte-uebersicht.yaml`:** eine Markdown-Karte mit Tabelle, Kosten, Außentemperatur und den letzten 7 Tagen. Sie findet alle Sensoren von selbst. Einfügen über *Dashboard bearbeiten → + → Karte hinzufügen → Markdown → Code-Editor anzeigen*.
- **`karten-diagramme.yaml`:** drei Diagramme mit dem Verbrauch pro Tag, dem Verbrauch pro Monat und dem Verbrauch im Vergleich zur Außentemperatur. Jede Karte über *Manuell* einzeln einfügen.
- **Energie-Dashboard:** Unter *Einstellungen → Dashboards → Energie → Einzelne Geräte* kannst du zusätzlich je Anlage den *Energy Usage Total* eintragen.

## Aktualisieren und Entfernen

- **Aktualisieren:** Den `cp`-Befehl von oben erneut ausführen und Home Assistant neu starten. Die Zählerstände bleiben erhalten. Sie liegen in `config/.storage/klimaverbrauch.*`.
- **Entfernen:** Die Integration in Home Assistant löschen und danach `config/custom_components/klimaverbrauch` entfernen.
