"""Tests für die reinen Hilfsfunktionen des Portal-Clients (ohne Netzwerk)."""

import base64
import hashlib
import importlib.util
import sys
import types
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "wienernetze_smartmeter"


def _load():
    pkg = types.ModuleType("wnapi")
    pkg.__path__ = [str(ROOT)]
    sys.modules["wnapi"] = pkg
    sub = types.ModuleType("wnapi.api")
    sub.__path__ = [str(ROOT / "api")]
    sys.modules["wnapi.api"] = sub
    for name, path in (
        ("wnapi.logic", ROOT / "logic.py"),
        ("wnapi.api.base", ROOT / "api" / "base.py"),
        ("wnapi.api.portal", ROOT / "api" / "portal.py"),
    ):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules["wnapi.api.portal"], sys.modules["wnapi.api.base"]


portal, base = _load()


def test_pkce_challenge_matches_verifier():
    verifier, challenge = portal.make_pkce()
    digest = hashlib.sha256(verifier.encode()).digest()
    assert challenge == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert "=" not in challenge and len(verifier) >= 43


def test_auth_url_contains_expected_parts():
    url = portal.build_auth_url("st", "no", "ch")
    assert url.startswith(
        "https://log.wien/auth/realms/logwien/protocol/openid-connect/auth?"
    )
    for part in (
        "client_id=wn-smartmeter",
        "code_challenge_method=S256",
        "response_mode=fragment",
    ):
        assert part in url


def test_extract_code_from_fragment_and_query():
    assert portal.extract_code("https://x/#state=a&code=ABC&session_state=z") == "ABC"
    assert portal.extract_code("https://x/?code=DEF&state=a") == "DEF"
    with pytest.raises(base.ApiAuthError):
        portal.extract_code("https://x/#error=login_required")


def test_params_winter_time_to_utc():
    p = portal.build_bewegungsdaten_params(
        "GP1", "AT001", "V002", date(2026, 12, 19), date(2026, 12, 19), "SUM_PER_DAY"
    )
    assert p["zeitpunktVon"] == "2026-12-18T23:00:00.000Z"
    assert p["zeitpunktBis"] == "2026-12-19T22:59:59.000Z"
    assert p["rolle"] == "V002" and p["aggregat"] == "SUM_PER_DAY"


LOGIN_PAGE = (
    '<html><body><form id="kc-form-login" onsubmit="x" '
    'action="https://log.wien/auth/realms/logwien/login-actions/authenticate?'
    'session_code=abc&amp;execution=1&amp;tab_id=t" method="post"></form></body></html>'
)


def test_login_form_action_is_unescaped():
    action = portal.parse_login_form_action(LOGIN_PAGE)
    assert "&amp;" not in action
    assert action.endswith("session_code=abc&execution=1&tab_id=t")


def test_login_form_missing_raises():
    with pytest.raises(base.ApiError):
        portal.parse_login_form_action("<html>kein Formular</html>")


def test_login_page_error_message():
    page = (
        '<span id="input-error" class="kc-feedback-text">Ungültiger Benutzername</span>'
    )
    assert portal.login_page_error(page) == "Ungültiger Benutzername"
    assert portal.login_page_error("<html></html>") is None


def test_extract_code_from_fragment():
    loc = "https://smartmeter-web.wienernetze.at/#state=s&session_state=x&code=CODE123"
    assert portal.extract_code(loc) == "CODE123"


def test_describe_hides_values():
    out = portal.describe({"a": {"geheim": "wert"}, "l": [1, 2]})
    assert out == {"a": {"geheim": "str"}, "l": ["int"]}


def test_find_ids_anywhere():
    payload = [
        {
            "x": {
                "geschaeftspartner": "123",
                "zaehlpunkte": [{"zaehlpunktnummer": "AT9"}],
            }
        }
    ]
    assert portal.find_first(payload, portal._BP_KEYS) == "123"
    assert portal.find_all(payload, portal._ZP_KEYS) == ["AT9"]


def test_extract_series_with_unit():
    payload = {
        "zaehlwerke": [
            {
                "einheit": "WH",
                "messwerte": [
                    {"messwert": 1500.0, "zeitVon": "2026-12-18T23:00:00.000Z"}
                ],
            }
        ]
    }
    rows = portal.extract_series(payload)
    assert rows[0][0].date() == date(2026, 12, 19)
    assert rows[0][1] == pytest.approx(1.5)


def test_extract_series_unknown_unit_does_not_guess():
    payload = {"werte": [{"messwert": 5, "zeitVon": "2026-12-19T00:00:00Z"}]}
    with pytest.raises(base.ApiError):
        portal.extract_series(payload)


STEP_EMAIL = (
    '<form id="kc-login-form" method="post" '
    'action="https://log.wien/auth/realms/logwien/login-actions/authenticate?execution=1&amp;tab_id=t">'
    '<input id="username" name="username" type="email" value="">'
    '<input name="login" type="submit" value="Weiter"></form>'
)
STEP_PASSWORD = (
    '<form id="kc-login-form" method="post" '
    'action="https://log.wien/auth/realms/logwien/login-actions/authenticate?execution=2">'
    '<input type="hidden" name="credentialId" value="abc">'
    '<input id="password" name="password" type="password">'
    '<input name="login" type="submit" value="Anmelden"></form>'
)


def test_parse_login_form_two_steps():
    action, fields = portal.parse_login_form(STEP_EMAIL)
    assert "&amp;" not in action and "execution=1" in action
    assert fields["username"] == "" and "login" in fields
    action2, fields2 = portal.parse_login_form(STEP_PASSWORD)
    assert "execution=2" in action2
    assert fields2["credentialId"] == "abc" and fields2["password"] == ""


def test_wandler_param_and_page_hint():
    from datetime import date

    params = portal.build_bewegungsdaten_params(
        "1", "AT1", "V002", date(2026, 12, 1), date(2026, 12, 2), "NONE"
    )
    assert params["wandler"] == "false"
    hint = portal.page_hint(STEP_PASSWORD)
    assert "password" in hint and "credentialId" in hint


def test_extract_series_unit_in_descriptor():
    payload = {
        "descriptor": {"einheit": "WH", "rolle": "V002"},
        "values": [
            {
                "wert": 1500.0,
                "zeitpunktVon": "2026-12-20T23:00:00.000Z",
                "zeitpunktBis": "2026-12-21T23:00:00.000Z",
                "geschaetzt": False,
                "qualitaet": "VAL",
            }
        ],
    }
    rows = portal.extract_series(payload)
    assert len(rows) == 1 and abs(rows[0][1] - 1.5) < 1e-9


def test_sum_by_local_day():
    from datetime import datetime, timezone

    rows = [
        (datetime(2026, 12, 20, 23, 0, tzinfo=timezone.utc), 0.1),  # 21.12. 00:00 lokal
        (datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc), 0.2),
        (datetime(2026, 12, 21, 23, 0, tzinfo=timezone.utc), 0.5),  # 22.12. lokal
    ]
    out = portal.sum_by_local_day(rows)
    assert [(v.day.isoformat(), round(v.kwh, 3)) for v in out] == [
        ("2026-12-21", 0.3),
        ("2026-12-22", 0.5),
    ]
