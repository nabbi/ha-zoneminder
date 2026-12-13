# Live end-to-end tests

These tests set the integration up in a test Home Assistant against a real ZoneMinder
server, then check entity states against what a separate zm-py client reads from that
server. The integration uses aiozoneminder, so zm-py is an independent reference here. The
unit tests mock aiozoneminder, so they can't catch what these do: the order of coordinator
refreshes, real ZoneMinder responses, and the real aiozoneminder error behaviour.

Every test here is skipped unless `ZM_HOST` is set. The `tox` unit environments ignore
this directory entirely.

## Running

`scripts/e2e.sh` runs them against a ZoneMinder that is **already running**; it never
starts, stops or rebuilds anything. Point it at the server with `--url`, or with `-p` at
a docker compose project whose `zoneminder` service publishes port 80. Credentials come
from `ZM_USER` / `ZM_PASSWORD`.

```bash
./scripts/e2e.sh --url http://127.0.0.1:8080             # read-only tier
./scripts/e2e.sh --url http://127.0.0.1:8080 --write     # plus the write tier
./scripts/e2e.sh -p my-zm --api v3 --write --run-state   # compose project, integration on API v3
./scripts/e2e.sh --url … --zm-py local                   # your ../zm-py checkout, uncommitted edits included
./scripts/e2e.sh --url … --zm-py zm-py==0.5.5            # any pip requirement (PyPI, git+https://…@ref, a path)
./scripts/e2e.sh --url … -- tests/e2e/test_e2e_entities.py -x   # custom pytest args
```

Use a ZoneMinder you can break: the write and run-state tiers change it.

## Choosing the zm-py reference

| How | zm-py used |
|-----|------------|
| `.venv/bin/pytest tests/e2e` (or `--zm-py venv`) | whatever `.venv` has. `pip install -e ../zm-py` makes that your working tree |
| `tox -e e2e-local` (`--zm-py local`) | editable install of `ZM_PY_SRC` (default `../zm-py`), so uncommitted edits are tested, with no commit or release needed |
| `ZM_PY=<requirement> tox -e e2e` (`--zm-py <requirement>`) | that requirement. Default: the pinned `zm-py==0.5.8` |

The tox environments skip installing the project (`package = skip`), so the pin in
`pyproject.toml` can't replace the zm-py you chose. They install aiozoneminder from `AIOZM`
(any pip requirement; `--aiozm` in the script), default the commit `tox.ini` pins. The run ends
with a summary of the aiozoneminder and zm-py it actually imported: the version, and for an editable install the checkout path and
`git describe --dirty`. For example:

```
================================ ZoneMinder E2E ================================
  aiozoneminder (integration): aiozoneminder 0.1.0, from https://github.com/ZoneMinder/aiozoneminder@b712f9059 (…)
  zm-py (reference): zm-py 0.5.6, editable from ../zm-py @ 2f08fcb-dirty (../zm-py/zoneminder)
  ZoneMinder: http://127.0.0.1:8080 (version 1.39.36)
  Write target: monitor 7 (axis-1)
  PTZ target: monitor 9 (hikvision-1)
  Tiers: read, write
```

## Configuration

Set these in the environment or in `.env.zm_e2e` at the project root (gitignored). The
names are the same as in zm-py's live suite.

| Variable | Meaning |
|----------|---------|
| `ZM_HOST` | base URL, e.g. `http://127.0.0.1:8080` (required) |
| `ZM_USER` / `ZM_PASSWORD` | credentials (default `admin` / `admin`) |
| `ZM_SERVER_PATH` / `ZM_ZMS_PATH` | default `/zm/` and `/zm/cgi-bin/nph-zms` |
| `ZM_VERIFY_SSL` | `1` to verify TLS certificates |
| `ZM_E2E_WRITE` | `1` enables the write tier |
| `ZM_E2E_RUN_STATE` | `1` enables the run-state tier |
| `ZM_E2E_API` | `v2` (default) or `v3`: the API the integration's entries use (`--api`) |
| `ZM_API_V3_URL` | zm-api's address, when it isn't under the ZoneMinder path |
| `ZM_E2E_MONITOR` | id or name of the monitor the write tier changes (default: first capturing one) |
| `ZM_E2E_PTZ_MONITOR` | id or name of the PTZ camera (default: a controllable one, Hikvision first, never Reolink) |

The HA test plugin blocks network access in every test. The live tests open sockets to
the configured server only (by name or IP).

## Tiers

| Tier | Marker | Files | What it does to the server |
|------|--------|-------|----------------------------|
| read | `zm_e2e` | `test_e2e_setup.py`, `test_e2e_entities.py` | logins, reads, one failed login (wrong password) |
| write | `zm_e2e_write` | `test_e2e_write.py` | changes Recording and Function on one monitor and restores them, forces an alarm (records an event), pans a PTZ camera and sends it home |
| run state | `zm_e2e_run_state` | `test_e2e_write_run_state.py` | switches to another run state and back. Each switch **restarts the ZoneMinder daemons** (not the containers). Waits until the monitors capture again |

The run-state test needs a second run state to switch to: save one in ZoneMinder first
(any name). Without it the test is skipped.
