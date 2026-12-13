"""Tests for ZoneMinder select entity."""

from __future__ import annotations

from datetime import timedelta

import pytest
from aiozoneminder import ZMApiError, ZMConnectionError
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.zoneminder.const import DOMAIN
from custom_components.zoneminder.monitor_state import MonitorState

from .conftest import create_mock_monitor, setup_entry


async def test_run_state_select_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test run state select entity is created."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    state = hass.states.get("select.zm_example_com_run_state_select")
    assert state is not None


async def test_run_state_select_current_option(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test run state select shows active run state name."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, active_state="Home")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.zm_example_com_run_state_select")
    assert state is not None
    assert state.state == "Home"


async def test_run_state_select_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test run state select options list matches available run states."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(
        hass,
        mock_config_entry,
        monitors=monitors,
        run_state_names=["Away", "Home", "Running"],
    )

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.zm_example_com_run_state_select")
    assert state is not None
    assert state.attributes.get("options") == ["Away", "Home", "Running", "stop", "restart"]


async def test_run_state_select_option_calls_set_run_state(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test selecting an option switches ZoneMinder to that run state."""
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.zm_example_com_run_state_select", "option": "Away"},
        blocking=True,
    )
    await hass.async_block_till_done()

    client.set_run_state.assert_awaited_once()
    assert client.set_run_state.await_args.args[0].name == "Away"
    client.server_control.assert_not_awaited()


async def test_run_state_select_sends_the_server_state(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The client gets the server's own run state: id and definition, not just the name.

    API v3 applies a state from its definition and marks it active by id; a
    name-only state changed no monitor and left every state inactive.
    """
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)
    states = await client.get_run_states()
    away = next(s for s in states if s.name == "Away")

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.zm_example_com_run_state_select", "option": "Away"},
        blocking=True,
    )

    client.set_run_state.assert_awaited_once_with(away)


async def test_run_state_unknown_name_raises(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A name the server doesn't have is refused before anything is sent."""
    await setup_entry(hass, mock_config_entry, monitors=[create_mock_monitor(name="Cam")])

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "set_run_state",
            {"id": "zm.example.com", "name": "Nowhere"},
            blocking=True,
        )
    client_calls = hass.data[DOMAIN][mock_config_entry.entry_id].client.set_run_state
    client_calls.assert_not_awaited()


@pytest.mark.parametrize("option", ["stop", "restart"])
async def test_run_state_select_system_commands(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, option: str
) -> None:
    """Test selecting stop/restart sends that command to ZoneMinder (zmpkg.pl)."""
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.zm_example_com_run_state_select", "option": option},
        blocking=True,
    )
    await hass.async_block_till_done()

    client.server_control.assert_awaited_once_with(option)
    client.set_run_state.assert_not_awaited()


async def test_run_state_select_shows_stop_when_daemons_down(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test run state select shows 'stop' when daemons are not running."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(
        hass, mock_config_entry, monitors=monitors, is_available=False, active_state=None
    )

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.zm_example_com_run_state_select")
    assert state is not None
    assert state.state == "stop"


async def test_run_state_select_device_info_includes_zm_version(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test run state select device info includes ZoneMinder version as sw_version."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    entity = hass.data["entity_components"]["select"].get_entity(
        "select.zm_example_com_run_state_select"
    )
    assert entity is not None
    info = entity.device_info
    assert info is not None
    assert info["sw_version"] == "1.38.0"


async def test_run_state_select_error_zoneminder(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test ZMApiError from set_run_state propagates."""
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)
    client.set_run_state.side_effect = ZMApiError("API error")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.zm_example_com_run_state_select", "option": "Away"},
            blocking=True,
        )


async def test_run_state_select_error_timeout(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test a timeout from set_run_state propagates."""
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)
    client.set_run_state.side_effect = ZMConnectionError("timed out")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.zm_example_com_run_state_select", "option": "Away"},
            blocking=True,
        )


async def test_run_state_select_no_monitors(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test select entity is created even with no monitors."""
    await setup_entry(hass, mock_config_entry, monitors=[])

    state = hass.states.get("select.zm_example_com_run_state_select")
    assert state is not None


# --- Per-monitor Capturing/Analysing/Recording Select Entities (ZM 1.37+) ---


async def test_capturing_select_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test capturing select entity is created on ZM 1.38."""
    monitors = [create_mock_monitor(name="Cam", capturing="Always")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_capturing")
    assert state is not None


async def test_analysing_select_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test analysing select entity is created on ZM 1.38."""
    monitors = [create_mock_monitor(name="Cam", analysing="Always")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_analysing")
    assert state is not None


async def test_recording_select_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test recording select entity is created on ZM 1.38."""
    monitors = [create_mock_monitor(name="Cam", recording="OnMotion")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_recording")
    assert state is not None


async def test_monitor_selects_not_created_on_old_zm(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test per-monitor select entities are NOT created on ZM < 1.37."""
    monitors = [create_mock_monitor(name="Cam", capturing=None, analysing=None, recording=None)]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.36.33")

    assert hass.states.get("select.cam_capturing") is None
    assert hass.states.get("select.cam_analysing") is None
    assert hass.states.get("select.cam_recording") is None
    # Run state select should still exist
    assert hass.states.get("select.zm_example_com_run_state_select") is not None


async def test_capturing_select_current_option(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test capturing select shows the current value."""
    monitors = [create_mock_monitor(name="Cam", capturing="Ondemand")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_capturing")
    assert state is not None
    assert state.state == "Ondemand"


async def test_analysing_select_current_option(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test analysing select shows the current value."""
    monitors = [create_mock_monitor(name="Cam", analysing="None")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_analysing")
    assert state is not None
    assert state.state == "None"


async def test_recording_select_current_option(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test recording select shows the current value."""
    monitors = [create_mock_monitor(name="Cam", recording="Always")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_recording")
    assert state is not None
    assert state.state == "Always"


async def test_capturing_select_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test capturing select has correct options."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_capturing")
    assert state is not None
    assert state.attributes.get("options") == ["None", "Ondemand", "Always"]


async def test_analysing_select_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test analysing select has correct options."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_analysing")
    assert state is not None
    assert state.attributes.get("options") == ["None", "Always"]


async def test_recording_select_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test recording select has correct options."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    state = hass.states.get("select.cam_recording")
    assert state is not None
    assert state.attributes.get("options") == ["None", "OnMotion", "Always"]


async def test_capturing_select_option_calls_setter(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test selecting a capturing option writes to the monitor."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cam_capturing", "option": "Ondemand"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert monitors[0].capturing == "Ondemand"


async def test_analysing_select_option_calls_setter(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test selecting an analysing option writes to the monitor."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cam_analysing", "option": "None"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert monitors[0].analysing == "None"


async def test_recording_select_option_calls_setter(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test selecting a recording option writes to the monitor."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cam_recording", "option": "OnMotion"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert monitors[0].recording == "OnMotion"


async def test_monitor_selects_device_info(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test per-monitor select entities have correct device info."""
    monitors = [create_mock_monitor(name="Cam", monitor_id=7)]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    entity = hass.data["entity_components"]["select"].get_entity("select.cam_capturing")
    assert entity is not None
    info = entity.device_info
    assert info is not None
    assert (DOMAIN, "zm.example.com_7") in info["identifiers"]


async def test_multiple_monitors_create_selects(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test multiple monitors each get their own select entities."""
    monitors = [
        create_mock_monitor(monitor_id=1, name="Front Door"),
        create_mock_monitor(monitor_id=2, name="Back Yard"),
    ]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    # Each monitor should have 4 selects (function + capturing/analysing/recording)
    # + 1 run state = 9 total
    states = hass.states.async_all("select")
    assert len(states) == 9

    assert hass.states.get("select.front_door_function") is not None
    assert hass.states.get("select.front_door_capturing") is not None
    assert hass.states.get("select.back_yard_function") is not None
    assert hass.states.get("select.back_yard_recording") is not None


# --- Per-monitor Function Select Entity ---


async def test_function_select_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test function select entity is created."""
    monitors = [create_mock_monitor(name="Front Door")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    state = hass.states.get("select.front_door_function")
    assert state is not None


async def test_function_select_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test function select has all 6 classic MonitorState options."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    state = hass.states.get("select.cam_function")
    assert state is not None
    assert state.attributes.get("options") == [
        "None",
        "Monitor",
        "Modect",
        "Record",
        "Mocord",
        "Nodect",
    ]


@pytest.mark.parametrize(
    ("function", "expected"),
    [
        (MonitorState.NONE, "None"),
        (MonitorState.MONITOR, "Monitor"),
        (MonitorState.MODECT, "Modect"),
        (MonitorState.RECORD, "Record"),
        (MonitorState.MOCORD, "Mocord"),
        (MonitorState.NODECT, "Nodect"),
    ],
)
async def test_function_select_current_option_pre137(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    function: MonitorState,
    expected: str,
) -> None:
    """Test current_option for each MonitorState on pre-1.37 ZM."""
    monitors = [
        create_mock_monitor(
            name="Cam",
            function=function,
            capturing=None,
            analysing=None,
            recording=None,
        )
    ]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.36.33")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_function")
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("capturing", "analysing", "recording", "expected"),
    [
        ("None", "None", "None", "None"),
        ("Always", "None", "None", "Monitor"),
        ("Always", "Always", "OnMotion", "Modect"),
        ("Always", "None", "Always", "Record"),
        ("Always", "Always", "Always", "Mocord"),
        ("Always", "None", "OnMotion", "Nodect"),
    ],
)
async def test_function_select_current_option_137_classic(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    capturing: str,
    analysing: str,
    recording: str,
    expected: str,
) -> None:
    """Test current_option derives classic function from 1.37+ fields."""
    monitors = [
        create_mock_monitor(
            name="Cam", capturing=capturing, analysing=analysing, recording=recording
        )
    ]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_function")
    assert state is not None
    assert state.state == expected


async def test_function_select_137_non_classic_returns_custom(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test non-classic 1.37+ combo shows 'Custom' state."""
    monitors = [
        create_mock_monitor(name="Cam", capturing="Ondemand", analysing="Always", recording="None")
    ]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_function")
    assert state is not None
    assert state.state == "Custom"
    # "Custom" appears in options only while active (HA @final state requires it)
    assert state.attributes.get("options") == [
        "None",
        "Monitor",
        "Modect",
        "Record",
        "Mocord",
        "Nodect",
        "Custom",
    ]


async def test_function_select_classic_state_no_custom_in_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test 'Custom' is NOT in options when a classic function is active."""
    monitors = [
        create_mock_monitor(
            name="Cam", capturing="Always", analysing="Always", recording="OnMotion"
        )
    ]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.38.0")

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=60), fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("select.cam_function")
    assert state is not None
    assert state.state == "Modect"
    assert "Custom" not in state.attributes.get("options", [])


async def test_function_select_option_calls_setter(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test selecting an option sets monitor.function."""
    monitors = [create_mock_monitor(name="Cam")]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cam_function", "option": "Record"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert monitors[0].function == MonitorState.RECORD


async def test_function_select_created_on_old_zm(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test function select IS created on ZM < 1.37 (not version-gated)."""
    monitors = [create_mock_monitor(name="Cam", capturing=None, analysing=None, recording=None)]
    await setup_entry(hass, mock_config_entry, monitors=monitors, zm_version="1.36.33")

    assert hass.states.get("select.cam_function") is not None


async def test_function_select_device_info(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test function select has correct device info."""
    monitors = [create_mock_monitor(name="Cam", monitor_id=7)]
    await setup_entry(hass, mock_config_entry, monitors=monitors)

    entity = hass.data["entity_components"]["select"].get_entity("select.cam_function")
    assert entity is not None
    info = entity.device_info
    assert info is not None
    assert (DOMAIN, "zm.example.com_7") in info["identifiers"]


async def test_function_select_error_raises(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test ZMApiError from the function write is raised as an error HA shows, not raised."""
    monitors = [create_mock_monitor(name="Cam")]
    client = await setup_entry(hass, mock_config_entry, monitors=monitors)

    client.set_monitor_state.side_effect = ZMApiError("Monitor 1 was not saved: Error")

    with pytest.raises(HomeAssistantError, match="Error setting monitor Cam Function to Record"):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.cam_function", "option": "Record"},
            blocking=True,
        )
    await hass.async_block_till_done()
