#!/usr/bin/env bash
# Run from the Compose project directory. Only the public recipient belongs here.
set -euo pipefail
umask 077

directory=${BACKUP_DIR:-/var/backups/gamevault}
recipients=${AGE_RECIPIENTS:-/etc/gamevault/recipients.txt}
[[ -d "$directory" && -s "$recipients" ]] || {
    echo "Missing backup directory or age recipients file" >&2
    exit 1
}
exec 9>"$directory/.backup.lock"
flock -n 9 || { echo "Backup already running" >&2; exit 1; }

pending=$(mktemp "$directory/.gamevault.XXXXXXXX")
trap 'rm -f -- "$pending"' EXIT
destination="$directory/gamevault-$(date -u +%Y%m%dT%H%M%SZ).sqlite3.age"
docker compose exec -T gamevault python -m app.backup | age -R "$recipients" > "$pending"
test -s "$pending"
# A hard link publishes a complete file atomically and refuses to replace an older one.
ln -- "$pending" "$destination"
printf 'Created %s\n' "$destination"
