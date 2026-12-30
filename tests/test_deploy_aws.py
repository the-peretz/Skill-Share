"""Guided AWS deployment, without credentials or external services."""

import json
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import deploy_aws as deploy

# Every top-level argument of Terraform's S3 backend. `terraform init` rejects any other name.
# https://developer.hashicorp.com/terraform/language/backend/s3
S3_BACKEND_ARGUMENTS = set("""
    access_key acl allowed_account_ids assume_role assume_role_with_web_identity bucket
    custom_ca_bundle dynamodb_endpoint dynamodb_table ec2_metadata_service_endpoint
    ec2_metadata_service_endpoint_mode encrypt endpoint endpoints forbidden_account_ids
    force_path_style http_proxy https_proxy iam_endpoint insecure key kms_key_id max_retries
    no_proxy profile region retry_mode secret_key shared_config_files shared_credentials_file
    shared_credentials_files skip_credentials_validation skip_metadata_api_check
    skip_region_validation skip_requesting_account_id skip_s3_checksum sse_customer_key
    sts_endpoint sts_region token use_dualstack_endpoint use_fips_endpoint use_lockfile
    use_path_style workspace_key_prefix
""".split())


class Deployment(TestCase):
    def test_task_failure_blocks_services(self):
        calls = []

        class Fake:
            def apply(self, enabled, digests):
                calls.append(("apply", enabled))
                return {}

            def configure(self, outputs):
                calls.append("credentials")

            def build(self, outputs):
                return {"api": "a" * 64, "web": "b" * 64}

            def task(self, outputs, name):
                calls.append(name)
                if name == "migrate":
                    raise RuntimeError()

            def ready(self, outputs):
                calls.append("ready")

        with self.assertRaises(RuntimeError):
            deploy.launch(Fake(), {})
        self.assertEqual(
            calls, [("apply", False), "credentials", ("apply", False), "bootstrap", "migrate"]
        )

    def test_active_install_is_not_disabled(self):
        with self.assertRaises(RuntimeError):
            deploy.launch(None, {"guided_state": {"enabled": True}})

    def test_never_replace_infrastructure(self):
        for actions in [["delete"], ["delete", "create"], ["create", "delete"]]:
            with self.assertRaises(RuntimeError):
                deploy.check_plan(
                    {
                        "resource_changes": [
                            {"address": "aws_db_instance.db", "change": {"actions": actions}}
                        ]
                    }
                )

    def test_nonzero_container_exit(self):
        with self.assertRaises(RuntimeError):
            deploy.check_task({"tasks": [{"lastStatus": "STOPPED", "containers": [{"exitCode": 1}]}]})
        with self.assertRaises(RuntimeError):
            deploy.check_task({"tasks": []})
        deploy.check_task({"tasks": [{"lastStatus": "STOPPED", "containers": [{"exitCode": 0}]}]})

    def test_existing_credentials_unchanged(self):
        with patch.object(
            deploy.Deployer, "aws", return_value={"VersionIdsToStages": {"existing": ["AWSCURRENT"]}}
        ) as aws:
            deploy.Deployer.__new__(deploy.Deployer).seed("secret", "unused")
            self.assertEqual(aws.call_count, 1)

    def test_never_stop_running_service(self):
        with self.assertRaises(RuntimeError):
            deploy.check_plan(
                {
                    "resource_changes": [
                        {
                            "address": 'aws_ecs_service.service["api"]',
                            "change": {
                                "actions": ["update"],
                                "before": {"desired_count": 1},
                                "after": {"desired_count": 0},
                            },
                        }
                    ]
                }
            )

    def test_new_secret_idempotency(self):
        with patch.object(deploy.Deployer, "aws", return_value={}) as aws:
            d = deploy.Deployer.__new__(deploy.Deployer)
            d.seed("secret", "first")
            one = aws.call_args
            d.seed("secret", "second")
            self.assertEqual(one.args, aws.call_args.args)
            self.assertIn("--client-request-token", one.args)
            self.assertNotIn("first", one.args)

    def test_input_safety(self):
        self.assertEqual(deploy.validate(deploy.EXAMPLE), "123456789012")
        for fields in (
            {"client_cidrs": ["0.0.0.0/0"]},
            {"name": "../bad"},
            {"region": "eu-west-1"},
            {"state_bucket": deploy.EXAMPLE["bucket_name"]},
            {"password": "unexpected"},
        ):
            with self.assertRaises(ValueError):
                deploy.validate(dict(deploy.EXAMPLE, **fields))

    def test_guided_install_with_simulated_commands(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from unittest.mock import MagicMock

        config = dict(deploy.EXAMPLE, zone_id="Z123")
        account = "123456789012"
        events = []
        outputs = {}
        running = {}

        def aws(service, operation, *args, **options):
            if operation == "get-caller-identity":
                return {"Account": account, "Arn": "fixture"}
            if operation == "describe-certificate":
                return {
                    "Certificate": {"Status": "ISSUED", "SubjectAlternativeNames": [config["hostname"]]}
                }
            if operation == "get-bucket-location":
                return {"LocationConstraint": "us-east-1"}
            if operation == "get-bucket-versioning":
                return {"Status": "Enabled"}
            if operation == "get-public-access-block":
                return {"PublicAccessBlockConfiguration": dict.fromkeys("abcd", True)}
            if operation == "describe-secret":
                return {}
            if operation == "put-secret-value":
                self.assertNotIn(options["data"], args)
                events.append("seed")
                return {}
            if operation == "run-task":
                name = args[args.index("--task-definition") + 1]
                events.append(name)
                self.assertEqual(
                    json.loads(args[-1])["awsvpcConfiguration"]["assignPublicIp"], "DISABLED"
                )
                return {"tasks": [{"taskArn": "task"}]}
            if operation == "describe-tasks":
                return {"tasks": [{"lastStatus": "STOPPED", "containers": [{"exitCode": 0}]}]}
            if operation == "describe-services":
                return {
                    "services": [
                        {"serviceName": k, "taskDefinition": k, "runningCount": 1}
                        for k in ("api", "web", "scanner")
                    ]
                }
            raise AssertionError(operation)

        def tf(op, *args, **kwargs):
            if op == "init":
                self.assertIn("-backend-config=use_lockfile=true", args)
                backend = {a.split("=")[1] for a in args if a.startswith("-backend-config=")}
                self.assertLessEqual(backend, S3_BACKEND_ARGUMENTS)
            elif op == "output":
                return json.dumps({k: {"value": v} for k, v in outputs.items()})
            elif op == "plan":
                running.update(json.loads((d.stack / "guided.auto.tfvars.json").read_text()))
            elif op == "show":
                return '{"resource_changes":[]}'
            elif op == "apply":
                events.append("enable" if running["enabled"] else "provision")
                outputs.update(
                    guided_state=dict(
                        running,
                        setup_secret="private",
                        tasks={k: k for k in ("bootstrap", "setup", "migrate", "api", "scanner", "web")},
                    ),
                    migration={
                        "cluster": "test",
                        "network_configuration": {"awsvpcConfiguration": {"assignPublicIp": "DISABLED"}},
                    },
                    database={"host": "db.local"},
                    secret_arns={k: k for k in ("runtime", "migration", "gateway")},
                )
            else:
                raise AssertionError(op)

        response = BytesIO(b'{"status":"ready"}')
        response.status = 200
        response.geturl = lambda: "https://skills.example.org/health/ready"
        with (
            TemporaryDirectory() as folder,
            patch.dict(deploy.os.environ, {}, clear=True),
            patch.object(deploy.shutil, "which", return_value="fixture"),
            patch.object(deploy, "run", return_value='{"terraform_version":"1.12.0"}'),
            patch.object(deploy, "urlopen", return_value=response),
            patch("builtins.print"),
            patch("builtins.input", return_value=account),
        ):
            d = deploy.Deployer(config, Path(folder))
            d.aws = aws
            d.tf = tf
            d.build = MagicMock(return_value={"api": "a" * 64, "web": "b" * 64})
            deploy.launch(d, d.preflight())
        self.assertEqual(
            events,
            [
                "provision",
                "seed",
                "seed",
                "seed",
                "provision",
                "bootstrap",
                "migrate",
                "enable",
                "setup",
            ],
        )
