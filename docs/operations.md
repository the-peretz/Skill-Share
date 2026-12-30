# Local operations

The default stack is for one trusted host. Keep the database socket volume private. PostgreSQL has no TCP listener. Peer authentication maps API UID 10001 to `skillshare_owner` for the `skillshare` database. It can create and change application tables. Only root and postgres in the trusted database container are mapped to the postgres administrator. Anyone who controls Docker can impersonate these UIDs. The API runs migrations before serving traffic. Readiness requires PostgreSQL, the expected schema revision and the installation record. A healthy API alone does not certify the model or scanner.

## Backup

Use a private directory outside the checkout. Back up the database and files from the same point in time. The example assumes the bundled PostgreSQL service and local package storage. With remote storage, retain a matching object-store snapshot instead. Record the Git revision and keep operator configuration in a separate secrets store.

The database dump includes the encrypted portal gateway and OIDC settings. If you configured either connection, separately back up the matching Fernet key in your secret manager. For the default API-only `gateway` volume, take an encrypted snapshot of the volume while the API is stopped. For `MODEL_ENCRYPTION_KEY_FILE`, retain the matching secret version. Record which key goes with each backup. The commands below cover only the database and packages. To export the default key separately when configured, run `docker compose cp api:/gateway/master.key /secure/staging/master.key` while the API is stopped, using a private encrypted staging directory. Import it into protected secret storage and remove the staged copy. Never commit the key or store it alongside the database dump.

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

## Gateway and identity key recovery

Portal-managed OIDC uses the same encryption key. Keep a separate local administrator. If the key is permanently lost, restore a backup in isolation. Clear the unreadable provider_ciphertext, delete all rows from sessions, truncate provider_tests, verified_bindings, devices and oidc_flows, and reconfigure the provider before allowing external access. Rotate the SCIM token and reconcile group membership with the directory before reopening a restored installation.

1. Stop the API. Restore the database with the original installation ID and verify the intended model destination before allowing outbound traffic.
2. For a real recovery, restore the matching `gateway` volume snapshot to this installation only. Check that `/gateway/master.key` belongs to UID 10001 and has mode 0600. If using an external secret, mount the matching file read-only at the path configured by `MODEL_ENCRYPTION_KEY_FILE`.
3. Start one API process and check readiness. Without a matching key, the API refuses to load encrypted settings. An environment-managed model takes precedence and bypasses those settings. Verify the connection in **Manage → LLM gateway** before resuming normal use.
4. If the encryption key is permanently lost, preserve the database backup. To discard the unrecoverable connection, run `UPDATE installation SET gateway_ciphertext = NULL` on the restored database while the API is stopped. Provision a fresh external key or an empty private gateway volume, restart and reconfigure the gateway. Rotate the provider API key at its source if exposure is suspected.

## Restore rehearsal

Use a separate Compose project with empty volumes and two free local ports. Never run a restore against a live installation. Start from the backed-up application revision. Verify the archive source before extraction. The rehearsal deliberately clears the encrypted gateway settings in the restored copy to keep provider traffic disabled. Leave the original key volume untouched.

```sh
# Run in a dedicated shell. Set backup to the verified snapshot directory.
set -eu
export COMPOSE_FILE=docker-compose.yml
export COMPOSE_DISABLE_ENV_FILE=1
export GITHUB_IMPORT_ENABLED=false GITHUB_SYNC_ENABLED=false SLACK_ENABLED=false
export SCIM_ENABLED=false OIDC_ENABLED=false
export MODEL_ENCRYPTION_KEY_FILE='' MODEL_ALLOWED_BASE_URLS='' MODEL_BASE_URL='' MODEL_NAME='' MODEL_API_KEY='' PUBLIC_ORIGIN=''
export SLACK_WEBHOOK_URL='' GITHUB_SYNC_TOKEN='' SCIM_TOKEN='' OIDC_CLIENT_SECRET=''
export COMPOSE_PROJECT_NAME="restore-$(date +%s)"
export API_PORT=18000 WEB_PORT=13000
docker compose up -d --build --wait db
docker compose exec -T db pg_restore -U postgres --no-owner --no-acl --role=skillshare_owner --exit-on-error --single-transaction -d skillshare < "$backup/database.dump"
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d skillshare \
  -c 'DELETE FROM sessions; TRUNCATE devices, oidc_flows; UPDATE installation SET setup_digest=NULL, setup_expires=NULL, gateway_ciphertext=NULL;' \
  -c "DO \$\$ BEGIN IF to_regclass('provider_tests') IS NOT NULL THEN TRUNCATE provider_tests, verified_bindings; UPDATE installation SET provider_ciphertext=NULL; END IF; IF to_regclass('scim_status') IS NOT NULL THEN UPDATE scim_status SET token_digest=NULL; END IF; END \$\$;"
docker compose run --build --rm --no-deps -T api python -c 'import sys,tarfile
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as source:
    source.extractall("/packages", filter="data")' < "$backup/packages.tar"
docker compose up -d --build --wait
```

Use http://127.0.0.1:13000 and keep outbound integrations disabled during rehearsal. Check that a fresh sign-in works, the expected users and audit events are present and several packages download with matching hashes. Confirm the original installation ID, then stop the restore project. Run `docker compose down` in the dedicated shell, then exit that shell before operating the original installation.

The restore command assigns tables and identity sequences to the application role even with a legacy dump. For a real recovery, omit the rehearsal-only SQL that clears credentials and gateway settings. Restore the matching key before starting the API. To use a key from your secret manager, mount its file read-only in an API override, set `MODEL_ENCRYPTION_KEY_FILE` to that container path and ensure UID 10001 can read it. Use the same override for subsequent starts.

## Upgrade from a bundled postgres-superuser installation

Back up the old installation before switching revisions. Keep the same Compose project name and named volumes. Stop the old API first. The new database image enforces peer authentication even for existing data volumes. PostgreSQL runs initialization scripts automatically only for empty data directories.

```sh
docker compose stop api
docker compose up -d --build --wait db
docker compose exec -T db psql -U postgres -d skillshare -Atc "SELECT rolname FROM pg_roles WHERE rolname='skillshare_owner'"
```

If the query succeeds and returns **no row**, run this once on the dedicated legacy database. It creates the application role and transfers the existing postgres-owned public tables and their identity sequences without deleting data. Skip the command when the role already exists.

```sh
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d skillshare -f /docker-entrypoint-initdb.d/bootstrap.sql
```

Continue with the normal upgrade below. Never use `down --volumes` to upgrade.

## Upgrade

Take a backup, rehearse the upgrade on the restore project and review changed environment variables. Build the target revision, start it with `docker compose up -d --build --wait` and verify health and a representative download. If migration fails, preserve logs and investigate the reported revision. Restore the earlier revision and its matching snapshot into fresh volumes for rollback. Do not mark an unknown migration as applied by hand.

## Upgrading the 0.2.0 schema

Quiesce submissions, validations and deliveries. Save a consistent database dump, package snapshot and the matching encryption key. Verify the restore on a disposable instance first. Upgrade from revision 0014 with the bundled migrator. Run one migration before starting the new external runtime. Local Compose migrates during startup. Verify revision 0021 and reconcile memberships, assignments, manager rights and pending deliveries before reopening access. Existing single department memberships are backfilled. Preview managed mappings before enabling multiple departments.

Rollback requires stopping writers and restoring the matching pre-upgrade application, database, package snapshot and key. A downgrade can discard new data or fail with multiple memberships or pending purges. Reconcile identity changes and revocations since the backup. Check provider delivery history before retrying an interrupted job.

## Permanent deletion

An administrator can preview deletion on a skill page. Confirm the exact latest version. This removes every version, source-linked drafts, subscriptions, assignments, jobs and delivery records for that skill. The audit trail remains. The worker retries package cleanup after a minute. Monitor `SELECT version_id, attempts, due FROM package_purges ORDER BY due` and resolve storage permissions or retention holds before declaring removal complete. Versioned S3 requires ListBucketVersions on the package prefix and DeleteObjectVersion on package objects.

Requests already sent, personal copies, exported files, independent drafts and backups can survive deletion. Apply your retention procedures to those systems. After restoring an older backup, reconcile deletions before allowing users or integrations to reconnect.
