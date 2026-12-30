# Optional AWS deployment

For a new installation use the [guided deployment command](guided.md). The manual steps below are also available.

This example is for a dedicated installation in a standard AWS commercial region. Review it with your cloud administrator before provisioning. Validation covers configuration only. Budget for two NAT gateways, four interface endpoints across two zones, a public load balancer and IPv4 addresses, three Fargate tasks, multi-AZ RDS, backups, storage, Cloud Map, logging, alarms, secrets and transfer. Setting `enabled = false` stops application tasks. Other charges continue.

Two public subnets serve the HTTPS listener and NAT. Private tasks use separate security groups. The public ALB accepts the specified hostname and IPv4 ranges. It forwards API, health, MCP, SCIM and discovery requests directly to the API and the remaining routes to the portal. Internal target traffic and scanner calls use HTTP inside the VPC. Use a different design if policy requires end-to-end TLS. Only the API receives the S3 task role. The scanner accepts port 8000 from the API and has egress rules only for AWS endpoints and the S3 prefix list. The scanner and web server receive no application credentials. One API process owns the local gateway configuration cache. Replacements stop the old task before starting its successor, so schedule downtime for changes.

## Validate locally

Run from the repository root with Terraform 1.6 or newer and an approved AWS provider mirror or registry access. No AWS credentials are required for these checks. Review the provider lock file before distributing it.

```sh
python3 -B deployment/terraform/stack/test_stack.py
terraform -chdir=deployment/terraform fmt -check -recursive
terraform -chdir=deployment/terraform/stack init -backend=false -input=false
terraform -chdir=deployment/terraform/stack validate
```

## Provisioning sequence

1. Use an isolated account and protected, encrypted, locked remote Terraform state. Configure your backend before the first deployment. Ensure `10.78.0.0/16` is available and select a region with two standard zones and the selected PostgreSQL instance class. Supply a unique `name`, a globally unique `bucket_name`, `region`, `hostname`, an issued regional ACM `certificate_arn` covering that hostname, and `client_cidrs` restricted to your network. Include identity provider addresses if SCIM requires them. Use `alarm_actions` with monitored SNS topic ARNs to receive alerts. Without an action, alarms only update in CloudWatch.
2. Start with `enabled = false` and no digests. Review the infrastructure plan and provision through your normal approved workflow. This creates repositories and empty secret containers. The initial task definitions reference placeholder digests and must stay stopped. Point a DNS alias or CNAME for the configured hostname at the `alias` output. Keep access limited through first setup.
3. Use your administrator network path into the private VPC. The stack creates no bastion or public database endpoint. Temporarily permit PostgreSQL traffic to the database security group from a dedicated DBA security group through a separately reviewed rule. Retrieve the RDS-managed administrator secret via the `database` output, verify the server certificate and hostname, and run the [dedicated database bootstrap](../../README.md#provision-postgresql). Remove the temporary ingress when finished. Store the distinct, URL-encoded `skillshare_runtime` and `skillshare_owner` URLs in their respective `runtime` and `migration` Secrets Manager entries from `secret_arns`. Store one stable Fernet key, generated with `cryptography.fernet.Fernet.generate_key()`, in `gateway`. Store all three as single-line plaintext secret values. Never put credentials in Terraform variables, shell history or logs. Keep a protected recovery copy of the key. The wrapper exposes the key through a Linux memory-backed file for the API process.
4. Obtain the [RDS trust bundle](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) for this region through your trusted distribution channel. Verify the bundle and place a world-readable public CA file at `deployment/terraform/stack/rds.pem` in an isolated build workspace. Build the images below from the same clean release. The backend overlay embeds the CA and switches scanner discovery to the private Cloud Map name. The same image runs the API, scanner and migration with distinct commands. Scan both images, push to the corresponding `image_repositories` outputs with unique immutable tags and record each registry digest.

```sh
docker build --platform linux/amd64 -t skill-share-api:local backend
docker build --platform linux/amd64 -t skill-share-api:aws deployment/terraform/stack
docker build --platform linux/amd64 -t skill-share-web:aws portal
```

5. Supply `digests = { api = "<64 hexadecimal characters>", web = "<64 hexadecimal characters>" }` using the values after each `sha256:` prefix. Leave services disabled. Apply reviewed task definition changes. Use `terraform -chdir=deployment/terraform/stack output -json migration` to get the cluster, task definition and private network configuration. Run exactly one Fargate task with these inputs and no command overrides. Require a successful stop with exit code zero. Check the dedicated migration log group on failure. Keep migration role access limited to deployment operators.
6. Enable services only after successful migration. Verify healthy targets, HTTPS and `/health/ready`. Generate the first setup token in a **private interactive session** on an approved operator host using the backend image with the runtime URL, verified CA and `python -m identity`. Use a protected URL file and the `DATABASE_URL_FILE` and `DATABASE_CA_FILE` settings as in the [deployment guide](../../README.md). Temporarily allow the approved host to reach PostgreSQL if necessary. Remove its access afterward. Avoid sending the printed token to CloudWatch. Complete setup over HTTPS, configure the LLM gateway in the portal, and provision an independent reviewer. Verify a synthetic submission, static scan, evaluation, approval, download and deletion before opening access.

## Operation and recovery

Use `api_settings` for allowlisted public settings such as `MODEL_ALLOWED_BASE_URLS`, `MODEL_MAX_OUTPUT_TOKENS`, OIDC metadata and SCIM enablement. Supply optional secret ARNs through `integration_secret_arns` using the variable names in [Compose](../../compose.yaml). This example assumes the default Secrets Manager encryption key. Customer-managed keys also need scoped decrypt grants. Restart affected tasks after secret rotation. Runtime logs are retained for 30 days. Monitor ALB target and database storage alarms, scanner task exits and pending validation jobs. A green API health check does not guarantee successful scans or provider delivery.

Before upgrading, set `enabled = false`, wait for all writers to stop and record the image digests, task revisions, database recovery point, S3 inventory and matching secret versions. RDS retains 14 days of automated backups. S3 versioning alone cannot recover versions purged by an administrator. Maintain independent protected package backups with a retention policy matching the database, as described in [operations](../../../docs/operations.md). Follow steps 4–6 with the new revision. A task rollback alone cannot reverse a schema upgrade. If schema or content changed, restore to a fresh private database and empty protected bucket from the same recovery point, reconcile Terraform state and application roles, restore the matching key, revoke stale sessions and reconcile directory access before directing DNS to the recovered deployment. Verify package digests and ensure deleted or revoked data is handled according to policy.

To retire the installation, withdraw DNS, disable services, verify backups and retain the recovery key. RDS deletion protection and the parent module's S3 destruction guard require independent operator review. Preserve the database final snapshot with a unique identifier and retain or transfer the bucket and its versions according to policy. ECR repositories containing images also prevent teardown. Review the destruction plan and any retained secrets, snapshots, backups and recurring costs separately.
