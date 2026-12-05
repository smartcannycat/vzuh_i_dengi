"""Intraday cumulative demand profile W(h) estimators (OrderStat & Hourly)."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from app.domain.entities import CanonicalDataset

_HOURS = tuple(range(10, 22))  # 10:00 .. 21:00 default


def _parse_hour(hhmm: str, default: int) -> int:
    try:
        return int(hhmm.split(":", 1)[0])
    except (ValueError, IndexError):
        return default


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
    *,
    opens_hour: int = 10,
    markdown_hour: int = 21,
) -> tuple[float, ...]:
    """Estimate W(opens..markdown) via order statistics P(max <= h) = W(h)^S."""
    span = max(1, markdown_hour - opens_hour)
    if not samples:
        return tuple(i / span for i in range(span + 1))

    n = float(len(samples))
    inner: list[float] = []
    for hour in range(opens_hour + 1, markdown_hour):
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
    """Shared interpolation and hourly weights over fitted W(opens..markdown)."""

    _opens_hour: int = 10
    _markdown_hour: int = 21
    _sku_to_group: dict[str, tuple[str, str]]
    _subcat_weekend_curves: dict[tuple[str, str, bool], tuple[float, ...]]
    _subcat_curves: dict[tuple[str, str], tuple[float, ...]]
    _workshop_curves: dict[str, tuple[float, ...]]
    _branch_curve: tuple[float, ...]
    _sample_counts: dict[tuple[str, str], int]

    def _curve_for(
        self, sku_id: str, *, is_weekend: bool = False
    ) -> tuple[float, ...]:
        ws_id, subcat = self._sku_to_group.get(sku_id, ("", ""))
        wk_key = (ws_id, subcat, is_weekend)
        if wk_key in getattr(self, "_subcat_weekend_curves", {}):
            return self._subcat_weekend_curves[wk_key]
        sc_key = (ws_id, subcat)
        if sc_key in self._subcat_curves:
            return self._subcat_curves[sc_key]
        if ws_id in self._workshop_curves:
            return self._workshop_curves[ws_id]
        return self._branch_curve

    def share_at(
        self, sku_id: str, hour: float, *, is_weekend: bool = False
    ) -> float:
        """Return cumulative daytime demand share W(h) in [0.0, 1.0]."""
        opens = getattr(self, "_opens_hour", 10)
        md_hr = getattr(self, "_markdown_hour", 21)
        if hour <= float(opens):
            return 0.0
        if hour >= float(md_hr):
            return 1.0
        curve = self._curve_for(sku_id, is_weekend=is_weekend)
        idx = min(max(int(hour) - opens, 0), len(curve) - 2)
        frac = min(max(hour - int(hour), 0.0), 1.0)
        return curve[idx] + frac * (curve[idx + 1] - curve[idx])

    def daytime_hourly_weights(
        self,
        sku_id: str,
        *,
        opens_hour: int | None = None,
        markdown_hour: int | None = None,
        is_weekend: bool = False,
    ) -> list[float]:
        """Return normalized incremental weights for [opens_hour, markdown_hour)."""
        op = opens_hour if opens_hour is not None else getattr(self, "_opens_hour", 10)
        md = (
            markdown_hour
            if markdown_hour is not None
            else getattr(self, "_markdown_hour", 21)
        )
        curve = self._curve_for(sku_id, is_weekend=is_weekend)
        base_op = getattr(self, "_opens_hour", 10)
        max_idx = len(curve) - 1
        weights: list[float] = []
        for h in range(op, md):
            w_cur = curve[min(max(h - base_op, 0), max_idx)]
            w_nxt = curve[min(max(h + 1 - base_op, 0), max_idx)]
            weights.append(max(0.0, w_nxt - w_cur))
        total = sum(weights)
        if total <= 1e-12:
            n = len(weights)
            return [1.0 / n] * n if n else []
        return [w / total for w in weights]

    def export_db_rows(
        self,
        *,
        profile_version: str,
        estimator_type: str,
        window_start: dt.date,
        window_end: dt.date,
    ) -> list[dict[str, Any]]:
        """Serialize fitted W(h) curves into hourly_profile_wh table dicts."""
        op = getattr(self, "_opens_hour", 10)
        rows: list[dict[str, Any]] = []
        counts = getattr(self, "_sample_counts", {})
        for (ws_id, sc), curve in self._subcat_curves.items():
            gkey = f"{ws_id}:{sc}"
            n_samp = counts.get(("subcat", gkey), 0)
            for idx, val in enumerate(curve):
                rows.append(
                    {
                        "profile_version": profile_version,
                        "estimator_type": estimator_type,
                        "hierarchy_level": "workshop_subcat",
                        "group_key": gkey,
                        "hour": op + idx,
                        "cum_share_w": float(val),
                        "sample_size": n_samp,
                        "window_start": window_start,
                        "window_end": window_end,
                    }
                )
        for ws_id, curve in self._workshop_curves.items():
            n_samp = counts.get(("workshop", ws_id), 0)
            for idx, val in enumerate(curve):
                rows.append(
                    {
                        "profile_version": profile_version,
                        "estimator_type": estimator_type,
                        "hierarchy_level": "workshop",
                        "group_key": ws_id,
                        "hour": op + idx,
                        "cum_share_w": float(val),
                        "sample_size": n_samp,
                        "window_start": window_start,
                        "window_end": window_end,
                    }
                )
        return rows


class OrderStatProfileEstimator(_BaseProfileMixin):
    """Estimates W(h) honestly from clean-day (last_sale_hour, S) <= train_end."""

    def __init__(
        self, *, min_subcat_samples: int = 150, min_workshop_samples: int = 30
    ) -> None:
        self.min_subcat_samples = min_subcat_samples
        self.min_workshop_samples = min_workshop_samples
        self._opens_hour = 10
        self._markdown_hour = 21
        self._sku_to_group = {}
        self._subcat_weekend_curves = {}
        self._subcat_curves = {}
        self._workshop_curves = {}
        self._branch_curve = tuple((h - 10) / 11.0 for h in _HOURS)
        self._sample_counts = {}

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit cumulative W(h) curves strictly on clean days <= train_end_date."""
        self._opens_hour = _parse_hour(dataset.branch.opens_at, 10)
        self._markdown_hour = _parse_hour(dataset.branch.markdown_at, 21)
        self._sku_to_group = {
            sku.sku_id: (sku.workshop_id, sku.subcat)
            for sku in dataset.skus.values()
        }
        by_subcat_wk: dict[tuple[str, str, bool], list[tuple[float, int]]] = (
            defaultdict(list)
        )
        by_subcat: dict[tuple[str, str], list[tuple[float, int]]] = defaultdict(list)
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
            cal = dataset.calendar.get(fact.date)
            is_wk = cal.is_weekend if cal is not None else (fact.date.weekday() >= 5)
            by_subcat_wk[(sku.workshop_id, sku.subcat, is_wk)].append(sample)
            by_subcat[(sku.workshop_id, sku.subcat)].append(sample)
            by_workshop[sku.workshop_id].append(sample)
            all_clean.append(sample)

        kw = {"opens_hour": self._opens_hour, "markdown_hour": self._markdown_hour}
        self._branch_curve = _fit_curve_from_order_stats(all_clean, **kw)
        self._workshop_curves = {
            ws: _fit_curve_from_order_stats(rows, **kw)
            for ws, rows in by_workshop.items()
            if len(rows) >= self.min_workshop_samples
        }
        self._subcat_curves = {
            sc: _fit_curve_from_order_stats(rows, **kw)
            for sc, rows in by_subcat.items()
            if len(rows) >= self.min_subcat_samples
        }
        self._subcat_weekend_curves = {
            wk: _fit_curve_from_order_stats(rows, **kw)
            for wk, rows in by_subcat_wk.items()
            if len(rows) >= self.min_subcat_samples
        }
        self._sample_counts = {
            **{("workshop", ws): len(r) for ws, r in by_workshop.items()},
            **{
                ("subcat", f"{ws}:{sc}"): len(r)
                for (ws, sc), r in by_subcat.items()
            },
        }


class HourlyReceiptsProfileEstimator(_BaseProfileMixin):
    """Estimates W(h) directly from hourly receipt aggregates (1C prod mode)."""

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
        self._opens_hour = 10
        self._markdown_hour = 21
        self._sku_to_group = {}
        self._subcat_weekend_curves = {}
        self._subcat_curves = {}
        self._workshop_curves = {}
        self._branch_curve = tuple((h - 10) / 11.0 for h in _HOURS)
        self._sample_counts = {}

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit W(h) from hourly daytime sales on clean days <= train_end_date."""
        self._opens_hour = _parse_hour(dataset.branch.opens_at, 10)
        self._markdown_hour = _parse_hour(dataset.branch.markdown_at, 21)
        span = max(1, self._markdown_hour - self._opens_hour)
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

        wk_bins: dict[tuple[str, str, bool], list[float]] = defaultdict(
            lambda: [0.0] * span
        )
        wk_days: dict[tuple[str, str, bool], set[tuple[dt.date, str]]] = defaultdict(
            set
        )
        subcat_bins: dict[tuple[str, str], list[float]] = defaultdict(
            lambda: [0.0] * span
        )
        subcat_days: dict[tuple[str, str], set[tuple[dt.date, str]]] = defaultdict(set)
        ws_bins: dict[str, list[float]] = defaultdict(lambda: [0.0] * span)
        branch_bins = [0.0] * span

        for day, hour, sku_id, qty in self.hourly_records:
            if (day, sku_id) not in clean_keys or not (
                self._opens_hour <= hour < self._markdown_hour
            ):
                continue
            sku = dataset.skus.get(sku_id)
            if sku is None:
                continue
            cal = dataset.calendar.get(day)
            is_wk = cal.is_weekend if cal is not None else (day.weekday() >= 5)
            b_idx = hour - self._opens_hour
            sc_key = (sku.workshop_id, sku.subcat)
            wk_key = (sku.workshop_id, sku.subcat, is_wk)
            wk_bins[wk_key][b_idx] += qty
            wk_days[wk_key].add((day, sku_id))
            subcat_bins[sc_key][b_idx] += qty
            subcat_days[sc_key].add((day, sku_id))
            ws_bins[sku.workshop_id][b_idx] += qty
            branch_bins[b_idx] += qty

        def to_cdf(bins: list[float]) -> tuple[float, ...]:
            tot = sum(bins)
            if tot <= 0.0:
                return tuple(i / span for i in range(span + 1))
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
        self._subcat_weekend_curves = {
            wk: to_cdf(b)
            for wk, b in wk_bins.items()
            if len(wk_days[wk]) >= self.min_cell_samples
        }
        self._sample_counts = {
            **{("workshop", ws): int(sum(b)) for ws, b in ws_bins.items()},
            **{
                ("subcat", f"{ws}:{sc}"): len(subcat_days[(ws, sc)])
                for (ws, sc) in subcat_bins
            },
        }
