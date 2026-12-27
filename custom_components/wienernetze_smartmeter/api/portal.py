"""Client für das Smart Meter-Webportal (B2C): Anmeldung mit Benutzer und Passwort.

STATUS: Anmeldung und Abruf sind umgesetzt, aber NOCH NIE gegen das echte Portal
gelaufen. Gesichert (öffentliche Portal-Konfiguration und Programmcode der Seite,
Stand 20.12.2026): Keycloak-Adresse, Realm, Client, PKCE, Basisadressen, Pfad und
Parameter der Verbrauchsabfrage.
NICHT gesichert (beim ersten Lauf im Log prüfen, es werden nur Feldnamen
geloggt, nie Werte, Token oder Passwörter):
- Formular-Anmeldung ohne Browser (Aufbau der Keycloak-Seite)
- Ermittlung von Geschäftspartner und Zählpunkt (sonst manuell eintragen)
- Aufbau der Antwort von /user/messwerte/bewegungsdaten und die Einheit
Den API-Key des Portals liest der Client zur Laufzeit aus der öffentlichen
Portal-Konfiguration. Er steht nicht im Code.
"""

from __future__ import annotations

import base64
import hashlib
import html
import logging
import re
import secrets
import time as time_mod
from collections.abc import Iterator
from datetime import date, datetime, time
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse
from zoneinfo import ZoneInfo

import aiohttp

from ..logic import DailyValue, MeterPoint, QuarterValue
from .base import ApiAuthError, ApiError

_LOGGER = logging.getLogger(__name__)

KEYCLOAK_URL = "https://log.wien/auth"
REALM = "logwien"
CLIENT_ID = "wn-smartmeter"
REDIRECT_URI = "https://smartmeter-web.wienernetze.at/"
APP_CONFIG_URL = "https://smartmeter-web.wienernetze.at/assets/app-config.json"
DEFAULT_B2C_URL = "https://api.wstw.at/gateway/WN_SMART_METER_PORTAL_API_B2C/1.0"
DEFAULT_WNSM_URL = "https://service.wienernetze.at/sm/api"
PATH_BEWEGUNGSDATEN = "/user/messwerte/bewegungsdaten"
PATH_REGISTRATIONS = "/user/business-partner-registrations-extended"
PATH_PROFILE = "/user/profile"

# Gateway-Header für den API-Key (derselbe Gateway wie bei der offiziellen API).
API_KEY_HEADER = "x-Gateway-APIKey"

# Rollen laut Portal-Code: V001/V002 = Verbrauch (Viertelstunde/Tag),
# E001/E002 = Einspeisung, PMAX = Leistungsspitze.
ROLE_CONSUMPTION_QUARTER = "V001"
ROLE_CONSUMPTION_DAY = "V002"
AGGREGATE_NONE = "NONE"
AGGREGATE_DAY = "SUM_PER_DAY"

UNIT_TO_KWH = {"WH": 0.001, "KWH": 1.0}
_VALUE_KEYS = ("messwert", "wert", "value")
_TIME_KEYS = ("zeitVon", "zeitpunktVon", "zeitpunkt", "zeit", "von")
_BP_KEYS = ("geschaeftspartner", "geschaeftspartnernummer", "businessPartner")
_ZP_KEYS = ("zaehlpunktnummer", "zaehlpunkt")

_TZ = ZoneInfo("Europe/Vienna")
_TOKEN_SAFETY_SECONDS = 30


def make_pkce() -> tuple[str, str]:
    """(code_verifier, code_challenge) für PKCE S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_auth_url(state: str, nonce: str, challenge: str) -> str:
    """Adresse der Anmeldeseite (wie sie der Browser aufruft)."""
    query = urlencode(
        {
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "state": state,
            "response_mode": "fragment",
            "response_type": "code",
            "scope": "openid",
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/auth?{query}"


def token_url() -> str:
    return f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/token"


def extract_code(location: str) -> str:
    """Autorisierungscode aus der Rücksprungadresse (Fragment oder Query)."""
    parsed = urlparse(location)
    params = parse_qs(parsed.fragment or parsed.query)
    codes = params.get("code")
    if not codes:
        raise ApiAuthError(
            "Anmeldung fehlgeschlagen: kein Code in der Rücksprungadresse."
        )
    return codes[0]


class _FormParser(HTMLParser):
    """Sammelt Formulare mit Zieladresse und Eingabefeldern (nur Namen, Startwerte)."""

    def __init__(self) -> None:
        super().__init__()
        self.forms: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: (v or "") for k, v in attrs}
        if tag == "form":
            self._current = {
                "id": values.get("id", ""),
                "action": values.get("action", ""),
                "fields": {},
            }
            self.forms.append(self._current)
        elif tag in ("input", "button") and self._current is not None:
            name = values.get("name")
            if name and values.get("type", "text") != "password":
                self._current["fields"].setdefault(name, values.get("value", ""))
            elif name:
                self._current["fields"].setdefault(name, "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._current = None


def parse_login_form(page: str) -> tuple[str, dict[str, str]]:
    """(Ziel-Adresse, Felder mit Startwerten) des Anmeldeformulars der Keycloak-Seite.

    Die Anmeldung läuft in Schritten (erst E-Mail, dann Passwort): jede Seite hat
    ein Formular `kc-login-form` bzw. eines mit `login-actions` in der Adresse.
    """
    parser = _FormParser()
    parser.feed(page)
    candidates = [
        f
        for f in parser.forms
        if f["action"]
        and (
            f["id"] in ("kc-login-form", "kc-form-login")
            or "login-actions" in f["action"]
        )
    ]
    if not candidates:
        raise ApiError("Anmeldeseite hat sich geändert: kein Anmeldeformular gefunden.")
    form = candidates[0]
    return html.unescape(form["action"]), dict(form["fields"])


def parse_login_form_action(page: str) -> str:
    """Nur die Ziel-Adresse (siehe parse_login_form)."""
    return parse_login_form(page)[0]


def login_page_error(page: str) -> str | None:
    """Fehlermeldung der Anmeldeseite (z. B. falsches Passwort), sonst None."""
    match = re.search(
        r"id=[\"']input-error[\"'][^>]*>(.*?)</|kc-feedback-text[\"'][^>]*>(.*?)</",
        page,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None
    text = match.group(1) or match.group(2) or ""
    return (
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(text))).strip() or None
    )


def page_hint(page: str) -> str:
    """Kurzbeschreibung einer Anmeldeseite für Fehlermeldungen: Titel, Meldung, Felder."""
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    parser = _FormParser()
    parser.feed(page)
    fields = sorted({n for f in parser.forms for n in f["fields"]})
    text = re.sub(r"\s+", " ", title.group(1)).strip() if title else "?"
    return (
        f"Seite '{text[:60]}', Meldung '{login_page_error(page) or '-'}', "
        f"Felder {fields}"
    )


def describe(obj: Any, depth: int = 4) -> Any:
    """Nur die Struktur (Feldnamen, Typen), keine Werte. Für Log-Ausgaben."""
    if depth <= 0:
        return "…"
    if isinstance(obj, dict):
        return {k: describe(v, depth - 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [describe(obj[0], depth - 1)] if obj else []
    return type(obj).__name__


def _walk(obj: Any) -> Iterator[dict]:
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk(value)


def find_first(obj: Any, keys: tuple[str, ...]) -> str | None:
    """Erster Textwert unter einem der Schlüssel, irgendwo in der Struktur."""
    for node in _walk(obj):
        for key in keys:
            value = node.get(key)
            if isinstance(value, (str, int)) and str(value):
                return str(value)
    return None


def find_all(obj: Any, keys: tuple[str, ...]) -> list[str]:
    seen: list[str] = []
    for node in _walk(obj):
        for key in keys:
            value = node.get(key)
            if isinstance(value, (str, int)) and str(value) and str(value) not in seen:
                seen.append(str(value))
    return seen


def parse_time(value: Any) -> datetime:
    """ISO-Text oder Epoch (s/ms) als lokale, zeitzonenbehaftete Zeit."""
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, tz=_TZ)
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_TZ)
    return dt.astimezone(_TZ)


def extract_series(payload: Any) -> list[tuple[datetime, float]]:
    """Werte als (Beginn, kWh) aus einer bewegungsdaten-Antwort.

    Tolerant gegenüber dem genauen Aufbau: sucht Einträge mit Zahlenwert und
    Zeitfeld und nimmt die Einheit vom nächsten Eintrag mit `einheit`.
    Fehlt die Einheit, wird nicht geraten.
    """

    def visit(
        node: Any, unit: str | None
    ) -> Iterator[tuple[datetime, float, str | None]]:
        if isinstance(node, dict):
            descriptor = node.get("descriptor")
            found = node.get("einheit") or (
                descriptor.get("einheit") if isinstance(descriptor, dict) else None
            )
            unit = str(found).upper() if found else unit
            vkey = next(
                (k for k in _VALUE_KEYS if isinstance(node.get(k), (int, float))), None
            )
            tkey = next((k for k in _TIME_KEYS if node.get(k) not in (None, "")), None)
            if vkey and tkey:
                yield parse_time(node[tkey]), float(node[vkey]), unit
            for child in node.values():
                if isinstance(child, (dict, list)):
                    yield from visit(child, unit)
        elif isinstance(node, list):
            for child in node:
                yield from visit(child, unit)

    out: list[tuple[datetime, float]] = []
    for start, value, unit in visit(payload, None):
        if unit not in UNIT_TO_KWH:
            raise ApiError(
                f"Einheit der Messwerte unbekannt ({unit!r}). Struktur: {describe(payload)}"
            )
        out.append((start, value * UNIT_TO_KWH[unit]))
    return out


def sum_by_local_day(rows: list[tuple[datetime, float]]) -> list[DailyValue]:
    """Summiert Werte je lokalem Kalendertag (Tageswerte bleiben unverändert)."""
    totals: dict[date, float] = {}
    for moment, kwh in rows:
        day = moment.astimezone(_TZ).date()
        totals[day] = totals.get(day, 0.0) + kwh
    return [DailyValue(day=d, kwh=v) for d, v in sorted(totals.items())]


def _iso(moment: datetime) -> str:
    """UTC-Zeitstempel mit Millisekunden wie im Portal (…T..:..:..mmmZ)."""
    utc = moment.astimezone(ZoneInfo("UTC"))
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def build_bewegungsdaten_params(
    business_partner: str,
    zaehlpunkt: str,
    role: str,
    start: date,
    end: date,
    aggregate: str,
) -> dict[str, str]:
    """Abfrage-Parameter; `start` und `end` sind lokale Kalendertage (inklusive)."""
    von = datetime.combine(start, time.min, tzinfo=_TZ)
    bis = datetime.combine(end, time.max.replace(microsecond=0), tzinfo=_TZ)
    return {
        "geschaeftspartner": business_partner,
        "zaehlpunktnummer": zaehlpunkt,
        "rolle": role,
        "zeitpunktVon": _iso(von),
        "zeitpunktBis": _iso(bis),
        "aggregat": aggregate,
        "wandler": "false",
    }


class PortalClient:
    """Anmeldung wie im Browser; Daten über das Gateway des Portals."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        business_partner: str | None = None,
        zaehlpunkt: str | None = None,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._business_partner = business_partner
        self._manual_zaehlpunkt = zaehlpunkt
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._config: dict[str, Any] | None = None

    # ---- Konfiguration und Anmeldung -------------------------------------------------

    async def _async_config(self) -> dict[str, Any]:
        """Öffentliche Portal-Konfiguration (Adressen und Gateway-Key)."""
        if self._config is None:
            try:
                async with self._session.get(
                    APP_CONFIG_URL, timeout=aiohttp.ClientTimeout(total=30)
                ) as resp:
                    if resp.status >= 400:
                        raise ApiError(
                            f"Portal-Konfiguration nicht abrufbar (HTTP {resp.status})"
                        )
                    self._config = await resp.json(content_type=None)
            except aiohttp.ClientError as err:
                raise ApiError(f"Portal-Konfiguration nicht abrufbar: {err}") from err
        return self._config

    async def _async_login(self) -> str:
        """Keycloak-Formular-Anmeldung mit PKCE, liefert das Access-Token."""
        verifier, challenge = make_pkce()
        auth_url = build_auth_url(
            secrets.token_urlsafe(16), secrets.token_urlsafe(16), challenge
        )
        timeout = aiohttp.ClientTimeout(total=30)
        try:
            # Alte Anmelde-Cookies verwerfen, sonst leitet Keycloak ohne Formular weiter.
            self._session.cookie_jar.clear()
            location = ""
            async with self._session.get(
                auth_url, allow_redirects=False, timeout=timeout
            ) as resp:
                if resp.status in (302, 303):
                    location = resp.headers.get("Location", "")
                elif resp.status >= 400:
                    raise ApiError(
                        f"Anmeldeseite nicht erreichbar (HTTP {resp.status})"
                    )
                page = await resp.text()
            # Weiterleitung ohne Code: der Anmeldeseite folgen (bis zu 3 Mal).
            for _hop in range(3):
                if not location or "code=" in location:
                    break
                async with self._session.get(
                    location, allow_redirects=False, timeout=timeout
                ) as resp:
                    page = await resp.text()
                    location = (
                        resp.headers.get("Location", "")
                        if resp.status in (302, 303)
                        else ""
                    )
            for _step in range(
                4 if not location else 0
            ):  # E-Mail-Schritt, Passwort-Schritt, Reserve
                action, fields = parse_login_form(page)
                if "password" in fields:
                    fields["password"] = self._password
                if "username" in fields:
                    fields["username"] = self._username
                if "password" not in fields and "username" not in fields:
                    raise ApiError(
                        f"Unbekannter Anmeldeschritt, Felder: {sorted(fields)}. "
                        "Eventuell ist ein weiterer Schritt nötig (z. B. zweiter Faktor)."
                    )
                _LOGGER.debug(
                    "Wiener Netze Portal: Anmeldeschritt %s: %s",
                    _step + 1,
                    page_hint(page),
                )
                async with self._session.post(
                    action, data=fields, allow_redirects=False, timeout=timeout
                ) as resp:
                    if resp.status in (302, 303):
                        location = resp.headers.get("Location", "")
                        break
                    page = await resp.text()
                    message = login_page_error(page)
                    if message:
                        raise ApiAuthError(f"Anmeldung abgelehnt: {message}")
                    if resp.status >= 400:
                        raise ApiError(
                            f"Anmeldung unerwartet beantwortet (HTTP {resp.status})."
                        )
            if not location:
                raise ApiError(
                    f"Anmeldung nicht abgeschlossen (zu viele Schritte). Letzte {page_hint(page)}"
                )
            code = extract_code(location)
            async with self._session.post(
                token_url(),
                data={
                    "grant_type": "authorization_code",
                    "client_id": CLIENT_ID,
                    "code": code,
                    "redirect_uri": REDIRECT_URI,
                    "code_verifier": verifier,
                },
                timeout=timeout,
            ) as resp:
                if resp.status >= 400:
                    body = (await resp.text())[:200]
                    raise ApiAuthError(
                        f"Token-Abruf abgelehnt (HTTP {resp.status}): {body}"
                    )
                payload = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise ApiError(f"Anmeldung fehlgeschlagen: {err}") from err
        token = payload.get("access_token")
        if not token:
            raise ApiAuthError("Anmeldung ohne Access-Token beantwortet.")
        self._token = token
        self._token_expires_at = time_mod.monotonic() + float(
            payload.get("expires_in", 240)
        )
        return token

    async def _async_token(self) -> str:
        if (
            self._token
            and time_mod.monotonic() < self._token_expires_at - _TOKEN_SAFETY_SECONDS
        ):
            return self._token
        return await self._async_login()

    # ---- Abfragen --------------------------------------------------------------------

    async def _async_get(
        self, base: str, path: str, params: dict[str, str] | None = None
    ) -> Any:
        config = await self._async_config()
        headers = {"Authorization": f"Bearer {await self._async_token()}"}
        api_key = config.get("b2cApiKey")
        if api_key:
            headers[API_KEY_HEADER] = api_key
        try:
            async with self._session.get(
                f"{base}{path}",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                if resp.status in (401, 403):
                    self._token = None
                    raise ApiAuthError(
                        f"Zugriff abgelehnt (HTTP {resp.status}) bei {path}"
                    )
                if resp.status >= 400:
                    body = (await resp.text())[:200]
                    raise ApiError(f"Abruf {path} HTTP {resp.status}: {body}")
                return await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise ApiError(f"Abruf {path} fehlgeschlagen: {err}") from err

    async def _async_discover(self) -> None:
        """Geschäftspartner (und Zählpunkt) aus dem Portal lesen, falls nicht eingetragen."""
        config = await self._async_config()
        wnsm = config.get("wnsmApiUrl", DEFAULT_WNSM_URL)
        last_error: ApiError | None = None
        for path in (PATH_REGISTRATIONS, PATH_PROFILE):
            try:
                payload = await self._async_get(wnsm, path)
            except ApiAuthError:
                raise
            except ApiError as err:
                last_error = err
                _LOGGER.warning("Wiener Netze Portal: %s nicht lesbar: %s", path, err)
                continue
            _LOGGER.info(
                "Wiener Netze Portal: Aufbau von %s: %s", path, describe(payload)
            )
            if self._business_partner is None:
                self._business_partner = find_first(payload, _BP_KEYS)
            if self._manual_zaehlpunkt is None:
                zps = find_all(payload, _ZP_KEYS)
                if zps:
                    self._manual_zaehlpunkt = zps[0]
            if self._business_partner:
                return
        raise ApiError(
            "Geschäftspartner nicht ermittelbar"
            + (f" ({last_error})" if last_error else "")
            + ". Bitte Geschäftspartnernummer und Zählpunkt bei der Einrichtung eintragen."
        )

    async def async_get_meter_points(self) -> list[MeterPoint]:
        if self._business_partner is None or self._manual_zaehlpunkt is None:
            await self._async_discover()
        if self._manual_zaehlpunkt is None:
            raise ApiError(
                "Zählpunkt nicht ermittelbar. Bitte bei der Einrichtung eintragen."
            )
        return [MeterPoint(zaehlpunkt=self._manual_zaehlpunkt)]

    async def _async_series(
        self,
        zaehlpunkt: str,
        start: date,
        end: date,
        role: str,
        aggregate: str = AGGREGATE_NONE,
    ) -> list[tuple[datetime, float]]:
        if self._business_partner is None:
            await self._async_discover()
        config = await self._async_config()
        params = build_bewegungsdaten_params(
            self._business_partner or "", zaehlpunkt, role, start, end, aggregate
        )
        # Die Adresse ist nicht dokumentiert: zuerst der Dienst, der auch das Profil
        # liefert (wnsmApiUrl), danach das B2C-Gateway.
        bases = [
            config.get("wnsmApiUrl", DEFAULT_WNSM_URL),
            config.get("b2cApiUrl", DEFAULT_B2C_URL),
        ]
        errors: list[str] = []
        payload = None
        for base in bases:
            try:
                payload = await self._async_get(base, PATH_BEWEGUNGSDATEN, params)
                break
            except ApiAuthError:
                raise
            except ApiError as err:
                errors.append(str(err))
        if payload is None:
            raise ApiError(" | ".join(errors))
        _LOGGER.debug(
            "Wiener Netze Portal: Aufbau der Messwerte-Antwort: %s", describe(payload)
        )
        return extract_series(payload)

    async def async_get_daily_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[DailyValue]:
        rows = await self._async_series(
            zaehlpunkt, start, end, ROLE_CONSUMPTION_DAY, AGGREGATE_DAY
        )
        return sum_by_local_day(rows)

    async def async_get_quarter_hour_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[QuarterValue]:
        rows = await self._async_series(
            zaehlpunkt, start, end, ROLE_CONSUMPTION_DAY
        )  # bei aggregat=NONE liefert diese Rolle Viertelstundenwerte
        _LOGGER.debug(
            "Wiener Netze Portal: Viertelstunden %s bis %s: %s Werte, %s verschiedene "
            "Zeitpunkte, erster %s, letzter %s, Abstand der ersten zwei %s",
            start,
            end,
            len(rows),
            len({t for t, _ in rows}),
            rows[0][0].isoformat() if rows else None,
            rows[-1][0].isoformat() if rows else None,
            (rows[1][0] - rows[0][0]) if len(rows) > 1 else None,
        )
        return [QuarterValue(start=t, kwh=kwh) for t, kwh in rows]
