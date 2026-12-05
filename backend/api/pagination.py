"""Signed continuation bound to a single result and query."""

import hashlib
import json

from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder

from backend.service.confirmation import OrderRejection

PAGE_SIZE = 100
_CURSOR_SALT = "manager-pagination-v1"


def page(rows: list, cursor: str | None, *, query: tuple, totals: dict | None = None):
    payload = json.dumps(
        [query, totals, rows], cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True
    )
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    offset = 0
    if cursor is not None:
        try:
            previous, offset = signing.loads(cursor, salt=_CURSOR_SALT, max_age=3600)
            if (
                previous != fingerprint
                or type(offset) is not int
                or not 0 < offset < len(rows)
                or offset % PAGE_SIZE
            ):
                raise ValueError
        except (signing.BadSignature, ValueError, TypeError) as exc:
            raise OrderRejection("conflict", "cursor_expired") from exc
    end = offset + PAGE_SIZE
    next_cursor = (
        signing.dumps([fingerprint, end], salt=_CURSOR_SALT)
        if end < len(rows)
        else None
    )
    return {"items": rows[offset:end], "next_cursor": next_cursor}
