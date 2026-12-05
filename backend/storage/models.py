from django.conf import settings
from django.db import models
from django.utils import timezone


class BranchManager(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    branch_id = models.CharField(max_length=128)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("user", "branch_id"), name="unique_branch_manager"
            ),
        )


class DeliveryRouting(models.Model):
    """Server-owned active routes and per-workshop cutoffs for one delivery date."""

    branch_id = models.CharField(max_length=128)
    delivery_date = models.DateField()
    routes = models.JSONField()
    workshop_headers = models.JSONField(default=dict, blank=True)
    submission_windows = models.JSONField()

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("branch_id", "delivery_date"), name="unique_delivery_routing"
            ),
        )


class Order(models.Model):
    id = models.CharField(max_length=128, primary_key=True)
    daily_plan = models.OneToOneField(
        "planning.DailyPlan", on_delete=models.PROTECT, related_name="order", null=True
    )
    branch_id = models.CharField(max_length=128)
    order_date = models.DateField()
    delivery_date = models.DateField()
    timezone = models.CharField(max_length=64)
    version = models.PositiveIntegerField()
    calculation_id = models.CharField(max_length=128)
    assessment_version = models.PositiveIntegerField()
    quantities = models.JSONField()
    reviewed_routes = models.JSONField()
    popular_risk_cases = models.JSONField()
    confirmed_at = models.DateTimeField(null=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True
    )
    reason = models.TextField(blank=True, default="")
    unknown_risk_reason = models.TextField(blank=True, default="")

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("branch_id", "delivery_date"), name="unique_branch_order"
            ),
        )


class TransferJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued"
        SENDING = "sending"
        UNKNOWN = "unknown"
        REGISTERED = "registered"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, editable=False)
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="submissions"
    )
    version = models.PositiveIntegerField()
    workshop_id = models.CharField(max_length=128)
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=Status, default=Status.QUEUED)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True)
    attempt_token = models.UUIDField(null=True, editable=False)
    document_ref = models.CharField(max_length=256, null=True)
    document_number = models.CharField(max_length=256, null=True)
    error_code = models.CharField(max_length=64, null=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("order", "version", "workshop_id"),
                name="unique_workshop_submission",
            ),
        )
        indexes = (
            models.Index(
                fields=("status", "next_attempt_at"), name="transfer_jobs_ready"
            ),
            models.Index(
                fields=("status", "lease_until"), name="transfer_jobs_expired"
            ),
        )


class DeliveryAttempt(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    job = models.ForeignKey(
        TransferJob, on_delete=models.PROTECT, related_name="attempts"
    )
    recovery = models.BooleanField()
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True)
    status = models.CharField(
        max_length=10, choices=TransferJob.Status, default=TransferJob.Status.SENDING
    )
    error_code = models.CharField(max_length=64, null=True)


class DraftCalculation(models.Model):
    """Original calculator input and variants plus the last saved revision."""

    id = models.CharField(max_length=128, primary_key=True)
    order = models.OneToOneField(
        Order, on_delete=models.CASCADE, related_name="calculation"
    )
    version = models.PositiveIntegerField()
    option_id = models.CharField(max_length=16)
    inputs = models.JSONField()
    catalog = models.JSONField()
    original = models.JSONField()
    current = models.JSONField()
    screen_context = models.JSONField(default=dict)
    last_edit = models.JSONField(null=True)
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True
    )
