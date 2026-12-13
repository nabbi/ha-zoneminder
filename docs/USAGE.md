# ZoneMinder Integration Usage Guide

## Compatibility

| ZoneMinder | Release to use | Tested |
|---|---|---|
| master (1.39) | latest | API v2 and API v3 (zm-api) |
| 1.38.x | latest | API v2 (zm-api doesn't run on 1.38) |
| 1.37.x, 1.36.x | **0.1.6** | no |

**On ZoneMinder before 1.38, stay on 0.1.6**, the last release on zm-py (in HACS:
**Redownload**, then pick `v0.1.6`). 0.2.0 moved to aiozoneminder, which no longer
handles ZoneMinder before 1.34 (session-cookie login) or the alarm state numbering of
1.36.16 to 1.36.25, and nothing before 1.38 is tested any more.

Last full test, 2026-12-13: the live suite (`tests/e2e`, write and run-state tests on)
against ZoneMinder built from source with simulated cameras (a zm-holodeck sandbox).

| ZoneMinder | API | Result |
|---|---|---|
| master `ae149fe98` (1.39.61) | v3, zm-api `ec74d22` | 35 passed |
| master `ae149fe98` (1.39.61) | v2 | 33 passed, 2 skipped (need v3) |
| `release-1.38` `84fe36230` (1.38.7, after the 1.38.6 tag) | v2 | 31 passed, 4 skipped (need v3) |

Home Assistant 2026.10.4 for the live runs, aiozoneminder `b712f90`. CI runs the unit
tests on Home Assistant 2026.6 and the latest release.

ZoneMinder 1.37 introduced a new monitor model that split the single `Function` field
into three independent controls: **Capturing**, **Analysing**, and **Recording**. The
integration detects the server version and exposes the appropriate entities automatically
(see [Entities by ZM Version](#entities-by-zm-version) below).

## Setup

### Adding the Integration

1. Go to **Settings > Devices & Services > Add Integration**
2. Search for **ZoneMinder**
3. Enter your connection details:

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| Host | Yes | — | ZoneMinder hostname (and optional port), without scheme |
| Username | No | — | ZoneMinder user (required if `OPT_USE_AUTH` is enabled) |
| Password | No | — | ZoneMinder password |
| Use SSL | No | `false` | Enable HTTPS |
| Verify SSL | No | `true` | Verify the server certificate |
| Path | No | `/zm/` | Web path to ZoneMinder |
| ZMS path | No | `/zm/cgi-bin/nph-zms` | Path to the ZMS streaming CGI (API v2 only) — must match `PATH_ZMS` in ZoneMinder's Paths settings |
| API | No | Auto | Auto, API v2 or API v3; see [API v2 and API v3](#api-v2-and-api-v3) |
| zm-api URL | No | — | Only for API v3 on its own address, e.g. `http://zm.local:8080`; empty looks under the path (API v3 also tries the server root) |

### API v2 and API v3

The **API** setting picks how the integration talks to ZoneMinder:

- **Auto** (default): ZoneMinder's API v2 when it answers, else API v3
  ([zm-api](https://github.com/SteveGilvarry/zm-api)) under the same path (`/zm/api/v3`),
  or at the zm-api URL when one is given
- **API v2**: ZoneMinder's own API under the path (`/zm/api`)
- **API v3**: zm-api only, under the path or at the server root (`/api/v3`). Set the
  zm-api URL when it runs on its own port (for example `http://zm.local:8080`)

The API found is stored with the entry, so Home Assistant doesn't look again at each
start; **Reconfigure** looks again. A wrong password stops the search (both APIs check
the same ZoneMinder users), and API v2 turned off (`OPT_USE_API`) counts as not
answering. Entries made before this setting are API v2. Entities and their IDs are the
same on both APIs.

zm-api needs a login even when ZoneMinder's authentication is off, so Auto prefers
API v2. What API v3 adds: cameras stream zm-api's RTSP or HLS instead of MJPEG
([Live view on API v3](#live-view-on-api-v3)), and the card's strip shows event frames
and plays clips.

### Reconfiguring Connection Settings

To change host, credentials, SSL or API settings after initial setup (this also
detects the API again):

**Settings > Devices & Services > ZoneMinder > (three-dot menu) > Reconfigure**

### Options

After setup, configure integration options via:

**Settings > Devices & Services > ZoneMinder > Configure**

| Option | Default | Description |
|--------|---------|-------------|
| Include archived events | `false` | Count archived events in event sensors |
| Monitored conditions | `all` | Which event time periods to create sensors for (`all`, `hour`, `day`, `week`, `month`) |
| Stream scale (%) | — | Percentage to scale MJPEG streams (1–100). Reduces bandwidth and CPU. API v2 only |
| Stream max FPS | — | Cap MJPEG stream frame rate (0.5–30.0 FPS). Reduces bandwidth. API v2 only |
| Monitor function ON* | `Modect` | Monitor function when switch is turned on |
| Monitor function OFF* | `Monitor` | Monitor function when switch is turned off |

*\* ON/OFF function options are only shown on ZoneMinder < 1.37, where the legacy
monitor function switch is used.*

## Card

The integration installs a dashboard card and loads it on every dashboard. Add it to
one:

```yaml
type: custom:zoneminder-card
```

That shows every ZoneMinder camera live, with a strip underneath covering the last
24 hours: blue where it recorded, amber where it saw motion. On API v3, hover for a
frame from that moment and click to play from there; clips play on into the next one,
at 1×, 4× or 16×. On API v2 the strip shows when events happened, without frames or
playback (API v2 has no event media the card can play). Cameras ZoneMinder rotates are
shown upright. Controllable cameras get a pan and tilt pad; releasing a direction
sends `stop`.

| Option     | Default                | What it does                                         |
| ---------- | ---------------------- | ---------------------------------------------------- |
| `entities` | all ZoneMinder cameras | Cameras to show, as entity ids or `{entity, name}`   |
| `columns`  | fits the width         | Fixed number of columns                              |
| `hours`    | 24                     | How far back the strip goes, 1 to 168                |
| `ptz`      | true                   | Show the pan and tilt pad on cameras that support it |

Tab to a strip to use the keyboard: Left and Right move a minute (ten with Shift), Home
and End jump to the start and to now, Enter plays, and Escape goes back to live.

The card comes from
[SteveGilvarry/zm-homeassistant](https://github.com/SteveGilvarry/zm-homeassistant)
(Apache-2.0); its source is in [`card/`](../card/README.md).

## Migrating from YAML Configuration

If you previously configured ZoneMinder via `configuration.yaml`, the integration
will **automatically import** your connection settings into a config entry on the
next restart. A notification will appear in **Settings > Repairs** confirming the
import.

After import, remove all ZoneMinder YAML from your `configuration.yaml`:

- The `zoneminder:` top-level block
- Any `sensor:`, `switch:`, or `camera:` platform entries for `zoneminder`

**What is imported automatically:**
- Connection settings: host, username, password, SSL, path, path_zms, verify_ssl

**What is NOT imported (set to defaults — configure via UI):**
- `monitored_conditions` (defaults to `all`)
- `command_on` / `command_off` (defaults to `Modect` / `Monitor`)
- `include_archived` (defaults to `false`)

## Entities

### Per Server

| Entity | Type | Description |
|--------|------|-------------|
| ZoneMinder Availability | Binary sensor | On while ZoneMinder's daemons run, off when they're stopped; unavailable when ZoneMinder can't be reached |
| Run State | Sensor | Current active run state (e.g., "default"); goes unavailable when ZM daemons are stopped |
| Run State Select | Select | Dropdown to change the active run state; includes built-in `stop` and `restart` options in addition to user-defined states; remains available even when ZM daemons are stopped so you can restart ZM from the UI |

### Per Monitor

| Entity | Type | Description |
|--------|------|-------------|
| Camera | Camera | Live view and still image: MJPEG on API v2; on API v3 zm-api's RTSP or HLS (see [Live view on API v3](#live-view-on-api-v3)) |
| Motion | Binary sensor | On while ZoneMinder has the monitor in alarm or alert; polled with the rest (every 30 s) |
| Status | Sensor | Current monitor function/state |
| Events (per period) | Sensor | Event count for selected time periods |
| Force Alarm | Switch | Trigger or cancel an alarm on the monitor |
| Function | Select | Set monitor function (None/Monitor/Modect/Record/Mocord/Nodect) — present on all ZM versions |

### Entities by ZM Version

The `Function` select is present on **all ZM versions**. Additional entities appear
depending on your ZoneMinder version:

**ZoneMinder 1.37+ (new monitor model):**

| Entity | Type | Options | Description |
|--------|------|---------|-------------|
| Capturing | Select | None, Ondemand, Always | Controls whether the monitor captures frames |
| Analysing | Select | None, Always | Controls motion detection analysis |
| Recording | Select | None, OnMotion, Always | Controls event recording |

When the three-field state (Capturing/Analysing/Recording) does not correspond to
a classic function, the `Function` select shows **"Custom"** and the Status sensor
displays the raw combination (e.g., `Always/Always/None`).

**ZoneMinder < 1.37 (legacy):**

| Entity | Type | Description |
|--------|------|-------------|
| {Monitor} State | Switch | Binary toggle between the configured ON function and OFF function (e.g., Modect/Monitor, set in integration options) |

## Services

### `zoneminder.set_run_state`

Changes the active run state of a ZoneMinder server.

| Field | Required | Description |
|-------|----------|-------------|
| `id` | Yes | Hostname of the ZoneMinder server to target |
| `name` | Yes | Name of the run state to activate |

Example automation action:

```yaml
action: zoneminder.set_run_state
data:
  id: zm.example.com
  name: Home
```

> **Note:** The Run State select entity provides the same functionality via the UI
> without needing to write service calls.

### `zoneminder.ptz`

Moves a PTZ-capable camera, or sends it any other PTZ command. Only available on
camera entities where ZoneMinder reports the monitor as controllable. Give `direction`
or `command`, not both.

| Field | Required | Description |
|-------|----------|-------------|
| `direction` | One of the two | One of: `right`, `left`, `up`, `down`, `up_left`, `up_right`, `down_left`, `down_right` |
| `command` | One of the two | Any PTZ command: a move (`up`, `down-left`, ...), `stop`, `zoom-in`, `zoom-out`, `zoom-stop`, `focus-near`, `focus-far`, `focus-auto`, `focus-stop`, `home`, `preset` |
| `preset` | No | Preset number (1–255), with `command: preset` |

A move keeps going on cameras that move continuously until told to stop; send
`command: stop` after it. The card does this when a direction is released.

Example automation action:

```yaml
action: zoneminder.ptz
target:
  entity_id: camera.front_door
data:
  direction: right
```

### `zoneminder.ptz_preset`

Moves a PTZ-capable camera to a stored preset position. Preset `0` is the home position.

| Field | Required | Description |
|-------|----------|-------------|
| `preset` | Yes | Preset number (0–99). `0` returns the camera to its home position |

Example automation action:

```yaml
action: zoneminder.ptz_preset
target:
  entity_id: camera.front_door
data:
  preset: 1
```

## Permissions

With ZoneMinder authentication on (`OPT_USE_AUTH`), the account needs, on API v2:

| To | Permission |
|---|---|
| Read monitors, events and run states | **View** for Monitors, Events and System |
| Change Function, Capturing/Analysing/Recording, force alarm | **Edit** for Monitors (that monitor) |
| Change the run state, or stop/restart ZoneMinder | **Edit** for System |
| Use PTZ | **View** for Control |

Without System view, the run state entities have no states to offer. A change the
account may not make fails with an error in Home Assistant. On API v3, zm-api checks
its own permissions for the same user.

## Live view on API v3

zm-api has no MJPEG. On API v3 a camera streams zm-api's signed RTSP link when
zm-api offers one, otherwise its HLS. HLS goes through a proxy in Home Assistant
(`/api/zoneminder/...`) that adds the login and allows only live, event media and
snapshot paths. Home Assistant needs an internal URL for it (**Settings > System >
Network**); without one the camera has no stream and the log says so. The proxy's
secret changes each time the integration is set up, so a copied link stops working
after a restart or reload.

## Known Limitations

- **Multiple ZoneMinder servers** are supported, but each must have a unique hostname.

## Troubleshooting

### Stream not loading

On API v3: Home Assistant needs an internal URL (**Settings > System > Network**), and
the `stream` integration (part of `default_config`). The log names the camera when the
URL is missing.

On API v2:

- Verify that `PATH_ZMS` in ZoneMinder's **Options > Paths** matches the **ZMS path**
  configured in the integration
- If using a reverse proxy, ensure the ZMS CGI path is proxied correctly
- Try lowering **Stream scale** and **Stream max FPS** in options to reduce bandwidth

### Entities show unavailable

- Check the **ZoneMinder Availability** binary sensor — if it's off, the server is
  unreachable
- Verify credentials via **Reconfigure** if you recently changed your ZoneMinder password
- Check Home Assistant logs for `zoneminder` entries
