"""Claim a transfer job, call the adapter outside PostgreSQL and save the result."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from backend.adapters.onec import OneC
from backend.jobs.onec import DeliveryResult, reconcile, send_once
from backend.storage.models import DeliveryAttempt, TransferJob
from backend.storage.snapshots import restore_submission
from backend.transfers import Submission

LEASE = timedelta(minutes=1)
RETRY_DELAY = timedelta(seconds=30)
Status = TransferJob.Status


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    token: UUID
    submission: Submission
    recovery: bool


@transaction.atomic(durable=True)
def _claim_next() -> Claim | None:
    now = timezone.now()
    ready = Q(status__in=(Status.QUEUED, Status.UNKNOWN), next_attempt_at__lte=now)
    expired = Q(status=Status.SENDING, lease_until__lte=now)
    job = (
        TransferJob.objects.filter(ready | expired)
        .select_for_update(skip_locked=True)
        .order_by("next_attempt_at", "pk")
        .first()
    )
    if job is None:
        return None

    token = uuid4()
    recovery = job.status != Status.QUEUED
    if job.status == Status.SENDING:
        DeliveryAttempt.objects.filter(pk=job.attempt_token).update(
            status=Status.UNKNOWN, error_code="lease_expired", finished_at=now
        )
    DeliveryAttempt.objects.create(id=token, job=job, recovery=recovery, started_at=now)
    job.status = Status.SENDING
    job.attempt_token = token
    job.lease_until = now + LEASE
    job.save(update_fields=["status", "attempt_token", "lease_until"])
    return Claim(job.pk, token, restore_submission(job.payload), recovery)


@transaction.atomic
def _finish(claim: Claim, result: DeliveryResult) -> None:
    now = timezone.now()
    updated = TransferJob.objects.filter(
        pk=claim.job_id, status=Status.SENDING, attempt_token=claim.token
    ).update(
        status=result.status,
        document_ref=result.document_ref,
        document_number=result.document_number,
        error_code=result.error_code,
        attempt_token=None,
        lease_until=None,
        next_attempt_at=now + RETRY_DELAY,
    )
    if updated:
        DeliveryAttempt.objects.filter(pk=claim.token).update(
            status=result.status, error_code=result.error_code, finished_at=now
        )


def process_next(adapter: OneC, *, resend_if_missing: bool = False) -> bool:
    """Process one due job. Only enable resends for an idempotent external store."""
    claim = _claim_next()
    if claim is None:
        return False

    if claim.recovery:
        result = reconcile(
            claim.submission, adapter, resend_if_missing=resend_if_missing
        )
    else:
        result = send_once(claim.submission, adapter)
    _finish(claim, result)
    return True
