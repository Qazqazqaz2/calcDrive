from dataclasses import dataclass
from typing import Optional

@dataclass
class CalcInputDTO:
    """Данные, собранные от пользователя"""
    user_id: int
    country: str
    transport_type: str
    currency: str
    price_in_currency: float
    client_type: str
    engine_type: str
    power_hp: int
    volume_cm3: int
    age: str

@dataclass
class CustomsResultDTO:
    """Результат расчёта таможенных платежей (формулы РФ)"""
    customs_fee: float       # Таможенные сборы
    duty: float              # Пошлина
    recycling_fee: float     # Утильсбор
    clearance_expenses: float # Оформление
    excise: float = 0.0      # Акциз (если учитывается в расчёте)
    nds: float = 0.0         # НДС (если учитывается в расчёте)
    customs_fee_formula: str = ""      # Формула: подстановка = результат
    duty_formula: str = ""
    excise_formula: str = ""
    nds_formula: str = ""
    recycling_fee_formula: str = ""
    clearance_expenses_formula: str = ""

@dataclass
class FinalCalculationDTO:
    """Итоговый расчёт для пользователя"""
    input_data: CalcInputDTO
    exchange_rate: float
    price_rub: float
    customs: CustomsResultDTO
    logistics_rub: float
    broker_fee: float
    company_commission_rub: float
    total_rub: float
    target_city: str
    logistics_formula: str = ""
    broker_fee_formula: str = ""
    company_commission_formula: str = ""