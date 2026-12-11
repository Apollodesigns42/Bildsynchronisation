"""Konstanten für den Fensterwächter."""

DOMAIN = "fensterwaechter"
SUBENTRY_TYPE = "raum"
EVENT = "fensterwaechter_ereignis"

# Raum (subentry.data)
CONF_WINDOWS = "window_sensors"
CONF_TEMPERATURE = "temperature_sensor"
CONF_CLIMATES = "climates"
CONF_USE_TEMPERATURE = "use_temperature"

# Global (entry.options)
CONF_OPEN_DELAY = "open_delay"          # s: so lange muss ein Kontakt offen sein
CONF_CLOSE_DELAY = "close_delay"        # s: so lange geschlossen, bevor es weitergeht
CONF_DROP = "temperature_drop"          # K Temperatursturz ...
CONF_DROP_MINUTES = "drop_minutes"      # ... innerhalb dieser Minuten
CONF_MAX_PAUSE = "max_pause"            # min: Pause nach Temperatur-Erkennung höchstens

DEFAULT_OPEN_DELAY = 60
DEFAULT_CLOSE_DELAY = 10
DEFAULT_DROP = 1.0
DEFAULT_DROP_MINUTES = 10
DEFAULT_MAX_PAUSE = 30

RISE_TO_CLOSE = 0.3      # K: steigt die Temperatur wieder um so viel, gilt das Fenster als zu
COOLDOWN_MINUTES = 30    # nach dem Fortsetzen keine neue Temperatur-Erkennung
