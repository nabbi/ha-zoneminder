# SPDX-License-Identifier: Apache-2.0
# Ported from SteveGilvarry/zm-homeassistant (Apache-2.0),
# custom_components/zoneminder/websocket_api.py at 69e6320.
"""Websocket commands for the ZoneMinder card.

The card draws a camera's day as a strip of events and plays a clip when one
is picked. It needs the raw numbers (start, length, alarm score), which the
media browser only offers as display strings, so they are served here.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

try:
    import probatio as vol
except ImportError:  # Home Assistant before 2026.9 validates with voluptuous
    import voluptuous as vol  # type: ignore[no-redef]
from aiozoneminder import ZMError
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .http import async_proxy_path
from .models import ZmEntryData

#: The longest window the card may ask for in one go.
MAX_HOURS = 7 * 24


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register the websocket commands once per Home Assistant instance."""
    if hass.data.get(f"{DOMAIN}_ws_registered"):
        return
    websocket_api.async_register_command(hass, ws_events)
    hass.data[f"{DOMAIN}_ws_registered"] = True


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zoneminder/events",
        vol.Required("entity_id"): str,
        vol.Optional("hours", default=24): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=MAX_HOURS)
        ),
    }
)
@websocket_api.async_response
async def ws_events(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return one camera's events for the last few hours, oldest first."""
    entity = er.async_get(hass).async_get(msg["entity_id"])
    if entity is None or entity.platform != DOMAIN or entity.domain != "camera":
        connection.send_error(
            msg["id"], "not_found", f"{msg['entity_id']} is not a ZoneMinder camera"
        )
        return

    entry_data: ZmEntryData | None = hass.data.get(DOMAIN, {}).get(entity.config_entry_id)
    monitor_id = _monitor_id(entity.unique_id)
    entry_id = entity.config_entry_id
    if entry_data is None or monitor_id is None or entry_id is None:
        connection.send_error(msg["id"], "not_ready", "That ZoneMinder server is not loaded")
        return

    end = dt_util.utcnow()
    start = end - timedelta(hours=msg["hours"])
    api = entry_data.client
    try:
        events = await api.get_events_between(monitor_id, start, end)
    except ZMError as err:
        connection.send_error(msg["id"], "zoneminder_error", str(err))
        return

    secret = entry_data.proxy_secret

    def proxied(path: str | None) -> str | None:
        return async_proxy_path(entry_id, secret, path) if path else None

    connection.send_result(
        msg["id"],
        {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "events": [
                {
                    "id": event.id,
                    "start": event.start_time.isoformat(),
                    "end": event.end_time.isoformat() if event.end_time else None,
                    "length": event.length,
                    "cause": event.cause,
                    "notes": event.notes,
                    "alarm_frames": event.alarm_frames,
                    "max_score": event.max_score,
                    "in_progress": event.in_progress,
                    "thumbnail": proxied(api.get_event_thumbnail_path(event.id)),
                    "video": proxied(api.get_event_media_path(event.id))
                    if event.has_video
                    else None,
                }
                for event in sorted(events, key=lambda e: e.start_time)
            ],
        },
    )


def _monitor_id(unique_id: str) -> int | None:
    """Return the monitor id from a camera's unique id, ``<host>_<monitor id>``."""
    _, _, tail = unique_id.rpartition("_")
    return int(tail) if tail.isdigit() else None
