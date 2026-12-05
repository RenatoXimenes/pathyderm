#!/bin/sh
set -eu

alembic -c db/alembic.ini upgrade head
exec "$@"
