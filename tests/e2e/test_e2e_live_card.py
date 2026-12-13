"""Live tests for what the card uses: motion, camera attributes, timeline, stream, PTZ.

API v2 and v3 both run these (``--api v2|v3``); the stream and media-proxy tests
need v3, the only API with HLS and event media.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

import pytest
from homeassistant.components.camera import CameraEntityFeature
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from zoneminder.monitor import Monitor

from custom_components.zoneminder.camera import ZoneMinderCamera
from custom_components.zoneminder.const import API_V3, DOMAIN

from .conftest import ZmE2EConfig, entity_id

pytestmark = pytest.mark.zm_e2e


def _camera(hass: HomeAssistant, ent_id: str) -> ZoneMinderCamera:
    camera = hass.data["camera"].get_entity(ent_id)
    assert isinstance(camera, ZoneMinderCamera)
    return camera


def _needs_v3(zm_config: ZmE2EConfig) -> None:
    if zm_config.api != API_V3:
        pytest.skip("API v2 has no HLS or event media (run with --api v3)")


async def test_motion_sensor_per_monitor(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    zm_monitors: list[Monitor],
    setup_live: MockConfigEntry,
) -> None:
    """Every monitor gets a motion sensor the card can find by its key."""
    for monitor in zm_monitors:
        ent_id = entity_id(hass, "binary_sensor", f"{zm_config.host}_{monitor.id}_motion")
        state = hass.states.get(ent_id)
        assert state is not None
        assert state.state in (STATE_ON, STATE_OFF), f"{ent_id} is {state.state}"
        assert state.attributes["device_class"] == "motion"


async def test_camera_attributes_match_server(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    zm_monitors: list[Monitor],
    setup_live: MockConfigEntry,
) -> None:
    """The card sizes and offers PTZ from these; they match what zm-py reads."""
    for monitor in zm_monitors:
        ent_id = entity_id(hass, "camera", f"{zm_config.host}_{monitor.id}")
        attrs = hass.states.get(ent_id).attributes
        raw = monitor._raw_result["Monitor"]
        assert attrs["monitor_id"] == monitor.id
        assert attrs["width"] == int(raw["Width"])
        assert attrs["height"] == int(raw["Height"])
        assert attrs["controllable"] == monitor.controllable
        assert isinstance(attrs["orientation_degrees"], int)


async def test_timeline_over_websocket(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    zm_monitors: list[Monitor],
    setup_live: MockConfigEntry,
    hass_ws_client: Callable[..., Awaitable[Any]],
) -> None:
    """zoneminder/events answers for each camera; v3 media links go through the proxy."""
    ws = await hass_ws_client(hass)
    proxied = 0
    for msg_id, monitor in enumerate(zm_monitors, start=1):
        ent_id = entity_id(hass, "camera", f"{zm_config.host}_{monitor.id}")
        await ws.send_json(
            {"id": msg_id, "type": "zoneminder/events", "entity_id": ent_id, "hours": 24}
        )
        msg = await ws.receive_json()
        assert msg["success"], msg
        for event in msg["result"]["events"]:
            if zm_config.api == API_V3:
                assert event["thumbnail"].startswith(f"/api/zoneminder/{setup_live.entry_id}/")
                proxied += 1
            else:
                assert event["thumbnail"] is None
    if zm_config.api == API_V3 and proxied == 0:
        pytest.skip("no events in the last 24 h to check media links on")


async def test_v3_stream_through_the_proxy(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    zm_monitors: list[Monitor],
    setup_live: MockConfigEntry,
    hass_client_no_auth: Callable[..., Awaitable[Any]],
) -> None:
    """On v3 a camera streams: its playlist, the child and a segment all come back."""
    _needs_v3(zm_config)
    hass.config.internal_url = "http://127.0.0.1:8123"
    monitor = next(m for m in zm_monitors if m.is_available)
    ent_id = entity_id(hass, "camera", f"{zm_config.host}_{monitor.id}")
    state = hass.states.get(ent_id)
    assert state.attributes["supported_features"] & CameraEntityFeature.STREAM

    source = await _camera(hass, ent_id).stream_source()
    if source.startswith("rtsp://"):
        pytest.skip("zm-api offers RTSP here; HA streams it directly, no proxy")
    assert source, "v3 camera returned no stream source"

    http = await hass_client_no_auth()
    resp = await http.get(urlsplit(source).path)
    assert resp.status == 200, await resp.text()
    master = await resp.text()
    assert master.startswith("#EXTM3U"), master[:200]

    uris = [line for line in master.splitlines() if line and not line.startswith("#")]
    assert uris, master
    assert all(u.startswith(f"/api/zoneminder/{setup_live.entry_id}/") for u in uris), uris
    child = await http.get(uris[0])
    assert child.status == 200
    playlist = await child.text()
    segments = [line for line in playlist.splitlines() if line and not line.startswith("#")]
    assert segments, playlist
    segment = await http.get(segments[0])
    assert segment.status == 200
    assert len(await segment.read()) > 0


async def test_v3_proxy_refuses_a_wrong_secret(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    zm_monitors: list[Monitor],
    setup_live: MockConfigEntry,
    hass_client_no_auth: Callable[..., Awaitable[Any]],
) -> None:
    """Without the entry's secret nothing reaches zm-api."""
    _needs_v3(zm_config)
    http = await hass_client_no_auth()
    monitor = zm_monitors[0]
    resp = await http.get(
        f"/api/zoneminder/{setup_live.entry_id}/wrong/api/v3/live/{monitor.id}/hls/master.m3u8"
    )
    assert resp.status == 404


@pytest.mark.zm_e2e_write
@pytest.mark.parametrize(
    "data",
    [
        {"command": "up"},
        {"command": "stop"},
        {"command": "zoom-in"},
        {"command": "zoom-stop"},
        {"command": "home"},
    ],
    ids=lambda d: d["command"],
)
async def test_ptz_commands_the_card_sends(
    hass: HomeAssistant,
    zm_config: ZmE2EConfig,
    ptz_monitor: Monitor,
    setup_live: MockConfigEntry,
    data: dict[str, Any],
) -> None:
    """The card's pad: a move, then stop on release; zoom; home."""
    ent_id = entity_id(hass, "camera", f"{zm_config.host}_{ptz_monitor.id}")
    await hass.services.async_call(DOMAIN, "ptz", {ATTR_ENTITY_ID: ent_id, **data}, blocking=True)
