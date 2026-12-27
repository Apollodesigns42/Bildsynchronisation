# Klima-Verbrauch

Eine eigene Home-Assistant-Integration, die den Stromverbrauch der Klimaanlagen zeigt:
- **aktuell** in Watt, dazu die **echte Raumtemperatur** von einem eigenen Sensor (z. B. X-Sense), Solltemperatur und Betriebsart
- **heute, gestern, diesen Monat, dieses Jahr** in kWh, dazu die Kosten
- im **Verhältnis zur Außentemperatur**: Tagesmittel, Heizgradtage und *Verbrauch je Gradtag*
- einen **geschätzten COP** und die daraus geschätzte abgegebene Wärme
- das **Taktverhalten** des Verdichters: Starts, Laufzeit, Laufzeit je Start und Kurztakte
- die **Abtauvorgänge** des Außengeräts
- wie viel davon aus **eigenem Strom** (PV, Speicher) kommt
- korrekt auch bei **Multisplit-Anlagen**, also mehreren Innengeräten an einem Außengerät

Die Integration liest nur vorhandene Sensoren und schaltet nichts.

## Voraussetzungen (Mitsubishi WF-RAC)

Die Integration *Mitsubishi WF-RAC* liefert pro Klimaanlage diese Sensoren:

| Sensor | Wofür |
|---|---|
| **Energy Usage Total** (kWh) | Pflicht. Das ist der fortlaufende Zähler. |
| **Operating Current** (A) | Optional, für die Leistung in Watt. **Ist standardmäßig deaktiviert.** |
| Klimagerät (`climate.…`) | Bei Multisplit nötig, damit erkannt wird, welche Innengeräte laufen |

**Betriebsstrom aktivieren:** *Einstellungen → Geräte & Dienste → Mitsubishi WF-RAC → Gerät → „+ … deaktivierte Entitäten“ → Operating Current → Aktivieren.*
- **Bei Multisplit nur bei einem Innengerät aktivieren.** Der Wert gehört zum Außengerät und ist bei allen Innengeräten gleich.
- Jeder dieser Betriebsdaten-Sensoren fragt das WLAN-Modul einmal pro Minute ab. Laut Integration kann das bei manchen Modulen den Energiezähler stören. Deshalb nicht mehr davon einschalten als nötig.
- Bei alter Firmware zeigt der Betriebsstrom dauerhaft 0. Dann den Sensor wieder deaktivieren, der Verbrauch in kWh funktioniert trotzdem.

Bei älteren Versionen ohne „Energy Usage Total“ geht auch „Energy Usage“. Dieser Zähler beginnt bei jedem Einschalten neu bei 0, das erkennt Klima-Verbrauch.

**Grenzen der Messung:**
- Die Anlage meldet den Verbrauch nur in Schritten von 0,25 kWh. Einzelne Tageswerte sind deshalb grob, über Wochen und Monate gleicht sich das aus.
- Pro Laufzeit gehen im Schnitt etwa 0,1 kWh verloren.
- Die Leistung in Watt wird aus Strom × Spannung × cos φ geschätzt.

## Multisplit

Bei einer Multisplit-Anlage meldet **jedes laufende Innengerät den Verbrauch des ganzen Außengeräts**. Würde man die Zähler einfach addieren, zählt der Verbrauch doppelt, sobald zwei Räume gleichzeitig laufen. Mit der Einstellung **Multisplit** macht Klima-Verbrauch deshalb Folgendes:

- **Gesamt:** Ein Verbrauchsschritt wird nur einmal gezählt, und zwar vom ersten gerade laufenden Innengerät.
- **Pro Raum:** Der Verbrauch wird gleichmäßig auf die gerade laufenden Innengeräte verteilt. Das ist eine Schätzung, denn das Außengerät misst nicht, wie viel jeder Raum bekommt. Läuft nur ein Raum, ist die Zuordnung exakt.
- **Leistung:** Der Betriebsstrom des Außengeräts zählt einmal und wird ebenso auf die laufenden Räume verteilt.

Beim Wechsel, welches Gerät gerade läuft, kann ein angefangener 0,25-kWh-Schritt einmal zu viel oder zu wenig zählen. Über einen Monat fällt das kaum ins Gewicht. Genau wird es nur mit einem eigenen Zwischenstecker oder Zähler in der Zuleitung des Außengeräts.

### Mit eingerichtetem Außengerät (Smart M-Air ab 2026.12.2)

Smart M-Air kann das Außengerät als eigenes Gerät führen, mit **einem** Zähler „Energy Usage Total“ und **einem**
„Operating Current“. Die gleichen Sensoren an den Innengeräten werden dann ausgeblendet. Klima-Verbrauch (ab 1.8)
nutzt in dem Fall die Werte des Außengeräts:

- **Verbrauch** wird genau einmal gezählt und auf die gerade laufenden Innengeräte verteilt. Kommt ein Schritt
  kurz nach dem Ausschalten (Nachlauf), geht er an die zuletzt gelaufenen Geräte.
- **Leistung und Verdichterstarts** kommen aus dem Betriebsstrom des Außengeräts.
- **Abtauen:** Den Sensor „Defrosting“ des Außengeräts unter *Konfigurieren* als **Abtau-Sensor** eintragen.

**Umstellen** – bisherige Werte (Tage, Monate, Jahr, Langzeit) bleiben erhalten:
1. Klima-Verbrauch auf 1.8 aktualisieren und Home Assistant neu starten.
2. In Smart M-Air das Außengerät einrichten (*Geräte & Dienste* → als gefunden angeboten, oder von Hand).
3. *Klima-Verbrauch → Konfigurieren*: **Außengerät: Energiezähler** = „Energy Usage Total“ des Außengeräts,
   **Außengerät: Betriebsstrom** = „Operating Current“ des Außengeräts, **Abtau-Sensor** = „Defrosting“.
   Klima-Verbrauch setzt auf dem neuen Zähler neu auf; dass er bei 0 beginnt, ist kein Problem.
4. Optional für das Energie-Dashboard: den alten Zählerstand mit `mitsubishi_wf_rac.set_energy_total` auf das
   Außengerät übertragen und dort den Zähler des Außengeräts statt der Innengeräte eintragen.

Die Energiezähler bei den einzelnen Klimaanlagen werden dann nicht mehr gebraucht und ignoriert.

## Raumtemperatur

Die Klimaanlage misst die Temperatur oben an der Wand, in der angesaugten Luft. Beim Heizen ist es dort deutlich wärmer als auf Sitz- oder Betthöhe, je nach Heizleistung 3 bis 7 Grad. Die Regelung gleicht das intern aus, die Anzeige aber nicht. Deshalb kann pro Klimaanlage ein **Raumtemperatur-Sensor** eingetragen werden, z. B. der X-Sense im Raum. Er wird verwendet:
- für die Spalte **Ist** in der Übersichtskarte, neben **Soll** und **Betriebsart** der Klimaanlage
- für die **COP-Schätzung** dieses Raums

## COP (Schätzung)

Der COP ist das Verhältnis von abgegebener Wärme zu verbrauchtem Strom. Die Wärme misst die Anlage nicht, deshalb **schätzt** Klima-Verbrauch den COP mit einem Modell:
- Grundlage ist der Carnot-Wirkungsgrad zwischen Raum und Außenluft, mit typischen Temperaturabständen an den Wärmetauschern.
- Davon wird ein Gütegrad von 50 % angesetzt.
- Als Raumtemperatur dient der Raumsensor. Ohne Sensor wird die Raumtemperatur aus den Einstellungen angenommen.
- Bei 21 °C innen ergibt das etwa COP 4,2 bei +10 °C, 3,7 bei +5 °C, 3,3 bei 0 °C und 3,0 bei −5 °C.
- Beim Kühlen wird entsprechend die Kältezahl (EER) geschätzt.

Das zeigt, **wie stark die Effizienz mit der Kälte sinkt**. Es ist keine Messung: Teillast, Abtauen und Lüfterstufe sind nicht berücksichtigt. Ob tatsächlich effizient geheizt wird, zeigt besser der gemessene **Verbrauch je Gradtag**.

## Taktverhalten (Verdichter)

Aus dem **Betriebsstrom** erkennt Klima-Verbrauch, wann der Verdichter läuft: über 0,3 A gilt er als an. Gezählt werden:
- **Verdichterstarts heute**, mit den Attributen `letzte_laufphase_min`, `letzte_pause_min`, `gestern_starts` und `verdichter_laeuft`
- **Verdichterlaufzeit heute** (h)
- **Laufzeit je Start** (min)
- **Kurztakte heute:** Laufphasen unter 10 Minuten

Bei Multisplit gibt es nur einen Verdichter, die Werte stehen deshalb beim Gerät *Klimaanlagen gesamt*. Ohne Multisplit stehen sie bei jeder Anlage mit Betriebsstrom-Sensor.

**Grenzen:** Die Integration fragt den Betriebsstrom etwa einmal pro Minute ab. Laufphasen unter einer Minute können deshalb fehlen, und Zeiten sind auf etwa eine Minute genau. Liefert der Betriebsstrom wegen alter Firmware dauerhaft 0, gibt es keine Taktwerte.

**So liest du die Werte:**
- **Gut:** Ein Inverter soll lange und gleichmäßig laufen, also wenige Starts pro Tag mit langen Laufphasen von 30 Minuten bis mehreren Stunden.
- **Ungünstig:** viele Kurztakte, etwa mehr als 3 Starts pro Stunde Betrieb oder Laufphasen unter 10 Minuten. Das passiert bei milder Witterung oft, weil die Anlage dann mehr Leistung hat als gebraucht wird. Es kostet Effizienz und verschleißt den Verdichter. Bei Multisplit verstärkt sich das, wenn nur ein kleiner Raum heizt.
- **Abhilfe:**
  - beide Räume gleichzeitig laufen lassen statt abwechselnd
  - die Solltemperatur nicht ständig ändern
  - keine Absenkung mit kurzen Ein-Aus-Zeiten
  - den Lüfter auf Auto statt auf hoher Stufe

## Langzeit: Verdichterstarts, Laufzeit, Abtauen

Für die Einschätzung des Verschleißes zählt Klima-Verbrauch auch über längere Zeit mit:
- **Verdichterstarts gesamt** und **Verdichterlaufzeit gesamt**: fortlaufende Zähler seit Beginn der Aufzeichnung. Die Attribute enthalten Starts, Kurztakte und Laufzeit für Woche, Monat, Jahr und gesamt sowie die **Starts je Betriebsstunde**.
- **Abtauvorgänge gesamt**, mit Anzahl und Dauer für Woche, Monat, Jahr und gesamt.
- Die Übersichtskarte zeigt das als Tabelle „🩺 Langzeit“.

**Einordnung:** Für Inverter-Klimageräte veröffentlichen die Hersteller keine feste Zahl zulässiger Starts. Entscheidend für die Lebensdauer ist vor allem, **wie** gestartet wird:
- **Gut:** wenige Starts mit langen Laufphasen, etwa unter 1 Start je Betriebsstunde.
- **Ungünstig:** dauerhaft viele Kurztakte unter 10 Minuten. Jeder Start belastet den Verdichter, weil das Öl erst wieder verteilt werden muss.

Die Werte im Zeitverlauf zu vergleichen (Winter mit Winter, Sommer mit Sommer) zeigt, ob sich das Verhalten verschlechtert. Die Zählung beginnt mit der Installation der Integration. Wie viele Starts die Anlage vorher hatte, lässt sich nicht auslesen.

## Kondensatpumpen

Pro Klimaanlage kann eine **Kondensatpumpe** eingetragen werden. Die Pumpe selbst meldet nichts, gebraucht wird deshalb eine Messung:
- eine **Zwischensteckdose mit Leistungsmessung**, falls die Pumpe einen eigenen Netzstecker hat. Läufe werden ab 3 W gezählt.
- oder ein **Shelly 1PM Mini** in der Zuleitung der Pumpe, vom Elektriker eingebaut, wenn die Pumpe aus dem Innengerät versorgt wird.
- oder ein Schalter bzw. Binärsensor, der „an“ meldet, während die Pumpe läuft.

Pumpenläufe dauern oft nur 10 bis 30 Sekunden. Die Messung muss deshalb schnell melden. Shelly-Geräte melden sofort, manche Cloud-Steckdosen nur alle 30 bis 60 Sekunden und verpassen kurze Läufe.

Gezählt werden **Läufe heute** und **Läufe gesamt**, im Attribut auch für Woche, Monat und Jahr, dazu Laufzeit und letzte Laufdauer. **Hinweise** erscheinen, wenn die Pumpe länger als 5 Minuten am Stück läuft, was auf einen verstopften Schlauch oder einen hängenden Schwimmer hindeutet, oder öfter als 30-mal pro Stunde anläuft.

Viele Kondensatpumpen haben außerdem einen **Alarmkontakt**, der bei Wasserstau das Innengerät abschaltet. Ein Shelly-Eingang daran kann zusätzlich einen Binärsensor „Kondensat-Alarm“ liefern.

## Abtauen

Beim Heizen vereist der Wärmetauscher des Außengeräts, vor allem bei 0 bis 7 °C und feuchter Luft. Die Anlage taut ihn dann einige Minuten ab und heizt in dieser Zeit nicht. Klima-Verbrauch zählt:
- **Abtauvorgänge heute**, mit den Attributen `letztes_abtauen`, `letzte_dauer_min`, `taut_gerade_ab` und den Werten von gestern
- **Abtaudauer heute** in Minuten

Erkannt wird das Abtauen am Betriebszustand der Klimageräte (`hvac_action: defrosting`). Dafür ist kein zusätzlicher Sensor nötig.

Zeigt sich an kalten, feuchten Tagen trotzdem nie ein Abtauvorgang, meldet die Anlage den Zustand nicht von selbst. Dann bei **einem** Innengerät den Mitsubishi-Sensor **„Abtauen“** aktivieren und unter *Konfigurieren* als **Abtau-Sensor** eintragen. Er ist ein Betriebsdaten-Sensor und belastet das WLAN-Modul wie der Betriebsstrom.

Bei Multisplit gibt es ein Außengerät. Melden beide Innengeräte gleichzeitig „Abtauen“, zählt das einmal.

**Einordnung:** 1 bis 2 Abtauvorgänge pro Stunde bei nasskaltem Wetter um 0 bis 5 °C sind normal und dauern meist 3 bis 10 Minuten. Bei trockener Kälte unter −5 °C oder über 7 °C sollte es selten sein. Häufiges Abtauen bei mildem Wetter kann auf einen verschmutzten Außenwärmetauscher hindeuten.

## Eigenstrom (PV)

Mit einem Sensor für die **Netzleistung** und einem für den **Hausverbrauch** oder die **PV-Erzeugung**, z. B. von Enpal, zeigt Klima-Verbrauch, wie viel Strom der Klimaanlagen vom eigenen Dach oder aus dem Speicher kam:

- **Eigenstromanteil jetzt:** Anteil des aktuellen Hausverbrauchs, der nicht aus dem Netz kommt
- **Eigenstrom heute / diesen Monat / dieses Jahr** in kWh, mit dem Anteil in % und der Ersparnis

Jeder 0,25-kWh-Schritt der Klimaanlage wird mit dem **zeitlich gemittelten Eigenanteil** seit dem letzten Schritt bewertet. Die Klimaanlage bekommt dabei denselben Anteil wie alle anderen Verbraucher im Haus.

Die Ersparnis berechnet sich als Eigenstrom × (Strompreis − Einspeisevergütung), weil selbst verbrauchter Solarstrom sonst eingespeist worden wäre.

**Einstellungen** (*Klima-Verbrauch → Konfigurieren*):
- **Netzleistung (W):** die Leistung am Netzanschluss
- **Vorzeichen:**
  - *Bezug positiv*, wenn der Sensor beim Strombezug positive Werte zeigt. Das gilt auch für Sensoren, die nur den Bezug zeigen.
  - *Einspeisung positiv*, wenn es umgekehrt ist.
  - Prüfen: Scheint die Sonne kräftig, muss *Eigenstromanteil jetzt* auf 100 % stehen. Steht er auf 0 %, ist das Vorzeichen falsch.
- **Hausverbrauch (W)** oder, falls es keinen gibt, **PV-Erzeugung (W)**
- **Einspeisevergütung** in €/kWh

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
   - **Multisplit:** einschalten, wenn die Innengeräte an einem Außengerät hängen
   - **Heizgrenze** 15 °C, **Kühlgrenze** 22 °C
   - **Raumtemperatur für die COP-Schätzung:** z. B. 21 °C. Sie wird nur für Räume ohne eigenen Raumsensor verwendet.
   - **Spannung** 230 V, **cos φ** 0,95
3. Bei der Integration auf **„Klimaanlage hinzufügen“** klicken, je Anlage einmal:
   - **Name:** `Klima Schlafzimmer` bzw. `Klima Kinderzimmer`
   - **Energiezähler:** *Energy Usage Total* der Anlage
   - **Betriebsstrom:** *Operating Current*. Bei Multisplit nur bei der Anlage eintragen, bei der er aktiviert ist.
   - **Klimagerät:** die `climate.…`-Entität der Anlage
   - **Raumtemperatur-Sensor:** der X-Sense im selben Raum

Gezählt wird ab der Einrichtung. Werte aus der Zeit davor gibt es nicht.

## Was entsteht

**Je Klimaanlage**, z. B. `sensor.klima_schlafzimmer_…`:
- `…_raumtemperatur` (°C) vom Raumsensor, mit den Attributen `soll`, `betriebsart` und `anzeige_klimaanlage`
- `…_leistung` (W), nur wenn ein Betriebsstrom-Sensor eingetragen ist. Bei Multisplit wird sie auf die laufenden Räume verteilt.
- `…_cop_jetzt_schatzung`, nur wenn ein Außensensor eingetragen ist
- `…_energie_heute` (kWh), mit den Attributen `gestern_kwh` und `kosten_eur`
- `…_energie_diesen_monat` und `…_energie_dieses_jahr`

**Gesamt** (`sensor.klimaanlagen_gesamt_…`):
- dieselben Werte als Summe
- `…_kosten_heute`, `…_kosten_diesen_monat` und `…_kosten_dieses_jahr` (nur wenn ein Strompreis eingetragen ist)
- `…_aussentemperatur_tagesmittel`: Mittelwert seit Mitternacht
- `…_heizgradtage_heute` und `…_kuehlgradtage_heute`
- `…_verbrauch_je_gradtag`
- `…_energie_zahlerstand`: fortlaufender Gesamtzähler, der richtige Sensor fürs Energie-Dashboard
- `…_cop_jetzt_schatzung`, `…_cop_heute_schatzung` sowie COP für Woche, Monat und Jahr. Gemittelt wird nach Strom gewichtet: Wärme ÷ Strom im Zeitraum.
- `…_warme_heute_schatzung`: geschätzte abgegebene Wärme in kWh
- bei Multisplit: `…_verdichterstarts_heute`, `…_verdichterlaufzeit_heute`, `…_laufzeit_je_start` und `…_kurztakte_heute`

### Was ist „Verbrauch je Gradtag“?

Ein **Heizgradtag** ist ein Tag, an dem es 1 °C kälter als die Heizgrenze war. Ein Tag mit durchschnittlich 5 °C hat bei 15 °C Heizgrenze also **10 Heizgradtage**.

*Verbrauch je Gradtag* teilt den Verbrauch der letzten 30 vollständigen Tage durch deren Gradtage. Gezählt werden nur Tage mit mindestens 0,5 Gradtagen. Das Ergebnis heißt z. B.: „pro Grad Kälte braucht die Heizung 0,5 kWh am Tag“.

So lassen sich Wochen mit unterschiedlichem Wetter vergleichen. Steigt der Wert bei ähnlichem Wetter, wird ineffizienter geheizt, etwa durch offene Fenster, verschmutzte Filter oder höhere Solltemperaturen. Das Attribut `verlauf` enthält die letzten 14 Tage mit Verbrauch, Ø-Temperatur und Gradtagen.

Im Sommer zählen die Kühlgradtage über 22 °C auf dieselbe Weise.

## Dashboard

- **`karte-uebersicht.yaml`:** eine Markdown-Karte mit Ist-, Soll-Temperatur, Betrieb, Leistung und COP je Raum, dazu Verbrauch, Kosten, Außentemperatur und den letzten 7 Tagen. Sie findet alle Sensoren von selbst. Einfügen über *Dashboard bearbeiten → + → Karte hinzufügen → Markdown → Code-Editor anzeigen*.
- **`karten-diagramme.yaml`:** drei Diagramme mit dem Verbrauch pro Tag, dem Verbrauch pro Monat und dem Verbrauch im Vergleich zur Außentemperatur. Jede Karte über *Manuell* einzeln einfügen.
- **Energie-Dashboard:** Unter *Einstellungen → Dashboards → Energie → Einzelne Geräte* den Sensor **„Klimaanlagen gesamt Energie Zählerstand“** eintragen. Bei Multisplit **nicht** die *Energy Usage Total* der einzelnen Anlagen addieren, sonst zählt der Verbrauch doppelt.

## Aktualisieren und Entfernen

**Auf 1.7:** Die Langzeit-Zähler werden beim Update aus dem bisherigen Tagesverlauf gebildet. Kondensatpumpen trägst du bei der jeweiligen Klimaanlage über *⋮ → Neu konfigurieren* ein. Die neue `karte-uebersicht.yaml` übernehmen.

**Auf 1.6:** Den COP gibt es jetzt auch für Woche, Monat und Jahr (Sensoren `…_cop_diese_woche_schatzung`, `…_cop_diesen_monat_schatzung`, `…_cop_dieses_jahr_schatzung`, jeweils mit den Attributen `waerme_kwh` und `strom_kwh`). Woche und Jahr werden beim Update aus dem bisherigen Tagesverlauf nachgerechnet. Die neue `karte-uebersicht.yaml` übernehmen.

**Auf 1.5:** Keine Einstellung nötig. Die Abtau-Sensoren erscheinen von selbst, und die neue `karte-uebersicht.yaml` zeigt sie an.

**Auf 1.4:** Unter *Konfigurieren* die Enpal-Sensoren für Netzleistung und Hausverbrauch bzw. PV-Erzeugung eintragen und die neue `karte-uebersicht.yaml` übernehmen. Gezählt wird ab dann.

**Auf 1.3:** Keine Einstellung nötig. Die Taktwerte erscheinen von selbst, sobald ein Betriebsstrom-Sensor eingetragen ist. Die neue `karte-uebersicht.yaml` übernehmen. 1.3 behebt außerdem einen Fehler, durch den zwischen 0 und 1 Uhr der Tageswechsel mehrfach ausgelöst werden konnte. Einträge mit doppeltem Datum im Verlauf stammen daher.

**Auf 1.2:** Bei jeder Klimaanlage über *⋮ → Neu konfigurieren* den **Raumtemperatur-Sensor** eintragen und die neue `karte-uebersicht.yaml` übernehmen.

**Von 1.0 auf 1.1 bei Multisplit:**
1. Nach dem Aktualisieren bei der Integration auf *Konfigurieren* gehen und **Multisplit** einschalten.
2. Bei jeder Klimaanlage über *⋮ → Neu konfigurieren* das **Klimagerät** eintragen.
3. Die mit 1.0 gezählten Werte sind doppelt. Am einfachsten löschst du die Integration und legst sie neu an, damit sie neu zu zählen beginnt.

- **Aktualisieren:** Den `cp`-Befehl von oben erneut ausführen und Home Assistant neu starten. Die Zählerstände bleiben erhalten. Sie liegen in `config/.storage/klimaverbrauch.*`.
- **Entfernen:** Die Integration in Home Assistant löschen und danach `config/custom_components/klimaverbrauch` entfernen.
