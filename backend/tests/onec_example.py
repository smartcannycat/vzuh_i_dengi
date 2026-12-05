"""Synthetic single-order fixture. Run with python3 -m backend.tests.onec_example."""

import argparse
import csv
import json
from dataclasses import asdict
from datetime import date, time
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.adapters.onec import Document, OneCSimulator
from backend.jobs.onec import send_once
from backend.service.submissions import prepare_submissions
from backend.transfers import CatalogRoute, PlanRef, Submission, TransferHeader


def _catalog_items() -> tuple[tuple[str, str, int], ...]:
    # Mirror synthetic_generator's v1 demo IDs. Never use row numbers in 1C.
    path = Path(__file__).resolve().parents[2] / "data" / "sku_catalog_v1.csv"
    with path.open(encoding="utf-8", newline="") as source:
        rows = sorted(
            csv.DictReader(source),
            key=lambda row: (row["dept"], row["subcat"], row["name"]),
        )
    return tuple(
        (f"SKU_{i:03d}", row["dept"], 1) for i, row in enumerate(rows, start=1)
    )


def example_order(
    *, full_catalog: bool = False
) -> tuple[PlanRef, dict[str, int], dict[str, CatalogRoute]]:
    plan = PlanRef(
        "DEMO-ORDER-001",
        1,
        "DEMO-BRANCH-031",
        date(2027, 1, 31),
        date(2027, 2, 1),
        "Asia/Vladivostok",
    )
    quantities = {}
    routes = {}
    items = (
        _catalog_items()
        if full_catalog
        else (
            ("SKU_057", "TO_GO", 10),  # Филадельфия Классик
            ("SKU_054", "TO_GO", 5),  # Ля Кревет
            ("SKU_043", "FACTORY", 8),  # Сэндвич с курицей
            ("SKU_001", "DEMO-THIRD", 2),  # Бенто Карри, тестовое назначение
        )
    )
    for sku, workshop, quantity in items:
        header = TransferHeader(
            "DEMO-ORG",
            f"DEMO-WH-{workshop}",
            "DEMO-WH-031",
            f"DEMO-MENU-{workshop}",
            "DEMO-SALES",
            time(10),
        )
        quantities[sku] = quantity
        routes[sku] = CatalogRoute(
            plan.branch_id,
            plan.delivery_date,
            sku,
            workshop,
            header,
            f"DEMO-ITEM-{sku}",
            "DEMO-UNIT-PCS",
            "demo-v1",
        )
    return plan, quantities, routes


class LostReplySimulator(OneCSimulator):
    def create(self, submission: Submission) -> Document:
        document = super().create(submission)
        if submission.workshop_id == "FACTORY":
            raise TimeoutError("Simulator lost the reply after commit")
        return document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog", action="store_true", help="Use the complete pilot CSV"
    )
    plan, quantities, routes = example_order(full_catalog=parser.parse_args().catalog)
    submissions = prepare_submissions(
        plan, quantities, reviewed=routes, current=routes.values()
    )
    with TemporaryDirectory() as directory:
        adapter = LostReplySimulator(Path(directory) / "onec.sqlite")
        result = [
            {"request": sub.payload(), "response": asdict(send_once(sub, adapter))}
            for sub in submissions
        ]
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
