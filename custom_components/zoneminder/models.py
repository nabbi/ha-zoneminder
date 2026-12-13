"""Runtime data models for ZoneMinder integration."""

from __future__ import annotations

from dataclasses import dataclass

from aiozoneminder import Monitor, ZoneMinderClient

from .coordinator import ZmDataUpdateCoordinator


@dataclass
class ZmEntryData:
    """Runtime data stored in hass.data for a single config entry."""

    client: ZoneMinderClient
    coordinator: ZmDataUpdateCoordinator
    monitors: list[Monitor]
    host_name: str
    # Authorises media proxy URLs (http.py); new on every setup, so a leaked URL
    # stops working at the next restart.
    proxy_secret: str = ""
