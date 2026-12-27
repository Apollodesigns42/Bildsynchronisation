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
CONF_MULTISPLIT = "multisplit"
CONF_INDOOR_TEMP = "indoor_temp"
CONF_GRID = "grid_sensor"
CONF_DEFROST = "defrost_sensor"
CONF_GRID_SIGN = "grid_sign"
CONF_HOUSE = "house_sensor"
CONF_PV = "pv_sensor"
CONF_FEED_IN = "feed_in"
# Multisplit mit Außengerät (z. B. Smart M-Air ab 2026.12.2): ein Zähler und ein Betriebsstrom für alle
CONF_SYSTEM_ENERGY = "system_energy_sensor"
CONF_SYSTEM_CURRENT = "system_current_sensor"
GRID_IMPORT_POSITIVE = "import_positive"
GRID_EXPORT_POSITIVE = "export_positive"

# Pro Klimaanlage (subentry.data)
CONF_ENERGY = "energy_sensor"
CONF_CURRENT = "current_sensor"
CONF_CLIMATE = "climate_entity"
CONF_ROOM_TEMP = "room_temp_sensor"
CONF_PUMP = "pump_entity"

DEFAULT_PRICE = 0.30
DEFAULT_HEAT_BASE = 15.0
DEFAULT_COOL_BASE = 22.0
DEFAULT_VOLTAGE = 230.0
DEFAULT_POWER_FACTOR = 0.95
DEFAULT_INDOOR_TEMP = 21.0
DEFAULT_FEED_IN = 0.08

# Modell für den geschätzten COP: Gütegrad gegenüber Carnot und
# Temperaturabstände von Verflüssiger/Verdampfer zur Luft.
COP_GUETEGRAD = 0.5
COP_DELTA_INNEN = 20.0
COP_DELTA_AUSSEN = 6.0
COP_DELTA_KUEHL_INNEN = 12.0
COP_DELTA_KUEHL_AUSSEN = 12.0
COP_MIN = 1.0
COP_MAX = 7.0

# Verdichter läuft, wenn der Betriebsstrom darüber liegt. Laufphasen
# darunter gelten als Kurztakt.
COMPRESSOR_MIN_AMPS = 0.3
SHORT_CYCLE_MIN = 10

# Kondensatpumpe: läuft ab dieser Leistung; Hinweise bei langen oder sehr häufigen Läufen
PUMP_MIN_W = 3.0
PUMP_LONG_S = 300
PUMP_MAX_PER_HOUR = 30

# Langzeit-Zähler: Felder im Tagesverlauf
LONG_FIELDS = ("starts", "kurztakte", "laufzeit_h", "abtauen", "abtauen_min", "pumpen", "pumpen_min")

HISTORY_DAYS = 400
FACTOR_DAYS = 30
MIN_DEGREE_DAYS = 0.5
MAX_STEP_KWH = 50.0
