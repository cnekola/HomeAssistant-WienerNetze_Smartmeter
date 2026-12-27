"""Datenabruf und Statistik-Import."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiAuthError, ApiError, SmartMeterClient
from .const import (
    BACKFILL_DAYS,
    CONF_PV_ENTITY,
    CONF_REFERENCE_ENTITY,
    CONF_ZAEHLPUNKT,
    DOMAIN,
    QUARTER_CHUNK_DAYS,
    UPDATE_INTERVAL,
)
from .logic import (
    build_daily_statistics,
    build_hour_points,
    build_hourly_statistics,
    unmeasured_kwh,
)
from .statistics_import import (
    async_day_change,
    async_import_points,
    async_import_power,
    async_last_imported,
    hourly_statistic_id_for,
    peak_statistic_id_for,
    statistic_id_for,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class SmartMeterData:
    """Was die Sensoren anzeigen."""

    latest_day: date | None
    latest_kwh: float | None
    unmeasured_kwh: float | None


class SmartMeterCoordinator(DataUpdateCoordinator[SmartMeterData]):
    """Holt Tageswerte, importiert sie in die Statistik und berechnet die Differenz."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: SmartMeterClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=UPDATE_INTERVAL,
        )
        self._client = client
        self._zaehlpunkt: str = entry.data[CONF_ZAEHLPUNKT]
        self.statistic_id = statistic_id_for(self._zaehlpunkt)
        self.hourly_id = hourly_statistic_id_for(self._zaehlpunkt)
        self.peak_id = peak_statistic_id_for(self._zaehlpunkt)

    async def _async_update_data(self) -> SmartMeterData:
        tz = dt_util.get_default_time_zone()
        yesterday = dt_util.now().date() - timedelta(days=1)

        last = await async_last_imported(self.hass, self.statistic_id)
        if last is None:
            base_sum, after_day = 0.0, None
            start = yesterday - timedelta(days=BACKFILL_DAYS)
        else:
            base_sum = last[0]
            after_day = last[1].astimezone(tz).date()
            start = after_day + timedelta(days=1)

        values = []
        if start <= yesterday:
            try:
                values = await self._client.async_get_daily_values(
                    self._zaehlpunkt, start, yesterday
                )
            except ApiAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except ApiError as err:
                raise UpdateFailed(str(err)) from err

        points = build_daily_statistics(
            values, tz, base_sum=base_sum, after_day=after_day
        )
        async_import_points(
            self.hass,
            self.statistic_id,
            f"Wiener Netze Netzbezug {self._zaehlpunkt[-6:]}",
            points,
        )

        await self._async_import_hours(tz, yesterday)

        # Neuester bekannter Tag: frisch geholt oder zuletzt importiert
        latest_day = max((v.day for v in values), default=after_day)
        latest_kwh = next((v.kwh for v in values if v.day == latest_day), None)
        if latest_kwh is None and last is not None and latest_day == after_day:
            latest_kwh = self.data.latest_kwh if self.data else None
        if latest_kwh is None and latest_day is not None:
            # Nach einem Neustart gibt es noch keine Daten im Speicher und keinen
            # neuen Tag: den Wert des letzten Tages einmal gezielt nachladen.
            try:
                one = await self._client.async_get_daily_values(
                    self._zaehlpunkt, latest_day, latest_day
                )
            except ApiAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except ApiError as err:
                _LOGGER.debug("Wiener Netze: letzter Tag nicht abrufbar: %s", err)
            else:
                latest_kwh = next((v.kwh for v in one if v.day == latest_day), None)

        diff = await self._async_difference(latest_day, latest_kwh)
        return SmartMeterData(latest_day, latest_kwh, diff)

    async def _async_difference(
        self, day: date | None, smart_kwh: float | None
    ) -> float | None:
        if day is None or smart_kwh is None:
            return None
        options = self.config_entry.options
        reference = options.get(CONF_REFERENCE_ENTITY) or self.config_entry.data.get(
            CONF_REFERENCE_ENTITY
        )
        if not reference:
            return None
        own = await async_day_change(self.hass, reference, day)
        if own is None:
            return None
        pv_entity = options.get(CONF_PV_ENTITY) or self.config_entry.data.get(
            CONF_PV_ENTITY
        )
        pv = (
            await async_day_change(self.hass, pv_entity, day) if pv_entity else 0.0
        ) or 0.0
        return round(unmeasured_kwh(smart_kwh, own, pv), 3)

    async def _async_import_hours(self, tz, yesterday: date) -> None:
        """Viertelstundenwerte holen und als Stunden- und Leistungsstatistik ablegen.

        Fehler hier dürfen die Tageswerte nicht stören: sie werden nur gemeldet.
        """
        last = await async_last_imported(self.hass, self.hourly_id)
        if last is None:
            base_sum, after_hour = 0.0, None
            start = yesterday - timedelta(days=BACKFILL_DAYS)
        else:
            base_sum, after_hour = last
            start = after_hour.astimezone(tz).date()
        if start > yesterday:
            return

        quarters = []
        day = start
        while day <= yesterday:
            end = min(day + timedelta(days=QUARTER_CHUNK_DAYS - 1), yesterday)
            try:
                quarters += await self._client.async_get_quarter_hour_values(
                    self._zaehlpunkt, day, end
                )
            except ApiAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except ApiError as err:
                _LOGGER.warning(
                    "Wiener Netze: Viertelstundenwerte %s bis %s nicht abrufbar: %s",
                    day,
                    end,
                    err,
                )
                break
            day = end + timedelta(days=1)

        _LOGGER.debug(
            "Wiener Netze: Abruf %s bis %s, ab %s, %s Viertelstunden gesamt",
            start,
            yesterday,
            after_hour,
            len(quarters),
        )
        sums = build_hourly_statistics(quarters, base_sum, after_hour)
        hours = build_hour_points(quarters, after_hour)
        async_import_points(
            self.hass,
            self.hourly_id,
            f"Wiener Netze Stundenverbrauch {self._zaehlpunkt[-6:]}",
            sums,
        )
        async_import_power(
            self.hass,
            self.peak_id,
            f"Wiener Netze Leistung {self._zaehlpunkt[-6:]}",
            hours,
        )
        _LOGGER.debug(
            "Wiener Netze: %s Viertelstunden, %s volle Stunden importiert",
            len(quarters),
            len(hours),
        )
