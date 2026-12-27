"""Tests für die offizielle API: Parser und Parameter (Format laut OpenAPI-Export)."""

import asyncio
import importlib.util
import sys
import types
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "wienernetze_smartmeter"


def _load():
    pkg = types.ModuleType("wnapi_o")
    pkg.__path__ = [str(ROOT)]
    sys.modules["wnapi_o"] = pkg
    sub = types.ModuleType("wnapi_o.api")
    sub.__path__ = [str(ROOT / "api")]
    sys.modules["wnapi_o.api"] = sub
    for name, path in (
        ("wnapi_o.logic", ROOT / "logic.py"),
        ("wnapi_o.api.base", ROOT / "api" / "base.py"),
        ("wnapi_o.api.official", ROOT / "api" / "official.py"),
    ):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules["wnapi_o.api.official"], sys.modules["wnapi_o.api.base"]


official, base = _load()
ApiError = base.ApiError

PAYLOAD = {
    "zaehlpunkt": "AT001",
    "zaehlwerke": [
        {
            "einheit": "WH",
            "obisCode": "1-1:1.9.0",
            "messwerte": [
                {
                    "zeitVon": "2026-12-18T23:00:00.000Z",
                    "zeitBis": "2026-12-19T23:00:00.000Z",
                    "messwert": 20057,
                    "qualitaet": "VAL",
                },
            ],
        },
        {
            "einheit": "WH",
            "obisCode": "1-1:2.9.0",
            "messwerte": [
                {
                    "zeitVon": "2026-12-18T23:00:00.000Z",
                    "zeitBis": "2026-12-19T23:00:00.000Z",
                    "messwert": 999,
                    "qualitaet": "VAL",
                },
            ],
        },
    ],
}


def test_extract_consumption_ignores_feed_in_and_converts_units():
    rows = official.extract_consumption(PAYLOAD)
    assert len(rows) == 1
    start, kwh = rows[0]
    assert start.date() == date(2026, 12, 19)  # lokaler Tag, nicht UTC-Tag
    assert kwh == pytest.approx(20.057)


def test_unknown_unit_raises():
    bad = {"zaehlwerke": [{"einheit": "XYZ", "obisCode": "1-1:1.9.0", "messwerte": []}]}
    with pytest.raises(ApiError):
        official.extract_consumption(bad)


def test_client_builds_request_and_parses(monkeypatch):
    client = official.OfficialApiClient(None, "id", "secret", "key")
    seen = {}

    async def fake_get(path, params):
        seen["path"], seen["params"] = path, params
        return PAYLOAD

    monkeypatch.setattr(client, "_async_get", fake_get)
    out = asyncio.run(
        client.async_get_daily_values("AT001", date(2026, 12, 19), date(2026, 12, 19))
    )
    assert seen["path"] == "/zaehlpunkte/AT001/messwerte"
    assert seen["params"] == {
        "datumVon": "2026-12-19",
        "datumBis": "2026-12-19",
        "wertetyp": "DAY",
    }
    assert out[0].day == date(2026, 12, 19)


def test_meter_points_root_array(monkeypatch):
    client = official.OfficialApiClient(None, "id", "secret", "key")

    async def fake_get(path, params):
        return {"$rootArray": [{"zaehlpunktnummer": "AT001", "zaehlpunktname": "Haus"}]}

    monkeypatch.setattr(client, "_async_get", fake_get)
    pts = asyncio.run(client.async_get_meter_points())
    assert pts[0].zaehlpunkt == "AT001"
