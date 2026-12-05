"""Intraday cumulative demand profile W(h) estimators (OrderStat & Hourly)."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Sequence

from app.domain.entities import CanonicalDataset

_HOURS = tuple(range(10, 22))  # 10:00 .. 21:00


def _pav_isotonic(values: list[float]) -> list[float]:
    """Pool Adjacent Violators algorithm for non-decreasing values in [0, 1]."""
    blocks: list[list[float]] = [[min(1.0, max(0.0, v)), 1.0] for v in values]
    idx = 0
    while idx < len(blocks) - 1:
        if blocks[idx][0] > blocks[idx + 1][0]:
            total_w = blocks[idx][1] + blocks[idx + 1][1]
            avg = (
                blocks[idx][0] * blocks[idx][1]
                + blocks[idx + 1][0] * blocks[idx + 1][1]
            ) / total_w
            blocks[idx] = [avg, total_w]
            blocks.pop(idx + 1)
            if idx > 0:
                idx -= 1
        else:
            idx += 1
    out: list[float] = []
    for val, count in blocks:
        out.extend([val] * int(count))
    return out


def _fit_curve_from_order_stats(
    samples: Sequence[tuple[float, int]],
) -> tuple[float, ...]:
    """Estimate W(10..21) from (last_sale_hour, S) using P(max <= h) = W(h)^S."""
    if not samples:
        return tuple((h - 10) / 11.0 for h in _HOURS)

    n = float(len(samples))
    inner: list[float] = []
    for hour in range(11, 21):
        emp = sum(1.0 for h_last, _ in samples if h_last <= hour) / n
        if emp <= 0.0:
            inner.append(0.0)
            continue
        if emp >= 1.0:
            inner.append(1.0)
            continue
        lo, hi = 0.0, 1.0
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            pred = sum(mid**s for _, s in samples) / n
            if pred < emp:
                lo = mid
            else:
                hi = mid
        inner.append(0.5 * (lo + hi))

    monotone = _pav_isotonic(inner)
    return (0.0, *monotone, 1.0)


class _BaseProfileMixin:
    """Shared interpolation and hourly weight slicing over fitted W(10..21) curves."""

    _sku_to_group: dict[str, tuple[str, str]]
    _subcat_curves: dict[str, tuple[float, ...]]
    _workshop_curves: dict[str, tuple[float, ...]]
    _branch_curve: tuple[float, ...]

    def _curve_for(self, sku_id: str) -> tuple[float, ...]:
        workshop_id, subcat = self._sku_to_group.get(sku_id, ("", ""))
        if subcat in self._subcat_curves:
            return self._subcat_curves[subcat]
        if workshop_id in self._workshop_curves:
            return self._workshop_curves[workshop_id]
        return self._branch_curve

    def share_at(self, sku_id: str, hour: float) -> float:
        """Return cumulative daytime demand share W(h) in [0.0, 1.0]."""
        if hour <= 10.0:
            return 0.0
        if hour >= 21.0:
            return 1.0
        curve = self._curve_for(sku_id)
        idx = int(hour) - 10
        frac = hour - int(hour)
        return curve[idx] + frac * (curve[idx + 1] - curve[idx])

    def daytime_hourly_weights(
        self, sku_id: str, *, opens_hour: int = 10, markdown_hour: int = 21
    ) -> list[float]:
        """Return normalized incremental hourly weights for [opens_hour, markdown)."""
        curve = self._curve_for(sku_id)
        weights: list[float] = []
        for h in range(opens_hour, markdown_hour):
            w_cur = curve[min(max(h - 10, 0), 11)]
            w_nxt = curve[min(max(h + 1 - 10, 0), 11)]
            weights.append(max(0.0, w_nxt - w_cur))
        total = sum(weights)
        if total <= 1e-12:
            n = len(weights)
            return [1.0 / n] * n if n else []
        return [w / total for w in weights]


class OrderStatProfileEstimator(_BaseProfileMixin):
    """Estimates W(h) honestly from clean-day (last_sale_hour, S) strictly <= train."""

    def __init__(
        self, *, min_subcat_samples: int = 150, min_workshop_samples: int = 30
    ) -> None:
        self.min_subcat_samples = min_subcat_samples
        self.min_workshop_samples = min_workshop_samples
        self._sku_to_group = {}
        self._subcat_curves = {}
        self._workshop_curves = {}
        self._branch_curve = tuple((h - 10) / 11.0 for h in _HOURS)

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit cumulative W(h) curves strictly on clean days <= train_end_date."""
        self._sku_to_group = {
            sku.sku_id: (sku.workshop_id, sku.subcat)
            for sku in dataset.skus.values()
        }
        by_subcat: dict[str, list[tuple[float, int]]] = defaultdict(list)
        by_workshop: dict[str, list[tuple[float, int]]] = defaultdict(list)
        all_clean: list[tuple[float, int]] = []

        for fact in dataset.facts:
            if fact.date > train_end_date:
                continue
            if (
                not fact.store_open
                or fact.is_stockout
                or fact.delivery_delay_min != 0
                or fact.qty_sold_daytime < 1
                or fact.last_sale_hour is None
            ):
                continue
            sku = dataset.skus.get(fact.sku_id)
            if sku is None or fact.date < sku.launch_date:
                continue
            sample = (float(fact.last_sale_hour), int(fact.qty_sold_daytime))
            by_subcat[sku.subcat].append(sample)
            by_workshop[sku.workshop_id].append(sample)
            all_clean.append(sample)

        self._branch_curve = _fit_curve_from_order_stats(all_clean)
        self._workshop_curves = {
            ws: _fit_curve_from_order_stats(rows)
            for ws, rows in by_workshop.items()
            if len(rows) >= self.min_workshop_samples
        }
        self._subcat_curves = {
            sc: _fit_curve_from_order_stats(rows)
            for sc, rows in by_subcat.items()
            if len(rows) >= self.min_subcat_samples
        }


class HourlyReceiptsProfileEstimator(_BaseProfileMixin):
    """Estimates W(h) directly from hourly receipt aggregates (1C production mode)."""

    def __init__(
        self,
        hourly_records: Sequence[tuple[dt.date, int, str, int]],
        *,
        min_cell_samples: int = 30,
        window_days: int = 90,
    ) -> None:
        self.hourly_records = tuple(hourly_records)
        self.min_cell_samples = min_cell_samples
        self.window_days = window_days
        self._sku_to_group = {}
        self._subcat_curves = {}
        self._workshop_curves = {}
        self._branch_curve = tuple((h - 10) / 11.0 for h in _HOURS)

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit W(h) from hourly daytime sales on clean days <= train_end_date."""
        self._sku_to_group = {
            sku.sku_id: (sku.workshop_id, sku.subcat)
            for sku in dataset.skus.values()
        }
        min_date = train_end_date - dt.timedelta(days=self.window_days)
        clean_keys = {
            (f.date, f.sku_id)
            for f in dataset.facts
            if min_date <= f.date <= train_end_date
            and f.store_open
            and not f.is_stockout
            and f.delivery_delay_min == 0
        }

        subcat_bins: dict[str, list[float]] = defaultdict(lambda: [0.0] * 11)
        subcat_days: dict[str, set[tuple[dt.date, str]]] = defaultdict(set)
        ws_bins: dict[str, list[float]] = defaultdict(lambda: [0.0] * 11)
        branch_bins = [0.0] * 11

        for day, hour, sku_id, qty in self.hourly_records:
            if (day, sku_id) not in clean_keys or not (10 <= hour < 21):
                continue
            sku = dataset.skus.get(sku_id)
            if sku is None:
                continue
            b_idx = hour - 10
            subcat_bins[sku.subcat][b_idx] += qty
            subcat_days[sku.subcat].add((day, sku_id))
            ws_bins[sku.workshop_id][b_idx] += qty
            branch_bins[b_idx] += qty

        def to_cdf(bins: list[float]) -> tuple[float, ...]:
            tot = sum(bins)
            if tot <= 0.0:
                return tuple((h - 10) / 11.0 for h in _HOURS)
            cum = 0.0
            out = [0.0]
            for val in bins:
                cum += val / tot
                out.append(min(1.0, cum))
            out[-1] = 1.0
            return tuple(out)

        self._branch_curve = to_cdf(branch_bins)
        self._workshop_curves = {ws: to_cdf(b) for ws, b in ws_bins.items()}
        self._subcat_curves = {
            sc: to_cdf(b)
            for sc, b in subcat_bins.items()
            if len(subcat_days[sc]) >= self.min_cell_samples
        }
