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
    stock_overrides = models.JSONField(default=dict)
    last_edit = models.JSONField(null=True)
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True
    )


class ManagerDemandFactor(models.Model):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="manager_factors"
    )
    request_id = models.UUIDField()
    request_version = models.PositiveIntegerField()
    payload = models.JSONField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("pk",)
        constraints = (
            models.UniqueConstraint(
                fields=("order", "request_id"), name="unique_manager_factor_request"
            ),
        )


class ForecastPublication(models.Model):
    """First published recommendation retained independently of the order revision."""

    order = models.OneToOneField(
        Order, on_delete=models.PROTECT, related_name="forecast_publication"
    )
    calculation_id = models.CharField(max_length=128)
    issued_at = models.DateTimeField()
    as_of = models.DateTimeField()
    sold_units = models.DecimalField(max_digits=24, decimal_places=4, null=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(as_of__lte=models.F("issued_at")),
                name="published_forecast_as_of_not_after_issuance",
            ),
        )


class ReconciliationDay(models.Model):
    """Local trading day and the authoritative feed for each kind of fact."""

    branch = models.ForeignKey("catalog.Branch", on_delete=models.PROTECT)
    date = models.DateField()
    revision = models.PositiveIntegerField()
    recorded_at = models.DateTimeField()
    is_open = models.BooleanField()
    is_final = models.BooleanField()
    feeds = models.JSONField()

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("branch", "date"), name="unique_reconciliation_trading_day"
            ),
        )


class TradingFact(models.Model):
    """One normalized sale, write-off or unavailable interval."""

    day = models.ForeignKey(
        ReconciliationDay, on_delete=models.PROTECT, related_name="facts"
    )
    dish = models.ForeignKey("catalog.Dish", on_delete=models.PROTECT)
    source = models.CharField(max_length=64)
    external_id = models.CharField(max_length=128)
    revision = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    stream = models.CharField(max_length=16)
    basis = models.CharField(max_length=8)
    category = models.CharField(max_length=32)
    quantity = models.IntegerField(null=True)
    amount_kopecks = models.BigIntegerField(null=True)
    ended_at = models.DateTimeField(null=True)
    voided = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("source", "external_id"),
                name="unique_reconciliation_trading_fact",
            ),
        )


class MovementFact(models.Model):
    """A shipment or acceptance line matched to a frozen submission."""

    submission = models.ForeignKey(
        TransferJob, on_delete=models.PROTECT, related_name="movement_facts"
    )
    sku = models.CharField(max_length=128)
    source = models.CharField(max_length=64)
    external_id = models.CharField(max_length=128)
    revision = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    kind = models.CharField(max_length=8)
    quantity = models.PositiveIntegerField(null=True)
    voided = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("source", "external_id"),
                name="unique_reconciliation_movement_fact",
            ),
        )


class MovementClose(models.Model):
    """Closing evidence for the two independent streams of a submission."""

    submission = models.OneToOneField(
        TransferJob, on_delete=models.PROTECT, related_name="movement_close"
    )
    revision = models.PositiveIntegerField()
    recorded_at = models.DateTimeField()
    shipment_closed_at = models.DateTimeField(null=True)
    receipt_closed_at = models.DateTimeField(null=True)
