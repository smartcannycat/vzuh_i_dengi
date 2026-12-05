"""Aggregate authoritative trading and movement facts."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from backend.reporting.imports import SALE_KINDS, WRITEOFF_KINDS
from backend.storage.models import (
    MovementFact,
    Order,
    ReconciliationDay,
    TradingFact,
    TransferJob,
)


@dataclass(frozen=True)
class Measure:
    value: int | None = None
    complete: bool = False


Measures = dict[str, Measure]


def combine(measures: Iterable[Measure], *, empty_known: bool = False) -> Measure:
    measures = list(measures)
    if not measures:
        return Measure(0, True) if empty_known else Measure()
    values = [measure.value for measure in measures if measure.value is not None]
    return Measure(sum(values) if values else None, all(m.complete for m in measures))


def measured(values: Iterable[int | None], *, ready: bool) -> Measure:
    values = list(values)
    known = [value for value in values if value is not None]
    complete = ready and len(known) == len(values)
    return Measure(sum(known) if known or complete else None, complete)


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime


def merged_intervals(facts: Iterable[TradingFact]) -> list[Interval]:
    result: list[Interval] = []
    for fact in sorted(facts, key=lambda row: row.occurred_at):
        interval = Interval(fact.occurred_at, fact.ended_at)
        if result and interval.start <= result[-1].end:
            previous = result.pop()
            interval = Interval(previous.start, max(previous.end, interval.end))
        result.append(interval)
    return result


class Trading:
    def __init__(self, day: ReconciliationDay | None):
        self.day = day
        self.feeds = day.feeds if day else {}
        self.final = bool(day and day.is_final)
        self.by_stream: dict[str, list[TradingFact]] = defaultdict(list)
        self.by_sku: dict[str, dict[str, list[TradingFact]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self.tracked = set(self.feeds.get("availability", {}).get("tracked_skus", []))
        if day:
            for fact in day.facts.all():
                feed = self.feeds.get(fact.stream)
                if (
                    fact.voided
                    or not feed
                    or fact.source != feed["source"]
                    or fact.basis != feed.get("basis", "detail")
                    or (
                        fact.stream == "availability"
                        and fact.dish.sku_code not in self.tracked
                    )
                ):
                    continue
                self.by_stream[fact.stream].append(fact)
                self.by_sku[fact.dish.sku_code][fact.stream].append(fact)

    def ready(self, stream: str) -> bool:
        return self.final and self.feeds.get(stream, {}).get("complete", False)

    def commerce(self, sku: str | None = None) -> Measures:
        streams = self.by_stream if sku is None else self.by_sku.get(sku, {})
        sales = streams.get("sales", [])
        writeoffs = streams.get("writeoffs", [])
        sales_ready = self.ready("sales")
        writeoffs_ready = self.ready("writeoffs")
        measures = {
            "sold_units": measured(
                (fact.quantity for fact in sales), ready=sales_ready
            ),
            "revenue_kopecks": measured(
                (fact.amount_kopecks for fact in sales), ready=sales_ready
            ),
            "writeoff_units": measured(
                (fact.quantity for fact in writeoffs), ready=writeoffs_ready
            ),
            "writeoff_cost_kopecks": measured(
                (fact.amount_kopecks for fact in writeoffs), ready=writeoffs_ready
            ),
        }
        for kind in SALE_KINDS:
            measures[f"sold_{kind}_units"] = measured(
                (fact.quantity for fact in sales if fact.category == kind),
                ready=sales_ready,
            )
        for kind in WRITEOFF_KINDS:
            relevant = [fact for fact in writeoffs if fact.category == kind]
            measures[f"writeoff_{kind}_units"] = measured(
                (fact.quantity for fact in relevant), ready=writeoffs_ready
            )
            measures[f"writeoff_{kind}_cost_kopecks"] = measured(
                (fact.amount_kopecks for fact in relevant), ready=writeoffs_ready
            )
        return measures

    def availability(self, sku: str) -> tuple[Measure, list[Interval]]:
        facts = self.by_sku.get(sku, {}).get("availability", [])
        intervals = merged_intervals(facts)
        ready = self.ready("availability") and sku in self.tracked
        duration_seconds = sum(
            int((i.end - i.start).total_seconds()) for i in intervals
        )
        return Measure(
            duration_seconds if intervals or ready else None, ready
        ), intervals

    def popular_availability(self, ordered_popular: set[str]) -> Measure:
        return combine(
            (self.availability(sku)[0] for sku in self.tracked | ordered_popular),
            empty_known=self.ready("availability"),
        )


@dataclass(frozen=True)
class DeliveryLine:
    sku: str
    submission: TransferJob | None
    measures: Measures


def delivery_lines(order: Order) -> list[DeliveryLine]:
    assignments = {}
    movements: dict[tuple[str, str], list[MovementFact]] = defaultdict(list)
    closed = {}
    for job in order.submissions.all():
        if job.version != order.version:
            continue
        facts = [fact for fact in job.movement_facts.all() if not fact.voided]
        for fact in facts:
            movements[fact.sku, fact.kind].append(fact)
        closure = getattr(job, "movement_close", None)
        for kind in ("shipment", "receipt"):
            cutoff = getattr(closure, f"{kind}_closed_at", None)
            closed[job.pk, kind] = cutoff is not None and all(
                fact.occurred_at <= cutoff for fact in facts if fact.kind == kind
            )
        for line in job.payload["lines"]:
            assignments[line["sku"]] = job

    lines = []
    for sku, qty in sorted(order.quantities.items()):
        if not qty:
            continue
        job = assignments.get(sku)
        shipped = measured(
            (f.quantity for f in movements[sku, "shipment"]),
            ready=bool(job and closed[job.pk, "shipment"]),
        )
        received = measured(
            (f.quantity for f in movements[sku, "receipt"]),
            ready=bool(job and closed[job.pk, "receipt"]),
        )
        lines.append(
            DeliveryLine(
                sku=sku,
                submission=job,
                measures={
                    "ordered_units": Measure(qty, True),
                    "shipped_units": shipped,
                    "received_units": received,
                    "shortfall_units": (
                        Measure(max(qty - received.value, 0), True)
                        if received.complete and received.value is not None
                        else Measure()
                    ),
                },
            )
        )
    return lines
