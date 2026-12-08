# PV-Auswertung

Eine eigene Home-Assistant-Integration für die PV-Anlage (Enpal/Huawei mit Speicher). Sie liest nur vorhandene Sensoren und steuert nichts.

- **Monatsbilanz:** Produktion, Eigenverbrauch, Einspeisung, Netzbezug, Hausverbrauch, Speicher geladen/entladen, Autarkie und Eigenverbrauchsquote. Vergangene Monate werden bei der Einrichtung **aus der Statistik von Home Assistant übernommen**, ab dann wird live gezählt.
- **Jahreswerte** mit Einspeisevergütung und Ersparnis.
- **Speicher:** SOH und nutzbare Kapazität (geschätzt), Vollzyklen, Wirkungsgrad über 12 Monate.
- **Strings:** Vergleich String 1 gegen String 2 über 7 Tage, mit Warnung bei mehr als 10 % Abweichung. Dazu der spezifische Ertrag in kWh/kWp.

## Installation

Auf dem NUC:

```bash
cd ~/bildsynchronisation && git pull
sudo cp -r heimserver/smarthome/pvauswertung/custom_components/pvauswertung heimserver/smarthome/config/custom_components/
docker restart homeassistant
```

Dann *Einstellungen → Geräte & Dienste → Integration hinzufügen → „PV-Auswertung“* mit diesen Werten:

| Feld | Enpal-Sensor bzw. Wert |
|---|---|
| Produktion (Zählerstand) | Inverter: Energy Production Total Lifetime |
| Netzbezug (Zählerstand) | Inverter: Energy Grid Import Lifetime |
| Einspeisung (Zählerstand) | Inverter: Energy Grid Export Lifetime |
| Speicher geladen | Battery: Energy Charge Lifetime |
| Speicher entladen | Battery: Energy Discharge Lifetime |
| Ladestand des Speichers | Battery: Energy Charge Level |
| Nennkapazität | 10 kWh |
| Leistung String 1 / 2 (W) | Inverter: Power DC String 1 / Power DC String 2 |
| Leistung String 1 / 2 (kWp) | je 3,8 (10 Module × 380 W) |
| Strompreis / Einspeisevergütung | dein Preis / 0,082 €/kWh |

„Energy produced today (DC)“ liefert bei Enpal keine Werte und wird nicht gebraucht.

Die Werte lassen sich später unter *Konfigurieren* ändern.

**Messfehler in der Statistik:** Enpal meldet gelegentlich kurz unsinnige Zählerstände wie 42.949.673 kWh. Das ist der Überlauf eines 32-Bit-Zählers. Bei der Übernahme werden deshalb Stundenwerte über 1.000 kWh verworfen. Nachgeholte Werte nach einem Ausfall, etwa 130 kWh für drei Tage in einer Stunde, bleiben erhalten. Wie viele, steht im Attribut `statistik_ausreisser_verworfen` von „Produktion diesen Monat“. Im Energie-Dashboard bleibt so ein Ausreißer sichtbar, bis er korrigiert wird: *Einstellungen → Entwicklerwerkzeuge bzw. Werkzeuge → Statistiken → beim Zähler das Anpassen-Symbol → die betroffene Stunde auf 0 setzen*.

## So wird gerechnet

| Größe | Formel |
|---|---|
| Hausverbrauch | Produktion + Netzbezug − Einspeisung − Speicher geladen + Speicher entladen |
| Eigenverbrauch | Produktion − Einspeisung, also selbst genutzter Solarstrom (direkt oder über den Speicher) |
| Autarkie | 1 − Netzbezug / Hausverbrauch |
| Eigenverbrauchsquote | Eigenverbrauch / Produktion |
| Ersparnis | Eigenverbrauch × Strompreis |
| Vergütung | Einspeisung × Einspeisevergütung |

Lädt der Speicher aus dem Netz, etwa die Schutzladung bei 0 % im Winter, fließt das als Netzbezug und Speicherladung ein. Der Hausverbrauch bleibt dabei richtig.

### SOH (Gesundheitszustand des Speichers)

Huawei/Enpal melden keinen SOH. Die Integration misst ihn deshalb selbst:
1. Entlädt der Speicher am Stück um mindestens **40 Prozentpunkte**, z. B. von 90 % auf 35 %, wird die dabei entnommene Energie durch den gefallenen Ladestand geteilt. Das ergibt die nutzbare Kapazität.
2. Der **Median der letzten 10 Messungen** geteilt durch die Nennkapazität ist der SOH.

Einzelmessungen sind auf etwa ±3 bis 5 % genau, der Trend über Monate ist aussagekräftig. **Im Winter gibt es meist keine Messung**, weil der Speicher kaum geladen wird. Die erste Schätzung kommt im Frühjahr.

**Vollzyklen** = gesamte Entladung / Nennkapazität. Huawei LUNA2000 ist für etwa 6.000 Zyklen ausgelegt.

### Strings

Beide Strings haben je 10 Module nach Süd und sollten deshalb praktisch gleich viel erzeugen. Verglichen wird der Ertrag je kWp der letzten 7 vollständigen Tage, sobald jeder String mindestens 2 kWh erzeugt hat. Eine Abweichung über 10 % gilt als **auffällig**. Mögliche Ursachen:
- Verschmutzung oder Laub
- Schnee, der nur teilweise abgerutscht ist
- neue Verschattung
- ein defektes Modul oder ein defekter Stecker

Einzelne Tage mit Schnee oder Reif können ausreißen. Erst eine Abweichung, die über Wochen bleibt, deutet auf ein Problem hin.

## Dashboard

`karte-pv.yaml` als Markdown-Karte einfügen: *Dashboard bearbeiten → + → Markdown → Code-Editor anzeigen*. Sie zeigt die Monatstabelle, das laufende Jahr, den Speicher und die Strings.

Für Diagramme eignet sich zusätzlich das eingebaute **Energie-Dashboard**. Dort werden dieselben Lifetime-Zähler eingetragen.
