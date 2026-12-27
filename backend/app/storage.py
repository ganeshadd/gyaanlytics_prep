import os
from pathlib import Path

from .config import get_settings

s = get_settings()


class LocalStorage:
    """A private directory, never served by the web server."""

    def __init__(self):
        self.root = Path(s.storage_path).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("bad storage key")
        return path

    def put(self, key: str, data: bytes):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str):
        self._path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self):
        import boto3
        self.client = boto3.client("s3", endpoint_url=s.s3_endpoint or None, region_name=s.s3_region,
                                   aws_access_key_id=s.s3_access_key or None, aws_secret_access_key=s.s3_secret_key or None)

    def put(self, key, data):
        self.client.put_object(Bucket=s.s3_bucket, Key=key, Body=data)

    def get(self, key):
        return self.client.get_object(Bucket=s.s3_bucket, Key=key)["Body"].read()

    def delete(self, key):
        self.client.delete_object(Bucket=s.s3_bucket, Key=key)


storage = S3Storage() if s.storage_backend == "s3" else LocalStorage()
