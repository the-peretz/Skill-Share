"""Exercise the deployment example against a disposable PostgreSQL TLS endpoint."""
import json
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import runtime_smoke as runtime


def main():
    signal.signal(signal.SIGTERM, runtime.shutdown)
    print(f"Testing {runtime.PROJECT}", flush=True)
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        cert, key = directory / "server.crt", directory / "server.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=db", "-addext", "subjectAltName=DNS:db",
                        "-keyout", key, "-out", cert], check=True, timeout=15,
                       stderr=subprocess.PIPE)
        stack = runtime.ROOT / "deployment/compose.yaml"
        variables = {"DATABASE_URL": "postgresql://postgres:fixture@db/skillshare",
                     "PUBLIC_ORIGIN": "https://example.invalid"}
        # Never interpolate operator integration settings into the fixture.
        environment = {k: v for k, v in os.environ.items()
                       if k in ("HOME", "PATH", "TMPDIR", "XDG_RUNTIME_DIR") or k.startswith("DOCKER_")}
        with patch.dict(os.environ, {**environment, **variables}, clear=True), patch.object(runtime, "STACK", stack):
            config = json.loads(runtime.compose("--env-file", "/dev/null",
                                                "config", "--format", "json"))
        assert set(config["services"]) == {"api", "web", "scanner"}
        api = config["services"]["api"]
        assert all(v["target"] != "/var/run/postgresql" for v in api["volumes"])
        assert not config["services"]["scanner"].get("environment")
        api["environment"] = {**variables, "DATABASE_CA_FILE": "/ca.crt"}
        api["volumes"].append(f"{cert}:/ca.crt:ro")
        api["depends_on"]["db"] = {"condition": "service_healthy"}
        api["ports"] = ["127.0.0.1:0:8000"]
        config["services"]["db"] = {
            "image": "postgres:16",
            "entrypoint": ["sh", "-ec", """
                install -m 600 -o postgres /key /tmp/key
                exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/cert -c ssl_key_file=/tmp/key
            """],
            "environment": {"POSTGRES_DB": "skillshare", "POSTGRES_PASSWORD": "fixture"},
            "volumes": [f"{cert}:/cert:ro", f"{key}:/key:ro"],
            "healthcheck": {"test": ["CMD", "pg_isready", "-h", "localhost", "-U", "postgres"],
                            "interval": "2s", "retries": 20},
        }
        with patch.object(runtime, "STACK", directory / "compose.json"):
            runtime.STACK.write_text(json.dumps(config))
            try:
                runtime.compose("up", "--build", "--wait", "--wait-timeout", "60", "api", timeout=300)
                runtime.check_ready()
                print(runtime.compose("exec", "-T", "api", "python", "-c",
                                      (runtime.ROOT / "tests/storage_contract.py").read_text()))
                installation = runtime.sql("SELECT id FROM installation")
                runtime.compose("restart", "api")
                runtime.compose("up", "--wait", "--wait-timeout", "45", "api", timeout=60)
                runtime.check_ready()
                assert installation and installation == runtime.sql("SELECT id FROM installation")
            finally:
                runtime.compose("down", "--volumes", "--rmi", "local", timeout=60)
    print("Deployment checks passed")


if __name__ == "__main__":
    main()
