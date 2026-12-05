"""Six blocking Data Quality Gates (DQ-01 .. DQ-06) before ML and MILP."""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from collections.abc import Collection

from app.core.errors import EconomicsValidationError, LeakageAttemptError
from app.domain.economics import compute_sku_economics
from app.domain.entities import CanonicalDataset, DQGateResult, DQReport

FORBIDDEN_COLUMNS: frozenset[str] = frozenset(
    {
        "actual_apparent_temp_max",
        "actual_precip_sum",
        "actual_wind_max",
        "actual_ice_snow_flag",
        "true_full_price_demand",
        "true_markdown_demand",
        "lost_sales_qty",
        "lost_margin_rub",
        "latent_traffic_shock",
        "md_penalty_loss_rub",
        "total_newsvendor_loss_rub",
        "oracle_newsvendor_loss_rub",
    }
)

DEFAULT_ALLOWED_WRITEOFF_REASONS: frozenset[str] = frozenset(
    {"EXPIRED", "05 Списание TO GO", "21 ТСП фабрика"}
)


class DataQualityGateEngine:
    """Evaluates DQ-01..DQ-06 on a canonicalized CanonicalDataset."""

    def __init__(
        self,
        *,
        allowed_writeoff_reasons: Collection[str] = DEFAULT_ALLOWED_WRITEOFF_REASONS,
        balance_tolerance: float = 0.02,
        max_invalid_ratio_per_day: float = 0.10,
        raise_on_leakage: bool = True,
    ) -> None:
        self.allowed_writeoff_reasons = frozenset(allowed_writeoff_reasons)
        self.balance_tolerance = balance_tolerance
        self.max_invalid_ratio_per_day = max_invalid_ratio_per_day
        self.raise_on_leakage = raise_on_leakage

    def validate(
        self,
        dataset: CanonicalDataset,
        *,
        extra_columns: Collection[str] = (),
    ) -> DQReport:
        """Run all six Data Quality Gates and return a structured report."""
        dq3 = self._gate_03_leakage(dataset, extra_columns=extra_columns)
        dq1, inv_dq1, block_dq1 = self._gate_01_material_balance(dataset)
        dq2, blocked_skus = self._gate_02_economics(dataset)
        dq4, inv_dq4 = self._gate_04_writeoff_reasons(dataset)
        dq5, relaxed_milp = self._gate_05_shelf_geometry(dataset)
        dq6, inv_dq6, block_dq6 = self._gate_06_panel_continuity(dataset)
        return DQReport(
            gates=(dq1, dq2, dq3, dq4, dq5, dq6),
            invalid_target_keys=inv_dq1 | inv_dq4 | inv_dq6,
            blocked_sku_ids=blocked_skus,
            requires_relaxed_milp=relaxed_milp,
            block_training=(block_dq1 or block_dq6),
        )

    def _gate_01_material_balance(
        self, dataset: CanonicalDataset
    ) -> tuple[DQGateResult, frozenset[tuple[dt.date, str]], bool]:
        total_by_day: dict[dt.date, int] = defaultdict(int)
        bad_by_day: dict[dt.date, int] = defaultdict(int)
        invalid_keys: set[tuple[dt.date, str]] = set()
        sample_keys: list[str] = []

        for fact in dataset.facts:
            total_by_day[fact.date] += 1
            mass_out = (
                fact.qty_sold_daytime + fact.qty_markdown_50 + fact.qty_writeoff
            )
            diff = abs(mass_out - fact.qty_received)
            limit = self.balance_tolerance * max(1, fact.qty_received)
            if diff > limit:
                bad_by_day[fact.date] += 1
                invalid_keys.add((fact.date, fact.sku_id))
                if len(sample_keys) < 10:
                    sample_keys.append(f"{fact.date.isoformat()}:{fact.sku_id}")

        n_rows = max(1, len(dataset.facts))
        failed_cnt = len(invalid_keys)
        block_train = any(
            bad_by_day[d] / total_by_day[d] > self.max_invalid_ratio_per_day
            for d in bad_by_day
        )
        passed = failed_cnt == 0
        severity = (
            "PASS" if passed else ("CRITICAL" if block_train else "WARN_ISOLATE")
        )
        action = (
            "NONE"
            if passed
            else ("BLOCK_TRAINING" if block_train else "MARKED_INVALID_TARGET")
        )
        return (
            DQGateResult(
                gate_code="DQ-01",
                passed=passed,
                severity=severity,
                failed_rows_cnt=failed_cnt,
                failed_ratio=round(failed_cnt / n_rows, 6),
                action_taken=action,
                details={"sample_keys": sample_keys} if sample_keys else {},
            ),
            frozenset(invalid_keys),
            block_train,
        )

    def _gate_02_economics(
        self, dataset: CanonicalDataset
    ) -> tuple[DQGateResult, frozenset[str]]:
        blocked: set[str] = set()
        errors: dict[str, str] = {}
        branch = dataset.branch
        for sku_id, sku in dataset.skus.items():
            try:
                compute_sku_economics(
                    sku,
                    mode=branch.markdown_policy_mode,
                    alpha_md=branch.alpha_md,
                )
            except EconomicsValidationError as exc:
                blocked.add(sku_id)
                errors[sku_id] = exc.message

        n_skus = max(1, len(dataset.skus))
        passed = not blocked
        return (
            DQGateResult(
                gate_code="DQ-02",
                passed=passed,
                severity="PASS" if passed else "ERROR_BLOCK_SKU",
                failed_rows_cnt=len(blocked),
                failed_ratio=round(len(blocked) / n_skus, 6),
                action_taken="NONE" if passed else "FALLBACK_ONLY_SKUS",
                details={"errors": errors} if errors else {},
            ),
            frozenset(blocked),
        )

    def _gate_03_leakage(
        self, dataset: CanonicalDataset, *, extra_columns: Collection[str]
    ) -> DQGateResult:
        bad_cols = sorted(
            col
            for col in extra_columns
            if col in FORBIDDEN_COLUMNS or col.startswith(("actual_", "true_"))
        )
        min_lt = min(
            (w.lead_time_days for w in dataset.branch.workshops.values()), default=1
        )
        bad_dates: list[str] = []
        for day, cal in dataset.calendar.items():
            latest_allowed = day - dt.timedelta(days=min_lt)
            if cal.forecast_issued_date > latest_allowed:
                bad_dates.append(day.isoformat())

        failed_cnt = len(bad_cols) + len(bad_dates)
        if failed_cnt > 0 and self.raise_on_leakage:
            raise LeakageAttemptError(
                "DQ-03 violation: future weather or forbidden columns detected",
                details={
                    "forbidden_columns": bad_cols,
                    "bad_forecast_dates": bad_dates,
                },
            )
        passed = failed_cnt == 0
        n_cal = max(1, len(dataset.calendar))
        return DQGateResult(
            gate_code="DQ-03",
            passed=passed,
            severity="PASS" if passed else "CRITICAL",
            failed_rows_cnt=failed_cnt,
            failed_ratio=round(failed_cnt / n_cal, 6),
            action_taken="NONE" if passed else "REJECT_BATCH",
            details={
                "forbidden_columns": bad_cols,
                "bad_forecast_dates": bad_dates,
            },
        )

    def _gate_04_writeoff_reasons(
        self, dataset: CanonicalDataset
    ) -> tuple[DQGateResult, frozenset[tuple[dt.date, str]]]:
        bad_reasons: set[str] = set()
        invalid_keys: set[tuple[dt.date, str]] = set()
        for fact in dataset.facts:
            if fact.writeoff_reason_code not in self.allowed_writeoff_reasons:
                bad_reasons.add(fact.writeoff_reason_code)
                invalid_keys.add((fact.date, fact.sku_id))
        n_rows = max(1, len(dataset.facts))
        failed_cnt = len(invalid_keys)
        passed = failed_cnt == 0
        return (
            DQGateResult(
                gate_code="DQ-04",
                passed=passed,
                severity="PASS" if passed else "WARN_ISOLATE",
                failed_rows_cnt=failed_cnt,
                failed_ratio=round(failed_cnt / n_rows, 6),
                action_taken="NONE" if passed else "ISOLATE_NON_EXPIRED_WRITEOFFS",
                details={"bad_reasons": sorted(bad_reasons)} if bad_reasons else {},
            ),
            frozenset(invalid_keys),
        )

    def _gate_05_shelf_geometry(
        self, dataset: CanonicalDataset
    ) -> tuple[DQGateResult, bool]:
        branch = dataset.branch
        bad_packs = [
            ws.workshop_id
            for ws in branch.workshops.values()
            if ws.pack_size < 1
        ]
        required_vol = 0.0
        for sku in dataset.skus.values():
            ws = branch.workshops.get(sku.workshop_id)
            pack = ws.pack_size if ws is not None else 1
            if pack >= 1 and sku.display_min_qty > 0:
                boxes = math.ceil(sku.display_min_qty / pack)
                required_vol += boxes * pack * sku.unit_volume

        shelf_violation = (
            branch.shelf_capacity_vol is not None
            and required_vol > branch.shelf_capacity_vol
        )
        failed_cnt = len(bad_packs) + (1 if shelf_violation else 0)
        passed = failed_cnt == 0
        return (
            DQGateResult(
                gate_code="DQ-05",
                passed=passed,
                severity="PASS" if passed else "CRITICAL_RELAX_MILP",
                failed_rows_cnt=failed_cnt,
                failed_ratio=1.0 if failed_cnt > 0 else 0.0,
                action_taken="NONE" if passed else "FALLBACK_LEVEL_2_SLACK",
                details={
                    "bad_pack_workshops": bad_packs,
                    "required_display_vol": round(required_vol, 4),
                    "shelf_capacity_vol": branch.shelf_capacity_vol,
                },
            ),
            not passed,
        )

    def _gate_06_panel_continuity(
        self, dataset: CanonicalDataset
    ) -> tuple[DQGateResult, frozenset[tuple[dt.date, str]], bool]:
        total_by_day: dict[dt.date, int] = defaultdict(int)
        bad_by_day: dict[dt.date, int] = defaultdict(int)
        invalid_keys: set[tuple[dt.date, str]] = set()
        missing_dates: list[str] = []

        for fact in dataset.facts:
            total_by_day[fact.date] += 1
            bad_numeric = any(
                v < 0
                for v in (
                    fact.qty_ordered,
                    fact.qty_received,
                    fact.qty_full_price,
                    fact.qty_promo,
                    fact.qty_sold_daytime,
                    fact.qty_markdown_50,
                    fact.qty_writeoff,
                )
            )
            closed_nonzero = (
                not fact.store_open or fact.op_override == "store_closed"
            ) and any(
                v != 0
                for v in (
                    fact.qty_ordered,
                    fact.qty_received,
                    fact.qty_sold_daytime,
                    fact.qty_markdown_50,
                    fact.qty_writeoff,
                )
            )
            if bad_numeric or closed_nonzero:
                bad_by_day[fact.date] += 1
                invalid_keys.add((fact.date, fact.sku_id))

        if dataset.facts and dataset.calendar:
            fact_days = {f.date for f in dataset.facts}
            min_f, max_f = min(fact_days), max(fact_days)
            for day, cal in sorted(dataset.calendar.items()):
                if (
                    min_f <= day <= max_f
                    and cal.op_override != "store_closed"
                    and day not in fact_days
                ):
                    missing_dates.append(day.isoformat())

        n_rows = max(1, len(dataset.facts))
        failed_cnt = len(invalid_keys) + len(missing_dates)
        block_train = any(
            bad_by_day[d] / total_by_day[d] > self.max_invalid_ratio_per_day
            for d in bad_by_day
        )
        passed = failed_cnt == 0
        details = {"missing_dates": missing_dates[:10]} if missing_dates else {}
        return (
            DQGateResult(
                gate_code="DQ-06",
                passed=passed,
                severity="PASS" if passed else "ERROR_CONTINUITY",
                failed_rows_cnt=failed_cnt,
                failed_ratio=round(failed_cnt / n_rows, 6),
                action_taken="NONE" if passed else "BLOCK_CORRUPTED_DAYS",
                details=details,
            ),
            frozenset(invalid_keys),
            block_train,
        )
