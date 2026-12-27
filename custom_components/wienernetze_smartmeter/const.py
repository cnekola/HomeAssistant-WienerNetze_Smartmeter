"""Konstanten für die Wiener Netze API Integration."""

from datetime import timedelta

DOMAIN = "wienernetze_smartmeter"

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_API_KEY = "api_key"
CONF_ZAEHLPUNKT = "zaehlpunkt"
CONF_REFERENCE_ENTITY = "reference_entity"
CONF_PV_ENTITY = "pv_entity"
CONF_AUTH_MODE = "auth_mode"
AUTH_PORTAL = "portal"
AUTH_API = "api"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_BUSINESS_PARTNER = "business_partner"
CONF_MANUAL_ZAEHLPUNKT = "manual_zaehlpunkt"

DEFAULT_REFERENCE_ENTITY = "sensor.gesamtenergie"

# Die Wiener Netze liefern Daten nur 1x täglich (Folgetag). Mehrmals täglich
# nachsehen, bis der Wert von gestern da ist.
UPDATE_INTERVAL = timedelta(hours=3)

# Beim ersten Start so viele Tage rückwirkend importieren.
BACKFILL_DAYS = 60

# Viertelstundenwerte in Blöcken dieser Länge abrufen (schont das Portal).
QUARTER_CHUNK_DAYS = 7
