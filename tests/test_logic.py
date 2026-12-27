import importlib.util
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# logic.py ohne Home Assistant laden (Paket-__init__ importiert HA)
_PATH = (
    Path(__file__).parent.parent / "custom_components" / "wienernetze_smartmeter" / "logic.py"
)
_spec = importlib.util.spec_from_file_location("wn_logic", _PATH)
logic = importlib.util.module_from_spec(_spec)
sys.modules["wn_logic"] = logic
_spec.loader.exec_module(logic)

TZ = ZoneInfo("Europe/Vienna")


def _day(d, kwh):
    return logic.DailyValue(day=d, kwh=kwh)


def test_daily_cumulative_and_local_midnight():
    pts = logic.build_daily_statistics(
        [_day(date(2026, 12, 18), 24.851), _day(date(2026, 12, 19), 21.191)], TZ
    )
    assert [p.sum for p in pts] == [24.851, 46.042]
    assert pts[0].start == datetime(2026, 12, 18, 0, 0, tzinfo=TZ)
    assert pts[0].start.utcoffset() == timedelta(
        hours=1
    )  # Winterzeit, kein Tagesversatz


def test_daily_skips_already_imported_days_no_double_count():
    vals = [_day(date(2026, 12, 18), 10.0), _day(date(2026, 12, 19), 5.0)]
    first = logic.build_daily_statistics(vals, TZ)
    again = logic.build_daily_statistics(
        vals + [_day(date(2026, 12, 20), 3.0)],
        TZ,
        base_sum=first[-1].sum,
        after_day=date(2026, 12, 19),
    )
    assert len(again) == 1
    assert again[0].sum == 18.0


def test_daily_duplicate_day_last_wins():
    pts = logic.build_daily_statistics(
        [_day(date(2026, 12, 18), 1.0), _day(date(2026, 12, 18), 2.0)], TZ
    )
    assert len(pts) == 1 and pts[0].sum == 2.0


def _quarters(day, hours, kwh):
    start = datetime(day.year, day.month, day.day, 0, 0, tzinfo=TZ)
    return [
        logic.QuarterValue(start=start + timedelta(minutes=15 * i), kwh=kwh)
        for i in range(hours * 4)
    ]


def test_hourly_groups_four_quarters():
    pts = logic.build_hourly_statistics(_quarters(date(2026, 12, 19), 2, 0.25))
    assert len(pts) == 2
    assert pts[0].sum == 1.0 and pts[1].sum == 2.0


def test_hourly_ignores_incomplete_hour():
    qs = _quarters(date(2026, 12, 19), 1, 0.25)[:3]
    assert logic.build_hourly_statistics(qs) == []


def test_hourly_after_hour_skips():
    qs = _quarters(date(2026, 12, 19), 2, 0.25)
    after = datetime(2026, 12, 19, 0, 0, tzinfo=TZ)
    pts = logic.build_hourly_statistics(qs, base_sum=10.0, after_hour=after)
    assert len(pts) == 1 and pts[0].sum == 11.0


def test_monthly_peak_is_quarter_hour_average_kw():
    qs = _quarters(date(2026, 12, 11), 1, 0.2)
    spike = logic.QuarterValue(
        start=datetime(2026, 12, 11, 19, 0, tzinfo=TZ), kwh=1.667
    )
    peak = logic.monthly_peak(qs + [spike], 2026, 12)
    assert peak is not None
    assert round(peak[0], 3) == 6.668 and peak[1] == spike.start
    assert logic.monthly_peak(qs, 2026, 11) is None


def test_unmeasured_with_and_without_pv():
    assert logic.unmeasured_kwh(21.0, 15.0) == 6.0
    assert round(logic.unmeasured_kwh(21.0, 15.0, pv_kwh=1.0), 3) == 7.0


def test_local_day_bounds_dst():
    from datetime import timezone

    start, end = logic.local_day_bounds(date(2026, 10, 25), TZ)  # Ende der Sommerzeit
    # Erst nach UTC umrechnen (so macht es auch die Integration), sonst rechnet
    # Python bei gleicher Zeitzone mit der Wanduhr und ignoriert die Umstellung.
    assert (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)) == timedelta(
        hours=25
    )


def test_hour_points_sum_and_peak():
    base = datetime(2026, 12, 22, 10, 0, tzinfo=TZ)
    quarters = [
        logic.QuarterValue(start=base + timedelta(minutes=15 * i), kwh=v)
        for i, v in enumerate([0.1, 0.2, 0.5, 0.2])
    ]
    # eine unvollständige Folgestunde wird übersprungen
    quarters.append(logic.QuarterValue(start=base + timedelta(hours=1), kwh=9.0))
    points = logic.build_hour_points(quarters)
    assert len(points) == 1
    p = points[0]
    assert abs(p.kwh - 1.0) < 1e-9
    assert abs(p.max_kw - 2.0) < 1e-9  # 0,5 kWh in 15 min = 2 kW
    assert abs(p.min_kw - 0.4) < 1e-9
    assert abs(p.mean_kw - 1.0) < 1e-9
    assert logic.build_hour_points(quarters, after_hour=base) == []
