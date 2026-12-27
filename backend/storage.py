"""The storage adapter receives a generated UUID and a bounded text package."""
import hashlib
import json
import os
import re
from contextlib import closing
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


class S3:
    # JSON escapes can expand one MiB of text sixfold, plus paths and framing.
    limit = 7 * 1024 * 1024

    def __init__(self, bucket, region):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region, config=Config(
            connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 2},
        ))

    def put(self, version_id, files):
        self.client.put_object(
            Bucket=self.bucket, Key=f"packages/{UUID(str(version_id))}",
            Body=json.dumps(files, ensure_ascii=False).encode(),
            IfNoneMatch="*", ContentType="application/json",
        )

    def get(self, version_id):
        response = self.client.get_object(Bucket=self.bucket, Key=f"packages/{UUID(str(version_id))}")
        with closing(response["Body"]) as stream:
            data = stream.read(self.limit + 1)
        if len(data) > self.limit:
            raise ValueError("Package too large")
        return json.loads(data.decode())


def configure():
    mode = os.getenv("PACKAGE_STORAGE", "local")
    bucket = os.getenv("S3_BUCKET", "")
    region = os.getenv("AWS_REGION", "")
    if mode == "local" and not bucket:
        return Local()
    if (mode != "s3" or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
            or not re.fullmatch(r"[a-z]{2}(-[a-z]+)+-[0-9]+", region)):
        raise ValueError("Use local storage without S3_BUCKET or set PACKAGE_STORAGE=s3, S3_BUCKET and AWS_REGION")
    return S3(bucket, region)


store = configure()


def manifest(files):
    return {name: hashlib.sha256(content.encode()).hexdigest() for name, content in files.items()}


def verified(version_id, expected):
    files = store.get(version_id)
    if not files or manifest(files) != expected:
        raise ValueError("Package integrity check failed")
    return files
