# Guided AWS installation

Use this command for the **first deployment** of a dedicated Skill-Share installation. Run it from a clean checkout that includes `deploy-aws.sh`. The published v0.3.0 archive predates this helper. The existing [manual stack](README.md) remains available.

```sh
./deploy-aws.sh
```

For a walkthrough without AWS credentials, network calls or Docker, run `./deploy-aws.sh --dry-run`. This previews the steps. It does not calculate a Terraform plan or a cost estimate.

## Before connecting

- Use macOS or Linux with Python 3.10+, AWS CLI v2, Terraform 1.10+ and a local Docker Engine with the Docker buildx driver and Linux AMD64 support. Use a clean, trusted checkout. The command builds the local source, including uncommitted application files.
- Authenticate using your normal AWS profile or SSO. Use an isolated commercial AWS account with two standard availability zones, a free 10.78.0.0/16 network range, sufficient quotas and permission to provision the resources in the [stack](README.md). The deployment role also needs to pass ECS roles, run and inspect tasks, push ECR images, inspect ACM certificates, describe and populate application secrets, and access the state object and lock. Keep this role separate from the running application.
- Prepare a private, versioned S3 bucket for Terraform state in the same account and region, with all four public access blocks enabled. Use a **different**, globally unique name for the new package bucket. State uses the [Terraform S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3) with encryption and native locking at `skill-share/ACCOUNT/REGION/NAME/terraform.tfstate`. Protect the state bucket and its history. Only run one installer against a deployment at a time.
- Provide a hostname, a matching issued ACM certificate ARN in that region and trusted IPv4 CIDRs including your current egress address. Supply a public Route 53 zone ID for an automatic A alias, or leave it blank and create the DNS record when prompted. The installer will not overwrite existing DNS records.
- Budget for **ongoing charges** including two NAT gateways, private endpoints, Multi-AZ RDS, the load balancer, Fargate, storage, secrets and logs. Stopping the command leaves earlier resources running. Check the [retirement instructions](README.md#operation-and-recovery) before provisioning.

## Save settings for retries

```sh
./deploy-aws.sh --example > "$HOME/skill-share-aws.json"
```

Edit all example values in that file. Leave `zone_id` as an empty string for manual DNS. Keep passwords, provider tokens and keys out of this file. The installer accepts only the documented fields.

```sh
./deploy-aws.sh --config "$HOME/skill-share-aws.json" --dry-run
./deploy-aws.sh --config "$HOME/skill-share-aws.json"
```

The command displays the account from your certificate and asks for `CONTINUE` before connecting. Verify the caller identity and review each saved Terraform plan. Enter the 12-digit account ID to approve each phase.

1. **Infrastructure.** Terraform provisions the network, storage, registry, private database, secret containers and disabled services. The installer generates independent database credentials and a gateway encryption key outside Terraform. Existing secret versions are preserved. Back up the encryption key securely.
2. **Images and migration.** The installer checks the pinned [AWS RDS CA bundle](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html), builds the web and backend images sequentially, pushes them to ECR and checks the registry digests. The API, scanner and maintenance tasks share the backend image. The second plan registers immutable image digests and a temporary database initialization task. A private ECS task connects to RDS over TLS and creates restricted roles. A separate task runs migrations. A failed task stops activation.
3. **Activation.** The final plan removes the temporary DBA task and its execution permissions, then enables services. Confirm DNS is ready. The installer checks the running ECS task revisions and the HTTPS readiness endpoint. A private setup task places a ten-minute administrator token in the Secrets Manager entry identified on screen. Retrieve the secret privately, create your first administrator at the portal URL and configure **LLM gateway**. Configure OIDC and SCIM separately in **Identity & Access**. Test approval with a second user before widening access.

## Recovery and maintenance

If a step fails, check the reported task ARN in ECS, deployment events and CloudWatch. Wait for outstanding tasks and Terraform operations to finish. If Terraform reports a failed state write, secure the recovery file reported under your home directory and reconcile state with an administrator before continuing. Never upload state or secrets in a support request.

For an interrupted first installation, use the same checkout, account, region, deployment name, buckets and configuration. Check for prior resources if the first apply was interrupted. Before registration a retry can publish new immutable image tags. Once image digests are registered the installer reuses them. Existing passwords are verified without rotation. If services are already enabled and DNS has propagated, or the initial token expired, run the following command.

```sh
./deploy-aws.sh --config "$HOME/skill-share-aws.json" --setup-only
```

This checks service health and refreshes the token only for an uninitialized installation. It cannot reset an existing administrator. Limit read access to the setup secret and permission to run maintenance tasks.

For upgrades, use the manual procedure against the **same** S3 backend, never an empty local state. In an isolated copy of the stack add an S3 backend declaration and initialize it with the bucket, key, region, encryption and lockfile settings above. Carry forward the original settings, `guided = true`, `zone_id`, `enabled = true` and `digests` from the `guided_state` output. Verify a no-change plan before maintenance. Follow the [backup and rollback instructions](README.md#operation-and-recovery). The guided command never destroys the stack.

## Verification boundaries

Local checks use mocked AWS and Terraform providers, local AMD64 image builds and a disposable TLS PostgreSQL instance. They do not establish live AWS permissions, DNS propagation, quotas or provider interoperability. Validate in a staging account before production use.
