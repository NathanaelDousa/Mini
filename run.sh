#!/bin/bash
cd "$(dirname "$0")"
# -u: unbuffered, so homebase.log shows output right away under autostart
exec ./.venv/bin/python -u -m homebase "$@"
