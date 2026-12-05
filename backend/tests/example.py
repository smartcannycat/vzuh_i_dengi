"""Reproducible synthetic input and JSON output. Run from the repository root."""

import argparse
import json

from backend.orders import Request, evaluate_orders


def example_request() -> Request:
    return {
        "branch_id": "demo",
        "delivery_date": "2026-12-06",
        "timezone": "Asia/Vladivostok",
        "data_version": "demo-v1",
        "opens_at": "10:00",
        "markdown_at": "21:00",
        "closes_at": "22:00",
        "interval_starts": [f"{hour}:00" for hour in range(10, 22)],
        "dishes": [
            {
                "sku": "roll",
                "workshop": "TO_GO",
                "price_kopecks": 30000,
                "cost_kopecks": 18000,
                "popular": True,
                "discountable": True,
                "expires_at": "22:00",
            },
            {
                "sku": "sandwich",
                "workshop": "FACTORY",
                "price_kopecks": 20000,
                "cost_kopecks": 8000,
                "popular": False,
                "discountable": False,
                "expires_at": "22:00",
            },
        ],
        "options": [
            {"id": name, "quantities": {"roll": q, "sandwich": 4}}
            for name, q in [("lean", 8), ("balance", 9), ("stock", 10)]
        ],
        "scenarios": [
            {
                "id": f"s{i:02d}",
                "demand": {
                    "roll": [1, 0, 2, 1, 0, 0, 1, 0, 2, 0, n - 7, 1],
                    "sandwich": [0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0, 1],
                },
            }
            for i, n in enumerate([8] * 17 + [9, 10, 10], start=1)
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--request", action="store_true", help="print the input instead"
    )
    args = parser.parse_args()
    request = example_request()
    print(json.dumps(request if args.request else evaluate_orders(request), indent=2))
