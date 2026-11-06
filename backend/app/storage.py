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


def make_storage(session_factory):
    """PHOTO_STORE=db|local; default is db when DATABASE_URL points at a hosted database, else the local folder."""
    mode = os.environ.get("PHOTO_STORE", "").strip().lower()
    if not mode:
        mode = "db" if os.environ.get("DATABASE_URL", "").strip() else "local"
    return DbStorage(session_factory) if mode == "db" else LocalStorage()
