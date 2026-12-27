"""Build and verify a local release from the current Git commit on macOS or Linux."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

VERSION = "0.3.1"
ROOT = Path(__file__).resolve().parents[1]
PREFIX = f"Skill-Share-{VERSION}/"
OUTPUT = ROOT / "releases" / VERSION
EXCLUDED = {".migration", ".superpowers", "docs/superpowers"}


def run(*args, cwd=ROOT):
    return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, timeout=120).stdout


def source_archive(commit, output, staging):
    run("git", "archive", "--format=zip", f"--prefix={PREFIX}", f"--output={output}",
        commit, "--", ".", *(f":(exclude){path}" for path in sorted(EXCLUDED)))
    entries = run("git", "ls-tree", "-rz", commit).decode().split("\0")
    expected = set()
    for entry in filter(None, entries):
        meta, path = entry.split("\t", 1)
        if any(path == x or path.startswith(x + "/") for x in EXCLUDED):
            continue
        if meta.split()[0] not in {"100644", "100755"}:
            raise ValueError(f"Unsupported Git entry {path}")
        expected.add(PREFIX + path)
    with ZipFile(output) as archive:
        files = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        if (set(files) != expected or len(files) != len(expected)
                or archive.comment != commit.encode() or archive.testzip()):
            raise ValueError("Source archive failed manifest, commit or CRC verification")
        for name in ("deploy-aws.sh", "scripts/deploy_aws.py", "deployment/terraform/stack/guided.md",
                     "deployment/terraform/stack/bootstrap.py", "deployment/terraform/stack/.terraform.lock.hcl"):
            if not archive.read(PREFIX + name):
                raise ValueError(f"Missing deployment input {name}")
        if not (archive.getinfo(PREFIX + "deploy-aws.sh").external_attr >> 16) & 0o111:
            raise ValueError("AWS installer must be executable")
        for name in ("cli/CLI.md", "cli/pyproject.toml", "cli/skill_share.py", "LICENSE", "NOTICE"):
            (staging / Path(name).name).write_bytes(archive.read(PREFIX + name))


def build_wheel(work, staging):
    constraints = work / "constraints.txt"
    constraints.write_text("setuptools==80.9.0\nwheel==0.45.1\n")
    run("uv", "build", "--no-build-logs", "--no-config", "--wheel", "--python", sys.executable,
        "--no-create-gitignore", "--build-constraints", constraints, "--out-dir", work,
        staging, cwd=work)
    wheel = work / f"skill_share_client-{VERSION}-py3-none-any.whl"
    with ZipFile(wheel) as archive:
        for name in ("LICENSE", "NOTICE"):
            if archive.read(f"skill_share_client-{VERSION}.dist-info/licenses/{name}") != (staging / name).read_bytes():
                raise ValueError(f"Incorrect wheel {name}")
        if archive.read("skill_share.py") != (staging / "skill_share.py").read_bytes() or archive.testzip():
            raise ValueError("Incorrect wheel contents")
    env = work / "venv"
    run("uv", "venv", "--no-config", "--python", sys.executable, env, cwd=work)
    run("uv", "pip", "install", "--no-config", "--python", env / "bin/python",
        "--no-index", "--no-deps", wheel, cwd=work)
    version = run(env / "bin/skill-share", "--version", cwd=work).decode().strip()
    if version != f"skill-share {VERSION}":
        raise ValueError(f"Unexpected installed version {version}")
    print(version)
    return wheel


def main():
    os.environ.pop("PYTHONPATH", None)
    os.environ.update(TZ="UTC", PYTHONHASHSEED="0")
    commit = run("git", "rev-parse", "HEAD").decode().strip()
    os.environ["SOURCE_DATE_EPOCH"] = run("git", "show", "-s", "--format=%ct", commit).decode().strip()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        staging = work / "cli"
        staging.mkdir()
        source = work / f"Skill-Share-{VERSION}-source.zip"
        source_archive(commit, source, staging)
        wheel = build_wheel(work, staging)
        assets = [source, wheel]
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        with ZipFile(source) as archive:
            for template in ("install.sh", "skill-share.rb.in"):
                data = archive.read(PREFIX + "scripts/" + template).decode()
                asset = work / template.removesuffix(".in")
                asset.write_text(data.replace("@VERSION@", VERSION).replace("@SHA256@", digest))
                assets.append(asset)
        os.environ["PYTHON"] = sys.executable
        run("sh", work / "install.sh", work / "isolated", wheel, cwd=work)
        sums = work / "SHA256SUMS"
        sums.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                for p in assets))
        OUTPUT.mkdir(parents=True, exist_ok=True)
        for asset in [*assets, sums]:
            shutil.copyfile(asset, OUTPUT / asset.name)
        run("shasum", "-a", "256", "-c", sums.name, cwd=OUTPUT)
        print(f"Verified {commit} in {OUTPUT}")


if __name__ == "__main__":
    main()
