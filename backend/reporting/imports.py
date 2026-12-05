"""Transactional ingestion of normalized post-sales facts."""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from backend.catalog.models import Branch, Dish
from backend.storage.models import (
    MovementClose,
    MovementFact,
    ReconciliationDay,
    TradingFact,
    TransferJob,
)

SaleKind = Literal["regular", "promo", "markdown"]
WriteoffKind = Literal["surplus", "damage", "shortage", "marketing", "staff", "other"]
Stream = Literal["sales", "writeoffs", "availability"]
SALE_KINDS = ("regular", "promo", "markdown")
WRITEOFF_KINDS = ("surplus", "damage", "shortage", "marketing", "staff", "other")
Source = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
]
Identity = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
Revision = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
Units = Annotated[int, Field(strict=True, ge=-2_147_483_647, le=2_147_483_647)]
Kopecks = Annotated[int, Field(strict=True, ge=-(2**63) + 1, le=2**63 - 1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Feed(Input):
    source: Source
    basis: Literal["detail", "summary"]
    complete: bool


class AvailabilityFeed(Input):
    source: Source
    complete: bool
    tracked_skus: set[Identity]


class Feeds(Input):
    sales: Feed | None = None
    writeoffs: Feed | None = None
    availability: AvailabilityFeed | None = None


class Evidence(Input):
    source: Source
    external_id: Identity
    revision: Revision = 1
    occurred_at: AwareDatetime
    voided: bool = False


class TradeEvidence(Evidence):
    sku: Identity
    basis: Literal["detail", "summary"] = "detail"


class Sale(TradeEvidence):
    stream: Literal["sales"]
    category: SaleKind
    quantity: Units | None
    amount_kopecks: Kopecks | None


class Writeoff(TradeEvidence):
    stream: Literal["writeoffs"]
    category: WriteoffKind
    quantity: Annotated[Units, Field(ge=0)] | None
    amount_kopecks: Annotated[Kopecks, Field(ge=0)] | None


class Unavailability(TradeEvidence):
    stream: Literal["availability"]
    basis: Literal["detail"] = "detail"
    ended_at: AwareDatetime


Trade = Annotated[Sale | Writeoff | Unavailability, Field(discriminator="stream")]


class TradingDay(Input):
    date: date
    revision: Revision = 1
    recorded_at: AwareDatetime
    is_open: bool
    is_final: bool
    feeds: Feeds
    facts: list[Trade] = Field(default_factory=list)


class Movement(Evidence):
    item_ref: Reference
    unit_ref: Reference
    kind: Literal["shipment", "receipt"]
    quantity: Annotated[Units, Field(ge=0)] | None


class ClosingEvidence(Input):
    revision: Revision = 1
    recorded_at: AwareDatetime
    shipment_closed_at: AwareDatetime | None
    receipt_closed_at: AwareDatetime | None


class Delivery(Input):
    submission_id: UUID
    base_document_ref: Reference
    organization_ref: Reference
    sender_warehouse_ref: Reference
    recipient_warehouse_ref: Reference
    close: ClosingEvidence | None = None
    movements: list[Movement] = Field(default_factory=list)


class FactBatch(Input):
    branch_id: Source
    days: list[TradingDay] = Field(default_factory=list)
    deliveries: list[Delivery] = Field(default_factory=list)


class InvalidFacts(ValueError):
    pass


def _store(query, identity: dict, attributes: dict, *, allowed=None):
    existing = query.filter(**identity).first()
    if existing is None:
        return query.create(**identity, **attributes)
    if allowed is not None and not allowed(existing):
        raise InvalidFacts(f"Fact belongs to a different scope: {identity}")
    if existing.revision == attributes["revision"]:
        if any(getattr(existing, key) != value for key, value in attributes.items()):
            raise InvalidFacts(f"Conflicting content at the same revision: {identity}")
    elif existing.revision < attributes["revision"]:
        for key, value in attributes.items():
            setattr(existing, key, value)
        existing.save(update_fields=list(attributes))
    return existing


def _trade_values(fact: Trade, day: TradingDay, zone: ZoneInfo) -> dict:
    if timezone.localtime(fact.occurred_at, zone).date() != day.date:
        raise InvalidFacts(f"Fact outside its local trading day: {fact.external_id}")
    values = fact.model_dump(exclude={"source", "external_id", "sku"})
    if isinstance(fact, Unavailability):
        end = timezone.localtime(fact.ended_at, zone)
        crosses_day = end.date() != day.date and (
            end.date() - day.date != timedelta(days=1)
            or end.time() != datetime.min.time()
        )
        if fact.ended_at <= fact.occurred_at or crosses_day:
            raise InvalidFacts(f"Invalid unavailable interval: {fact.external_id}")
        values["category"] = "unavailable"
    values.setdefault("quantity", None)
    values.setdefault("amount_kopecks", None)
    values.setdefault("ended_at", None)
    return values


def _store_day(branch: Branch, spec: TradingDay, dishes: dict[str, Dish]) -> None:
    feeds = spec.feeds.model_dump(mode="json", exclude_none=True)
    if "availability" in feeds:
        feed = feeds["availability"]
        feed["tracked_skus"].sort()
        if set(feed["tracked_skus"]) - dishes.keys():
            raise InvalidFacts(f"Unknown tracked SKU on {spec.date}")
    if (
        spec.is_final
        and timezone.localtime(spec.recorded_at, ZoneInfo(branch.timezone)).date()
        < spec.date
    ):
        raise InvalidFacts(f"Trading day closed before its date: {spec.date}")

    day = _store(
        ReconciliationDay.objects,
        {"branch": branch, "date": spec.date},
        {**spec.model_dump(exclude={"date", "facts", "feeds"}), "feeds": feeds},
    )
    zone = ZoneInfo(branch.timezone)
    for fact in spec.facts:
        if fact.sku not in dishes:
            raise InvalidFacts(f"Unknown SKU: {fact.sku}")
        _store(
            TradingFact.objects,
            {"source": fact.source, "external_id": fact.external_id},
            {**_trade_values(fact, spec, zone), "day": day, "dish": dishes[fact.sku]},
            allowed=lambda existing: existing.day.branch_id == branch.pk,
        )


def _store_delivery(branch: Branch, spec: Delivery) -> None:
    submission = (
        TransferJob.objects.select_related("order")
        .filter(pk=spec.submission_id, order__branch_id=branch.code)
        .first()
    )
    if (
        submission is None
        or submission.version != submission.order.version
        or not submission.order.confirmed_at
        or submission.status != TransferJob.Status.REGISTERED
        or submission.document_ref != spec.base_document_ref
    ):
        raise InvalidFacts(f"Unknown base transfer order: {spec.submission_id}")
    payload = submission.payload
    if any(
        payload[field] != getattr(spec, field)
        for field in (
            "organization_ref",
            "sender_warehouse_ref",
            "recipient_warehouse_ref",
        )
    ):
        raise InvalidFacts(f"Transfer header mismatch: {spec.submission_id}")

    lines = {}
    for line in payload["lines"]:
        lines.setdefault((line["item_ref"], line["unit_ref"]), []).append(line["sku"])
    for fact in spec.movements:
        skus = lines.get((fact.item_ref, fact.unit_ref), [])
        if len(skus) != 1:
            raise InvalidFacts(
                f"Missing or ambiguous transfer line: {fact.external_id}"
            )
        _store(
            MovementFact.objects,
            {"source": fact.source, "external_id": fact.external_id},
            {
                **fact.model_dump(
                    exclude={"source", "external_id", "item_ref", "unit_ref"}
                ),
                "submission": submission,
                "sku": skus[0],
            },
            allowed=lambda existing: existing.submission_id == submission.pk,
        )
    if spec.close is not None:
        for closed_at in (spec.close.shipment_closed_at, spec.close.receipt_closed_at):
            if closed_at is not None and closed_at > spec.close.recorded_at:
                raise InvalidFacts(
                    f"Closing evidence predates the closure: {spec.submission_id}"
                )
        _store(
            MovementClose.objects, {"submission": submission}, spec.close.model_dump()
        )


def import_facts(batch: FactBatch) -> None:
    try:
        with transaction.atomic():
            # Serialize publishers for this branch. Unique source keys still protect
            # against a misrouted import from a different branch.
            branch = (
                Branch.objects.select_for_update(no_key=True)
                .filter(code=batch.branch_id)
                .first()
            )
            if branch is None:
                raise InvalidFacts(f"Unknown branch: {batch.branch_id}")
            skus = {fact.sku for day in batch.days for fact in day.facts}
            for day in batch.days:
                if day.feeds.availability is not None:
                    skus.update(day.feeds.availability.tracked_skus)
            dishes = Dish.objects.in_bulk(skus, field_name="sku_code")
            for day in batch.days:
                _store_day(branch, day, dishes)
            for delivery in batch.deliveries:
                _store_delivery(branch, delivery)
    except IntegrityError as exc:
        raise InvalidFacts("Conflicting reconciliation facts") from exc
