"""Support for ZoneMinder camera streaming."""

from __future__ import annotations

import logging
from typing import Any

try:
    import probatio as vol
except ImportError:  # Home Assistant before 2026.9 validates with voluptuous
    import voluptuous as vol  # type: ignore[no-redef]
from aiohttp import web
from aiozoneminder import Monitor, ZMError, ZoneMinderClient, ZoneMinderLegacyClient
from aiozoneminder.const import PTZ_COMMANDS
from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.mjpeg import MjpegCamera, filter_urllib3_logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_COMMAND,
    ATTR_DIRECTION,
    ATTR_PRESET,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    SERVICE_PTZ,
    SERVICE_PTZ_PRESET,
    SUPPORT_PTZ,
)
from .coordinator import ZmDataUpdateCoordinator
from .device import monitor_device_info
from .http import async_proxy_url
from .models import ZmEntryData

_LOGGER = logging.getLogger(__name__)

PTZ_DIRECTIONS = [
    "right",
    "left",
    "up",
    "down",
    "up_left",
    "up_right",
    "down_left",
    "down_right",
]


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up ZoneMinder camera platform (deprecated YAML)."""
    _LOGGER.warning(
        "Configuration of the ZoneMinder camera platform via YAML is deprecated "
        "and will be removed in a future release. Your connection settings have "
        "been imported into a config entry. Please remove 'camera' platform "
        "entries for 'zoneminder' from your configuration.yaml"
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the ZoneMinder cameras."""
    filter_urllib3_logging()
    entry_data: ZmEntryData = hass.data[DOMAIN][entry.entry_id]
    cameras = []
    for monitor in entry_data.monitors:
        _LOGGER.debug("Initializing camera %s", monitor.id)
        cameras.append(
            ZoneMinderCamera(
                entry_data.coordinator,
                monitor,
                entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                entry_data.host_name,
            )
        )
    async_add_entities(cameras)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_PTZ,
        vol.All(
            cv.make_entity_service_schema(
                {
                    # direction is the original field; command adds stop, zoom,
                    # focus and home, which the card's PTZ pad needs.
                    vol.Exclusive(ATTR_DIRECTION, "ptz"): vol.In(PTZ_DIRECTIONS),
                    vol.Exclusive(ATTR_COMMAND, "ptz"): vol.In(PTZ_COMMANDS),
                    vol.Optional(ATTR_PRESET): vol.All(vol.Coerce(int), vol.Range(min=1, max=255)),
                }
            ),
            cv.has_at_least_one_key(ATTR_DIRECTION, ATTR_COMMAND),
        ),
        "async_perform_ptz",
        required_features=[SUPPORT_PTZ],
    )
    platform.async_register_entity_service(
        SERVICE_PTZ_PRESET,
        {vol.Required(ATTR_PRESET): vol.All(vol.Coerce(int), vol.Range(min=0, max=99))},
        "async_perform_ptz_preset",
        required_features=[SUPPORT_PTZ],
    )


def _mjpeg_url(client: ZoneMinderClient, monitor_id: int) -> str | None:
    """Return the monitor's MJPEG URL; None on API v3, which has no MJPEG."""
    if isinstance(client, ZoneMinderLegacyClient):
        return client.get_stream_url(monitor_id)
    return None


class ZoneMinderCamera(CoordinatorEntity[ZmDataUpdateCoordinator], MjpegCamera):
    """Representation of a ZoneMinder Monitor Stream."""

    def __init__(
        self,
        coordinator: ZmDataUpdateCoordinator,
        monitor: Monitor,
        verify_ssl: bool,
        host_name: str,
    ) -> None:
        """Initialize as a subclass of CoordinatorEntity and MjpegCamera."""
        CoordinatorEntity.__init__(self, coordinator)
        MjpegCamera.__init__(
            self,
            name=monitor.name,
            # Built again for each stream: it carries the API token, which expires.
            mjpeg_url=_mjpeg_url(coordinator.zm_client, monitor.id) or "",
            still_image_url=None,
            verify_ssl=verify_ssl,
        )
        self._monitor = monitor
        self._attr_unique_id = f"{host_name}_{monitor.id}"
        features = CameraEntityFeature(0)
        if monitor.controllable:
            features |= CameraEntityFeature(SUPPORT_PTZ)
        if not isinstance(coordinator.zm_client, ZoneMinderLegacyClient):
            # API v3 has no MJPEG; Home Assistant's stream component plays its
            # signed RTSP or HLS instead (stream_source).
            features |= CameraEntityFeature.STREAM
        self._attr_supported_features = features
        self._attr_device_info = monitor_device_info(
            host_name, monitor, coordinator.server_device_id
        )

    @property
    def _zm_client(self) -> ZoneMinderClient:
        return self.coordinator.zm_client

    async def stream_source(self) -> str:
        """Return a URL for Home Assistant's stream component.

        API v2: the MJPEG URL, with a current token. API v3: zm-api's signed
        RTSP link when it offers one (Home Assistant's go2rtc turns that into
        WebRTC), else its HLS playlist through the media proxy, which adds the
        bearer token ffmpeg can't send.

        Home Assistant asks this of every camera as it adds it (to pick a
        WebRTC provider), not only when someone watches, so it starts no live
        session: the proxy's first playlist request does (aiozoneminder's
        async_stream_media starts one when zm-api answers 404).
        """
        client = self._zm_client
        if isinstance(client, ZoneMinderLegacyClient):
            self._mjpeg_url = _mjpeg_url(client, self._monitor.id) or ""
            return await super().stream_source()
        try:
            if (rtsp := await client.async_get_rtsp_url(self._monitor.id)) is not None:
                return rtsp
            if (path := client.get_live_media_path(self._monitor.id)) is None:
                return ""
        except ZMError as err:
            raise HomeAssistantError(f"No stream for {self._monitor.name}: {err}") from err
        entry = self.coordinator.config_entry
        assert entry is not None  # noqa: S101 - set up from a config entry
        entry_data: ZmEntryData = self.hass.data[DOMAIN][entry.entry_id]
        url = async_proxy_url(self.hass, entry.entry_id, entry_data.proxy_secret, path)
        if url is None:
            _LOGGER.warning(
                "Camera %s has no stream: Home Assistant has no internal URL configured",
                self._monitor.name,
            )
        return url or ""

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        """Proxy the MJPEG stream, with a current token; on API v3, a stream of stills."""
        if (url := _mjpeg_url(self._zm_client, self._monitor.id)) is None:
            return await Camera.handle_async_mjpeg_stream(self, request)
        self._mjpeg_url = url
        return await super().handle_async_mjpeg_stream(request)

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return a still image from ZMS."""
        return await self._zm_client.async_get_snapshot(self._monitor.id)

    @property
    def is_recording(self) -> bool:
        """Return True if the camera is recording."""
        if (data := self.coordinator.data) and (md := data.monitors.get(self._monitor.id)):
            return bool(md.is_recording)
        return False

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        if not self.coordinator.last_update_success:
            return False
        if (data := self.coordinator.data) and (md := data.monitors.get(self._monitor.id)):
            return bool(md.is_available)
        return False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what the card needs: size, rotation, PTZ and recording mode."""
        monitor = self._monitor
        attrs: dict[str, Any] = {
            "monitor_id": monitor.id,
            "width": monitor.width,
            "height": monitor.height,
            "orientation_degrees": monitor.orientation_degrees,
            "controllable": monitor.controllable,
        }
        if (data := self.coordinator.data) and (md := data.monitors.get(monitor.id)):
            attrs["recording"] = md.recording
        return attrs

    async def async_perform_ptz(
        self,
        direction: str | None = None,
        command: str | None = None,
        preset: int | None = None,
    ) -> None:
        """Send a PTZ command: a direction, or any command aiozoneminder knows."""
        # aiozoneminder spells directions up-left where the service takes up_left.
        name = command or (direction or "").replace("_", "-")
        kwargs = {"preset": preset} if preset is not None else {}
        try:
            await self._zm_client.ptz(self._monitor.id, name, **kwargs)
        except ZMError as err:
            raise HomeAssistantError(f"Failed to move camera {self._monitor.name}: {err}") from err

    async def async_perform_ptz_preset(self, preset: int) -> None:
        """Move PTZ camera to a preset position (0 = home)."""
        try:
            if preset == 0:
                await self._zm_client.ptz(self._monitor.id, "home")
            else:
                await self._zm_client.ptz(self._monitor.id, "preset", preset=preset)
        except ZMError as err:
            raise HomeAssistantError(
                f"Failed to move camera {self._monitor.name} to preset {preset}: {err}"
            ) from err
