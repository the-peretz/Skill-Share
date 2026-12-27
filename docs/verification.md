# Verifying a checkout

Run these commands from the repository root in a clean checkout. Use Python 3.12, Node 22 with npm, Git, OpenSSL, Docker with Compose and a Bash shell. The [verification workflow](../.github/workflows/verify.yml) runs one job with read-only repository access and a 45-minute limit. It publishes no images or packages.

Use a disposable virtual environment outside the checkout. Installation and auditing require access to public package registries. The browser test also needs Chromium and its system libraries. On Linux CI, Playwright installs those libraries with `--with-deps`.

```bash
python3.12 -m venv ../skill-share-checks
source ../skill-share-checks/bin/activate
python -m pip install uv==0.13.6 pip-audit==2.10.0 playwright==1.66.1
python -m playwright install chromium
```

## Check dependencies

Edit direct backend version pins in `backend/requirements.txt`. Regenerate the universal lock using the command below. By default uv retains compatible locked versions. To refresh transitive dependencies intentionally, add `--upgrade` and then repeat the standard command to restore the generated header. Review the entire diff and commit both files together. The API and scanner install wheels from the lock with pip hash verification.

```bash
uv pip compile --no-config --python-version 3.12 --universal --generate-hashes --no-emit-index-url --output-file backend/requirements.lock backend/requirements.txt
git diff --exit-code -- backend/requirements.lock
pip-audit --disable-pip --require-hashes --strict -r backend/requirements.lock
```

The diff check should pass on an unchanged checkout. The audit checks packages applicable to the host platform. CI runs it on Linux x86-64. Package audits cover known advisories at the time of the run. They do not cover the operating system or Docker base images.

## Run checks in sequence

```bash
(
  set -e
  python -B -m unittest discover -s tests -v
  python -B tests/distribution_files.py
  (
    cd portal
    npm ci --no-fund --no-audit
    npm audit
    npm run lint
    npm test
    npm run build
  )
  docker compose version
  for suite in tests/*_smoke.py; do
    if [[ "$suite" == tests/browser_smoke.py ]]; then continue; fi
    echo "Running $suite"
    python -B "$suite"
  done
  python -B tests/browser_smoke.py
)
```

Each smoke script prints its unique Compose project name, starts temporary services and tears them down on exit. The deployment smoke test runs locally against a temporary PostgreSQL TLS endpoint. The browser test creates a synthetic administrator, submits and approves a skill, verifies the downloaded archive and checks the mobile view. No provider tokens are needed.

After an abrupt interruption, inspect the exact printed project using `docker compose -p "$project" ps -a` after setting `project` to that name. Only for a confirmed disposable test project, remove its local resources with `docker compose -p "$project" down --volumes --rmi local --remove-orphans`.

## Roadmap checks

Run the additional checks after committing all intended files in a disposable checkout. The release builder reads HEAD and writes only local files under releases. Use an empty output directory to avoid replacing existing artifacts.

```sh
python3 -B deployment/terraform/stack/test_stack.py
terraform -chdir=deployment/terraform fmt -check -recursive
terraform -chdir=deployment/terraform/stack init -backend=false -input=false
terraform -chdir=deployment/terraform/stack validate
python3.12 scripts/release.py
git diff --check
```

The builder verifies the source manifest, wheel contents, installed version, generated installer in a temporary prefix and artifact checksums. Test Homebrew separately before publishing a tap. The recovery test starts at schema 0014 and exercises an expired delivery lease, restored gateway key and package, legacy manager backfill and startup refusal on unknown schema versions.

The browser, registry, database and CLI journeys use disposable local services. External model, identity and delivery tests use fixtures. Terraform validation does not establish cloud connectivity, IAM effectiveness, deployment success or cost. Live JumpCloud, third-party MCP clients, the optional external scanner, Homebrew, AWS, GitHub exports and Slack delivery require separate operator validation.
