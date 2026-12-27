"""The storage adapter receives a generated UUID and a bounded text package."""
import hashlib
import json
import os
from pathlib import Path
from uuid import UUID


class Local:
    def put(self, version_id, files):
        path = Path("/packages", str(UUID(str(version_id))))
        with path.open("x", encoding="utf8") as package:
            json.dump(files, package, ensure_ascii=False)
            package.flush()
            os.fsync(package.fileno())
            os.fchmod(package.fileno(), 0o400)

    def get(self, version_id):
        path = Path("/packages", str(UUID(str(version_id))))
        with path.open(encoding="utf8") as package:
            return json.load(package)


store = Local()


def manifest(files):
    return {name: hashlib.sha256(content.encode()).hexdigest() for name, content in files.items()}


def verified(version_id, expected):
    files = store.get(version_id)
    if not files or manifest(files) != expected:
        raise ValueError("Package integrity check failed")
    return files
