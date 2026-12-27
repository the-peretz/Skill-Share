import json
import subprocess
import sys
from collections import Counter
from pathlib import Path


def classify(mode, path):
    if mode not in ("100644", "100755"):
        return "exclude"
    if path.startswith("cli/") and not path.startswith("cli/dist/") and path.endswith(".py"):
        return "review"
    if path.startswith(("backend/app/", "backend/tests/", "portal/src/",
                        "portal/tests/")) and path.endswith(
                            (".py", ".ts", ".tsx", ".css")):
        return "review"
    if path.startswith(("backend/", "portal/", "cli/", "scripts/", "terraform/", ".github/")):
        if not path.startswith(("cli/dist/", "portal/public/", "portal/src/assets/")):
            return "replace"
    return "exclude"


def inventory(source, revision):
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", source, *args], timeout=30)

    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    files = []
    for row in git("ls-tree", "-rz", commit).split(b"\0"):
        if row:
            fields, name = row.split(b"\t", 1)
            mode, _, oid = fields.decode().split()
            path = name.decode("utf-8", "surrogateescape")
            files.append(dict(path=path, blob=oid, decision=classify(mode, path)))
    return dict(revision=commit, files=files)


if __name__ == "__main__":
    result = inventory(*sys.argv[1:])
    output = Path(__file__).resolve().parents[1] / ".migration"
    if output.is_symlink():
        raise SystemExit("Refusing linked output directory")
    output.mkdir(mode=0o700, exist_ok=True)
    with (output / (result["revision"] + ".json")).open("x") as stream:
        json.dump(result, stream, indent=2)
    print(dict(Counter(item["decision"] for item in result["files"])))
