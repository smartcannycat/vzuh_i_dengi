"""Validate before computing. Missing demand must never be interpreted as zero."""

from __future__ import annotations

import re
from collections.abc import Set as AbstractSet
from datetime import date
from typing import Any

from .models import (
    MARKDOWN_AT,
    SCENARIO_COUNT,
    WORKSHOPS,
    Dish,
    InvalidRequest,
    Option,
    Request,
    Scenario,
)


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise InvalidRequest(message)


def _keys(value: Any, expected: AbstractSet[str], path: str) -> None:
    _require(isinstance(value, dict), f"{path}: expected an object")
    missing = sorted(set(expected) - value.keys())
    extra = sorted(map(str, value.keys() - set(expected)))
    _require(
        not missing and not extra, f"{path}: missing {missing}, unexpected {extra}"
    )


def _label(value: object, path: str) -> None:
    _require(
        isinstance(value, str) and bool(value) and value == value.strip(),
        f"{path}: expected a nonempty string without surrounding whitespace",
    )


def _number(value: object, path: str) -> None:
    _require(
        type(value) is int and value >= 0, f"{path}: expected a nonnegative integer"
    )


def _time(value: object, path: str) -> None:
    _require(
        isinstance(value, str)
        and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) is not None,
        f"{path}: expected local HH:MM",
    )


def _rows(
    rows: Any, fields: AbstractSet[str], key: str, path: str, count: int | None = None
) -> set[str]:
    _require(isinstance(rows, list) and bool(rows), f"{path}: expected a nonempty list")
    if count is not None:
        _require(len(rows) == count, f"{path}: expected {count} entries")
    ids = set()
    for i, row in enumerate(rows):
        _keys(row, fields, f"{path}[{i}]")
        value = row[key]
        _label(value, f"{path}[{i}].{key}")
        _require(value not in ids, f"{path}: duplicate {key} {value}")
        ids.add(value)
    return ids


def validate(request: Request) -> None:
    _keys(request, Request.__required_keys__, "request")
    for field in ("branch_id", "data_version", "timezone", "delivery_date"):
        _label(request[field], field)
    day = request["delivery_date"]
    try:
        canonical_date = date.fromisoformat(day).isoformat()
    except ValueError as exc:
        raise InvalidRequest("delivery_date: expected YYYY-MM-DD") from exc
    _require(day == canonical_date, "delivery_date: expected YYYY-MM-DD")

    start, end = request["opens_at"], request["closes_at"]
    _time(start, "opens_at")
    _time(end, "closes_at")
    _require(request["markdown_at"] == MARKDOWN_AT, "markdown_at: expected 21:00")
    _require(start < MARKDOWN_AT < end, "expected opens_at < 21:00 < closes_at")

    times = request["interval_starts"]
    _require(
        isinstance(times, list) and bool(times), "interval_starts: expected a list"
    )
    for t in times:
        _time(t, "interval_starts")
    _require(
        times == sorted(set(times)), "interval_starts: must be strictly increasing"
    )
    _require(
        times[0] == start and times[-1] < end, "interval_starts: invalid boundaries"
    )
    for hour in range(24):
        t = f"{hour:02d}:00"
        if start < t < end:
            _require(t in times, f"interval_starts: missing {t}")

    skus = _rows(request["dishes"], Dish.__required_keys__, "sku", "dishes")
    for dish in request["dishes"]:
        sku = dish["sku"]
        _require(dish["workshop"] in WORKSHOPS, f"{sku}: unknown workshop")
        for flag in ("popular", "discountable"):
            _require(type(dish[flag]) is bool, f"{sku}.{flag}: expected boolean")
        for rate in ("price_kopecks", "cost_kopecks"):
            if dish[rate] is not None:
                _number(dish[rate], f"{sku}.{rate}")
        price = dish["price_kopecks"]
        if dish["discountable"] and price is not None:
            _require(price % 2 == 0, f"{sku}: half price must be whole kopecks")
        expiry = dish["expires_at"]
        _time(expiry, f"{sku}.expires_at")
        _require(start < expiry <= end, f"{sku}: expiry outside trading day")
        _require(expiry == end or expiry in times, f"{sku}: split interval at {expiry}")

    _rows(request["options"], Option.__required_keys__, "id", "options", 3)
    for option in request["options"]:
        path = f"options[{option['id']}].quantities"
        _keys(option["quantities"], skus, path)
        for sku, quantity in option["quantities"].items():
            _number(quantity, f"{path}[{sku}]")

    _rows(
        request["scenarios"],
        Scenario.__required_keys__,
        "id",
        "scenarios",
        SCENARIO_COUNT,
    )
    for scenario in request["scenarios"]:
        path = f"scenarios[{scenario['id']}].demand"
        _keys(scenario["demand"], skus, path)
        for sku, series in scenario["demand"].items():
            _require(
                isinstance(series, list) and len(series) == len(times),
                f"{path}[{sku}]: expected {len(times)} interval values",
            )
            for t, demand in zip(times, series, strict=True):
                _number(demand, f"{path}[{sku}][{t}]")
