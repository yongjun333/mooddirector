"""Photo storage. Local folder for the prototype; swap for S3/GCS (presigned URLs) in production."""
from __future__ import annotations

import os


class LocalStorage:
    def __init__(self, root: str | None = None):
        self.root = root or os.environ.get("PHOTO_DIR", "photos")

    def put(self, key: str, data: bytes) -> None:
        path = os.path.join(self.root, key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def get(self, key: str) -> bytes:
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def delete(self, key: str) -> None:
        try:
            os.remove(os.path.join(self.root, key))
        except FileNotFoundError:
            pass


class DbStorage:
    """Photos as rows in the database (Blob). Used when a hosted DATABASE_URL is set, because the disk is wiped on redeploy."""
    def __init__(self, session_factory):
        self.sf = session_factory

    def put(self, key: str, data: bytes) -> None:
        from .db import Blob
        with self.sf() as s:
            row = s.get(Blob, key)
            if row is None:
                s.add(Blob(key=key, data=data))
            else:
                row.data = data
            s.commit()

    def get(self, key: str) -> bytes:
        from .db import Blob
        with self.sf() as s:
            row = s.get(Blob, key)
            if row is None:
                raise FileNotFoundError(key)
            return bytes(row.data)

    def delete(self, key: str) -> None:
        from .db import Blob
        with self.sf() as s:
            row = s.get(Blob, key)
            if row is not None:
                s.delete(row)
                s.commit()


class R2Storage:
    """Cloudflare R2 through its S3-compatible API. Cheap object storage that survives redeploys."""
    def __init__(self, client=None, bucket: str | None = None):
        self.bucket = bucket or os.environ["R2_BUCKET"].strip()
        if client is None:
            import boto3
            from botocore.config import Config
            client = boto3.client(
                "s3", region_name="auto",
                endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID'].strip()}.r2.cloudflarestorage.com",
                aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"].strip(),
                aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"].strip(),
                config=Config(retries={"max_attempts": 3}, connect_timeout=5, read_timeout=20),
            )
        self.c = client

    def put(self, key: str, data: bytes) -> None:
        self.c.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="image/jpeg")

    def get(self, key: str) -> bytes:
        try:
            return self.c.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as exc:                      # a missing key must look like a missing file to callers
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise

    def delete(self, key: str) -> None:
        self.c.delete_object(Bucket=self.bucket, Key=key)


R2_VARS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


def make_storage(session_factory):
    """PHOTO_STORE=r2|db|local; default is r2 when the four R2_* variables are set, else db when DATABASE_URL points at a hosted database, else the local folder."""
    mode = os.environ.get("PHOTO_STORE", "").strip().lower()
    if mode == "r2" or (not mode and all(os.environ.get(v, "").strip() for v in R2_VARS)):
        return R2Storage()
    if not mode:
        mode = "db" if os.environ.get("DATABASE_URL", "").strip() else "local"
    return DbStorage(session_factory) if mode == "db" else LocalStorage()
