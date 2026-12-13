#!/bin/bash
set -euo pipefail

# Run the live tests (tests/e2e) against a running ZoneMinder.
# Never starts, stops or rebuilds anything; the write tiers change the server (see
# tests/e2e/README.md).
#
# Usage: ./scripts/e2e.sh [options] [-- pytest args]
#   --url URL            ZoneMinder base URL (sets ZM_HOST), e.g. http://127.0.0.1:8080
#   --port PORT          short for --url http://127.0.0.1:PORT
#   -p, --compose-project NAME
#                        take the port from a docker compose project whose `zoneminder`
#                        service publishes port 80
#   --zm-py WHICH        zm-py to test with:
#                          venv   whatever .venv has installed (default)
#                          local  editable ../zm-py, uncommitted edits included
#                                 (tox -e e2e-local; ZM_PY_SRC overrides the path)
#                          SPEC   any pip requirement, via tox -e e2e
#                                 (e.g. zm-py==0.5.5, git+https://...@branch, ../zm-py)
#                        zm-py is the reference the integration is compared with.
#   --aiozm SPEC         aiozoneminder for the tox runs (local, SPEC): any pip requirement,
#                        e.g. -e ../aiozoneminder (default: the commit tox.ini pins)
#   --api v2|v3          API the live entries use (default v2; v3 needs zm-api)
#   --write              enable the write tier (monitor settings, force alarm, PTZ)
#   --run-state          enable run state switching (restarts ZoneMinder's daemons)
#
# Without --url, --port or -p, ZM_HOST comes from the environment or .env.zm_e2e.
# ZM_USER and ZM_PASSWORD come from the environment or .env.zm_e2e (default admin/admin).

cd "$(dirname "$0")/.."

URL=""
PORT=""
PROJECT=""
ZM_PY_CHOICE=venv
PYTEST_ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --url) URL="$2"; shift 2 ;;
        --port) PORT="$2"; shift 2 ;;
        -p|--compose-project) PROJECT="$2"; shift 2 ;;
        --zm-py) ZM_PY_CHOICE="$2"; shift 2 ;;
        --aiozm) export AIOZM="$2"; shift 2 ;;
        --api) export ZM_E2E_API="$2"; shift 2 ;;
        --write) export ZM_E2E_WRITE=1; shift ;;
        --run-state) export ZM_E2E_RUN_STATE=1; shift ;;
        --) shift; PYTEST_ARGS=("$@"); break ;;
        -h|--help) sed -n '4,28p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ -z "$URL" && -z "$PORT" && -n "$PROJECT" ]]; then
    PORT="$(docker compose -p "$PROJECT" port zoneminder 80 2>/dev/null | sed 's/.*://')" || true
    if [[ -z "$PORT" ]]; then
        echo "Compose project $PROJECT has no running zoneminder service publishing port 80; pass --url" >&2
        exit 1
    fi
fi
[[ -z "$URL" && -n "$PORT" ]] && URL="http://127.0.0.1:$PORT"
[[ -n "$URL" ]] && export ZM_HOST="$URL"

if [[ -z "${ZM_HOST:-}" ]] && ! grep -qs '^ *ZM_HOST=' .env.zm_e2e; then
    echo "No ZoneMinder to test: pass --url, --port or -p, or set ZM_HOST (environment or .env.zm_e2e)" >&2
    exit 2
fi

[[ ${#PYTEST_ARGS[@]} -eq 0 ]] && PYTEST_ARGS=(tests/e2e -v -rs)

case "$ZM_PY_CHOICE" in
    venv) exec .venv/bin/pytest "${PYTEST_ARGS[@]}" ;;
    local) exec .venv/bin/tox -e e2e-local -- "${PYTEST_ARGS[@]}" ;;
    *) ZM_PY="$ZM_PY_CHOICE" exec .venv/bin/tox -e e2e -- "${PYTEST_ARGS[@]}" ;;
esac
