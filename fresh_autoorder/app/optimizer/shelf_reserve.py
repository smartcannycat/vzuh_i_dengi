"""Post-MVP / Standalone shelf reservation manager for asynchronous LT >= 2."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True)
class ShelfReservation:
    """Committed shelf volume reserved by an earlier LT >= 2 supplier order."""

    branch_id: str
    delivery_date: dt.date
    workshop_id: str
    lead_time_days: int
    reserved_volume: float
    run_id: str
    status: str = "COMMITTED"


class ShelfReservationManager:
    """Computes remaining free shelf capacity after committed LT >= 2 orders."""

    def compute_free_capacity(
        self,
        total_shelf_capacity_vol: float | None,
        reservations: list[ShelfReservation],
        *,
        branch_id: str,
        delivery_date: dt.date,
    ) -> float | None:
        """Subtract committed reservations for (branch_id, delivery_date)."""
        if total_shelf_capacity_vol is None:
            return None
        used = sum(
            r.reserved_volume
            for r in reservations
            if r.branch_id == branch_id
            and r.delivery_date == delivery_date
            and r.status == "COMMITTED"
        )
        return max(0.0, total_shelf_capacity_vol - used)
