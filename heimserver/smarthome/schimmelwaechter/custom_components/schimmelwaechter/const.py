"""Konstanten für den Schimmelwächter."""

DOMAIN = "schimmelwaechter"
SUBENTRY_TYPE = "raum"

# Einstellungen (entry.options)
CONF_OUTDOOR_TEMP = "outdoor_temp"
CONF_OUTDOOR_HUMIDITY = "outdoor_humidity"

# Pro Raum (subentry.data)
CONF_TEMP = "temp_sensor"
CONF_HUMIDITY = "humidity_sensor"
CONF_WINDOWS = "window_sensors"
CONF_FRSI = "frsi"

# Temperaturfaktor fRsi nach DIN 4108-2 für die kälteste Stelle (Außenecke):
# Oberflächentemperatur = außen + fRsi × (innen − außen). Mindestanforderung 0,70;
# Mauerwerk ab etwa 2000 (Poroton, Wärmeschutzverordnung 1995) erreicht in Ecken etwa 0,75–0,80.
DEFAULT_FRSI = 0.75

# Schimmel kann wachsen, wenn die Oberfläche über längere Zeit mehr als 80 % relative Feuchte hat.
CRITICAL_RH = 80.0
CONDENSATION_RH = 100.0
# Bewertung über die kritischen Stunden pro Tag
RISK_HIGH_H = 12.0
RISK_RAISED_H = 6.0
HISTORY_DAYS = 60
# Wirkung des Lüftens: absolute Feuchte so lange nach dem Schließen nochmals messen
EFFECT_DELAY_S = 15 * 60
WEAK_EFFECT_G = 0.5
MAX_GAP_S = 3 * 3600
