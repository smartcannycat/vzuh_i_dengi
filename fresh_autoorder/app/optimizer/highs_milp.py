"""Joint store-day HiGHS MILP optimizer minimizing expected Newsvendor loss."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from app.domain.economics import kopecks_to_rub_str


@dataclass(frozen=True)
class SkuOptimizationInput:
    """Single-SKU economics, constraints, and K scenario demands for MILP."""

    sku_id: str
    workshop_id: str
    cu_kopecks: int
    co_kopecks: int
    cost_kopecks: int
    pack_size: int
    display_min_qty: int
    guardrail_max_qty: int
    unit_volume: float
    quantile_demands: tuple[float, ...]
    same_dow_mean_4w: float


@dataclass(frozen=True)
class SolverOutcome:
    """Result of MILP / Fallback optimization for one store-day."""

    status: str
    fallback_level: int
    packs_by_sku: dict[str, int]
    quantities_by_sku: dict[str, int]
    expected_nv_loss_kopecks: int
    expected_nv_loss_rub: str
    guardrail_flags: dict[str, str]
    shelf_allocated_vol: float
    mov_satisfied_by_workshop: dict[str, bool] = field(default_factory=dict)


def _expected_loss_kopecks(
    item: SkuOptimizationInput, qty_units: int
) -> float:
    k_len = max(1, len(item.quantile_demands))
    loss = 0.0
    for d_k in item.quantile_demands:
        loss += item.cu_kopecks * max(d_k - qty_units, 0.0)
        loss += item.co_kopecks * max(qty_units - d_k, 0.0)
    return loss / k_len


def _compute_bounds(
    item: SkuOptimizationInput, *, relax_display: bool
) -> tuple[int, int]:
    pack = max(1, item.pack_size)
    lb = 0 if relax_display else math.ceil(max(0, item.display_min_qty) / pack)
    ub_raw = max(0, item.guardrail_max_qty) // pack
    ub = max(lb, ub_raw)
    return lb, ub


def _build_guardrail_flags(
    items: Sequence[SkuOptimizationInput],
    quantities: Mapping[str, int],
    alert_pct: float = 0.40,
) -> dict[str, str]:
    flags: dict[str, str] = {}
    for item in items:
        qty = quantities[item.sku_id]
        base = item.same_dow_mean_4w
        if base > 0.5 and abs(qty - base) / base > alert_pct:
            flags[item.sku_id] = "MANUAL_REVIEW_REQUIRED"
        else:
            flags[item.sku_id] = "NORMAL"
    return flags


class HighsMilpSolver:
    """Solves joint store-day Newsvendor MILP via SciPy HiGHS or exact SAA fallback."""

    def __init__(
        self,
        *,
        timeout_sec: float = 3.0,
        guardrail_alert_pct: float = 0.40,
        use_scipy_if_available: bool = True,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.guardrail_alert_pct = guardrail_alert_pct
        self.use_scipy_if_available = use_scipy_if_available

    def solve(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None = None,
        mov_kopecks_by_workshop: Mapping[str, int] | None = None,
        relax_soft_constraints: bool = False,
    ) -> SolverOutcome:
        """Solve integer box allocation m_i >= 0 under shelf and MOV limits."""
        if not items:
            return SolverOutcome(
                status="OPTIMAL_MILP",
                fallback_level=1,
                packs_by_sku={},
                quantities_by_sku={},
                expected_nv_loss_kopecks=0,
                expected_nv_loss_rub="0.00",
                guardrail_flags={},
                shelf_allocated_vol=0.0,
                mov_satisfied_by_workshop={},
            )

        mov_map = dict(mov_kopecks_by_workshop or {})
        if self.use_scipy_if_available:
            try:
                from scipy import sparse  # type: ignore[import-not-found]
                from scipy.optimize import (  # type: ignore[import-not-found]
                    Bounds,
                    LinearConstraint,
                    milp,
                )

                return self._solve_scipy_highs(
                    items,
                    shelf_capacity_vol=shelf_capacity_vol,
                    mov_map=mov_map,
                    relax_soft_constraints=relax_soft_constraints,
                    sparse=sparse,
                    milp=milp,
                    LinearConstraint=LinearConstraint,
                    Bounds=Bounds,
                )
            except ImportError:
                pass

        return self._solve_discrete_saa(
            items,
            shelf_capacity_vol=shelf_capacity_vol,
            mov_map=mov_map,
            relax_soft_constraints=relax_soft_constraints,
        )

    def _solve_scipy_highs(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None,
        mov_map: dict[str, int],
        relax_soft_constraints: bool,
        sparse: object,
        milp: object,
        LinearConstraint: object,
        Bounds: object,
    ) -> SolverOutcome:
        n = len(items)
        k_len = len(items[0].quantile_demands)
        by_ws: dict[str, list[int]] = {}
        for i, item in enumerate(items):
            by_ws.setdefault(item.workshop_id, []).append(i)
        active_mov_ws = [
            ws_id
            for ws_id, mov_kop in mov_map.items()
            if mov_kop > 0 and ws_id in by_ws
        ]

        n_core = n + 2 * n * k_len
        n_mov = len(active_mov_ws) if relax_soft_constraints else 0
        n_disp = n if relax_soft_constraints else 0
        n_vars = n_core + (1 + n_mov + n_disp if relax_soft_constraints else 0)

        c_obj = np.zeros(n_vars, dtype=np.float64)
        lb_vec = np.zeros(n_vars, dtype=np.float64)
        ub_vec = np.full(n_vars, np.inf, dtype=np.float64)
        integrality = np.zeros(n_vars, dtype=np.int32)

        for i, item in enumerate(items):
            lo, hi = _compute_bounds(item, relax_display=relax_soft_constraints)
            lb_vec[i] = float(lo)
            ub_vec[i] = float(hi)
            integrality[i] = 1
            for k in range(k_len):
                u_idx = n + i * k_len + k
                o_idx = n + n * k_len + i * k_len + k
                c_obj[u_idx] = (item.cu_kopecks / 100.0) / k_len
                c_obj[o_idx] = (item.co_kopecks / 100.0) / k_len

        if relax_soft_constraints:
            c_obj[n_core] = 1e6  # shelf slack penalty (RUB / vol unit)
            for w_pos in range(n_mov):
                c_obj[n_core + 1 + w_pos] = 1e4  # per-workshop MOV slack (RUB)
            for i in range(n_disp):
                c_obj[n_core + 1 + n_mov + i] = 1e3  # display_min slack (RUB)

        rows: list[int] = []
        cols: list[int] = []
        data: list[float] = []
        con_lb: list[float] = []
        con_ub: list[float] = []
        r_idx = 0

        for i, item in enumerate(items):
            pack = float(max(1, item.pack_size))
            for k, d_k in enumerate(item.quantile_demands):
                u_idx = n + i * k_len + k
                o_idx = n + n * k_len + i * k_len + k
                # u_{i,k} + pack * m_i >= d_k
                rows.extend([r_idx, r_idx])
                cols.extend([u_idx, i])
                data.extend([1.0, pack])
                con_lb.append(float(d_k))
                con_ub.append(np.inf)
                r_idx += 1
                # o_{i,k} - pack * m_i >= -d_k
                rows.extend([r_idx, r_idx])
                cols.extend([o_idx, i])
                data.extend([1.0, -pack])
                con_lb.append(-float(d_k))
                con_ub.append(np.inf)
                r_idx += 1

        if shelf_capacity_vol is not None:
            for i, item in enumerate(items):
                pack = float(max(1, item.pack_size))
                rows.append(r_idx)
                cols.append(i)
                data.append(pack * item.unit_volume)
            if relax_soft_constraints:
                rows.append(r_idx)
                cols.append(n_core)
                data.append(-1.0)
            con_lb.append(-np.inf)
            con_ub.append(float(shelf_capacity_vol))
            r_idx += 1

        if relax_soft_constraints:
            for i, item in enumerate(items):
                if item.display_min_qty <= 0:
                    continue
                pack = float(max(1, item.pack_size))
                disp_slack_idx = n_core + 1 + n_mov + i
                rows.extend([r_idx, r_idx])
                cols.extend([i, disp_slack_idx])
                data.extend([pack, 1.0])
                con_lb.append(float(item.display_min_qty))
                con_ub.append(np.inf)
                r_idx += 1

        for w_pos, ws_id in enumerate(active_mov_ws):
            mov_kop = mov_map[ws_id]
            idxs = by_ws[ws_id]
            max_cost = sum(
                _compute_bounds(items[i], relax_display=relax_soft_constraints)[1]
                * max(1, items[i].pack_size)
                * items[i].cost_kopecks
                for i in idxs
            )
            if not relax_soft_constraints and max_cost < mov_kop:
                return self._infeasible_outcome(items, mov_map)
            for i in idxs:
                pack = float(max(1, items[i].pack_size))
                rows.append(r_idx)
                cols.append(i)
                data.append(pack * (items[i].cost_kopecks / 100.0))
            if relax_soft_constraints:
                rows.append(r_idx)
                cols.append(n_core + 1 + w_pos)
                data.append(1.0)
            con_lb.append(mov_kop / 100.0)
            con_ub.append(np.inf)
            r_idx += 1

        mat = sparse.csc_matrix(  # type: ignore[attr-defined]
            (data, (rows, cols)), shape=(r_idx, n_vars)
        )
        res = milp(  # type: ignore[operator]
            c=c_obj,
            integrality=integrality,
            bounds=Bounds(lb_vec, ub_vec),  # type: ignore[operator]
            constraints=LinearConstraint(mat, con_lb, con_ub),  # type: ignore[operator]
            options={"time_limit": self.timeout_sec},
        )
        if not res.success or res.x is None:
            return self._infeasible_outcome(items, mov_map)

        packs = {
            item.sku_id: int(round(res.x[i]))
            for i, item in enumerate(items)
        }
        return self._finalize_outcome(
            items,
            packs,
            status="RELAXED_MILP" if relax_soft_constraints else "OPTIMAL_MILP",
            fallback_level=2 if relax_soft_constraints else 1,
            mov_map=mov_map,
        )

    def _solve_discrete_saa(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None,
        mov_map: dict[str, int],
        relax_soft_constraints: bool,
    ) -> SolverOutcome:
        bounds = {
            item.sku_id: _compute_bounds(item, relax_display=relax_soft_constraints)
            for item in items
        }
        # Check hard geometric shelf feasibility on lower bounds.
        min_vol = sum(
            bounds[item.sku_id][0] * max(1, item.pack_size) * item.unit_volume
            for item in items
        )
        if (
            not relax_soft_constraints
            and shelf_capacity_vol is not None
            and min_vol > shelf_capacity_vol + 1e-9
        ):
            return self._infeasible_outcome(items, mov_map)

        # Pick unconstrained discrete SAA optimum m_i in [lb, ub].
        packs: dict[str, int] = {}
        for item in items:
            lo, hi = bounds[item.sku_id]
            pack = max(1, item.pack_size)
            best_m = lo
            best_loss = _expected_loss_kopecks(item, lo * pack)
            for m in range(lo + 1, hi + 1):
                cur_loss = _expected_loss_kopecks(item, m * pack)
                if cur_loss < best_loss:
                    best_loss = cur_loss
                    best_m = m
            packs[item.sku_id] = best_m

        item_by_id = {item.sku_id: item for item in items}
        # Enforce shelf capacity by reducing SKUs with lowest loss-per-volume penalty.
        if shelf_capacity_vol is not None:
            cur_vol = sum(
                packs[sid]
                * max(1, item_by_id[sid].pack_size)
                * item_by_id[sid].unit_volume
                for sid in packs
            )
            while cur_vol > shelf_capacity_vol + 1e-9:
                best_sid: str | None = None
                best_penalty = float("inf")
                for item in items:
                    sid = item.sku_id
                    lo, _ = bounds[sid]
                    if packs[sid] <= lo:
                        continue
                    pack = max(1, item.pack_size)
                    vol_step = max(1e-9, pack * item.unit_volume)
                    delta = _expected_loss_kopecks(
                        item, (packs[sid] - 1) * pack
                    ) - _expected_loss_kopecks(item, packs[sid] * pack)
                    score = delta / vol_step
                    if score < best_penalty:
                        best_penalty = score
                        best_sid = sid
                if best_sid is None:
                    break
                packs[best_sid] -= 1
                step_v = (
                    max(1, item_by_id[best_sid].pack_size)
                    * item_by_id[best_sid].unit_volume
                )
                cur_vol -= step_v

        # Enforce per-workshop MOV by adding boxes with lowest loss-per-kopeck.
        by_ws: dict[str, list[SkuOptimizationInput]] = {}
        for item in items:
            by_ws.setdefault(item.workshop_id, []).append(item)

        for ws_id, mov_kop in mov_map.items():
            if mov_kop <= 0 or ws_id not in by_ws:
                continue
            ws_items = by_ws[ws_id]
            cur_cost = sum(
                packs[it.sku_id] * max(1, it.pack_size) * it.cost_kopecks
                for it in ws_items
            )
            while cur_cost < mov_kop:
                cur_vol = sum(
                    packs[it.sku_id] * max(1, it.pack_size) * it.unit_volume
                    for it in items
                )
                best_it: SkuOptimizationInput | None = None
                best_score = float("inf")
                for it in ws_items:
                    _, hi = bounds[it.sku_id]
                    if packs[it.sku_id] >= hi:
                        continue
                    pack = max(1, it.pack_size)
                    add_vol = pack * it.unit_volume
                    if (
                        not relax_soft_constraints
                        and shelf_capacity_vol is not None
                        and cur_vol + add_vol > shelf_capacity_vol + 1e-9
                    ):
                        continue
                    delta = _expected_loss_kopecks(
                        it, (packs[it.sku_id] + 1) * pack
                    ) - _expected_loss_kopecks(it, packs[it.sku_id] * pack)
                    score = delta / max(1, pack * it.cost_kopecks)
                    if score < best_score:
                        best_score = score
                        best_it = it
                if best_it is None:
                    if not relax_soft_constraints:
                        return self._infeasible_outcome(items, mov_map)
                    break
                packs[best_it.sku_id] += 1
                cur_cost += max(1, best_it.pack_size) * best_it.cost_kopecks

        return self._finalize_outcome(
            items,
            packs,
            status="RELAXED_MILP" if relax_soft_constraints else "OPTIMAL_MILP",
            fallback_level=2 if relax_soft_constraints else 1,
            mov_map=mov_map,
        )

    def _infeasible_outcome(
        self, items: Sequence[SkuOptimizationInput], mov_map: Mapping[str, int]
    ) -> SolverOutcome:
        return SolverOutcome(
            status="INFEASIBLE",
            fallback_level=1,
            packs_by_sku={it.sku_id: 0 for it in items},
            quantities_by_sku={it.sku_id: 0 for it in items},
            expected_nv_loss_kopecks=0,
            expected_nv_loss_rub="0.00",
            guardrail_flags={it.sku_id: "NORMAL" for it in items},
            shelf_allocated_vol=0.0,
            mov_satisfied_by_workshop={ws: False for ws in mov_map},
        )

    def _finalize_outcome(
        self,
        items: Sequence[SkuOptimizationInput],
        packs: dict[str, int],
        *,
        status: str,
        fallback_level: int,
        mov_map: Mapping[str, int],
    ) -> SolverOutcome:
        quantities = {
            it.sku_id: packs[it.sku_id] * max(1, it.pack_size) for it in items
        }
        loss_kop = int(
            round(
                sum(
                    _expected_loss_kopecks(it, quantities[it.sku_id]) for it in items
                )
            )
        )
        shelf_vol = round(
            sum(quantities[it.sku_id] * it.unit_volume for it in items), 4
        )
        ws_costs: dict[str, int] = {}
        for it in items:
            ws_costs[it.workshop_id] = (
                ws_costs.get(it.workshop_id, 0)
                + quantities[it.sku_id] * it.cost_kopecks
            )
        mov_ok = {
            ws: ws_costs.get(ws, 0) >= mov for ws, mov in mov_map.items() if mov > 0
        }
        return SolverOutcome(
            status=status,
            fallback_level=fallback_level,
            packs_by_sku=packs,
            quantities_by_sku=quantities,
            expected_nv_loss_kopecks=loss_kop,
            expected_nv_loss_rub=kopecks_to_rub_str(loss_kop),
            guardrail_flags=_build_guardrail_flags(
                items, quantities, alert_pct=self.guardrail_alert_pct
            ),
            shelf_allocated_vol=shelf_vol,
            mov_satisfied_by_workshop=mov_ok,
        )
