"""The disposable Compose projects must not inherit configured cloud services."""
import os
import unittest
from unittest.mock import patch

import runtime_smoke


class SmokeIsolation(unittest.TestCase):
    def test_providers_are_disabled_even_with_developer_settings(self):
        with patch.dict(os.environ, {"MODEL_NAME": "example", "SLACK_ENABLED": "true",
                                    "COMPOSE_PROFILES": "other"}), \
             patch.object(runtime_smoke.subprocess, "run") as run:
            runtime_smoke.compose("config")
        environment = run.call_args.kwargs["env"]
        for key in ("MODEL_NAME", "SLACK_ENABLED", "COMPOSE_PROFILES"):
            self.assertFalse(key in environment, key)
        self.assertIn("--env-file", run.call_args.args[0])
        self.assertIn(os.devnull, run.call_args.args[0])
        self.assertEqual(environment["WEB_PORT"], "0")
