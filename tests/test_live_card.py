"""Tests for what the card and API v3 live view need.

The media proxy, the card's websocket timeline, camera streams on API v3, the
camera attributes the card reads, the PTZ command field and the motion sensor.
The playlist tests are ported from SteveGilvarry/zm-homeassistant
(Apache-2.0), tests/test_http.py at 69e6320.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

try:
    import probatio as vol
except ImportError:  # Home Assistant before 2026.9 validates with voluptuous
    import voluptuous as vol  # type: ignore[no-redef]
from aiozoneminder import Event, ZoneMinderV3Client
from homeassistant.components.camera import CameraEntityFeature
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.zoneminder.camera import ZoneMinderCamera
from custom_components.zoneminder.const import DOMAIN
from custom_components.zoneminder.http import _rewrite_playlist
from custom_components.zoneminder.models import ZmEntryData

from .conftest import create_mock_monitor, setup_entry

ENTRY = "abc123"
SECRET = "s3cret"  # noqa: S105 - test fixture, not a credential

MASTER = (
    "#EXTM3U\n"
    "#EXT-X-VERSION:6\n"
    '#EXT-X-STREAM-INF:BANDWIDTH=5000000,CODECS="avc1.42e01e"\n'
    "/api/v3/live/1/hls/live.m3u8\n"
)

CHILD = (
    "#EXTM3U\n"
    "#EXT-X-TARGETDURATION:4\n"
    '#EXT-X-MAP:URI="init.mp4"\n'
    "#EXTINF:2.000,\n"
    "segment_00000.m4s\n"
    "#EXTINF:2.000,\n"
    "segment_00001.m4s\n"
)


def _uris(playlist: str) -> list[str]:
    return [line for line in playlist.splitlines() if line and not line.startswith("#")]


def test_master_playlist_child_is_proxied() -> None:
    """An absolute child path comes back through the proxy, not to zm-api."""
    result = _rewrite_playlist(MASTER, "api/v3/live/1/hls/master.m3u8", ENTRY, SECRET)
    assert _uris(result) == [f"/api/zoneminder/{ENTRY}/{SECRET}/api/v3/live/1/hls/live.m3u8"]


def test_prefixed_paths_behind_a_proxy_are_proxied() -> None:
    """zm-api behind /zm writes paths with the prefix; they map back to api/v3."""
    master = MASTER.replace("/api/v3/live/1/hls/live.m3u8", "/zm/api/v3/live/1/hls/live.m3u8")
    result = _rewrite_playlist(
        master, "api/v3/live/1/hls/master.m3u8", ENTRY, SECRET, base_path="/zm"
    )
    assert _uris(result) == [f"/api/zoneminder/{ENTRY}/{SECRET}/api/v3/live/1/hls/live.m3u8"]


def test_relative_segments_are_proxied() -> None:
    """Relative segment names resolve against the playlist, then get proxied."""
    result = _rewrite_playlist(CHILD, "api/v3/live/1/hls/live.m3u8", ENTRY, SECRET)
    base = f"/api/zoneminder/{ENTRY}/{SECRET}/api/v3/live/1/hls"
    assert f'#EXT-X-MAP:URI="{base}/init.mp4"' in result
    assert f"{base}/segment_00000.m4s" in result
    assert f"{base}/segment_00001.m4s" in result


def test_comments_and_blank_lines_survive() -> None:
    """Rewriting leaves the rest of the playlist alone."""
    result = _rewrite_playlist(CHILD, "api/v3/live/1/hls/live.m3u8", ENTRY, SECRET)
    assert result.startswith("#EXTM3U\n")
    assert "#EXT-X-TARGETDURATION:4" in result
    assert "#EXTINF:2.000," in result


def test_absolute_urls_are_left_alone() -> None:
    """A fully qualified URI is already reachable and isn't rewritten."""
    playlist = "#EXTM3U\nhttps://cdn.example/seg.m4s\n"
    result = _rewrite_playlist(playlist, "api/v3/live/1/hls/live.m3u8", ENTRY, SECRET)
    assert "https://cdn.example/seg.m4s" in result
    assert "/api/zoneminder" not in result


def _v3(client: MagicMock) -> MagicMock:
    """Give a mock v3 client the live-view and media calls."""
    client.host = "http://zm.example.com/zm"
    client.async_get_rtsp_url = AsyncMock(return_value=None)
    client.get_live_media_path = MagicMock(
        side_effect=lambda mid: f"api/v3/live/{mid}/hls/master.m3u8"
    )
    client.async_prepare_live = AsyncMock()
    return client


async def _setup_v3(
    hass: HomeAssistant, entry: MockConfigEntry, monitors: list[MagicMock]
) -> MagicMock:
    client = await setup_entry(hass, entry, monitors=monitors, spec=ZoneMinderV3Client)
    return _v3(client)


def _camera(hass: HomeAssistant, entity_id: str) -> ZoneMinderCamera:
    component = hass.data["camera"]
    camera = component.get_entity(entity_id)
    assert isinstance(camera, ZoneMinderCamera)
    return camera


async def test_v2_camera_keeps_mjpeg(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """API v2 cameras stay MJPEG: no stream feature."""
    await setup_entry(hass, mock_config_entry, monitors=[create_mock_monitor()])
    state = hass.states.get("camera.front_door")
    assert state is not None
    assert not state.attributes["supported_features"] & CameraEntityFeature.STREAM


async def test_v3_camera_streams_hls_through_the_proxy(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """API v3 has no MJPEG: the camera streams zm-api's HLS through the proxy."""
    await async_setup_component(hass, "http", {})
    hass.config.internal_url = "http://ha.local:8123"
    client = await _setup_v3(hass, mock_config_entry, [create_mock_monitor()])
    state = hass.states.get("camera.front_door")
    assert state is not None
    assert state.attributes["supported_features"] & CameraEntityFeature.STREAM

    secret = hass.data[DOMAIN][mock_config_entry.entry_id].proxy_secret
    url = await _camera(hass, "camera.front_door").stream_source()

    assert url == (
        f"http://ha.local:8123/api/zoneminder/{mock_config_entry.entry_id}/{secret}"
        "/api/v3/live/1/hls/master.m3u8"
    )
    # HA asks every camera at setup; a live session starts only when the
    # playlist is fetched (aiozoneminder's async_stream_media).
    client.async_prepare_live.assert_not_awaited()


async def test_v3_camera_prefers_signed_rtsp(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """zm-api's signed RTSP link wins over HLS: go2rtc can make WebRTC of it."""
    client = await _setup_v3(hass, mock_config_entry, [create_mock_monitor()])
    client.async_get_rtsp_url.return_value = "rtsp://zm.example.com:8554/1?token=t"

    url = await _camera(hass, "camera.front_door").stream_source()

    assert url == "rtsp://zm.example.com:8554/1?token=t"
    client.async_prepare_live.assert_not_awaited()


async def test_camera_attributes_for_the_card(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The card sizes, rotates and offers PTZ from the camera's attributes."""
    monitors = [create_mock_monitor(name="PTZ Cam", controllable=True, recording="Always")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)
    attrs = hass.states.get("camera.ptz_cam").attributes

    assert attrs["monitor_id"] == 1
    assert attrs["width"] == 1920
    assert attrs["height"] == 1080
    assert attrs["orientation_degrees"] == 0
    assert attrs["controllable"] is True
    assert attrs["recording"] == "Always"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"command": "stop"}, ((1, "stop"), {})),
        ({"command": "zoom-in"}, ((1, "zoom-in"), {})),
        ({"command": "preset", "preset": 3}, ((1, "preset"), {"preset": 3})),
        ({"direction": "up_left"}, ((1, "up-left"), {})),
    ],
)
async def test_ptz_command(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    data: dict[str, Any],
    expected: tuple[tuple[Any, ...], dict[str, Any]],
) -> None:
    """Ptz takes the old direction or any aiozoneminder command (the card's stop)."""
    monitors = [create_mock_monitor(name="PTZ Cam", controllable=True)]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)

    await hass.services.async_call(
        DOMAIN, "ptz", data, target={"entity_id": "camera.ptz_cam"}, blocking=True
    )

    args, kwargs = expected
    client.ptz.assert_awaited_once_with(*args, **kwargs)


@pytest.mark.parametrize(
    "data",
    [{}, {"command": "sideways"}, {"direction": "up", "command": "stop"}],
)
async def test_ptz_rejects_bad_calls(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, data: dict[str, Any]
) -> None:
    """Neither field, an unknown command, or both fields at once are refused."""
    monitors = [create_mock_monitor(name="PTZ Cam", controllable=True)]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "ptz", data, target={"entity_id": "camera.ptz_cam"}, blocking=True
        )
    client.ptz.assert_not_awaited()


async def test_motion_follows_the_alarm_state(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Motion is on while the monitor is in alarm, and the card can find it."""
    monitor = create_mock_monitor()
    await setup_entry(hass, mock_config_entry, monitors=[monitor])
    entity_id = "binary_sensor.front_door_motion"
    assert hass.states.get(entity_id).state == STATE_OFF
    assert er.async_get(hass).async_get(entity_id).translation_key == "motion"

    monitor.is_recording = True
    async_fire_time_changed(hass, datetime.now(UTC).replace(year=2100))
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == STATE_ON


@asynccontextmanager
async def _upstream(status: int, body: bytes, content_type: str):  # type: ignore[no-untyped-def]
    response = MagicMock()
    response.status = status
    response.content_type = content_type
    response.headers = {"Content-Type": content_type, "Content-Length": str(len(body))}
    response.text = AsyncMock(return_value=body.decode())

    async def _chunks(_size: int):  # type: ignore[no-untyped-def]
        yield body

    response.content.iter_chunked = _chunks
    yield response


async def test_proxy_serves_allowed_media(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_client_no_auth
) -> None:
    """With the entry's secret, an allowed zm-api path is fetched with the client."""
    await async_setup_component(hass, "http", {})
    client = await _setup_v3(hass, mock_config_entry, [create_mock_monitor()])
    client.async_stream_media = MagicMock(
        side_effect=lambda path, headers: _upstream(200, b"jpegbytes", "image/jpeg")
    )
    secret = hass.data[DOMAIN][mock_config_entry.entry_id].proxy_secret
    http = await hass_client_no_auth()

    resp = await http.get(
        f"/api/zoneminder/{mock_config_entry.entry_id}/{secret}/api/v3/events/7/thumbnail"
    )

    assert resp.status == HTTPStatus.OK
    assert await resp.read() == b"jpegbytes"
    client.async_stream_media.assert_called_once()
    assert client.async_stream_media.call_args.args[0] == "api/v3/events/7/thumbnail"


async def test_proxy_refuses_a_wrong_secret_and_other_paths(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_client_no_auth
) -> None:
    """A wrong secret is 404 and a path outside the allowlist is 403, never fetched."""
    await async_setup_component(hass, "http", {})
    client = await _setup_v3(hass, mock_config_entry, [create_mock_monitor()])
    client.async_stream_media = MagicMock()
    entry_id = mock_config_entry.entry_id
    secret = hass.data[DOMAIN][entry_id].proxy_secret
    http = await hass_client_no_auth()

    wrong = await http.get(f"/api/zoneminder/{entry_id}/nope/api/v3/events/7/thumbnail")
    other = await http.get(f"/api/zoneminder/{entry_id}/{secret}/api/v3/users")

    assert wrong.status == HTTPStatus.NOT_FOUND
    assert other.status == HTTPStatus.FORBIDDEN
    client.async_stream_media.assert_not_called()


async def test_secret_changes_with_each_setup(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A leaked proxy URL stops working once the entry is set up again."""
    client = await setup_entry(hass, mock_config_entry, monitors=[create_mock_monitor()])
    first = hass.data[DOMAIN][mock_config_entry.entry_id].proxy_secret
    with patch("custom_components.zoneminder.create_zm_client", return_value=client):
        await hass.config_entries.async_reload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    data: ZmEntryData = hass.data[DOMAIN][mock_config_entry.entry_id]
    assert first
    assert data.proxy_secret != first


async def test_websocket_events_feed_the_card(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_ws_client
) -> None:
    """zoneminder/events returns the camera's events with proxied media links."""
    client = await _setup_v3(hass, mock_config_entry, [create_mock_monitor()])
    start = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    event = MagicMock(spec=Event)
    event.id = 7
    event.start_time = start
    event.end_time = start.replace(minute=1)
    event.length = 60.0
    event.cause = "Motion"
    event.notes = "person"
    event.alarm_frames = 4
    event.max_score = 30
    event.in_progress = False
    event.has_video = True
    client.get_events_between = AsyncMock(return_value=[event])
    client.get_event_thumbnail_path = MagicMock(return_value="api/v3/events/7/thumbnail")
    client.get_event_media_path = MagicMock(return_value="api/v3/events/7/video")
    secret = hass.data[DOMAIN][mock_config_entry.entry_id].proxy_secret

    ws = await hass_ws_client(hass)
    await ws.send_json(
        {"id": 1, "type": "zoneminder/events", "entity_id": "camera.front_door", "hours": 2}
    )
    msg = await ws.receive_json()

    assert msg["success"], msg
    (got,) = msg["result"]["events"]
    base = f"/api/zoneminder/{mock_config_entry.entry_id}/{secret}"
    assert got["id"] == 7
    assert got["thumbnail"] == f"{base}/api/v3/events/7/thumbnail"
    assert got["video"] == f"{base}/api/v3/events/7/video"
    assert client.get_events_between.await_args.args[0] == 1


async def test_websocket_events_reject_other_entities(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_ws_client
) -> None:
    """Only ZoneMinder cameras have a timeline."""
    await setup_entry(hass, mock_config_entry, monitors=[create_mock_monitor()])
    ws = await hass_ws_client(hass)
    await ws.send_json(
        {"id": 1, "type": "zoneminder/events", "entity_id": "binary_sensor.front_door_motion"}
    )
    msg = await ws.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"


async def test_card_is_served_and_loaded(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_client_no_auth
) -> None:
    """With the frontend up, the card's file is served and added to every dashboard."""
    await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await setup_entry(hass, mock_config_entry, monitors=[create_mock_monitor()])

    (url,) = add_js.call_args.args[1:]
    assert url.startswith("/zoneminder_static/zoneminder-card.js?v=")
    http = await hass_client_no_auth()
    resp = await http.get("/zoneminder_static/zoneminder-card.js")
    assert resp.status == HTTPStatus.OK
    assert "zoneminder-card" in await resp.text()
