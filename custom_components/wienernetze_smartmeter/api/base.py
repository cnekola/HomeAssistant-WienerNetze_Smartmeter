"""Gemeinsame Schnittstelle aller API-Clients (offizielle API, Portal-Login, Demo)."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from ..logic import DailyValue, MeterPoint, QuarterValue


class ApiError(Exception):
    """Allgemeiner API-Fehler (Netzwerk, unerwartete Antwort)."""


class ApiAuthError(ApiError):
    """Anmeldung fehlgeschlagen (Zugangsdaten falsch oder abgelaufen)."""


class SmartMeterClient(Protocol):
    """Was die Integration von einem Client erwartet.

    Neue Datenquelle = neue Klasse, die diese drei Methoden liefert.
    Der Rest der Integration ändert sich dadurch nicht.
    """

    async def async_get_meter_points(self) -> list[MeterPoint]:
        """Zählpunkte des Kontos."""

    async def async_get_daily_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[DailyValue]:
        """Tageswerte (kWh Netzbezug) von `start` bis `end` (jeweils inklusive)."""

    async def async_get_quarter_hour_values(
        self, zaehlpunkt: str, start: date, end: date
    ) -> list[QuarterValue]:
        """Viertelstundenwerte (kWh) von `start` bis `end` (jeweils inklusive)."""
