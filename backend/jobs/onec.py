"""Run a single delivery attempt or a read-only reconciliation per workshop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backend.adapters.onec import Document, KeyConflict, OneC
from backend.transfers import Submission


@dataclass(frozen=True)
class DeliveryResult:
    submission_id: str
    workshop_id: str
    status: Literal["registered", "unknown", "failed"]
    document_ref: str | None = None
    document_number: str | None = None
    error_code: str | None = None


def _result(submission: Submission, doc: Document | None) -> DeliveryResult:
    key = submission.submission_id
    workshop = submission.workshop_id
    if doc is None:
        return DeliveryResult(key, workshop, "unknown", error_code="unconfirmed")
    if not doc.matches(submission.payload()):
        return DeliveryResult(key, workshop, "failed", error_code="key_conflict")
    if not all(
        isinstance(ref, str) and ref.strip()
        for ref in (doc.document_ref, doc.document_number)
    ):
        return DeliveryResult(key, workshop, "unknown", error_code="incomplete_reply")
    return DeliveryResult(
        key, workshop, "registered", doc.document_ref, doc.document_number
    )


def reconcile(
    submission: Submission, adapter: OneC, *, resend_if_missing: bool = False
) -> DeliveryResult:
    """Find an uncertain document. Resending requires an idempotent adapter."""
    try:
        document = adapter.find(submission.external_key)
    except (ConnectionError, TimeoutError):
        return DeliveryResult(
            submission.submission_id,
            submission.workshop_id,
            "unknown",
            error_code="lookup_unavailable",
        )
    if document is None and resend_if_missing:
        return send_once(submission, adapter)
    return _result(submission, document)


def send_once(submission: Submission, adapter: OneC) -> DeliveryResult:
    """Use only for a new attempt. For an unknown result call reconcile instead."""
    try:
        document = adapter.create(submission)
    except (ConnectionError, TimeoutError):
        # A missing response does not establish that creation failed.
        return reconcile(submission, adapter)
    except KeyConflict:
        return DeliveryResult(
            submission.submission_id,
            submission.workshop_id,
            "failed",
            error_code="key_conflict",
        )
    return _result(submission, document)
