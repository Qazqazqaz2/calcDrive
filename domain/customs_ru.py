"""
Расчёт таможенных платежей РФ / ЕАЭС.
Константы и таблицы — в `config/customs_formulas.yaml` (см. `core.customs_formulas`).
"""

from __future__ import annotations

from typing import Any, Literal

from core.customs_formulas import get_customs_formulas

AgeCategory = Literal["u3", "3to5", "5to7", "o7"]


def calculate_customs_fees(taxable_value_rub: float) -> float:
    x = float(taxable_value_rub)
    sec = get_customs_formulas().customs_fees
    for band in sec.bands:
        if x <= band.max_rub:
            return float(band.fee)
    return float(sec.over_max_fee)


def calculate_ets_duty_physical(
    taxable_value_rub: float,
    volume_cm3: int,
    age_category: str,
    engine_type: str,
    eur_rub: float,
) -> float:
    cfg = get_customs_formulas()
    vol = int(volume_cm3)
    if engine_type == "electric":
        vol = 0

    value_eur = taxable_value_rub / eur_rub

    if age_category == "u3":
        for band in cfg.ets_physical_u3.bands:
            if value_eur < band.max_eur:
                pct = band.percent / 100.0
                from_pct = taxable_value_rub * pct
                from_min = band.min_eur_per_cm3 * vol * eur_rub
                return max(from_pct, from_min)
        return 0.0

    if vol == 0:
        return taxable_value_rub * cfg.ets_physical_electric.duty_percent_over_3_years

    rates = cfg.ets_physical_eur_per_cm3[age_category]
    breakpoints = cfg.ets_physical_volume_cc_breakpoints
    idx = 0
    for i, bp in enumerate(breakpoints):
        if vol <= bp:
            idx = i
            break
    rate = rates[idx] if idx < len(rates) else rates[-1]
    return rate * vol * eur_rub


def _pick_legal_band(
    volume_cc: int, bands: list[tuple[int, int, float, float]]
) -> tuple[float, float]:
    v = int(volume_cc)
    for lo, hi, pct, eur_cm3 in bands:
        if lo <= v <= hi:
            return pct, eur_cm3
    return bands[-1][2], bands[-1][3]


def _rows_to_bands(rows: list[list[Any]]) -> list[tuple[int, int, float, float]]:
    out: list[tuple[int, int, float, float]] = []
    for r in rows:
        out.append((int(r[0]), int(r[1]), float(r[2]), float(r[3])))
    return out


def calculate_duty_legal(
    taxable_value_rub: float,
    volume_cm3: int,
    age_category: str,
    engine_type: str,
    eur_rub: float,
) -> float:
    vol = max(int(volume_cm3), 0)
    et = "diesel" if engine_type == "diesel" else "petrol"
    ld = get_customs_formulas().legal_duty[et]
    rows = ld[age_category]
    bands = _rows_to_bands(rows)
    pct, em = _pick_legal_band(vol, bands)
    from_pct = taxable_value_rub * pct
    from_min = em * vol * eur_rub
    return max(from_pct, from_min)


def calculate_recycling_fee(
    vehicle_type: str,
    engine_volume_cc: int,
    power_hp: int,
    age_category: str,
    engine_type: str,
    client_type: str,
) -> float:
    cfg = get_customs_formulas().recycling
    hp = max(int(power_hp), 0)
    is_new = age_category == "u3"
    phys = cfg.physical
    vm = cfg.vehicle_multipliers

    if client_type == "physical":
        if engine_type == "electric" and hp <= phys.luxury_hp_electric:
            return float(phys.fixed_new_rub if is_new else phys.fixed_old_rub)
        if engine_type in ("hybrid_parallel", "hybrid_series") and hp <= phys.luxury_hp_hybrid:
            return float(phys.fixed_new_rub if is_new else phys.fixed_old_rub)
        if engine_type not in ("electric", "hybrid_parallel", "hybrid_series") and hp <= phys.luxury_hp_ice:
            return float(phys.fixed_new_rub if is_new else phys.fixed_old_rub)

    coeff: float
    if engine_type == "electric":
        coeff = cfg.electric_legal_over_500_coeff
        for row in cfg.electric_legal_hp:
            if hp <= row.max_hp:
                coeff = row.coeff_new if is_new else row.coeff_old
                break
    else:
        coeff = cfg.ice_legal_over_350.base_coeff
        for row in cfg.ice_legal_hp:
            if hp <= row.max_hp:
                coeff = row.coeff_new if is_new else row.coeff_old
                break
        else:
            o = cfg.ice_legal_over_350
            coeff = o.base_coeff + max(0, hp - 350) * o.per_hp_above_350

    if vehicle_type == "motorcycle":
        coeff *= (
            vm.motorcycle_physical if client_type == "physical" else vm.motorcycle_legal
        )
    if vehicle_type == "pickup" and client_type != "physical":
        coeff *= vm.pickup_legal

    return round(cfg.base_rub * coeff, 2)
