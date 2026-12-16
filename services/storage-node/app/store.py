import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from threading import RLock

from app.common import ApiError

# One process per volume. Keep file operations and their rows together.
lock = RLock()


def root():
    return Path(os.getenv("DATA_DIR", "/data"))


@contextmanager
def connection():
    with lock, closing(sqlite3.connect(root() / "storage.db")) as db, db:
        yield db


def initialize():
    root().mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript(Path(__file__).with_name("schema.sql").read_text())


def usage():
    with connection() as db:
        return db.execute(
            "SELECT count(*), coalesce(sum(size),0) FROM objects"
        ).fetchone()


def save(chunk_id, body, digest):
    if sha256(body).hexdigest() != digest:
        raise ApiError(400, "HASH_MISMATCH", "Chunk hash does not match")
    path = root() / str(chunk_id)
    with connection() as db:
        tmp = tempfile.NamedTemporaryFile(dir=root(), delete=False)  # noqa: SIM115 - cleanup also covers failed writes
        try:
            with tmp:
                tmp.write(body)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        db.execute(
            """INSERT INTO objects(chunk_id,path,size,hash) VALUES(?,?,?,?)
            ON CONFLICT(chunk_id) DO UPDATE SET path=excluded.path,
            size=excluded.size,hash=excluded.hash""",
            (chunk_id, str(path), len(body), digest),
        )


def read(chunk_id):
    with connection() as db:
        row = db.execute(
            "SELECT path,hash FROM objects WHERE chunk_id=?", (chunk_id,)
        ).fetchone()
        if not row or not Path(row[0]).is_file():
            raise ApiError(404, "OBJECT_NOT_FOUND", "Chunk missing")
        body = Path(row[0]).read_bytes()
        if sha256(body).hexdigest() != row[1]:
            raise ApiError(500, "CHUNK_CORRUPTED", "Stored chunk hash changed")
        return body, row[1]


def delete(chunk_id):
    with connection() as db:
        (root() / str(chunk_id)).unlink(missing_ok=True)
        return (
            db.execute("DELETE FROM objects WHERE chunk_id=?", (chunk_id,)).rowcount
            == 1
        )
