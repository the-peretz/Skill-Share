# Skill-Share

Share AI skills inside your organization. Submit a folder of instructions and examples, review changes side by side, and publish only after the package passes scanning and model evaluation. Members can use the portal, CLI, npm registry or MCP to access approved releases.

[Watch the demo](https://the-peretz.github.io/Skill-Share/#demo) · [Quick start](#run-locally) · [Deploy on AWS](#deploy-on-aws) · [LLM gateway](#connect-your-llm-gateway) · [Production deployment](deployment/README.md) · [Client guide](docs/clients.md)

![The Graphite catalog displaying four synthetic example skills](docs/images/catalog.png)

## Run locally

For an existing preview installation, [back up and upgrade the database first](docs/operations.md). For a fresh install, start with a running Docker engine and Compose v2.20 or later. The first build downloads public images and dependencies. No cloud account, external identity provider or paid AI key is required to start.

```sh
git clone https://github.com/the-peretz/Skill-Share.git
cd Skill-Share
docker compose up -d --build --wait
docker compose exec -T api python -m identity
```

Open [Skill-Share on localhost](http://127.0.0.1:3000). Paste the one-time token into the setup form and create an administrator account. The token expires after ten minutes. Generate a replacement with the same command before setup completes. After setup, sign in with your account.

The web port defaults to 3000 and the direct API port to 8000. Set `WEB_PORT` or `API_PORT` before starting if either is occupied. The web server proxies the API on the same origin. The catalog starts empty. The screenshot shows synthetic data from a disposable installation.

## Deploy on AWS

For a **new AWS installation**, use the [v0.4.0 source ZIP](https://github.com/the-peretz/Skill-Share/releases/download/v0.4.0/Skill-Share-0.4.0-source.zip) or clone the repository. Skip the local Compose steps above if you only want to deploy on AWS.

### Preview offline

From a fresh checkout, run the walkthrough without AWS credentials, network calls or charges.

```sh
git clone https://github.com/the-peretz/Skill-Share.git
cd Skill-Share
./deploy-aws.sh --dry-run
```

### Start the guided deployment

Before you begin, read the [AWS setup and recovery guide](deployment/terraform/stack/guided.md). Have these ready.

- macOS or Linux with Python 3.10+, AWS CLI v2, Terraform 1.10+ and local Docker with Linux AMD64 support.
- An authenticated AWS profile, an existing private versioned S3 bucket for Terraform state and a unique name for a new package bucket.
- A hostname, a matching regional ACM certificate and trusted IPv4 network ranges. The installer can create a Route 53 alias, or you can configure DNS yourself.

**AWS charges apply.** Multi-AZ RDS, NAT gateways, load balancing and other resources continue to incur charges if you stop partway through. Review each Terraform plan before approving it.

```sh
./deploy-aws.sh
```

The installer provisions infrastructure, builds and pushes images to your ECR repositories, generates credentials, migrates PostgreSQL and checks service health over HTTPS. Retrieve the ten-minute setup token from the AWS Secrets Manager entry shown at completion. Open your portal, create the first administrator and [connect your LLM gateway](#connect-your-llm-gateway).

The installer has been tested with simulated AWS services, local image builds and a disposable PostgreSQL database over TLS. Live AWS deployment remains unverified.

## Install the command-line client

After starting a server, install the CLI from the [Homebrew tap](https://github.com/the-peretz/homebrew-tap) or use the [verified release wheel](docs/clients.md#installer-artifacts).

```sh
brew install the-peretz/tap/skill-share
skill-share --version
skill-share login --origin http://127.0.0.1:3000
```

To install from [PyPI](https://pypi.org/project/skill-share-client/) instead, run `pipx install skill-share-client` with Python 3.10 or newer. The command is still `skill-share`. Use one installation method per environment.

For a remote server, replace the local URL with your HTTPS portal origin.

## Connect your identity provider

Open **Manage → Identity & Access** as a local administrator. Use OIDC for sign-in and SCIM for accounts and group membership. Preview group mappings before applying them and review access by user or skill. See the [JumpCloud setup and provider guide](docs/federation.md) for deployment requirements and recovery.

## Connect your LLM gateway

Open **Manage → LLM gateway** as an administrator. Enter the OpenAI-compatible base URL including the version prefix, model ID and optional API key. Select **Test connection**, then **Save gateway**. Each action sends a short synthetic prompt. The new gateway applies to evaluations, Playground and AI assistance without a rebuild.

![LLM gateway settings with a synthetic test connection](docs/images/gateway.png)

You can skip this step to browse, submit and review. Publication waits for a passing evaluation. Public HTTPS gateways work from the form. Operators can allow specific private gateway addresses or lock the settings through the environment. See the [gateway guide](docs/local-model.md) before connecting a service to workspace content.

## Publish your first skill

1. In **Administration**, create a team and add an account if you want to try restricted visibility.
2. Open **Submit skill**, choose a name and a unique slug, and upload the [example SKILL.md](examples/meeting-summary/SKILL.md). Add the inputs and expected phrases from [cases.json](examples/meeting-summary/cases.json).
3. Inspect the package in **Review queue**. Use **Scan package** to inspect a submission before saving. The worker independently scans the submitted package. Without a model, evaluation is unavailable and the version stays pending. [Configure a model](docs/local-model.md) and retry the checks.
4. Review and approve the exact version. Local onboarding allows one person to try the workflow. Production requires a different eligible reviewer. A release needs approval, a complete successful scan and a passing result for every case. A new version goes through its own checks. A failed update leaves the previous release available.
5. Open the released skill in **Discover** and download the ZIP or add it to **My installs** for CLI sync. Inspect it before use. The [static analyzer](docs/marketplace.md#package-checks-and-storage) checks text and Python syntax without executing the files. Always inspect skills before use.

To revise a release, submit a new version with a changelog. The details page lets you compare files, review feedback or restore a previous version as a new submission. All versions follow the same release rules.

## Install with the CLI

Use Python 3.10 or later on macOS or Linux. Approve the device code from the same deployment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ./cli
skill-share login --origin http://127.0.0.1:3000
skill-share list
skill-share sync
```

See the [client guide](docs/clients.md) for install paths, local change protection, npm packages and MCP tools.

## Operate the stack

```sh
docker compose ps
curl -fsS http://127.0.0.1:8000/health/ready
docker compose logs --tail 50 api
docker compose down
```

The database and local package volumes survive shutdown. Adding `--volumes` permanently removes them and the default gateway encryption key. Keep a separate backup of that key. See [backup and upgrade instructions](docs/operations.md).

**Deployment boundary.** The default Compose stack targets a trusted local host. Both host ports bind to loopback. PostgreSQL has no TCP listener and authenticates the API by its operating-system identity on the private socket. The local API owns its schema and has no database superuser privileges. The [external deployment](deployment/README.md) separates the runtime and migration roles. Do not expose this default stack to untrusted networks or mount the socket into other workloads. Sessions use bearer tokens held in browser memory. Refreshing the page requires signing in again. When a session ends, the portal covers the open page with a sign-in form. Unsaved work stays if the same account signs in again, and nothing is resubmitted automatically.

## Documentation

- [Accounts, teams and device approval](docs/identity.md)
- [Skill API and package formats](docs/http.md)
- [Workspace analytics for administrators](docs/analytics.md)
- [Publication and scanning](docs/marketplace.md)
- [Local evaluation](docs/local-model.md)
- [OIDC and SCIM](docs/federation.md)
- [Community imports, GitHub and Slack](docs/connectors.md)
- [Guided AWS installation](deployment/terraform/stack/guided.md) · [Manual Terraform setup](deployment/terraform/stack/README.md)
- [External PostgreSQL, S3 and Terraform](deployment/README.md)
- [Workflow parity audit](docs/parity.md)
- [Migration inventory and compatibility boundaries](docs/migration.md)
- [Local verification results and release boundaries](docs/preview.md)
- [Running the verification suite](docs/verification.md)
- [Building and verifying release artifacts](docs/releasing.md)
- [Contributing](CONTRIBUTING.md), [security reports](SECURITY.md) and [community expectations](CODE_OF_CONDUCT.md)

## License

The original material in this repository is distributed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md) for attribution. No private tenant data or model weights are included.

## Workflows in 0.4.0

See the [release notes](docs/release-0.4.0.md) for catalog, analytics and authoring changes.

Open **Guide** for setup and **Groups** to see department and team releases. Authors can save private drafts, import archives and review proposed test cases, supporting files and repairs. Administrators can configure notifications, review public sources and manage automatic installs. See [workflow coverage](docs/parity.md), [MCP OAuth](docs/oauth.md) and the [optional AWS stack](deployment/terraform/stack/README.md).
