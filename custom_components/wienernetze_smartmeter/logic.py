"""Reine Rechenlogik ohne Home-Assistant-Abhängigkeit (einfach testbar)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo


@dataclass(frozen=True)
class MeterPoint:
    """Ein Zählpunkt (Smart Meter)."""

    zaehlpunkt: str
    name: str = ""


@dataclass(frozen=True)
class DailyValue:
    """Tagesverbrauch (Netzbezug) in kWh für einen lokalen Kalendertag."""

    day: date
    kwh: float


@dataclass(frozen=True)
class QuarterValue:
    """Viertelstundenverbrauch in kWh. `start` ist der Beginn (tz-aware)."""

    start: datetime
    kwh: float


@dataclass(frozen=True)
class StatPoint:
    """Ein Punkt der externen Statistik (stundengenau, laufende Summe)."""

    start: datetime
    state: float
    sum: float


def _dedupe_days(values: Iterable[DailyValue]) -> list[DailyValue]:
    """Pro Tag nur ein Wert (der letzte gewinnt), aufsteigend sortiert."""
    by_day: dict[date, DailyValue] = {}
    for value in values:
        by_day[value.day] = value
    return [by_day[d] for d in sorted(by_day)]


def build_daily_statistics(
    values: Iterable[DailyValue],
    tz: tzinfo,
    base_sum: float = 0.0,
    after_day: date | None = None,
) -> list[StatPoint]:
    """Tageswerte -> Statistik-Punkte mit laufender Summe.

    Jeder Tag wird auf die erste Stunde des lokalen Tages gebucht (00:00 lokal),
    damit das Energie-Dashboard den Wert am richtigen Tag zeigt.
    Tage <= `after_day` werden übersprungen (verhindert doppeltes Zählen).
    """
    points: list[StatPoint] = []
    running = base_sum
    for value in _dedupe_days(values):
        if after_day is not None and value.day <= after_day:
            continue
        running += value.kwh
        start = datetime.combine(value.day, time(0, 0), tzinfo=tz)
        points.append(StatPoint(start=start, state=running, sum=running))
    return points


def build_hourly_statistics(
    quarters: Iterable[QuarterValue],
    base_sum: float = 0.0,
    after_hour: datetime | None = None,
) -> list[StatPoint]:
    """Viertelstundenwerte -> Stundenpunkte mit laufender Summe.

    Stunden <= `after_hour` werden übersprungen. Unvollständige Stunden
    (weniger als 4 Viertelstunden) werden NICHT gebucht, damit später
    nachgelieferte Werte nicht fehlen.
    """
    buckets: dict[datetime, dict[datetime, float]] = {}
    for q in quarters:
        hour = q.start.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour, {})[q.start] = (
            q.kwh
        )  # gleiche Viertelstunde: letzter gewinnt

    points: list[StatPoint] = []
    running = base_sum
    for hour in sorted(buckets):
        if after_hour is not None and hour <= after_hour:
            continue
        if len(buckets[hour]) < 4:
            continue
        running += sum(buckets[hour].values())
        points.append(StatPoint(start=hour, state=running, sum=running))
    return points


@dataclass(frozen=True)
class HourPoint:
    """Eine vollständige Stunde: Verbrauch (kWh) und Leistung der Viertelstunden (kW)."""

    start: datetime
    kwh: float
    mean_kw: float
    max_kw: float
    min_kw: float


def build_hour_points(
    quarters: Iterable[QuarterValue],
    after_hour: datetime | None = None,
) -> list[HourPoint]:
    """Viertelstundenwerte -> vollständige Stunden mit Summe und Leistungs-Extremen.

    Stunden <= `after_hour` und Stunden mit weniger als 4 Viertelstunden werden
    übersprungen (wie bei build_hourly_statistics).
    """
    buckets: dict[datetime, dict[datetime, float]] = {}
    for q in quarters:
        hour = q.start.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour, {})[q.start] = q.kwh
    points: list[HourPoint] = []
    for hour in sorted(buckets):
        if after_hour is not None and hour <= after_hour:
            continue
        values = list(buckets[hour].values())
        if len(values) < 4:
            continue
        kwh = sum(values)
        points.append(
            HourPoint(
                start=hour,
                kwh=kwh,
                mean_kw=kwh,  # kWh in einer Stunde = mittlere Leistung in kW
                max_kw=max(values) * 4,
                min_kw=min(values) * 4,
            )
        )
    return points


def monthly_peak(
    quarters: Iterable[QuarterValue], year: int, month: int
) -> tuple[float, datetime] | None:
    """Höchste Viertelstunden-Leistung (kW) eines Monats und ihr Beginn.

    Leistung = kWh der Viertelstunde * 4 (Durchschnitt über 15 Minuten).
    """
    best: tuple[float, datetime] | None = None
    for q in quarters:
        if q.start.year != year or q.start.month != month:
            continue
        kw = q.kwh * 4
        if best is None or kw > best[0]:
            best = (kw, q.start)
    return best


def unmeasured_kwh(
    smart_meter_import_kwh: float,
    own_total_kwh: float,
    pv_kwh: float = 0.0,
) -> float:
    """Selbst nicht gemessener Verbrauch eines Tages.

    Smart Meter misst nur den Netzbezug. Die eigenen Shellys messen den
    Gesamtverbrauch (inkl. dem Teil, den das Balkonkraftwerk direkt deckt).
    Gesamtverbrauch laut Netz = Netzbezug + PV-Eigenverbrauch.
    Annahme: gesamte PV-Erzeugung wird im Haus verbraucht (keine Einspeisung).
    """
    return (smart_meter_import_kwh + pv_kwh) - own_total_kwh


def local_day_bounds(day: date, tz: tzinfo) -> tuple[datetime, datetime]:
    """Beginn und Ende (exklusiv) eines lokalen Kalendertags."""
    start = datetime.combine(day, time(0, 0), tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=tz)
    return start, end
