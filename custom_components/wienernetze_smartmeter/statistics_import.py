"""Import der Smart-Meter-Werte als externe Langzeitstatistik (Energie-Dashboard)."""

from __future__ import annotations

import re
from datetime import date, datetime

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .logic import HourPoint, StatPoint, local_day_bounds

try:  # neuere HA-Versionen
    from homeassistant.components.recorder.models import StatisticMeanType

    _MEAN_KWARGS: dict = {"mean_type": StatisticMeanType.NONE}
    _MEAN_ON_KWARGS: dict = {"mean_type": StatisticMeanType.ARITHMETIC}
except ImportError:  # ältere HA-Versionen
    _MEAN_KWARGS = {"has_mean": False}
    _MEAN_ON_KWARGS = {"has_mean": True}


def statistic_id_for(zaehlpunkt: str) -> str:
    """Stabile ID, z. B. wienernetze_smartmeter:<zaehlpunkt>_consumption."""
    slug = re.sub(r"[^a-z0-9]+", "_", zaehlpunkt.lower()).strip("_")
    return f"{DOMAIN}:{slug[-24:]}_consumption"


def _slug(zaehlpunkt: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", zaehlpunkt.lower()).strip("_")[-24:]


def hourly_statistic_id_for(zaehlpunkt: str) -> str:
    """Stundenverbrauch (kWh, laufende Summe) für die Heatmap."""
    return f"{DOMAIN}:{_slug(zaehlpunkt)}_hourly"


def peak_statistic_id_for(zaehlpunkt: str) -> str:
    """Leistung je Stunde in kW (Mittel, Minimum, höchste Viertelstunde)."""
    return f"{DOMAIN}:{_slug(zaehlpunkt)}_peak"


def _metadata(statistic_id: str, name: str) -> StatisticMetaData:
    return StatisticMetaData(
        has_sum=True,
        name=name,
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_of_measurement="kWh",
        unit_class="energy",
        **_MEAN_KWARGS,
    )


def async_import_power(
    hass: HomeAssistant, statistic_id: str, name: str, points: list[HourPoint]
) -> None:
    """Leistungsstatistik (kW) je Stunde schreiben: Mittel, Minimum, Maximum."""
    if not points:
        return
    meta = StatisticMetaData(
        has_sum=False,
        name=name,
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_of_measurement="kW",
        unit_class="power",
        **_MEAN_ON_KWARGS,
    )
    data = [
        StatisticData(start=p.start, mean=p.mean_kw, min=p.min_kw, max=p.max_kw)
        for p in points
    ]
    async_add_external_statistics(hass, meta, data)


async def async_last_imported(
    hass: HomeAssistant, statistic_id: str
) -> tuple[float, datetime] | None:
    """Letzte Summe und Startzeit der bereits importierten Statistik."""
    last = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, statistic_id, True, {"sum"}
    )
    rows = last.get(statistic_id)
    if not rows:
        return None
    row = rows[0]
    return float(row["sum"] or 0.0), dt_util.utc_from_timestamp(row["start"])


def async_import_points(
    hass: HomeAssistant, statistic_id: str, name: str, points: list[StatPoint]
) -> None:
    """Punkte in die Statistik schreiben (gleicher Start = überschreiben)."""
    if not points:
        return
    data = [StatisticData(start=p.start, state=p.state, sum=p.sum) for p in points]
    async_add_external_statistics(hass, _metadata(statistic_id, name), data)


async def async_day_change(
    hass: HomeAssistant, entity_id: str, day: date
) -> float | None:
    """Änderung (kWh) einer eigenen Energie-Entität über einen lokalen Kalendertag.

    Nutzt die Langzeitstatistik (Summenänderung), nicht den Rohzustand.
    """
    start, end = local_day_bounds(day, dt_util.get_default_time_zone())
    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.as_utc(start),
        dt_util.as_utc(end),
        {entity_id},
        "hour",
        None,
        {"change"},
    )
    rows = stats.get(entity_id)
    if not rows:
        return None
    return float(sum((row.get("change") or 0.0) for row in rows))
