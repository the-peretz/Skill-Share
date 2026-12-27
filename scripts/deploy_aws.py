"""Guided first installation of Skill-Share on AWS. No third-party Python modules."""

import argparse
import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT / "deployment/terraform/stack"
BUNDLE = "https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem"
BUNDLE_SHA = "90a6f1a7978a1b1b096dca6c57511ca48d3b8cf052f8e704baf358f34ea2f21b"
FIELDS = {
    "region": "AWS region",
    "name": "Deployment name (3–18 lowercase letters, numbers and hyphens)",
    "state_bucket": "Existing private versioned S3 state bucket in that region",
    "bucket_name": "New unique S3 package bucket",
    "hostname": "Portal hostname",
    "certificate_arn": "Issued regional ACM certificate ARN",
    "client_cidrs": "Trusted IPv4 networks, comma separated",
    "zone_id": "Public Route 53 zone ID (blank for manual DNS)",
}
EXAMPLE = {
    "region": "us-east-1",
    "name": "skill-share",
    "state_bucket": "example-private-tf-state",
    "bucket_name": "example-skill-share-packages",
    "hostname": "skills.example.org",
    "certificate_arn": "arn:aws:acm:us-east-1:123456789012:certificate/12345678-1234-1234-1234-123456789012",
    "client_cidrs": ["192.0.2.0/24"],
    "zone_id": "",
}


def validate(cfg):
    if set(cfg) != set(FIELDS):
        raise ValueError("Use the fields shown by --example")
    for key, pattern in {
        "region": r"[a-z]{2}-[a-z]+-\d+",
        "name": r"[a-z][a-z0-9-]{1,16}[a-z0-9]",
        "hostname": r"[a-z0-9][a-z0-9.-]+[.][a-z]+",
        "zone_id": r"(?:Z[A-Z0-9]+)?",
        "state_bucket": r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]",
        "bucket_name": r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]",
    }.items():
        if not isinstance(cfg[key], str) or not re.fullmatch(pattern, cfg[key]):
            raise ValueError("Check " + key)
    if cfg["state_bucket"] == cfg["bucket_name"] or "--" in cfg["name"]:
        raise ValueError("Use distinct buckets and a name without consecutive hyphens")
    arn = re.fullmatch(
        r"arn:aws:acm:" + cfg["region"] + r":(\d{12}):certificate/[a-f0-9-]{36}", cfg["certificate_arn"]
    )
    if not arn:
        raise ValueError("Use an ACM certificate for the selected region")
    if not isinstance(cfg["client_cidrs"], list) or not cfg["client_cidrs"]:
        raise ValueError("At least one IPv4 CIDR is required")
    for cidr in cfg["client_cidrs"]:
        if not isinstance(cidr, str) or "/" not in cidr or not ipaddress.IPv4Network(cidr).prefixlen:
            raise ValueError("Use explicit trusted IPv4 CIDRs, excluding 0.0.0.0/0")
    return arn[1]


def check_plan(plan):
    for change in plan["resource_changes"]:
        actions = change["change"]["actions"]
        address = change["address"]
        if (
            address.startswith("aws_ecs_service.service[")
            and (change["change"].get("before") or {}).get("desired_count", 0) > 0
            and not (change["change"].get("after") or {}).get("desired_count")
        ):
            raise RuntimeError("Refusing to disable a running service")
        if "delete" not in actions:
            continue
        # ECS registers immutable revisions. Drop the temporary DBA task on activation.
        if address.startswith("aws_ecs_task_definition.task[") and "create" in actions:
            continue
        if address in {
            x + '["bootstrap"]'
            for x in (
                "aws_ecs_task_definition.task",
                "aws_iam_role.execution",
                "aws_iam_role_policy.execution",
                "aws_cloudwatch_log_group.tasks",
            )
        }:
            continue
        raise RuntimeError("Refusing destructive plan for " + address)


def check_task(result):
    tasks = result.get("tasks", [])
    if (
        result.get("failures")
        or len(tasks) != 1
        or tasks[0].get("lastStatus") != "STOPPED"
        or [c.get("exitCode") for c in tasks[0].get("containers", [])] != [0]
    ):
        raise RuntimeError("Private task failed. Inspect ECS events before resuming.")


def launch(d, previous):
    state = previous.get("guided_state", {})
    if state.get("enabled"):
        raise RuntimeError("Already enabled. Use --setup-only to finish administrator setup.")
    if state.get("digests"):
        outputs = previous
    else:
        outputs = d.apply(False, {})
        d.configure(outputs)
        outputs = d.apply(False, d.build(outputs))
    d.task(outputs, "bootstrap")
    d.task(outputs, "migrate")
    outputs = d.apply(True, outputs["guided_state"]["digests"])
    d.ready(outputs)


def run(*argv, timeout=90, data=None, display=False):
    result = subprocess.run(
        argv,
        check=False,
        input=data,
        text=True,
        timeout=timeout,
        stdout=None if display else subprocess.PIPE,
        stderr=subprocess.DEVNULL if data is not None else None,
    )
    if result.returncode:
        raise RuntimeError(f"{Path(argv[0]).name} {argv[1]} failed (exit {result.returncode})")
    return (result.stdout or "").strip()


class Deployer:
    def __init__(self, cfg, work):
        self.cfg = cfg
        self.account = validate(cfg)
        self.region = cfg["region"]
        self.work = work
        self.stack = work / "terraform/stack"
        self.stack.mkdir(parents=True)
        # Do not pick up a local override or a manually configured backend.
        for file in (
            STACK / name
            for name in (
                "main.tf",
                "ecs.tf",
                "ingress.tf",
                "network.tf",
                "guided.tf",
                ".terraform.lock.hcl",
            )
        ):
            shutil.copyfile(file, self.stack / file.name)
        shutil.copyfile(STACK.parent / "main.tf", self.stack.parent / "main.tf")
        self.key = f"skill-share/{self.account}/{self.region}/{cfg['name']}/terraform.tfstate"

    def aws(self, service, operation, *args, data=None, timeout=120):
        text = run(
            "aws",
            service,
            operation,
            *args,
            "--region",
            self.region,
            "--output",
            "json",
            "--no-cli-pager",
            data=data,
            timeout=timeout,
        )
        return json.loads(text) if text else {}

    def tf(self, *args, **opts):
        return run("terraform", "-chdir=" + str(self.stack), *args, **opts)

    def preflight(self):
        if any(
            k.startswith(("TF_CLI_ARGS", "TF_VAR_", "AWS_ENDPOINT_URL"))
            or k in {"TF_WORKSPACE", "TF_DATA_DIR", "TF_LOG", "TF_LOG_PATH"}
            for k in os.environ
        ):
            raise RuntimeError("Unset Terraform overrides, debug logs and AWS endpoint overrides first")
        for cmd in ("terraform", "aws", "docker"):
            if not shutil.which(cmd):
                raise RuntimeError("Missing " + cmd)
        version = json.loads(run("terraform", "version", "-json"))["terraform_version"]
        if tuple(map(int, version.split(".")[:2])) < (1, 10):
            raise RuntimeError("Terraform 1.10 or newer is required for S3 locking")
        identity = self.aws("sts", "get-caller-identity")
        if identity["Account"] != self.account:
            raise RuntimeError("AWS account does not match the certificate")
        cert = self.aws("acm", "describe-certificate", "--certificate-arn", self.cfg["certificate_arn"])[
            "Certificate"
        ]
        host = self.cfg["hostname"]
        if cert["Status"] != "ISSUED" or not {host, "*." + host.partition(".")[2]}.intersection(
            cert["SubjectAlternativeNames"]
        ):
            raise RuntimeError("ACM certificate is not issued for this hostname")
        bucket = self.cfg["state_bucket"]
        flags = ("--bucket", bucket, "--expected-bucket-owner", self.account)
        location = self.aws("s3api", "get-bucket-location", *flags).get("LocationConstraint")
        if ("eu-west-1" if location == "EU" else location or "us-east-1") != self.region:
            raise RuntimeError("The state bucket must be in the deployment region")
        if self.aws("s3api", "get-bucket-versioning", *flags).get("Status") != "Enabled":
            raise RuntimeError("Enable versioning on the state bucket")
        public = self.aws("s3api", "get-public-access-block", *flags)["PublicAccessBlockConfiguration"]
        if len(public) != 4 or not all(public.values()):
            raise RuntimeError("Enable all public access blocks on the state bucket")
        print(f"Using {identity['Arn']} in {self.region}. State at s3://{bucket}/{self.key}")
        (self.stack / "backend.tf").write_text('terraform {\n  backend "s3" {}\n}\n')
        config = {
            "region": self.region,
            "bucket": bucket,
            "key": self.key,
            "encrypt": "true",
            "use_lockfile": "true",
            "expected_bucket_owner": self.account,
        }
        self.tf(
            "init",
            "-input=false",
            "-lockfile=readonly",
            *["-backend-config=" + k + "=" + v for k, v in config.items()],
            timeout=300,
            display=True,
        )
        results = self.outputs()
        if results:
            state = results.get("guided_state")
            if not state or any(
                state[k] != self.cfg[k] for k in ("name", "hostname", "region", "bucket_name")
            ):
                raise RuntimeError("Existing state does not match this guided installation")
        return results

    def outputs(self):
        return {k: v["value"] for k, v in json.loads(self.tf("output", "-json")).items()}

    def apply(self, enabled, digests):
        stage = (
            "start services" if enabled else "register images" if digests else "provision infrastructure"
        )
        print("Terraform will " + stage + ".")
        values = {k: v for k, v in self.cfg.items() if k != "state_bucket"}
        values.update(guided=True, enabled=enabled, digests=digests)
        (self.stack / "guided.auto.tfvars.json").write_text(json.dumps(values))
        self.tf("plan", "-input=false", "-out=guided.tfplan", timeout=900, display=True)
        check_plan(json.loads(self.tf("show", "-json", "guided.tfplan", timeout=180)))
        if input(f"Type {self.account} to {stage} or press Enter to stop: ").strip() != self.account:
            raise RuntimeError("Stopped before applying this plan")
        try:
            self.tf("apply", "-input=false", "guided.tfplan", timeout=5400, display=True)
        finally:
            recovery = self.stack / "errored.tfstate"
            if recovery.exists():
                saved = Path(mkdtemp(prefix="skill-share-recovery-", dir=Path.home()))
                shutil.move(recovery, saved / recovery.name)
                print(
                    "Remote state write failed. Protect and reconcile recovery state in",
                    saved,
                    file=sys.stderr,
                )
        return self.outputs()

    def seed(self, arn, value):
        meta = self.aws("secretsmanager", "describe-secret", "--secret-id", arn)
        versions = meta.get("VersionIdsToStages", {})
        if any("AWSCURRENT" in stages for stages in versions.values()):
            return
        if versions or meta.get("LastAccessedDate"):
            raise RuntimeError("Inspect the existing secret versions before continuing")
        # A second installer racing this one cannot replace the first credential.
        self.aws(
            "secretsmanager",
            "put-secret-value",
            "--secret-id",
            arn,
            "--client-request-token",
            hashlib.sha256(arn.encode()).hexdigest(),
            "--secret-string",
            "file:///dev/stdin",
            data=value,
        )

    def configure(self, outputs):
        host = outputs["database"]["host"]
        arns = outputs["secret_arns"]
        for key, role in (("runtime", "skillshare_runtime"), ("migration", "skillshare_owner")):
            self.seed(
                arns[key], f"postgresql://{role}:{secrets.token_urlsafe(32)}@{host}:5432/skillshare"
            )
        self.seed(arns["gateway"], base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())

    def prepare_images(self):
        self.host = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        if not self.host.startswith("unix://") or os.environ.get("DOCKER_HOST", self.host) != self.host:
            raise RuntimeError("Use a local Docker socket")
        if not re.search(r"(?m)^Driver:\s+docker$", run("docker", "buildx", "inspect")):
            raise RuntimeError("Use the local Docker buildx driver")
        run("docker", "info", "--format", "{{.ServerVersion}}")
        if (ROOT / "portal/.npmrc").read_text().strip() != "registry=https://registry.npmjs.org/":
            raise RuntimeError("Use the repository npm configuration without local credentials")
        overlay = self.work / "overlay"
        overlay.mkdir()
        for name in ("Dockerfile", "start_api.py", "bootstrap.py", ".dockerignore"):
            shutil.copyfile(STACK / name, overlay / name)
        with urlopen(BUNDLE, timeout=30) as response:
            pem = response.read(2_000_000)
        if hashlib.sha256(pem).hexdigest() != BUNDLE_SHA:
            raise RuntimeError(
                "RDS CA bundle changed. Verify the updated AWS trust bundle before continuing."
            )
        ca = overlay / "rds.pem"
        ca.write_bytes(pem)
        ca.chmod(0o644)
        ssl.create_default_context(cafile=str(ca))
        # Copy only build inputs. The checkout can contain local state or credentials.
        for context, inputs in {
            "backend": ["Dockerfile", "requirements.lock", "*.py", "migrations/**/*.py"],
            "portal": [
                "Dockerfile",
                "*.conf",
                "*.inc",
                ".npmrc",
                "package*.json",
                "index.html",
                "vite.config.ts",
                "tsconfig.json",
                "public/**/*",
                "src/**/*",
            ],
        }.items():
            src = ROOT / context
            for pattern in inputs:
                for item in src.glob(pattern):
                    if item.is_symlink():
                        raise RuntimeError("Linked build input " + str(item))
                    if item.is_file():
                        dest = self.work / context / item.relative_to(src)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(item, dest)
                        dest.chmod(0o644)
        for name in ("start_api.py", "bootstrap.py"):
            (overlay / name).chmod(0o644)
        for path in self.work.rglob("*"):
            if path.is_dir() and path.relative_to(self.work).parts[0] in {"backend", "portal"}:
                path.chmod(0o755)

    def build(self, outputs):
        registry = f"{self.account}.dkr.ecr.{self.region}.amazonaws.com"
        tag = secrets.token_hex(12)
        repos = outputs["image_repositories"]
        expected = {k: f"{registry}/{self.cfg['name']}/{k}" for k in ("api", "web")}
        if repos != expected:
            raise RuntimeError("Unexpected ECR destinations")
        base = "skill-share-base:" + tag

        def build_image(folder, target, *extra):
            run(
                "docker",
                "build",
                "--platform",
                "linux/amd64",
                "--provenance=false",
                "-t",
                target,
                *extra,
                str(self.work / folder),
                timeout=1800,
                display=True,
            )

        build_image("backend", base)
        build_image("overlay", repos["api"] + ":" + tag, "--build-arg", "BACKEND_IMAGE=" + base)
        build_image("portal", repos["web"] + ":" + tag)
        result = {}
        with TemporaryDirectory(dir=self.work) as auth:
            token = run("aws", "ecr", "get-login-password", "--region", self.region, "--no-cli-pager")
            password = base64.b64encode(("AWS:" + token).encode()).decode()
            (Path(auth) / "config.json").write_text(
                json.dumps({"auths": {registry: {"auth": password}}})
            )
            for name, repo in repos.items():
                pushed = run(
                    "docker",
                    "--config",
                    auth,
                    "--host",
                    self.host,
                    "push",
                    repo + ":" + tag,
                    timeout=1200,
                )
                images = self.aws(
                    "ecr",
                    "describe-images",
                    "--repository-name",
                    repo.split("/", 1)[1],
                    "--image-ids",
                    "imageTag=" + tag,
                )["imageDetails"]
                digest = images[0]["imageDigest"]
                if not re.fullmatch("sha256:[0-9a-f]{64}", digest) or digest not in pushed:
                    raise RuntimeError("Unexpected ECR digest")
                result[name] = digest.split(":")[1]
        print("Verified image digests", json.dumps(result))
        return result

    def task(self, outputs, name):
        print("Running private ECS task", name)
        migration = outputs["migration"]
        cluster = migration["cluster"]
        spec = outputs["guided_state"]["tasks"][name]
        response = self.aws(
            "ecs",
            "run-task",
            "--cluster",
            cluster,
            "--launch-type",
            "FARGATE",
            "--task-definition",
            spec,
            "--network-configuration",
            json.dumps(migration["network_configuration"]),
        )
        if response.get("failures") or len(response.get("tasks", [])) != 1:
            raise RuntimeError("ECS could not launch " + name)
        arn = response["tasks"][0]["taskArn"]
        print("Waiting for", arn)
        self.aws_wait("tasks-stopped", cluster, "--tasks", arn)
        check_task(self.aws("ecs", "describe-tasks", "--cluster", cluster, "--tasks", arn))

    def aws_wait(self, waiter, cluster, *args):
        run(
            "aws",
            "ecs",
            "wait",
            waiter,
            "--region",
            self.region,
            "--cluster",
            cluster,
            *args,
            "--no-cli-pager",
            timeout=720,
        )

    def ready(self, outputs):
        cluster = outputs["migration"]["cluster"]
        state = outputs["guided_state"]
        args = ("--services", "api", "web", "scanner")
        self.aws_wait("services-stable", cluster, *args)
        status = self.aws("ecs", "describe-services", "--cluster", cluster, *args)
        services = status.get("services", [])
        if (
            status.get("failures")
            or len(services) != 3
            or any(
                s["runningCount"] != 1 or s["taskDefinition"] != state["tasks"][s["serviceName"]]
                for s in services
            )
        ):
            raise RuntimeError("Check ECS service deployments and rollback events")
        host = self.cfg["hostname"]
        if not self.cfg["zone_id"]:
            print(f"Point {host} to {outputs['alias']['dns_name']} in DNS.")
            input("Press Enter when the hostname resolves and HTTPS is accessible. ")
        with urlopen("https://" + host + "/health/ready", timeout=20) as response:
            if (
                response.status != 200
                or response.geturl() != "https://" + host + "/health/ready"
                or json.loads(response.read(2048)) != {"status": "ready"}
            ):
                raise RuntimeError("Unexpected readiness response")
        self.task(outputs, "setup")
        print(f"Open https://{host} and configure the LLM gateway after signing in.")
        print("For a new installation, retrieve the ten-minute administrator token in Secrets Manager:")
        print(state["setup_secret"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--example", action="store_true", help="print example configuration JSON")
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="offline walkthrough using example or supplied configuration",
    )
    mode.add_argument(
        "--setup-only",
        action="store_true",
        help="check running services and refresh initial administrator token",
    )
    parser.add_argument(
        "--config", type=Path, help="read non-secret JSON configuration in place of prompts"
    )
    args = parser.parse_args()
    if args.example:
        print(json.dumps(EXAMPLE, indent=2))
        return
    if args.config:
        cfg = json.loads(args.config.read_text())
    elif args.dry_run:
        cfg = EXAMPLE
    else:
        cfg = {k: input(prompt + ": ").strip() for k, prompt in FIELDS.items()}
        cfg["client_cidrs"] = [x.strip() for x in cfg["client_cidrs"].split(",")]
    account = validate(cfg)
    print(f"Target {cfg['name']} in account {account}, {cfg['region']} for {cfg['hostname']}")
    if args.dry_run:
        print("Offline preview. No AWS calls, infrastructure changes or image builds.")
        print("1. Verify account, ACM, Docker, CA bundle and protected state bucket.")
        print("2. Review infrastructure plan. Create networking, ECR, RDS, S3 and secrets.")
        print("3. Seed new secrets. Build, push and verify API and web images.")
        print("4. Review task plan. Bootstrap private roles and migrate the database.")
        print("5. Review activation plan. Remove DBA task and start services.")
        print("6. Check DNS and HTTPS. Issue a private first-login token.")
        return
    print("Billable resources include Multi-AZ RDS, two NAT gateways, endpoints, ALB and Fargate.")
    print("Stopping does not roll back earlier steps. Keep this config for recovery.")
    if input("Type CONTINUE to connect with your current AWS credentials: ") != "CONTINUE":
        raise RuntimeError("Cancelled")
    with TemporaryDirectory(prefix="skill-share-deploy-") as tmp:
        d = Deployer(cfg, Path(tmp))
        previous = d.preflight()
        if args.setup_only:
            if not previous.get("guided_state", {}).get("enabled"):
                raise RuntimeError("No enabled installation in this state")
            d.ready(previous)
        else:
            if not previous.get("guided_state", {}).get("digests"):
                d.prepare_images()
            launch(d, previous)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, subprocess.TimeoutExpired):
        sys.exit("Deployment interrupted. Check existing AWS resources and task status before resuming.")
    except (RuntimeError, ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        sys.exit("Deployment stopped. " + str(exc))
