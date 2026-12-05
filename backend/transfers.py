"""Internal order snapshot shared by the service and the 1C adapter."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, time
from uuid import NAMESPACE_URL, uuid5


@dataclass(frozen=True)
class PlanRef:
    order_id: str
    version: int
    branch_id: str
    order_date: date
    delivery_date: date
    timezone: str


@dataclass(frozen=True)
class TransferHeader:
    organization_ref: str
    sender_warehouse_ref: str
    recipient_warehouse_ref: str
    menu_ref: str
    purpose_ref: str
    delivery_time: time


@dataclass(frozen=True)
class CatalogRoute:
    """An active assignment resolved by the server for one delivery date."""

    branch_id: str
    delivery_date: date
    sku: str
    workshop_id: str
    header: TransferHeader
    item_ref: str
    unit_ref: str
    route_version: str


@dataclass(frozen=True)
class TransferLine:
    sku: str
    item_ref: str
    unit_ref: str
    route_version: str
    quantity: int


@dataclass(frozen=True)
class Submission:
    plan: PlanRef
    workshop_id: str
    header: TransferHeader
    lines: tuple[TransferLine, ...]

    @property
    def submission_id(self) -> str:
        # Structured encoding keeps arbitrary order and workshop IDs unambiguous.
        identity = [
            "vzuh/transfer",
            self.plan.order_id,
            self.plan.version,
            self.workshop_id,
        ]
        return str(uuid5(NAMESPACE_URL, json.dumps(identity, separators=(",", ":"))))

    @property
    def external_key(self) -> str:
        return self.submission_id

    def payload(self) -> dict[str, object]:
        """Return a detached JSON-compatible snapshot for the simulator."""
        return {
            **asdict(self.plan),
            **asdict(self.header),
            "submission_id": self.submission_id,
            "external_key": self.external_key,
            "document_type": "Заказ на перемещение",
            "workshop_id": self.workshop_id,
            "order_date": self.plan.order_date.isoformat(),
            "delivery_date": self.plan.delivery_date.isoformat(),
            "delivery_time": self.header.delivery_time.isoformat(timespec="minutes"),
            "lines": [asdict(line) for line in self.lines],
        }
