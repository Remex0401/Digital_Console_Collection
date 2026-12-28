# Deployment and recovery

## Run behind an authenticated gateway

The production overlay in `deploy/compose.auth.yaml` publishes only Nginx. Use a recent Docker Compose v2 with support for `!reset`. Terminate HTTPS at a trusted proxy or tunnel before the gateway. Restrict HTTP access to that private connection. Basic Auth requires transport encryption to protect the credentials.

On a new Linux host, run the following as root in the project directory. Install the configuration before publishing a hostname. The password prompt requires `htpasswd` from apache2-utils.

```bash
install -d -m 700 /etc/gamevault
install -m 644 deploy/nginx.conf /etc/gamevault/nginx.conf
install -m 644 deploy/compose.auth.yaml /etc/gamevault/compose.auth.yaml
ln -s /etc/gamevault/compose.auth.yaml compose.override.yaml
docker pull nginx:1.30.9-trixie
htpasswd -B -c /etc/gamevault/htpasswd gamevault
chgrp "$(docker run --rm --entrypoint id nginx:1.30.9-trixie -g nginx)" /etc/gamevault/htpasswd
chmod 640 /etc/gamevault/htpasswd
```

Keep `APP_BIND=127.0.0.1` in `.env`. Set `GATEWAY_BIND` to the private interface used by the HTTPS proxy. Use `docker compose up -d --build --wait gamevault gateway` for deployments, including after a restore. Check `docker compose ps` to confirm that only the gateway publishes a host port. For password changes, run `htpasswd -B /etc/gamevault/htpasswd gamevault`, reapply the file ownership and mode above, then recreate the gateway so the bind mount uses the new file.

The gallery at `/` and the wishlist at `/wishlist` are both public. Each list shows a release once. Use **Kopiuj link** on the wishlist to share its permanent URL. Visitors can see titles, platforms, product types and artwork. Wishlist cards also show the packaging language and full offer URLs, including query parameters. Use public product links only. Moving a copy to the collection hides its links from the gallery but retains them for editing and CSV export.

Photos uploaded to a saved item appear automatically as public thumbnails of up to 480 pixels on the longest side. This applies to every product type in the collection and wishlist. They take priority over catalogue artwork. Changing or removing a photo invalidates its previous public URL. Scan previews in unfinished drafts are part of the private admin workflow.

After deployment, verify that anonymous GET requests to `/`, `/wishlist`, `/api/gallery`, `/api/gallery?status=wishlist`, public `/api/gallery/covers/{token}` thumbnails and the gallery assets return 200. Expect 401 for `/admin`, all other API routes (including CSV and SQLite) and all writes. Use **Zaloguj** to open the full application over HTTPS. Browsers can cache Basic Auth credentials. **Podgląd publiczny** changes views without signing out. On a shared device, use a private browser session and close all private windows afterwards.

## Upgrades

Keep the Compose project name and data volume unchanged. Save a verified backup and the current image references first. The installation above uses copies of the gateway files. Update both copies when the release changes them. Recheck the group that can read the password file whenever the Nginx image changes.

```bash
install -m 644 deploy/nginx.conf /etc/gamevault/nginx.conf
install -m 644 deploy/compose.auth.yaml /etc/gamevault/compose.auth.yaml
docker compose config --quiet
docker compose pull gateway
docker compose up -d --wait --build --force-recreate gamevault gateway
docker compose ps
```

Verify the [anonymous access checks](../SECURITY.md#verification) and sign in over HTTPS. The first launch adds missing SQLite columns, including the flag for copies without a retail barcode. Refresh any open editor tabs after an upgrade.

## Back up and restore

Open **Ustawienia** and select **Kopia bazy SQLite** to download a consistent SQLite snapshot, including transactions committed to the WAL. The backup contains private collection data, including any saved serial numbers. It includes cover URLs, pending drafts, and photos explicitly saved to copies. Scan originals are discarded after processing. Saving an unfinished scan as a draft can retain a cropped barcode preview. The CSV export includes offer URLs in a JSON array and cannot restore a database.

### Daily encrypted backups

Install [age](https://github.com/FiloSottile/age) on the Linux Docker host and on a separate trusted recovery machine. Run the following on the recovery machine in a private directory outside the repository. Keep the identity file offline and backed up. Losing it prevents recovery.

```bash
umask 077
age-keygen -o identity.txt
age-keygen -y identity.txt > recipients.txt
```

Transfer only the public `recipients.txt` to the Docker host. From the project directory as root, install the recipients and create the first backup manually.

```bash
install -d -m 700 /etc/gamevault /var/backups/gamevault
install -m 600 /path/to/recipients.txt /etc/gamevault/recipients.txt
bash deploy/backup.sh
```

The script uses the running Compose service and checks a temporary SQLite snapshot inside the container before streaming it to age. The host writes encrypted output only. The destination filesystem must support hard links. To use different locations set `BACKUP_DIR` and `AGE_RECIPIENTS`. Keep the backup directory private.

The systemd service assumes the project lives in `/opt/gamevault`. If needed, change `WorkingDirectory` in the installed unit before enabling it. Check that the same Compose project is selected as in your deployment.

```bash
install -m 644 deploy/gamevault-backup.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl start gamevault-backup.service
systemctl enable --now gamevault-backup.timer
systemctl list-timers gamevault-backup.timer
```

The timer runs daily at 03:15 host time and catches up after downtime. Check failures with `journalctl -u gamevault-backup.service`. Copy the encrypted files off the host and monitor space. The script keeps all snapshots and never removes older backups.

### Recovery drill

On the recovery machine, select a backup, decrypt it into an empty private directory and check it before use.

```bash
umask 077
age -d -i identity.txt -o gamevault-backup.sqlite3 /path/to/snapshot.sqlite3.age
sqlite3 -readonly gamevault-backup.sqlite3 'PRAGMA integrity_check'
sqlite3 -readonly gamevault-backup.sqlite3 'PRAGMA foreign_key_check'
```

Expect `ok` followed by no foreign key errors. To restore on a fresh host with an empty volume, store the decrypted backup outside the project and run the following in the project directory. Substitute its absolute path.

```bash
docker compose build gamevault
docker compose run --rm --no-deps --user root \
  -v "/path/to/private/gamevault-backup.sqlite3:/backup.sqlite3:ro" gamevault \
  sh -c 'test ! -e /data/gamevault.sqlite3 && cp /backup.sqlite3 /data/gamevault.sqlite3 && chown gamevault:gamevault /data/gamevault.sqlite3'
# Private, loopback-only installation
docker compose up -d --wait gamevault
# For a gateway installation, use this instead
# docker compose up -d --wait gamevault gateway
```

The restore command stops if the destination database already exists. Before restoring on a server that has an existing collection, back up that collection separately. After a restore, check the collection count and a few individual records.
