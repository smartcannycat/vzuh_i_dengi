"""Convert server-owned snapshots between domain objects and JSON fields."""

from dataclasses import asdict
from datetime import date, time

from backend.transfers import (
    CatalogRoute,
    PlanRef,
    Submission,
    TransferHeader,
    TransferLine,
)


def route_snapshot(route: CatalogRoute) -> dict:
    data = asdict(route)
    data["delivery_date"] = route.delivery_date.isoformat()
    data["header"]["delivery_time"] = route.header.delivery_time.isoformat()
    return data


def _header(data: dict) -> TransferHeader:
    return TransferHeader(
        organization_ref=data["organization_ref"],
        sender_warehouse_ref=data["sender_warehouse_ref"],
        recipient_warehouse_ref=data["recipient_warehouse_ref"],
        menu_ref=data["menu_ref"],
        purpose_ref=data["purpose_ref"],
        delivery_time=time.fromisoformat(data["delivery_time"]),
    )


def restore_route(data: dict) -> CatalogRoute:
    return CatalogRoute(
        **{
            **data,
            "delivery_date": date.fromisoformat(data["delivery_date"]),
            "header": _header(data["header"]),
        }
    )


def restore_submission(data: dict) -> Submission:
    return Submission(
        plan=PlanRef(
            order_id=data["order_id"],
            version=data["version"],
            branch_id=data["branch_id"],
            order_date=date.fromisoformat(data["order_date"]),
            delivery_date=date.fromisoformat(data["delivery_date"]),
            timezone=data["timezone"],
        ),
        workshop_id=data["workshop_id"],
        header=_header(data),
        lines=tuple(TransferLine(**line) for line in data["lines"]),
    )
