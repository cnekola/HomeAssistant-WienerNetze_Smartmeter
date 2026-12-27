"""Sensoren."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ZAEHLPUNKT, DOMAIN
from .coordinator import SmartMeterCoordinator, SmartMeterData


@dataclass(frozen=True, kw_only=True)
class WnSensorDescription(SensorEntityDescription):
    """Sensor mit Wert-Funktion."""

    value_fn: Callable[[SmartMeterData], float | date | None]


SENSORS: tuple[WnSensorDescription, ...] = (
    WnSensorDescription(
        key="latest_kwh",
        translation_key="latest_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.latest_kwh,
    ),
    WnSensorDescription(
        key="latest_day",
        translation_key="latest_day",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d.latest_day,
    ),
    WnSensorDescription(
        key="unmeasured_kwh",
        translation_key="unmeasured_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.unmeasured_kwh,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: SmartMeterCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(WnSensor(coordinator, entry, desc) for desc in SENSORS)


class WnSensor(CoordinatorEntity[SmartMeterCoordinator], SensorEntity):
    """Ein Wert des Smart Meters."""

    _attr_has_entity_name = True
    entity_description: WnSensorDescription

    def __init__(
        self,
        coordinator: SmartMeterCoordinator,
        entry: ConfigEntry,
        description: WnSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        zp = entry.data[CONF_ZAEHLPUNKT]
        self._attr_unique_id = f"{zp}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, zp)},
            name="Wiener Netze Smart Meter",
            manufacturer="Wiener Netze",
        )

    @property
    def native_value(self) -> float | date | None:
        return self.entity_description.value_fn(self.coordinator.data)
