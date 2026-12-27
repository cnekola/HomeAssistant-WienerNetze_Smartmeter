"""Wiener Netze Smart Meter."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType

from .api import create_client
from .const import DOMAIN
from .coordinator import SmartMeterCoordinator

PLATFORMS = [Platform.SENSOR]

CARDS_URL = f"/{DOMAIN}"
CARD_FILES = ("wn-heatmap-card.js", "wn-cards.js")
VERSION = "1.0.0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Karten der Integration im Frontend bereitstellen (einmal pro Start)."""
    www = Path(__file__).parent / "www"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARDS_URL, str(www), cache_headers=False)]
    )
    for name in CARD_FILES:
        add_extra_js_url(hass, f"{CARDS_URL}/{name}?v={VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = create_client(hass, dict(entry.data))
    coordinator = SmartMeterCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded
