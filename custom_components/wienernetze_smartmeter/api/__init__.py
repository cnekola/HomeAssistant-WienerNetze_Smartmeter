"""API-Schicht: austauschbare Clients."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from ..const import (
    AUTH_PORTAL,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_BUSINESS_PARTNER,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_MANUAL_ZAEHLPUNKT,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from .base import ApiAuthError, ApiError, SmartMeterClient
from .official import OfficialApiClient
from .portal import PortalClient

__all__ = ["ApiAuthError", "ApiError", "SmartMeterClient", "create_client"]


def create_client(hass: HomeAssistant, data: dict) -> SmartMeterClient:
    """Passenden Client anhand der Konfiguration bauen.

    Eigene Sitzung (eigener Cookie-Speicher), damit die Anmeldung beim
    Portal nicht mit anderen Integrationen vermischt wird.
    """
    session = async_create_clientsession(hass)
    if data.get(CONF_AUTH_MODE) == AUTH_PORTAL:
        return PortalClient(
            session,
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            business_partner=data.get(CONF_BUSINESS_PARTNER) or None,
            zaehlpunkt=data.get(CONF_MANUAL_ZAEHLPUNKT) or None,
        )
    return OfficialApiClient(
        session,
        data[CONF_CLIENT_ID],
        data[CONF_CLIENT_SECRET],
        data[CONF_API_KEY],
    )
