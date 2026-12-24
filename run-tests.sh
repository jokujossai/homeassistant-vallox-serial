#!/bin/sh
# Pure logic tests always run; tests/integration runs when
# pytest-homeassistant-custom-component is importable, otherwise skipped.
if [ -x .venv/bin/python ]; then
    exec .venv/bin/python -m pytest "$@"
fi
exec python3 -m pytest "$@"
