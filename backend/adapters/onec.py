"""Local 1C simulator. The SQLite file represents the external document store."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from backend.transfers import Submission


@dataclass(frozen=True)
class Document:
    document_ref: str
    document_number: str
    payload: dict[str, object]


class KeyConflict(ValueError):
    """An external key already identifies a different document."""


class OneC(Protocol):
    def create(self, submission: Submission) -> Document: ...

    def find(self, external_key: str) -> Document | None: ...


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
        with closing(sqlite3.connect(self.path)) as db:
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
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                """INSERT INTO demo_transfers (external_key, payload) VALUES (?, ?)
                   ON CONFLICT (external_key) DO NOTHING""",
                (key, json.dumps(payload, ensure_ascii=False)),
            )
            document = _read(db, key)
            if document is None or document.payload != payload:
                raise KeyConflict(key)
        return document

    def find(self, external_key: str) -> Document | None:
        with closing(sqlite3.connect(self.path)) as db:
            return _read(db, external_key)
