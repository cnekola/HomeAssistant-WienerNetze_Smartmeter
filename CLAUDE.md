# Projekt: HomeAssistant-WienerNetze_Smartmeter

Inoffizielle HA-Integration (Domain `wienernetze_smartmeter`) für den Smart Meter der Wiener Netze, mit eigenen Karten (`wn-heatmap-card`, `wn-cards.js`: daily, peak, baseload, cost). Öffentliches Repo, Verteilung über benutzerdefiniertes Repository.

## Regeln
- Öffentliches Repo: nie Zugangsdaten, Zählpunkt, Tokens oder echte Verbrauchswerte committen. Screenshots nur mit Demo-Daten.
- Antworten auf Deutsch (österreichisch), Du-Form, direkt.
- Änderungen an der Domain oder an Statistik-IDs sind für Nutzer ein Neustart der Integration: vorher abstimmen.
- Immer gleich pushen, wenn ein Schritt fertig ist.

## Test
- `python3 -m pytest -q tests` (Rechenlogik, Portal-Parser, Official-Client).
- Karten: `docs/` enthält Screenshots, erzeugt per headless Chrome mit Demo-Hass (siehe `tools/demo.html`).
- Bei Änderungen an Karten `VERSION` in `custom_components/wienernetze_smartmeter/__init__.py` und `manifest.json` erhöhen (Cache-Busting).

## Release
- Versionsnummer in `manifest.json` und `VERSION` in `__init__.py` erhöhen, pushen.
- Release legt Chris im GitHub-Browser an (Releases, neuer Tag `vX.Y.Z`, Target `main`). In Claude-Sitzungen geht das per `gh` nicht (HTTP 403).
- In HA nach dem Update: Neustart, bei Kartenänderung Strg+F5.
- Ausführliche Projekt-Doku: Claude-Projekt „Home Assistant“ (`claude/smartmeter.md`) und `LOGBUCH.md` im privaten Repo `cnekola/archiv`.

## Offen
- Releases pro Version auf GitHub anlegen (HACS erkennt Updates damit zuverlässig); aktuell v1.0.2.
- Historie-Backfill (`BACKFILL_DAYS = 60`) bei Bedarf erhöhen.
- Standard des Vergleichssensors (`sensor.gesamtenergie`) ist ein Eigenwert des Autors, für andere Nutzer neutralisieren.
