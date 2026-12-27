# Local operations

The default stack is for one trusted host. Keep the database socket volume private. The API runs migrations before serving traffic. Readiness requires PostgreSQL, the expected schema revision and the installation record. A healthy API alone does not certify the model or scanner.

## Backup

Use a private directory outside the checkout. Back up the database and files from the same point in time. The example assumes the bundled PostgreSQL service and local package storage. With remote storage, retain a matching object-store snapshot instead. Record the Git revision and keep operator configuration in a separate secrets store.

The portal gateway connection and bearer key live separately in the API-only `gateway` volume. The example deliberately excludes them from the rehearsal. For disaster recovery, keep the endpoint, model and a replacement key in your secrets manager or take a separate encrypted snapshot of this volume while the API is stopped. Reconfigure the gateway only after verifying the restored installation and the intended destination. Keep the volume private to one installation and one API process.

```sh
set -eu
umask 077
backup="$(mktemp -d "$HOME/skill-share-backup.XXXXXXXX")"
git rev-parse HEAD > "$backup/revision"
docker compose stop api
docker compose exec -T db pg_dump -U postgres -Fc skillshare > "$backup/database.dump"
docker compose run --rm --no-deps -T api python -c 'import sys,tarfile
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    archive.add("/packages", arcname=".")' > "$backup/packages.tar"
docker compose start api
printf 'Snapshot directory %s\n' "$backup"
```

If a command fails, check disk capacity and service logs. Restart the original API when it is safe to resume writes. Treat snapshots as sensitive. The database includes credential hashes, sessions and audit records. Keep encrypted copies off the host.

## Restore rehearsal

Use a separate Compose project with empty volumes and two free local ports. Never run a restore against a live installation. Start from the backed-up application revision. Verify the archive source before extraction.

```sh
# Run in a dedicated shell. Set backup to the verified snapshot directory.
set -eu
export COMPOSE_FILE=docker-compose.yml
export COMPOSE_DISABLE_ENV_FILE=1
export GITHUB_IMPORT_ENABLED=false GITHUB_SYNC_ENABLED=false SLACK_ENABLED=false
export SCIM_ENABLED=false OIDC_ENABLED=false
export MODEL_ALLOWED_BASE_URLS='' MODEL_BASE_URL='' MODEL_NAME='' MODEL_API_KEY='' PUBLIC_ORIGIN=''
export SLACK_WEBHOOK_URL='' GITHUB_SYNC_TOKEN='' SCIM_TOKEN='' OIDC_CLIENT_SECRET=''
export COMPOSE_PROJECT_NAME="restore-$(date +%s)"
export API_PORT=18000 WEB_PORT=13000
docker compose up -d --wait db
docker compose exec -T db pg_restore -U postgres --exit-on-error --single-transaction -d skillshare < "$backup/database.dump"
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d skillshare \
  -c 'TRUNCATE sessions, devices, oidc_flows; UPDATE installation SET setup_digest=NULL, setup_expires=NULL;'
docker compose run --build --rm --no-deps -T api python -c 'import sys,tarfile
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as source:
    source.extractall("/packages", filter="data")' < "$backup/packages.tar"
docker compose up -d --build --wait
```

Use http://127.0.0.1:13000 and keep outbound integrations disabled during rehearsal. Check that a fresh sign-in works, the expected users and audit events are present and several packages download with matching hashes. Confirm the original installation ID, then stop the restore project. Run `docker compose down` in the dedicated shell, then exit that shell before operating the original installation.

## Upgrade

Take a backup, rehearse the upgrade on the restore project and review changed environment variables. Build the target revision, start it with `docker compose up -d --build --wait` and verify health and a representative download. If migration fails, preserve logs and investigate the reported revision. Restore the earlier revision and its matching snapshot into fresh volumes for rollback. Do not mark an unknown migration as applied by hand.
