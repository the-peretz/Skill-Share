# Deploy with external PostgreSQL

Use [compose.yaml](compose.yaml) as a standalone stack on a trusted Docker host. Only the web service publishes a port, on loopback. Terminate TLS at a reverse proxy on the host and forward the whole origin to `127.0.0.1:3000`. Stop API writers during upgrades. Compose runs a one-shot migration before starting the API. Give the scanner only its internal network. Protect Docker access because operators can inspect container environment variables.

## Provision PostgreSQL

Use a dedicated PostgreSQL database named `skillshare` with a dedicated `public` schema. Keep database ownership with a DBA. Restrict network access to the application host, require TLS and SCRAM and prevent both application roles from connecting to unrelated databases via server policy. Use the server's certificate hostname. Both clients verify the certificate chain and hostname using system roots. For a private CA, bind mount its PEM read-only into **both** `migrate` and `api` in an override and set `DATABASE_CA_FILE` to the same in-container path. URL query options such as `sslmode=disable` fail startup.

Run [bootstrap.sql](bootstrap.sql) once as the DBA from the repository root, with psql configured for the target server using verified TLS. Set distinct random passwords at the prompts and store them in your secret manager.

```sh
psql -X -d skillshare -v ON_ERROR_STOP=1 -f deployment/bootstrap.sql
psql -X -d skillshare -c '\password skillshare_owner'
psql -X -d skillshare -c '\password skillshare_runtime'
```

For an **existing external installation**, first stop writers, take a coordinated backup and rehearse on a copy. Verify that the old login owns only application tables in this public schema. Add `-v legacy_owner=old_login` to the bootstrap command, substituting its actual role name. This transfers its public tables and owned identity sequences in the same transaction. Verify ownership and retire the old dedicated login and credentials. If the old login already uses one of the new names, rename it first as DBA. Keep the previous credentials for rollback in protected storage. Never run this bootstrap on a shared schema.

The `migrate` service receives only the `skillshare_owner` URL. It upgrades the schema, grants runtime data access and leaves the revision table read-only for the API. The API receives only the `skillshare_runtime` URL and checks the role and schema revision before serving. Never grant runtime membership in other roles. The API should have no schema creation privileges. Keep the migration secret unavailable to running services.

Store each URL on one line in its own file outside the checkout, percent-encoding special characters in credentials. For example, use `postgresql://skillshare_runtime:REPLACE_ME@db.example.invalid:5432/skillshare` and a separate URL for `skillshare_owner`. Restrict the parent directory to the operator. Compose file secrets are bind mounts, so ensure container UID 10001 can read the files (for example via a scoped ACL). Never give other host users access. Replace the old inline `DATABASE_URL` with these **host file paths** in a private file such as `/etc/skill-share/production.env` with mode 0600.

```dotenv
DATABASE_URL_FILE=/etc/skill-share/runtime.url
MIGRATION_DATABASE_URL_FILE=/etc/skill-share/migration.url
PUBLIC_ORIGIN=https://skills.example.invalid
PACKAGE_STORAGE=local
```

Run from the repository root in a dedicated shell. Compose shell variables take precedence over the file. Never export production variables into a development shell or put them in a project `.env`. Run smoke tests in a clean environment with a local Docker context. Keep real integration credentials and production endpoints out of tests.

```sh
docker compose -p skill-share-production --env-file /etc/skill-share/production.env -f deployment/compose.yaml up -d --build --wait
docker compose -p skill-share-production --env-file /etc/skill-share/production.env -f deployment/compose.yaml exec -T api python -m identity
```

Complete setup over HTTPS and check `/health/ready`. Configure a [model](../docs/local-model.md) for releases. [OIDC and SCIM](../docs/federation.md) and [GitHub and Slack](../docs/connectors.md) remain opt-in. Test a submission, scan, approval and download before inviting users. Database readiness alone cannot confirm storage access.

## Use S3 instead of the named package volume

Choose storage before uploading. For S3 use these settings in the private file, substituting the bucket and region.

```dotenv
PACKAGE_STORAGE=s3
S3_BUCKET=replace-with-your-unique-bucket
AWS_REGION=us-east-1
```

Give the API temporary credentials through the AWS SDK role chain. For instance, use a workload role or mount a rotating shared credentials file read-only into the API and set `AWS_SHARED_CREDENTIALS_FILE` in an API-only override. Keep credentials and metadata endpoints inaccessible to the scanner and web server. The example supplies no AWS keys. Local mode skips the SDK entirely.

The API stores UTF-8 JSON at `packages/<version UUID>` with create-only writes. Reads check file digests against PostgreSQL. Switching adapters does not copy existing data. For a migration, stop writes, take coordinated [backups](../docs/operations.md), copy each local UUID file to the corresponding key with a create-only condition, and verify downloads before resuming. Preserve object versions and database recovery points together. Use separate recovery permissions and restore to an empty destination. Failed transactions can leave unreferenced objects.

## Optional AWS example

[terraform/main.tf](terraform/main.tf) defines a dedicated private versioned bucket with server-side encryption, TLS and conditional write requirements. It creates an IAM policy limited to reading and creating package objects. Attach the output policy ARN to the API role only. Keep provisioning credentials separate. The database, role, compute, reverse proxy and DNS are operator supplied.

```sh
terraform -chdir=deployment/terraform fmt -check
terraform -chdir=deployment/terraform init -backend=false
terraform -chdir=deployment/terraform validate
```

These checks download a provider and validate configuration locally. For actual deployment configure protected state, retain the provider lock file, supply `region` and `bucket_name`, and review the plan, costs, retention and recovery procedures in your own account. The bucket has destruction protection. Versioning incurs ongoing storage charges.

Run `python3 -B tests/deployment_smoke.py` with Docker Compose and OpenSSL supporting `-addext` to check a temporary TLS database and stubbed S3 requests. No cloud account is required.
