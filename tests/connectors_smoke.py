"""Use a disposable database and intercept all connector traffic inside the API image."""
import signal
from runtime_smoke import ROOT, PROJECT, compose, shutdown


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    print("Testing", PROJECT, flush=True)
    try:
        compose("build", "api", timeout=180)
        compose("up", "--wait", "--wait-timeout", "40", "db", timeout=60)
        print(compose("run", "--rm", "--no-deps", "-T", "api", "python", "-c",
                      (ROOT / "tests/connectors_contract.py").read_text(), timeout=60))
    finally:
        compose("down", "--volumes", "--rmi", "local", timeout=60)
