"""Konstanten für PV-Auswertung."""

DOMAIN = "pvauswertung"

# Zählerstände (kWh, fortlaufend)
CONF_PRODUCTION = "production"
CONF_IMPORT = "grid_import"
CONF_EXPORT = "grid_export"
CONF_CHARGE = "battery_charge"
CONF_DISCHARGE = "battery_discharge"
COUNTERS = (CONF_PRODUCTION, CONF_IMPORT, CONF_EXPORT, CONF_CHARGE, CONF_DISCHARGE)
SHORT = {
    CONF_PRODUCTION: "p",
    CONF_IMPORT: "i",
    CONF_EXPORT: "e",
    CONF_CHARGE: "c",
    CONF_DISCHARGE: "d",
}

# Speicher
CONF_SOC = "battery_soc"
CONF_CAPACITY = "battery_capacity"

# Strings (W) und ihre Leistung (kWp)
CONF_STRING1 = "string1_power"
CONF_STRING2 = "string2_power"
CONF_KWP1 = "string1_kwp"
CONF_KWP2 = "string2_kwp"

CONF_PRICE = "price"
CONF_FEED_IN = "feed_in"

DEFAULT_CAPACITY = 10.0
DEFAULT_KWP = 3.8
DEFAULT_PRICE = 0.30
DEFAULT_FEED_IN = 0.082

MAX_STEP_KWH = 100.0
# Statistik-Übernahme: Stundenwerte darüber sind Messfehler (z. B. 21474836 kWh
# = Überlauf eines 32-Bit-Zählers, oder der ganze Zählerstand nach einem
# vermeintlichen Zähler-Reset) und werden verworfen. Nachholwerte nach einem
# Ausfall der Integration (z. B. 130 kWh für drei Tage) bleiben erhalten.
MAX_HOURLY_KWH = 1000.0
BACKFILL_VERSION = 3
MONTHS_KEPT = 60
STRING_DAYS_KEPT = 60
SOH_MIN_DSOC = 40          # Prozentpunkte am Stück entladen für eine Messung
SOH_ESTIMATES = 10         # Median über die letzten Messungen
STRING_ALERT = 10.0        # % Abweichung zwischen den Strings (7 Tage)
STRING_MIN_KWH = 2.0       # Mindestertrag je String für den Vergleich
