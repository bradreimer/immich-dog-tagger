#!/bin/sh
# `immich-dog-tagger` inside the container. `docker compose exec` starts as root, so without
# this a CLI command would leave root-owned files that the server can't update.
set -eu

cli=/app/.venv/bin/immich-dog-tagger
user_file=/run/immich-dog-tagger.user

# The file exists only when docker/entrypoint.sh switched the server to an unprivileged user.
if [ "$(id -u)" -eq 0 ] && [ -f "${user_file}" ]; then
  read -r uid gid < "${user_file}"
  exec setpriv --reuid "${uid}" --regid "${gid}" --clear-groups "${cli}" "$@"
fi

exec "${cli}" "$@"
