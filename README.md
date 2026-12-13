# ha-zoneminder

[![QA](https://github.com/nabbi/ha-zoneminder/actions/workflows/qa.yml/badge.svg)](https://github.com/nabbi/ha-zoneminder/actions/workflows/qa.yml)

ZoneMinder custom integration for Home Assistant (HACS-compatible): a maintained
replacement for the core ZoneMinder integration.

- Set up from the UI, with reconfigure and re-login; YAML is imported once
- Talks to ZoneMinder's API v2, or API v3 through
  [zm-api](https://github.com/SteveGilvarry/zm-api), chosen automatically or by hand
- One poll every 30 s for every entity, through
  [aiozoneminder](https://github.com/ZoneMinder/aiozoneminder)
- Monitor controls for ZoneMinder 1.38: Function, Capturing, Analysing, Recording
- Run state select, force alarm, Motion sensor and event counts
- PTZ: directions, stop, zoom, focus, home and presets
- A dashboard card: every camera live, a 24-hour event strip and a PTZ pad

## Compatibility

| ZoneMinder | Use |
|---|---|
| 1.38 and master | the latest release (tested on API v2, and API v3 on master) |
| 1.36, 1.37 | **0.1.6**, the last release before 0.2.0 (not tested; won't get updates) |

From 0.2.0 the integration runs on aiozoneminder instead of zm-py, which drops what
only older ZoneMinder needed. Tested versions and results:
[Compatibility](docs/USAGE.md#compatibility).

## Installation

**HACS:** add this repository as a custom repository, then install **ZoneMinder**. For
0.1.6, open the integration in HACS, choose **Redownload** and pick `v0.1.6`.

**Manual:** copy `custom_components/zoneminder/` into Home Assistant's
`config/custom_components/` and restart.

Then **Settings > Devices & Services > Add Integration > ZoneMinder**: host,
credentials, and leave **API** on **Auto**. Add the card to a dashboard with
`type: custom:zoneminder-card`.

## Documentation

- [Usage Guide](docs/USAGE.md): setup, API v2 and v3, the card, entities, actions,
  permissions, troubleshooting
- [Breaking Changes](docs/BREAKING-CHANGES.md): moving from the core integration, and
  what changed in 0.2.0
- [Architecture](docs/ARCHITECTURE.md): components, data flow, config flow
- [DEV.md](DEV.md): development and tests

The card comes from
[SteveGilvarry/zm-homeassistant](https://github.com/SteveGilvarry/zm-homeassistant)
(Apache-2.0); its source is in [`card/`](card/README.md).

## License

Apache-2.0
