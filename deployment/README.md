# Deploy with external PostgreSQL

Use [compose.yaml](compose.yaml) as a standalone stack on a trusted Docker host. Only the web service publishes a port, on loopback. Terminate TLS at a reverse proxy on the host and forward the whole origin to `127.0.0.1:3000`. Keep one API instance during startup migrations. Give the scanner only its internal network. Protect Docker access because operators can inspect container environment variables.

Create a dedicated PostgreSQL database and password-authenticated schema owner with migration privileges. Use the server's certificate hostname. The API verifies the certificate chain and hostname using system roots. For a private CA, add a read-only bind mount of the PEM file to the API in a Compose override and set `DATABASE_CA_FILE` to its path **inside** the container. A blank URL or query options such as `sslmode=disable` fail startup. Only the default local stack omits the URL to use a Unix socket.

Keep settings in a private file outside the repository, for example `/etc/skill-share/production.env` with mode 0600. Replace the placeholders and percent-encode special characters in credentials.

```dotenv
DATABASE_URL=postgresql://skillshare:REPLACE_ME@db.example.invalid:5432/skillshare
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
