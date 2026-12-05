"""Pure Newsvendor economics in exact integer kopecks, Decimal, and LT_safe."""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from app.core.errors import EconomicsValidationError
from app.domain.entities import EconomicsSnapshot, MarkdownPolicyMode, SkuEconomics


def rub_to_kopecks(amount_rub: float | Decimal | str) -> int:
    """Convert RUB amount to exact integer kopecks using half-up rounding."""
    dec = amount_rub if isinstance(amount_rub, Decimal) else Decimal(str(amount_rub))
    if dec < 0:
        raise EconomicsValidationError(
            f"Monetary amount must be nonnegative, got {amount_rub}"
        )
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def kopecks_to_rub_str(kopecks: int) -> str:
    """Format integer kopecks as a fixed two-decimal RUB string."""
    sign = "-" if kopecks < 0 else ""
    whole, frac = divmod(abs(kopecks), 100)
    return f"{sign}{whole}.{frac:02d}"


def half_price_kopecks_round_up(price_kopecks: int) -> int:
    """Apply 50% evening markdown rounding half-kopeck up: (p + 1) // 2."""
    if price_kopecks < 0:
        raise EconomicsValidationError(
            f"price_kopecks must be nonnegative, got {price_kopecks}"
        )
    return (price_kopecks + 1) // 2


def compute_lt_safe(lead_time_days: int, cut_off_time: str, closes_at: str) -> int:
    """Return safe lag shift in days so features never peek into unclosed days."""
    if lead_time_days < 1:
        raise EconomicsValidationError(
            f"lead_time_days must be >= 1, got {lead_time_days}"
        )
    if cut_off_time < closes_at:
        return lead_time_days + 1
    return lead_time_days


def compute_newsvendor_loss_kopecks(
    demand: int,
    order_qty: int,
    cu_kopecks: int,
    co_kopecks: int,
) -> int:
    """Compute exact asymmetric single-period Newsvendor loss in integer kopecks."""
    underage = max(demand - order_qty, 0)
    overage = max(order_qty - demand, 0)
    return cu_kopecks * underage + co_kopecks * overage


def compute_sku_economics(
    sku: SkuEconomics,
    *,
    mode: MarkdownPolicyMode = MarkdownPolicyMode.EFFECTIVE_MARKDOWN_PENALTY,
    alpha_md: float = 0.35,
    no_evening_discount_day: bool = False,
    goodwill_override_kopecks: int | None = None,
    cu_multiplier: float = 1.0,
    cap_ratio: float = 0.65,
    enforce_quantile_bounds: bool = True,
) -> EconomicsSnapshot:
    """Compute Cu, Co, salvage, critical quantile q*, and integer kopeck prices."""
    p_kop = sku.price_kopecks
    c_kop = sku.cost_kopecks
    if p_kop <= 0 or c_kop <= 0 or p_kop <= c_kop:
        raise EconomicsValidationError(
            f"{sku.sku_id}: invalid price_kopecks={p_kop}, cost_kopecks={c_kop} "
            "(expected p > c > 0)"
        )
    if cu_multiplier <= 0.0:
        raise EconomicsValidationError(
            f"{sku.sku_id}: cu_multiplier must be > 0, got {cu_multiplier}"
        )

    g_kop = (
        sku.goodwill_penalty_kopecks
        if goodwill_override_kopecks is None
        else goodwill_override_kopecks
    )
    if g_kop < 0:
        raise EconomicsValidationError(
            f"{sku.sku_id}: goodwill_penalty_kopecks must be >= 0, got {g_kop}"
        )

    cu_dec = Decimal(p_kop - c_kop) * Decimal(str(cu_multiplier)) + Decimal(g_kop)
    cu_kopecks = int(cu_dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    discountable = sku.evening_discount_50 and not no_evening_discount_day

    if mode == MarkdownPolicyMode.EFFECTIVE_MARKDOWN_PENALTY:
        if not (0.0 < alpha_md <= 1.0):
            raise EconomicsValidationError(
                f"alpha_md must be in (0, 1], got {alpha_md}"
            )
        if discountable:
            co_dec = Decimal(c_kop) * Decimal(str(alpha_md))
            co_kopecks = int(co_dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            salvage_kopecks = c_kop - co_kopecks
        else:
            co_kopecks = c_kop
            salvage_kopecks = 0
    elif mode == MarkdownPolicyMode.SINGLE_STAGE_SALVAGE:
        if discountable:
            keep_frac = Decimal(10000 - sku.markdown_discount_bps) / Decimal(10000)
            prob_frac = Decimal(sku.markdown_sell_prob_bps) / Decimal(10000)
            salvage_dec = Decimal(p_kop) * keep_frac * prob_frac
            salvage_kopecks = int(
                salvage_dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            )
        else:
            salvage_kopecks = 0
        co_kopecks = c_kop - salvage_kopecks
    elif mode == MarkdownPolicyMode.TWO_STAGE_CLEARANCE:
        if not (0.0 <= cap_ratio < 1.0):
            raise EconomicsValidationError(
                f"cap_ratio must be in [0, 1), got {cap_ratio}"
            )
        if discountable:
            keep_frac = Decimal(10000 - sku.markdown_discount_bps) / Decimal(10000)
            prob_frac = Decimal(sku.markdown_sell_prob_bps) / Decimal(10000)
            p2_eff = min(
                Decimal(p_kop) * keep_frac, Decimal(c_kop) * Decimal(str(cap_ratio))
            )
            salvage_dec = p2_eff * prob_frac
            salvage_kopecks = int(
                salvage_dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            )
        else:
            salvage_kopecks = 0
        co_kopecks = c_kop - salvage_kopecks
    else:
        raise EconomicsValidationError(f"Unsupported markdown policy mode: {mode}")

    if cu_kopecks <= 0 or co_kopecks <= 0:
        raise EconomicsValidationError(
            f"{sku.sku_id}: non-positive Newsvendor cost Cu={cu_kopecks} kop, "
            f"Co={co_kopecks} kop (mode={mode.value})"
        )

    q_star = float(Decimal(cu_kopecks) / Decimal(cu_kopecks + co_kopecks))
    if enforce_quantile_bounds and not (0.05 <= q_star <= 0.98):
        raise EconomicsValidationError(
            f"{sku.sku_id}: critical quantile q*={q_star:.4f} outside [0.05, 0.98]"
        )

    md_kopecks = half_price_kopecks_round_up(p_kop) if discountable else p_kop
    return EconomicsSnapshot(
        sku_id=sku.sku_id,
        workshop_id=sku.workshop_id,
        discountable=discountable,
        price_kopecks=p_kop,
        cost_kopecks=c_kop,
        markdown_price_kopecks=md_kopecks,
        cu_kopecks=cu_kopecks,
        co_kopecks=co_kopecks,
        salvage_kopecks=salvage_kopecks,
        cu_rub=kopecks_to_rub_str(cu_kopecks),
        co_rub=kopecks_to_rub_str(co_kopecks),
        salvage_rub=kopecks_to_rub_str(salvage_kopecks),
        critical_quantile=round(q_star, 6),
    )


def compute_guardrail_max_qty(
    same_dow_max_4w: float,
    display_min_qty: int,
    pack_size: int,
    *,
    cold_start_mode: bool = False,
    fallback_proxy_max: float = 0.0,
    max_mult: float = 2.5,
) -> int:
    """Compute hard upper order guardrail without self-expanding outlier chase."""
    pack = max(1, pack_size)
    if not cold_start_mode and same_dow_max_4w > 0.0:
        base_ref = same_dow_max_4w
    else:
        base_ref = max(same_dow_max_4w, fallback_proxy_max, 2.0)
    return max(
        int(math.floor(max_mult * base_ref)),
        max(0, display_min_qty) + 2 * pack,
        2 * pack,
    )
