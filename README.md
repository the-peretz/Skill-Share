# Skill-Share

A self-hosted marketplace for sharing versioned AI skills inside a team. Authors submit instructions, supporting files and example cases. Reviewers inspect the package and its checks before release. Team members can discover and download the versions they have permission to use.

![The Graphite catalog displaying four synthetic example skills](docs/images/catalog.png)

## Run locally

For an existing preview installation, [back up and upgrade the database first](docs/operations.md). For a fresh install, start with a running Docker engine and Compose v2.20 or later. The first build downloads public images and dependencies. No cloud account, external identity provider or paid AI key is required to start.

```sh
docker compose up -d --build --wait
docker compose exec -T api python -m identity
```

Open [Skill-Share on localhost](http://127.0.0.1:3000). Paste the one-time token into the setup form and create an administrator account. The token expires after ten minutes. Generate a replacement with the same command before setup completes. After setup, sign in with your account.

The web port defaults to 3000 and the direct API port to 8000. Set `WEB_PORT` or `API_PORT` before starting if either is occupied. The web server proxies the API on the same origin. The catalog starts empty. The screenshot shows synthetic data from a disposable installation.

## Connect your LLM gateway

Open **Manage → LLM gateway** as an administrator. Enter the OpenAI-compatible base URL including the version prefix, model ID and optional API key. Select **Test connection**, then **Save gateway**. Each action sends a short synthetic prompt. The new gateway applies to evaluations, Playground and AI assistance without a rebuild.

![LLM gateway settings with a synthetic test connection](docs/images/gateway.png)

You can skip this step to browse, submit and review. Publication waits for a passing evaluation. Public HTTPS gateways work from the form. Operators can allow specific private gateway addresses or lock the settings through the environment. See the [gateway guide](docs/local-model.md) before connecting a service to workspace content.

## Publish your first skill

1. In **Administration**, create a team and add an account if you want to try restricted visibility.
2. Open **Submit skill**, choose a name and a unique slug, and upload the [example SKILL.md](examples/meeting-summary/SKILL.md). Add the inputs and expected phrases from [cases.json](examples/meeting-summary/cases.json).
3. Inspect the package in **Review queue**. Scanning runs locally. Without a model, evaluation is unavailable and the version stays pending. [Configure a model](docs/local-model.md) and retry the checks.
4. Approve the exact version after reviewing it. A release needs approval, a complete successful scan and a passing result for every case. A new version goes through its own checks. A failed update leaves the previous release available.
5. Open the released skill in **Discover** and download the ZIP or add it to **My installs** for CLI sync. Inspect it before use. The built-in scanner checks a limited set of text patterns and cannot establish that arbitrary instructions are safe.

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

The database and local package volumes survive shutdown. Adding `--volumes` permanently removes them. See [backup and upgrade instructions](docs/operations.md).

**Deployment boundary.** This preview targets a trusted local host. Both host ports bind to loopback. PostgreSQL has no TCP listener. PostgreSQL authenticates the API by its operating-system identity on the private socket. The local API owns its schema and has no database superuser privileges. The [external deployment](deployment/README.md) separates the runtime and migration roles. Do not expose this default stack to untrusted networks or mount the socket into other workloads. Sessions use bearer tokens held in browser memory. Refreshing the page requires signing in again.

## Documentation

- [Accounts, teams and device approval](docs/identity.md)
- [Skill API and package formats](docs/http.md)
- [Publication and scanning](docs/marketplace.md)
- [Local evaluation](docs/local-model.md)
- [OIDC and SCIM](docs/federation.md)
- [Community imports, GitHub and Slack](docs/connectors.md)
- [External PostgreSQL, S3 and Terraform](deployment/README.md)
- [Workflow parity audit](docs/parity.md)
- [Migration inventory and compatibility boundaries](docs/migration.md)
- [Local verification results and release boundaries](docs/preview.md)
- [Running the verification suite](docs/verification.md)
- [Contributing](CONTRIBUTING.md), [security reports](SECURITY.md) and [community expectations](CODE_OF_CONDUCT.md)

## License

The original material in this repository is distributed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md) for attribution. No private tenant data or model weights are included.
