"""Tare weight & remaining-filament calculation engine.

Pure functions — no DB, no I/O. This keeps the maths trivially testable and
lets the inventory manager compose them.
"""

from __future__ import annotations

from typing import Optional

from config import DEFAULT_TARE_WEIGHT_G


# Known brand tare weights (grams). Override per-spool if you have a scale.
BRAND_TARE_WEIGHTS: dict[str, float] = {
    "esun": 220.0,      # eSUN plastic spools
    "esun-cardboard": 170.0,
    "polymaker": 200.0,
    "bambu": 200.0,
    "prusament": 200.0,
    "hatchbox": 200.0,
}


def resolve_tare_weight(
    brand: Optional[str] = None,
    explicit_tare: Optional[float] = None,
) -> float:
    """Return the best tare weight to use for a spool.

    Priority: explicit value > brand lookup > default 200 g.
    """
    try:
        tare = float(explicit_tare) if explicit_tare is not None else None
    except (TypeError, ValueError):
        tare = None
    if tare is not None and tare > 0:
        return tare
    if brand:
        key = brand.strip().lower()
        if key in BRAND_TARE_WEIGHTS:
            return BRAND_TARE_WEIGHTS[key]
    return DEFAULT_TARE_WEIGHT_G


def remaining_from_gross(
    current_gross_g: float,
    empty_spool_weight_g: float,
) -> float:
    """Remaining filament = current gross weight − empty spool tare.

    Never returns negative; a near-empty spool reports 0.
    """
    remaining = current_gross_g - empty_spool_weight_g
    return round(max(0.0, remaining), 2)


def apply_deduction(
    current_net_weight_g: float,
    weight_used_g: float,
) -> float:
    """Subtract a print-job weight from the current net weight.

    Clamped to 0 so we never store negative filament.
    """
    new_weight = current_net_weight_g - weight_used_g
    return round(max(0.0, new_weight), 2)


def is_spool_empty(current_net_weight_g: float, threshold_g: float = 5.0) -> bool:
    """True when remaining filament is below the given threshold."""
    return current_net_weight_g <= threshold_g


def percent_remaining(
    current_net_weight_g: float,
    initial_net_weight_g: float,
) -> float:
    """Percentage of filament left (0–100), rounded to 1 decimal place."""
    if initial_net_weight_g <= 0:
        return 0.0
    pct = (current_net_weight_g / initial_net_weight_g) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)