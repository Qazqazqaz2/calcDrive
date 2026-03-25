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
    """
    Расчёт пошлины для физлиц по актуальным ставкам 2025–2026
    """
    cfg = get_customs_formulas()
    vol = int(volume_cm3) if engine_type != "electric" else 0
    value_eur = taxable_value_rub / eur_rub

    if age_category == "u3":
        # До 3 лет — по стоимости + минимум по объёму
        for band in cfg.ets_physical_u3.bands:
            if value_eur <= band.max_eur:
                pct = band.percent / 100.0
                from_pct = taxable_value_rub * pct
                from_min = band.min_eur_per_cm3 * vol * eur_rub
                return max(from_pct, from_min)
        # Если больше последнего диапазона — используем последний
        last = cfg.ets_physical_u3.bands[-1]
        from_pct = taxable_value_rub * (last.percent / 100.0)
        from_min = last.min_eur_per_cm3 * vol * eur_rub
        return max(from_pct, from_min)

    # Старше 3 лет
    if vol == 0:
        # Электромобили > 3 лет
        return taxable_value_rub * cfg.ets_physical_electric.duty_percent_over_3_years

    # ДВС старше 3 лет — только по объёму
    if age_category == "3to5":
        rates = cfg.ets_physical_over_3.three_to_five
    else:
        rates = cfg.ets_physical_over_3.over_seven

    breakpoints = cfg.ets_physical_volume_cc_breakpoints
    idx = len(rates) - 1
    for i, bp in enumerate(breakpoints):
        if vol <= bp:
            idx = i
            break

    rate_eur_cm3 = rates[idx]
    return round(rate_eur_cm3 * vol * eur_rub, 2)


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
    vehicle_type: str | None = None,
) -> float:
    vol = max(int(volume_cm3), 0)

    # Пикапы: отдельные правила (таблица из ТЗ) по возрасту/объёму.
    # Применяем независимо от типа топлива (иначе пикапы "бензин" уезжают в общие YAML-таблицы).
    if vehicle_type == "pickup" and age_category in ("3to5", "5to7", "o7"):
        # Диапазоны объёма: <=2500, 2500..2800, >2800
        if age_category == "3to5":
            pct = 0.10 if vol <= 2500 else 0.15
            em = 0.0
            return max(taxable_value_rub * pct, em * vol * eur_rub)
        if age_category == "5to7":
            if vol <= 2500:
                pct = 0.10
                em = 0.13
            else:
                pct = 0.15
                em = 0.0
            return max(taxable_value_rub * pct, em * vol * eur_rub)
        # age_category == "o7"
        return round(1.0 * vol * eur_rub, 2)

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
    """Утильсбор 2026. Пикапы юр.лиц — отдельный конфиг, всё остальное — по старым правилам."""
    cfg = get_customs_formulas().recycling
    hp = max(int(power_hp), 0)
    vol = max(int(engine_volume_cc), 0)
    is_new = age_category == "u3"               # до 3 лет
    is_physical = client_type.lower() == "physical"

    # ====================== ОТДЕЛЬНАЯ ЛОГИКА ДЛЯ ПИКАПОВ (юрлица) ======================
    if vehicle_type == "pickup" and not is_physical:
        pickup_cfg = cfg.pickup_legal
        coeff = pickup_cfg.u3_coeff if is_new else pickup_cfg.over3_coeff
        return round(pickup_cfg.base_rub * coeff, 2)
    # ================================================================================

    # Всё остальное (легковые авто, мотоциклы, физлица-пикапы) — по старым формулам
    # Определяем, EV/последовательный гибрид или ДВС
    is_ev_or_seq_hybrid = engine_type in ("electric", "hybrid_series")

    # Выбор нужной таблицы коэффициентов
    if is_ev_or_seq_hybrid:
        bands_key = "physical_ev_hybrid_bands" if is_physical else "legal_ev_hybrid_bands"
    else:  # ДВС
        if vol > 3000 and is_physical:
            if vol <= 3500:
                bands_key = "legal_ice_3to35_bands"
            else:
                bands_key = "legal_ice_over35_bands"
        else:
            if vol <= 2000:
                bands_key = "physical_ice_1to2_bands" if is_physical else "legal_ice_1to2_bands"
            elif vol <= 3000:
                bands_key = "physical_ice_2to3_bands" if is_physical else "legal_ice_2to3_bands"
            elif vol <= 3500:
                bands_key = "legal_ice_3to35_bands"
            else:
                bands_key = "legal_ice_over35_bands"

    bands = getattr(cfg, bands_key)

    # Находим подходящий коэффициент по мощности
    coeff = bands[-1].coeff_old
    for row in bands:
        if hp <= row.max_hp:
            coeff = row.coeff_new if is_new else row.coeff_old
            break

    # Множители ТОЛЬКО для мотоциклов
    vm = cfg.vehicle_multipliers
    if vehicle_type == "motorcycle":
        coeff *= vm.motorcycle_physical if is_physical else vm.motorcycle_legal

    return round(cfg.base_rub * coeff, 2)