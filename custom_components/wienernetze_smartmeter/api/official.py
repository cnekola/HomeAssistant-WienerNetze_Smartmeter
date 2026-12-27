"""Client für die offizielle WN_SMART_METER_API (Wiener Stadtwerke API-Portal).

STATUS: URLs, Pfade, Parameternamen und Antwortformat stammen aus dem OpenAPI-Export
der API (Developer Portal, 22.12.2026). NOCH NICHT gegen die echte API getestet.
Offen ist nur die Einheit der Messwerte (Annahme: Wh), die beim ersten
echten Abruf geprüft werden müssen.
"""

from __future__ import annotations

import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import aiohttp

from ..logic import DailyValue, MeterPoint, QuarterValue
from .base import ApiAuthError, ApiError

TOKEN_URL = "https://log.wien/auth/realms/logwien/protocol/openid-connect/token"  # laut Postman-Beispiel
BASE_URL = "https://api.wstw.at/gateway/WN_SMART_METER_API/1.0"
API_KEY_HEADER = "x-Gateway-APIKey"  # laut OpenAPI securitySchemes
PATH_METER_POINTS = "/zaehlpunkte"
PATH_MEASUREMENTS = "/zaehlpunkte/{zaehlpunkt}/messwerte"

# Laut "Erste Schritte" (PDF) erlaubte Werte für `wertetyp`: QUARTER_HOUR, DAY, METER_READ
WERTETYP_DAY = "DAY"
WERTETYP_QUARTER = "QUARTER_HOUR"
# Datumsformat der Parameter datumVon/datumBis laut PDF: YYYY-MM-DD
DATE_FORMAT = "%Y-%m-%d"

LOCAL_TZ = ZoneInfo("Europe/Vienna")
# Einheit (aus `einheit`, Großschreibung) -> Faktor nach kWh. ANNAHME: Wh
UNIT_TO_KWH = {"WH": 0.001, "KWH": 1.0}


def parse_time(value: str) -> datetime:
    """ISO-Zeitstempel ('...Z' oder mit Offset) als tz-aware lokale Zeit."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    return dt.astimezone(LOCAL_TZ)


def extract_consumption(payload: dict) -> list[tuple[datetime, float]]:
    """Bezugswerte (OBIS 1-x:1.*) als (Beginn, kWh) aus einer Messwerte-Antwort.

    Einspeisung (OBIS 1-x:2.*) wird ignoriert. Unbekannte Einheit -> ApiError.
    """
    out: list[tuple[datetime, float]] = []
    for werk in payload.get("zaehlwerke", []):
        obis = str(werk.get("obisCode", ""))
        if ":1." not in obis:
            continue
        unit = str(werk.get("einheit", "")).upper()
        if unit not in UNIT_TO_KWH:
            raise ApiError(f"Unbekannte Einheit '{werk.get('einheit')}' (OBIS {obis})")
        factor = UNIT_TO_KWH[unit]
        for m in werk.get("messwerte", []):
            out.append((parse_time(m["zeitVon"]), float(m["messwert"]) * factor))
    return out


class OfficialApiClient:
    """OAuth2-Client mit Token-Cache."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        client_id: str,
        client_secret: str,
        api_key: str,
    ) -> None:
        self._session = session
        self._client_id = client_id
        self._client_secret = client_secret
        self._api_key = api_key
        self._token: str | None = None
        self._token_expires_at = 0.0

    def _ensure_configured(self) -> None:
        if not (TOKEN_URL and BASE_URL and API_KEY_HEADER):
            raise ApiError(
                "Offizielle API noch nicht konfiguriert: URLs/Header aus der "
                "Doku in api/official.py eintragen."
            )

    async def _async_token(self) -> str:
        """Token holen (Client Credentials) und bis kurz vor Ablauf wiederverwenden."""
        if self._token and time.monotonic() < self._token_expires_at - 60:
            return self._token
        self._ensure_configured()
        data = {
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._client_secret,
        }
        try:
            async with self._session.post(
                TOKEN_URL, data=data, timeout=aiohttp.ClientTimeout(total=30)
            ) as resp:
                if resp.status in (400, 401, 403):
                    body = (await resp.text())[:300]
                    raise ApiAuthError(
                        f"Anmeldung abgelehnt (HTTP {resp.status}): {body}"
                    )
                if resp.status >= 400:
                    body = (await resp.text())[:300]
                    raise ApiError(f"Token-Abruf HTTP {resp.status}: {body}")
                payload = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise ApiError(f"Token-Abruf fehlgeschlagen: {err}") from err
        self._token = payload["access_token"]
        self._token_expires_at = time.monotonic() + float(
            payload.get("expires_in", 300)
        )
        return self._token

    async def _async_get(self, path: str, params: dict[str, str]) -> dict:
        token = await self._async_token()
        headers = {"Authorization": f"Bearer {token}", API_KEY_HEADER: self._api_key}
        try:
            async with self._session.get(
                f"{BASE_URL}{path}",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                if resp.status in (401, 403):
                    self._token = None
                    body = (await resp.text())[:300]
                    raise ApiAuthError(
                        f"Zugriff abgelehnt (HTTP {resp.status}): {body}"
                    )
                if resp.status >= 400:
                    body = (await resp.text())[:300]
                    raise ApiError(f"Abruf {path} HTTP {resp.status}: {body}")
                return await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise ApiError(f"Abruf fehlgeschlagen: {err}") from err

    async def async_get_meter_points(self) -> list[MeterPoint]:
        payload = await self._async_get(PATH_METER_POINTS, {})
        # Laut Doku liegt die Liste unter "$rootArray"; echte API liefert evtl. direkt eine Liste.
        items = payload.get("$rootArray", []) if isinstance(payload, dict) else payload
        return [
            MeterPoint(
                zaehlpunkt=item["zaehlpunktnummer"], name=item.get("zaehlpunktname", "")
            )
            for item in items
        ]

    async def _async_measurements(
        self, zaehlpunkt: str, start: date, end: date, wertetyp: str
    ) -> list[tuple[datetime, float]]:
        params = {
            "datumVon": start.strftime(DATE_FORMAT),
            "datumBis": end.strftime(DATE_FORMAT),
            "wertetyp": wertetyp,
        }
        payload = await self._async_get(
            PATH_MEASUREMENTS.format(zaehlpunkt=zaehlpunkt), params
        )
        return extract_consumption(payload)

    async def async_get_daily_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[DailyValue]:
        rows = await self._async_measurements(zaehlpunkt, start, end, WERTETYP_DAY)
        return [DailyValue(day=t.date(), kwh=kwh) for t, kwh in rows]

    async def async_get_quarter_hour_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[QuarterValue]:
        rows = await self._async_measurements(zaehlpunkt, start, end, WERTETYP_QUARTER)
        return [QuarterValue(start=t, kwh=kwh) for t, kwh in rows]
