"""Konstanten für den Mining-Monitor."""

DOMAIN = "miningmonitor"
SUBENTRY_TYPE = "miner"

CONF_POOL_API = "pool_api"
CONF_ADDRESS = "btc_address"
CONF_PRICE = "price"
CONF_HOST = "host"

DEFAULT_POOL_API = "https://pool.solomining.de/api"
DEFAULT_PRICE = 0.30

MINER_INTERVAL = 30          # s
POOL_INTERVAL = 300          # s
DIFFICULTY_FALLBACK = "https://blockchain.info/q/getdifficulty"
TWO_32 = 4294967296

# Grenzen für Hinweise
OFFLINE_AFTER = 120          # s ohne Antwort
HASHRATE_LOW = 0.7           # unter 70 % des Sollwerts
TEMP_ASIC_MAX = 70.0         # °C
TEMP_VR_MAX = 90.0           # °C
REJECT_MAX = 1.0             # % abgelehnte Shares
ERROR_MAX = 3.0              # % Hash-Fehler (neuere AxeOS-Versionen)
POOL_STALE = 600             # s ohne Meldung beim Pool
