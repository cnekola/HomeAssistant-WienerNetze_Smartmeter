<p align="center"><img src="docs/images/banner.png" alt="Wiener Netze Smart Meter für Home Assistant"></p>

# Wiener Netze Smart Meter für Home Assistant

Inoffizielle Integration für den Smart Meter der **Wiener Netze**. Sie holt deine Verbrauchswerte aus dem Smart-Meter-Webportal, legt sie als **Langzeitstatistik** in Home Assistant ab (Stundenverbrauch, Leistungsspitzen) und bringt **eigene Dashboard-Karten** mit, die ohne weitere Einrichtung funktionieren.

> Dieses Projekt steht in keiner Verbindung zu den Wiener Netze. Logo und Name gehören den jeweiligen Inhabern. Das Icon ist nur als Hinweis auf den Zähler gedacht.

## Das bekommst du

| | |
|---|---|
| **Heatmap** | Verbrauch nach Wochentag und Stunde, oder nach Tagen. Zeiträume Tag bis Jahr, Umschalter kWh / Spitze kW, rot markierte Spitze, frei einstellbares Nachtband |
| **Tagesverbrauch** | Balken pro Tag mit Vergleich zu Vortag und Vorwoche. Zeitraum: Anzahl Tage, aktuelle Woche oder aktueller Monat |
| **Leistungsspitze** | Höchste Viertelstunde pro Monat, optional mit Grenzlinie (wichtig bei leistungsabhängigen Netzentgelten) |
| **Grundlast** | Durchschnittlicher Nachtverbrauch in Watt |
| **Kosten** | Kosten pro Tag und Monat mit deinem eigenen Tarif, Hochrechnung und Vormonat |
| **Sensoren** | Netzbezug letzter Tag, letzter Datenstand, optional "nicht gemessener Verbrauch" |

Alle Karten haben einen **visuellen Editor**, finden deinen Zählpunkt selbst und passen sich dem Theme an.

### Heatmap
![Heatmap](docs/images/heatmap-kwh.png)

### Leistungsspitze und Tagesverbrauch
![Leistungsspitze](docs/images/peak.png)
![Tagesverbrauch](docs/images/daily.png)

### Grundlast und Kosten
![Grundlast](docs/images/baseload.png)
![Kosten](docs/images/cost.png)

*Die Screenshots zeigen erfundene Demo-Daten.*

## Installation (über ein benutzerdefiniertes Repository)

Voraussetzung: [HACS](https://hacs.xyz) oder der Marketplace von Home Assistant (ab 2026.11) ist installiert.

1. **HACS / Marketplace** öffnen, Menü oben rechts **Benutzerdefinierte Repositorys**.
2. Dieses Repository eintragen: `https://github.com/cnekola/HomeAssistant-WienerNetze_Smartmeter`, Typ **Integration**.
3. **Wiener Netze Smart Meter** suchen, herunterladen, **Home Assistant neu starten**.
4. **Einstellungen > Geräte & Dienste > Integration hinzufügen > Wiener Netze Smart Meter**.
5. Anmeldeart wählen (siehe unten), Zählpunkt auswählen.
6. Browser einmal hart neu laden (**Strg+F5**). Die Karten erscheinen in der Kartenauswahl unter **Wiener Netze – …**.

Ohne HACS: Ordner `custom_components/wienernetze_smartmeter` nach `/config/custom_components/` kopieren und neu starten.

## Einrichtung

Du kannst dich auf zwei Arten verbinden:

- **Benutzer und Passwort** des Smart-Meter-Webportals der Wiener Netze (empfohlen, funktioniert mit den normalen Zugangsdaten).
- **Offizielle API** mit Client-ID, Client-Secret und API-Key aus dem Developer Portal.

Danach wählst du den **Zählpunkt** und optional einen Vergleichssensor mit deiner eigenen Gesamtenergie (kWh). Daraus berechnet die Integration den "nicht gemessenen Verbrauch". Deine Zugangsdaten bleiben in Home Assistant und gehen nur an die Wiener Netze.

**Erster Start:** Die Integration holt die letzten Tage rückwirkend. Die Wiener Netze liefern die Werte immer erst für den Vortag, die Karten zeigen deshalb "bis gestern".

## Karten

Alle Karten findest du in der Kartenauswahl, oder per YAML:

```yaml
type: custom:wn-heatmap-card
default_metric: kw        # kwh | kw
default_period: month     # day | week | month | quarter | year
default_view: week        # week | days
night_start: 22           # Nachtband
night_end: 6
font_size: 8
```

```yaml
type: custom:wn-daily-card
period: week              # days | week | month
days: 14                  # nur bei period: days
```

```yaml
type: custom:wn-cost-card
price_kwh: 0.2355         # brutto
base_fee_month: 17.19
show_forecast: true
```

Weitere Karten: `custom:wn-peak-card` (`months`, `limit_kw`) und `custom:wn-baseload-card` (`days`, `night_start`, `night_end`). Gemeinsame Optionen: `title`, `zaehlpunkt`, `color`.

## Bekannte Grenzen

- Inoffizielle Schnittstelle: Ändert das Portal etwas, kann die Anmeldung brechen. Bitte ein Issue mit der Fehlermeldung aus dem Log anlegen.
- Werte kommen erst am Folgetag.
- Getestet mit Home Assistant 2026.x und einem Zähler in Wien.

## Entwicklung

```bash
python3 -m pytest -q tests
```

Beiträge sind willkommen.
