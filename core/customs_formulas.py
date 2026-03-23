"""
Загрузка констант расчёта таможни из YAML (`config/customs_formulas.yaml`).
Перед использованием вызовите `init_customs_formulas(path)` (см. main.py).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, field_validator

# Singleton
_config: "CustomsFormulasConfig | None" = None


class FeeBandRub(BaseModel):
    max_rub: float
    fee: float


class CustomsFeesSection(BaseModel):
    bands: list[FeeBandRub]
    over_max_fee: float


class EtsU3Band(BaseModel):
    max_eur: float
    percent: float
    min_eur_per_cm3: float


class EtsPhysicalU3Section(BaseModel):
    bands: list[EtsU3Band]


class EtsPhysicalElectricSection(BaseModel):
    duty_percent_over_3_years: float


class ExciseBracket(BaseModel):
    max_hp: int
    rate: float


class ClearanceSection(BaseModel):
    fixed_rub: float
    percent_of_value: float


class RecyclingPhysicalSection(BaseModel):
    luxury_hp_electric: int
    luxury_hp_hybrid: int
    luxury_hp_ice: int
    fixed_new_rub: float
    fixed_old_rub: float


class RecyclingElectricHpRow(BaseModel):
    max_hp: int
    coeff_new: float
    coeff_old: float


class RecyclingIceHpRow(BaseModel):
    max_hp: int
    coeff_new: float
    coeff_old: float


class RecyclingIceOver350(BaseModel):
    base_coeff: float
    per_hp_above_350: float


class RecyclingVehicleMultipliers(BaseModel):
    motorcycle_physical: float
    motorcycle_legal: float
    pickup_legal: float


class RecyclingSection(BaseModel):
    base_rub: float
    vehicle_multipliers: RecyclingVehicleMultipliers

    # Новые точные таблицы 2026
    physical_ev_hybrid_bands: list[RecyclingElectricHpRow]
    physical_ice_1to2_bands: list[RecyclingIceHpRow]
    physical_ice_2to3_bands: list[RecyclingIceHpRow]

    legal_ev_hybrid_bands: list[RecyclingElectricHpRow]
    legal_ice_1to2_bands: list[RecyclingIceHpRow]
    legal_ice_2to3_bands: list[RecyclingIceHpRow]
    legal_ice_3to35_bands: list[RecyclingIceHpRow]
    legal_ice_over35_bands: list[RecyclingIceHpRow]


class CustomsFormulasConfig(BaseModel):
    version: int = 1
    customs_fees: CustomsFeesSection
    ets_physical_u3: EtsPhysicalU3Section
    ets_physical_electric: EtsPhysicalElectricSection
    ets_physical_volume_cc_breakpoints: list[int]
    ets_physical_eur_per_cm3: dict[str, list[float]]
    legal_duty: dict[str, Any]
    recycling: RecyclingSection
    excise_rub_per_hp: list[ExciseBracket]
    nds_rate: float
    clearance: ClearanceSection

    @field_validator("ets_physical_eur_per_cm3")
    @classmethod
    def check_age_keys(cls, v: dict[str, list[float]]) -> dict[str, list[float]]:
        for key in ("3to5", "5to7", "o7"):
            if key not in v:
                raise ValueError(f"ets_physical_eur_per_cm3 must contain '{key}'")
        return v


def init_customs_formulas(path: str | Path) -> CustomsFormulasConfig:
    """Загрузить YAML и зафиксировать конфиг для процесса."""
    global _config
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Файл констант таможни не найден: {p}")
    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    _config = CustomsFormulasConfig.model_validate(raw)
    return _config


def get_customs_formulas() -> CustomsFormulasConfig:
    if _config is None:
        raise RuntimeError(
            "Конфиг таможни не загружен. Вызовите init_customs_formulas() при старте приложения."
        )
    return _config


def excise_rate_for_hp(power_hp: int) -> float:
    """Ставка акциза ₽ за 1 л.с. по таблице из YAML."""
    hp = int(power_hp)
    cfg = get_customs_formulas().excise_rub_per_hp
    for row in cfg:
        if hp <= row.max_hp:
            return float(row.rate)
    return float(cfg[-1].rate)
