"""Run offline with python3 -B test_stack.py before validating the provider schema."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent


class Stack(unittest.TestCase):
    def setUp(self):
        self.tf = "\n".join(path.read_text() for path in ROOT.glob("*.tf"))

    def test_boundary(self):
        for kind in ("vpc", "subnet", "lb_listener", "ecr_repository", "ecs_task_definition",
                     "ecs_service", "db_instance", "cloudwatch_log_group", "cloudwatch_metric_alarm",
                     "secretsmanager_secret", "service_discovery_service"):
            self.assertIn(f'resource "aws_{kind}"', self.tf)
        self.assertNotIn("aws_secretsmanager_secret_version", self.tf)
        self.assertNotRegex(self.tf, r'(?m)^\s*(?:password|secret_string)\s*=')
        for field, expected in dict(publicly_accessible="false", storage_encrypted="true",
                                    manage_master_user_password="true", assign_public_ip="false",
                                    deletion_protection="true").items():
            self.assertRegex(self.tf, rf'\b{field}\s*=\s*{expected}\b')
        self.assertRegex(self.tf, r'backup_retention_period\s*=\s*(?:[789]|[123]\d)')
        self.assertIn('module "storage"', self.tf)
        self.assertIn('protocol', self.tf)
        self.assertIn('"HTTPS"', self.tf)

    def test_contract(self):
        for token in ('"scanner"', '"web"', '"api"', '"migrate"', '"schema"', 'DATABASE_CA_FILE',
                      'DATABASE_URL', '/health/ready', '@sha256:'):
            self.assertIn(token, self.tf)
        self.assertRegex(self.tf, r'task_role_arn\s*=\s*each.key == "setup" \? aws_iam_role.setup\[0\].arn : each.key == "api" \? aws_iam_role.api.arn : null')
        self.assertRegex(self.tf, r'var.enabled \? 1 : 0')
        self.assertIn("http://scanner:8000/scan", (ROOT.parents[2]/"backend/checks.py").read_text())
        self.assertIn("scanner.skillshare.internal", (ROOT/"Dockerfile").read_text())
        self.assertIn("MODEL_ENCRYPTION_KEY_FILE", (ROOT/"start_api.py").read_text())


if __name__ == "__main__":
    unittest.main()
