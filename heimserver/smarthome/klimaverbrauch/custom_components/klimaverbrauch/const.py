"""Konstanten für Klima-Verbrauch."""

DOMAIN = "klimaverbrauch"
SUBENTRY_TYPE = "klimaanlage"

# Globale Einstellungen (entry.options)
CONF_OUTDOOR = "outdoor_sensor"
CONF_PRICE = "price"
CONF_HEAT_BASE = "heat_base"
CONF_COOL_BASE = "cool_base"
CONF_VOLTAGE = "voltage"
CONF_POWER_FACTOR = "power_factor"

# Pro Klimaanlage (subentry.data)
CONF_ENERGY = "energy_sensor"
CONF_CURRENT = "current_sensor"

DEFAULT_PRICE = 0.30
DEFAULT_HEAT_BASE = 15.0
DEFAULT_COOL_BASE = 22.0
DEFAULT_VOLTAGE = 230.0
DEFAULT_POWER_FACTOR = 0.95

HISTORY_DAYS = 400
FACTOR_DAYS = 30
MIN_DEGREE_DAYS = 0.5
MAX_STEP_KWH = 50.0
