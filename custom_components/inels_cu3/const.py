"""Konštanty integrácie iNELS CU3."""
DOMAIN = "inels_cu3"

CONF_SEPARATOR = "separator"
CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_PORT = 1111
DEFAULT_SEPARATOR = " "
DEFAULT_SCAN_INTERVAL = 10          # s – pravidelné čítanie všetkých prvkov (poistka popri udalostiach)

PLATFORMS = ["binary_sensor", "button", "climate", "cover", "light", "sensor", "switch"]

SERVICE_IMPORT_MAP = "import_map"
SERVICE_SET_VALUE = "set_value"

STORAGE_VERSION = 1
COUNTER_WRAP = 65536                # čítače v CU sú 16-bitové

# kúrenie – Control-Manual-IN (manuál iDM3 kap. 15.7)
MANUAL_AUTO = 0
MANUAL_ANTIFREEZE = 5
MANUAL_MAX = 6
MANUAL_TEMP = 7
