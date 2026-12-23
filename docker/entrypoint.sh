#!/bin/sh
# Backend container entrypoint: hands the data directories to a non-root user, then runs the
# command as that user. See docs/deployment.md "Container user".
#
# PUID/PGID choose the user (default 1000:1000). PUID=0 keeps running as root. A container
# started with an explicit `user:` is already unprivileged, so nothing here applies to it.
set -eu

# `docker run <image> scan` runs a CLI subcommand. Named explicitly rather than looked up on
# PATH, because some subcommands (`sync`) are also system commands.
case "${1:-}" in
  uvicorn | immich-dog-tagger | python | sh | bash | */*) ;;
  *) set -- immich-dog-tagger "$@" ;;
esac

uid="${PUID:-1000}"
gid="${PGID:-1000}"

if [ "$(id -u)" -ne 0 ] || [ "${uid}" -eq 0 ]; then
  exec "$@"
fi

as_app() {
  setpriv --reuid "${uid}" --regid "${gid}" --clear-groups "$@"
}

for dir in "${STATE_DIR:-/app/state}" "${CACHE_DIR:-/app/cache}" /app/models "${HOME}"; do
  mkdir -p "${dir}"
  # Only touch what needs it, so a large photo cache doesn't slow every start. Some network
  # shares refuse chown but are writable anyway; the check below decides.
  find "${dir}" \( ! -user "${uid}" -o ! -group "${gid}" \) \
    -exec chown -h "${uid}:${gid}" {} + 2>/dev/null || true

  if ! as_app test -w "${dir}"; then
    echo "error: ${dir} isn't writable by user ${uid}:${gid}." \
      "Set PUID and PGID to the owner of the mounted directory." >&2
    exit 1
  fi
done

if [ -f "${CONFIG_FILE:-}" ] && ! as_app test -r "${CONFIG_FILE}"; then
  echo "error: ${CONFIG_FILE} isn't readable by user ${uid}:${gid}." \
    "Give that user read access on the host, or set PUID and PGID to the file's owner." >&2
  exit 1
fi

# Read by docker/cli.sh, so `docker compose exec` commands use the same user as the server.
echo "${uid} ${gid}" > /run/immich-dog-tagger.user

exec setpriv --reuid "${uid}" --regid "${gid}" --clear-groups "$@"
