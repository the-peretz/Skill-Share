#!/bin/sh
set -eu
# The upstream entrypoint requires an initial password. Disable it in
# bootstrap.sql. Only peer authentication is enabled, even during init.
if [ ! -s "$PGDATA/PG_VERSION" ]; then
    POSTGRES_PASSWORD="$(cat /proc/sys/kernel/random/uuid)"
    export POSTGRES_PASSWORD
fi
exec docker-entrypoint.sh "$@"
