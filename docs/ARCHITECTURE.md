# Architecture

## Components

The integration talks to ZoneMinder only through
[aiozoneminder](https://github.com/ZoneMinder/aiozoneminder), on Home Assistant's own
HTTP session. The config entry's API decides which client it gets: API v2
(ZoneMinder's own API) or API v3 ([zm-api](https://github.com/SteveGilvarry/zm-api)).
Up to 0.1.6 the integration used zm-py, API v2 only.

```mermaid
flowchart TB
  subgraph HA["Home Assistant"]
    direction TB
    CF["config_flow<br/>user, import, reconfigure, reauth, options"]
    SETUP["async_setup_entry<br/>client, coordinator, platforms, services"]
    COORD["ZmDataUpdateCoordinator<br/>one poll every 30 s"]
    PLAT["platforms<br/>camera, binary_sensor, sensor, select, switch"]
    SVC["actions<br/>set_run_state, ptz, ptz_preset"]
    CARD["zoneminder-card<br/>served from www/, loaded on every dashboard"]
    WS["websocket zoneminder/events<br/>the card's timeline"]
    PROXY["media proxy /api/zoneminder/...<br/>per-setup secret, allowlisted paths"]
  end
  subgraph AIO["aiozoneminder"]
    V2["ZoneMinderLegacyClient<br/>API v2"]
    V3["ZoneMinderV3Client<br/>API v3"]
  end
  subgraph ZM["ZoneMinder server"]
    API2["API v2 /zm/api"]
    ZMS["nph-zms<br/>MJPEG, stills"]
    ZMAPI["zm-api /api/v3<br/>REST, HLS, RTSP, event media"]
  end
  CF --> SETUP --> COORD --> PLAT
  PLAT --> SVC
  CARD --> WS
  CARD --> PROXY
  COORD --> V2
  COORD --> V3
  SVC --> V2
  SVC --> V3
  WS --> V3
  WS --> V2
  PROXY --> V3
  V2 --> API2
  V2 --> ZMS
  V3 --> ZMAPI
```

On API v2 cameras stream MJPEG from nph-zms with a token in the URL. On API v3 they
stream zm-api's signed RTSP link when it offers one, otherwise its HLS through the
media proxy, which adds the login. The card reads its timeline over the websocket and
loads event frames and clips through the proxy; API v2 has no event media, so there the
timeline has no frames.

## Coordinator data flow

Entities read only `coordinator.data`. Writes go to the client, then ask the
coordinator for a refresh.

```mermaid
flowchart LR
  subgraph POLL["every 30 s"]
    direction TB
    M["get_monitors<br/>get_monitor_statuses"]
    A["get_alarm_state<br/>per monitor"]
    E["get_event_summary<br/>per monitor, per period"]
    R["get_run_states<br/>get_server_info"]
  end
  DATA["ZmData<br/>monitors: function, capturing, analysing, recording,<br/>is_recording, is_available, events<br/>run_state, available_run_states, server_available"]
  ENT["entities<br/>camera, motion, status, events,<br/>selects, switches, availability, run state"]
  W["writes<br/>set_monitor_state, trigger_alarm, cancel_alarm,<br/>set_run_state, server_control, ptz"]
  POLL --> DATA --> ENT
  ENT -- "user action" --> W
  W -- "async_request_refresh" --> POLL
```

A refused login during the poll stops polling and asks for the login again (reauth)
instead of retrying every 30 s. Any other error makes the entities unavailable until
the next poll succeeds.

## Config flow

```mermaid
flowchart TB
  U["user: add integration"] --> V
  I["import: YAML zoneminder block<br/>API v2 only"] --> V
  RC["reconfigure"] --> V
  RA["reauth: login refused<br/>at setup or poll"] --> RAC["reauth_confirm<br/>new username and password"] --> V
  V{"validate connection<br/>API choice"}
  V -- "Auto: try v2, then v3" --> T["try each API<br/>a wrong password stops the search"]
  V -- "v2 or v3" --> T
  T -- "found" --> OK["store api_version and api_backend<br/>create entry, or update and reload"]
  T -- "error" --> ERR["form again with the error<br/>import: abort"]
  I -.-> REP["repair notice:<br/>remove the YAML"]
  O["options"] --> OPT["include_archived, monitored_conditions,<br/>stream_scale, stream_maxfps<br/>command_on, command_off on ZoneMinder before 1.37"] --> RL["reload the entry"]
```

Each server is one entry, keyed by its host name.
