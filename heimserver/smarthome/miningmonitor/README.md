# Mining-Monitor

Eine eigene Home-Assistant-Integration für Bitcoin-Solominer mit **AxeOS-Firmware** (Bitaxe, NerdQAxe und ähnliche) an einem **public-pool**-Pool wie pool.solomining.de. Sie fragt die Miner im Heimnetz alle 30 Sekunden und den Pool alle 5 Minuten ab. Sie steuert nichts.

## Was angezeigt wird

**Je Miner:**
- Hashrate (TH/s), Leistung (W) und Effizienz (J/TH)
- ASIC- und Spannungswandler-Temperatur, Lüfter
- beste Difficulty seit dem Neustart und insgesamt
- akzeptierte und abgelehnte Shares, Laufzeit
- Energie heute und diesen Monat
- **Online** und **Problem** mit den Gründen

**Gesamt:**
- Hashrate, Leistung, Effizienz, Energie und Kosten
- **Blockchance** pro Tag, Monat und Jahr, dazu die erwartete Zeit bis zum Block
- Netzwerk-Difficulty und Blockhöhe
- bester Treffer aller Zeiten, auch in % der Netzwerk-Difficulty
- Worker und Hashrate aus Sicht des Pools
- **Problem gesamt** mit allen Hinweisen

### Blockchance

Für einen Block muss ein Hash die Netzwerk-Difficulty D erreichen. Bei der Hashrate H dauert das im Schnitt T = D × 2³² / H Sekunden. Die Chance, in einem Zeitraum t mindestens einen Block zu finden, ist 1 − e^(−t/T).

Bei 6 TH/s und D = 150 T sind das etwa 1 zu 1,2 Millionen pro Tag bzw. 0,03 % pro Jahr. Jeder Hash hat dieselbe Chance: Es gibt keinen Fortschritt, der sich ansammelt, und kein Glück, das sich aufbraucht.

### Hinweise (Problem-Melder)

| Hinweis | Bedingung |
|---|---|
| offline | länger als 2 Minuten keine Antwort |
| Hashrate niedrig | unter 70 % des Normalwerts (Soll-Hashrate der Firmware oder Median der letzten 24 h) |
| ASIC zu heiß | über 70 °C |
| Spannungswandler zu heiß | über 90 °C |
| Lüfter steht | 0 U/min bei über 50 °C |
| abgelehnte Shares | über 1 % (ab 100 Shares) |
| Hash-Fehler | über 3 % (neuere AxeOS) |
| Fallback-Pool aktiv / falscher Pool / andere Adresse | Stratum-Einstellungen passen nicht zum Pool |
| Pool kennt Worker nicht | Der Pool hat den Worker länger als 10 Minuten nicht gesehen. Prüfbar nur, wenn der Stratum-Benutzer die Form `Adresse.Workername` hat. |
| kürzlich neu gestartet | Neustart in der letzten halben Stunde |
| Überhitzungsschutz aktiv | die Firmware hat gedrosselt |
| Pool nicht erreichbar | die Pool-API antwortet seit 15 Minuten nicht |

## Installation

Die Miner brauchen eine **feste IP** in der FritzBox, sonst sind sie nach einem Neustart nicht mehr erreichbar.

Auf dem NUC:

```bash
cd ~/bildsynchronisation && git pull
sudo cp -r heimserver/smarthome/miningmonitor/custom_components/miningmonitor heimserver/smarthome/config/custom_components/
docker restart homeassistant
```

1. *Einstellungen → Geräte & Dienste → Integration hinzufügen → „Mining-Monitor“*
   - **Pool-API:** `https://pool.solomining.de/api`
   - **Bitcoin-Adresse:** deine Auszahlungsadresse, also das, was im Pool-Link nach `/app/` steht
   - **Strompreis**
2. Bei der Integration zweimal **„Miner hinzufügen“** wählen, je mit Name und IP: `192.168.178.200` und `192.168.178.83`.
3. **Dashboard „Mining“** anlegen, wie bei Klima und PV. Darin eine Markdown-Karte mit dem Inhalt von `karte-mining.yaml` einfügen.
4. **Optional:** die Automatisierung aus `automation-hinweise.yaml` für Push-Nachrichten anlegen.

**Pool-API prüfen:** Öffne im Browser `https://pool.solomining.de/api/network`. Dort sollte Text mit `"difficulty"` erscheinen. Kommt eine Fehlerseite, liegt die API woanders. Dann im Pool im Browser die Entwicklertools öffnen (F12 → Netzwerk), die Seite neu laden und nach Anfragen mit `client/` suchen. Deren Basisadresse unter *Konfigurieren* eintragen. Ohne Pool-API funktioniert alles bis auf die Worker-Prüfung, und die Netzwerk-Difficulty kommt dann von den Minern oder von blockchain.info.
