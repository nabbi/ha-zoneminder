"""Support for ZoneMinder binary sensors."""

from __future__ import annotations

from aiozoneminder import Monitor
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ZmDataUpdateCoordinator
from .device import monitor_device_info, server_device_info
from .models import ZmEntryData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the ZoneMinder binary sensor platform."""
    entry_data: ZmEntryData = hass.data[DOMAIN][entry.entry_id]
    coordinator = entry_data.coordinator
    async_add_entities(
        [
            ZMAvailabilitySensor(coordinator, entry_data.host_name),
            *(
                ZMMotionSensor(coordinator, monitor, entry_data.host_name)
                for monitor in entry_data.monitors
            ),
        ]
    )


class ZMAvailabilitySensor(CoordinatorEntity[ZmDataUpdateCoordinator], BinarySensorEntity):
    """Representation of the availability of ZoneMinder as a binary sensor."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: ZmDataUpdateCoordinator, host_name: str) -> None:
        """Initialize availability sensor."""
        super().__init__(coordinator)
        self._attr_name = host_name
        self._attr_unique_id = f"{host_name}_availability"
        self._attr_device_info = server_device_info(host_name, coordinator.zm_version)

    @property
    def is_on(self) -> bool | None:
        """Return True if ZoneMinder server is available, None when it doesn't say."""
        if data := self.coordinator.data:
            return data.server_available
        return False


class ZMMotionSensor(CoordinatorEntity[ZmDataUpdateCoordinator], BinarySensorEntity):
    """Motion on a monitor: on while ZoneMinder has it in alarm or alert.

    Follows ZoneMinder's alarm state, not whether it is writing an event, so
    a monitor that records all the time doesn't read as constant motion.
    Polled with the rest of the monitor's data.
    """

    _attr_device_class = BinarySensorDeviceClass.MOTION
    _attr_has_entity_name = True
    # The card finds a camera's motion sensor by this key.
    _attr_translation_key = "motion"

    def __init__(
        self, coordinator: ZmDataUpdateCoordinator, monitor: Monitor, host_name: str
    ) -> None:
        """Initialize the motion sensor."""
        super().__init__(coordinator)
        self._monitor_id = monitor.id
        self._attr_unique_id = f"{host_name}_{monitor.id}_motion"
        self._attr_device_info = monitor_device_info(
            host_name, monitor, coordinator.server_device_id
        )

    @property
    def available(self) -> bool:
        """Return True while the monitor is in the polled data."""
        return super().available and bool(
            self.coordinator.data and self._monitor_id in self.coordinator.data.monitors
        )

    @property
    def is_on(self) -> bool | None:
        """Return True while the monitor is in alarm or alert."""
        if (data := self.coordinator.data) and (md := data.monitors.get(self._monitor_id)):
            return md.is_recording
        return None
