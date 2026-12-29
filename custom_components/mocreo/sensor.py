"""Support for MOCREO IoT Platform sensors."""
import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SUPPORTED_FIELDS = ("temperature", "humidity", "battery_percentage", "water_level", "water_leak", "frozen")

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MOCREO sensors based on a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[tuple[str, str]] = set()

    @callback
    def add_new_entities() -> None:
        """Add entities for devices and properties that were not seen before."""
        new = {
            (device_id, field)
            for device_id, device in coordinator.data.items()
            for field in SUPPORTED_FIELDS
            if field in device["properties"]
        } - known
        known.update(new)
        async_add_entities(MocreoSensor(coordinator, *key) for key in sorted(new))

    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))

class MocreoSensor(CoordinatorEntity, SensorEntity):
    """Representation of a MOCREO sensor."""

    def __init__(self, coordinator, device_id: str, sensor_type: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._device_id = device_id
        self._sensor_type = sensor_type
        
        # Configure settings depending on sensor type
        if sensor_type == "temperature":
            self._attr_name = "Temperature"
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_icon = "mdi:thermometer"
        elif sensor_type == "humidity":
            self._attr_name = "Humidity"
            self._attr_device_class = SensorDeviceClass.HUMIDITY
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_icon = "mdi:water-percent"
        elif sensor_type == "battery_percentage":
            self._attr_name = "Battery"
            self._attr_device_class = SensorDeviceClass.BATTERY
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_icon = "mdi:battery"
        elif sensor_type == "water_level":
            self._attr_name = "Water Level"
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_icon = "mdi:water-depth"
        elif sensor_type == "water_leak":
            self._attr_name = "Water Leak State"
            self._attr_icon = "mdi:water-alert"
        elif sensor_type == "frozen":
            self._attr_name = "Frozen State"
            self._attr_icon = "mdi:snowflake"
            
        self._attr_unique_id = f"mocreo_{device_id}_{sensor_type}"
        self._attr_has_entity_name = True

    @property
    def available(self) -> bool:
        """Return whether the last update succeeded and included the device."""
        return super().available and self._device_id in self.coordinator.data

    @property
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        device = self.coordinator.data.get(self._device_id)
        if device:
            val = device.get("properties", {}).get(self._sensor_type)
            if val is not None:
                if self._sensor_type in ("temperature", "humidity"):
                    return val / 100.0
                return val
        return None

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        device = self.coordinator.data.get(self._device_id)
        if not device:
            return None
            
        labels = device.get("attributes", {}).get("labels", {})
        display_name = labels.get("displayName") or device.get("name") or f"Mocreo {device.get('model')} {self._device_id}"
        
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=display_name,
            manufacturer="MOCREO",
            model=device.get("model"),
        )
