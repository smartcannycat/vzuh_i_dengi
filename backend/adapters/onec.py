"""Local 1C simulator. The SQLite file represents the external document store."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from backend.transfers import Submission


@dataclass(frozen=True)
class Document:
    document_ref: str
    document_number: str
    payload: dict[str, object]

    def matches(self, expected: dict[str, object]) -> bool:
        # Dict equality alone treats True and 1.0 as the integer 1.
        if not isinstance(self.payload, dict):
            return False
        lines = self.payload.get("lines")
        return (
            type(self.payload.get("version")) is int
            and isinstance(lines, list)
            and all(
                isinstance(line, dict) and type(line.get("quantity")) is int
                for line in lines
            )
            and self.payload == expected
        )


class KeyConflict(ValueError):
    """An external key already identifies a different document."""


class OneC(Protocol):
    def create(self, submission: Submission) -> Document: ...

    def find(self, external_key: str) -> Document | None: ...


@contextmanager
def _connection(path: Path) -> Iterator[sqlite3.Connection]:
    try:
        with closing(sqlite3.connect(path)) as db:
            yield db
    except sqlite3.OperationalError as exc:
        # Extended SQLite result codes keep the primary code in the low byte.
        if exc.sqlite_errorcode & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ConnectionError("1C simulator database is busy") from exc
        raise


def _read(db: sqlite3.Connection, external_key: str) -> Document | None:
    row = db.execute(
        "SELECT number, payload FROM demo_transfers WHERE external_key = ?",
        (external_key,),
    ).fetchone()
    if row is None:
        return None
    number, payload = row
    return Document(f"DEMO-DOC-{number:06}", f"DEMO-{number:06}", json.loads(payload))


class OneCSimulator:
    """Use a dedicated test file to preserve documents across worker restarts."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        with _connection(self.path) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS demo_transfers (
                    number INTEGER PRIMARY KEY,
                    external_key TEXT NOT NULL UNIQUE,
                    payload TEXT NOT NULL
                )"""
            )

    def create(self, submission: Submission) -> Document:
        key = submission.external_key
        payload = submission.payload()
        with _connection(self.path) as db, db:
            db.execute(
                """INSERT INTO demo_transfers (external_key, payload) VALUES (?, ?)
                   ON CONFLICT (external_key) DO NOTHING""",
                (key, json.dumps(payload, ensure_ascii=False)),
            )
            document = _read(db, key)
            if document is None or not document.matches(payload):
                raise KeyConflict(key)
        return document

    def find(self, external_key: str) -> Document | None:
        with _connection(self.path) as db:
            return _read(db, external_key)
