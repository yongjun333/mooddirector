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
