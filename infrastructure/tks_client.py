"""
Расчёт таможни по формулам из ТЗ (без библиотеки TKS).
"""
from __future__ import annotations

from typing import Final

from core.customs_formulas import excise_rate_for_hp, get_customs_formulas
from domain.customs_ru import (
    calculate_customs_fees,
    calculate_duty_legal,
    calculate_ets_duty_physical,
    calculate_recycling_fee,
)
from domain.interfaces import ICurrencyProvider, ICustomsCalculator
from domain.models import CalcInputDTO, CustomsResultDTO


class RussianCustomsCalculator(ICustomsCalculator):
    """
    Таможенные платежи в разбивке как у tks.ru (СТП): сборы, пошлина, акциз, НДС, утильсбор.
    Пошлина: физлицо — ЕТС (Решение ЕЭК №107), юрлицо — ЕТТ; акциз и НДС — по СТП для обоих.
    """

    # Категории возраста под таблицы ЕЭК (u3 = до 3 лет, 3to5, 5to7, o7 = старше 7)
    _AGE_TO_CATEGORY: Final[dict[str, str]] = {
        "Меньше 3-х лет": "u3",
        "3–5 лет": "3to5",
        "5–7 лет": "5to7",
        "Больше 7 лет": "o7",
    }

    _TRANSPORT: Final[dict[str, str]] = {
        "Легковой": "passenger",
        "Мотоцикл": "motorcycle",
        "Пикап": "pickup",
    }

    _CLIENT: Final[dict[str, str]] = {
        "физ. лицо": "physical",
        "юр. лицо": "legal",
    }

    _ENGINE: Final[dict[str, str]] = {
        "Бензин": "petrol",
        "Дизель": "diesel",
        "Электро": "electric",
        "Гибрид параллельный": "hybrid_parallel",
        "Гибрид последовательный": "hybrid_series",
    }

    def __init__(self, currency_provider: ICurrencyProvider):
        self._currency = currency_provider

    @staticmethod
    def _map(mapping: dict[str, str], value: str, field: str) -> str:
        out = mapping.get(value)
        if not out:
            raise ValueError(f"Некорректное значение «{field}»: {value!r}")
        return out

    @staticmethod
    def _excise_and_nds(
        taxable_rub: float, duty: float, power_hp: int
    ) -> tuple[float, float]:
        """Акциз и НДС по СТП: база НДС = таможенная стоимость + пошлина + акциз."""
        rate = excise_rate_for_hp(power_hp)
        excise_rub = round(float(power_hp) * rate, 2)
        nds_base = taxable_rub + duty + excise_rub
        nds_rub = round(nds_base * get_customs_formulas().nds_rate, 2)
        return excise_rub, nds_rub

    async def calculate(self, data: CalcInputDTO) -> CustomsResultDTO:
        age_raw = (data.age or "").strip()
        age_code = self._AGE_TO_CATEGORY.get(age_raw) or {
            "больше 7 лет": "o7",
            ">7 лет": "o7",
            "старше 7 лет": "o7",
        }.get(age_raw.lower())
        if age_code is None:
            raise ValueError(f"Неизвестный возраст автомобиля: {data.age!r}")

        engine_type = self._map(self._ENGINE, data.engine_type, "тип двигателя")
        vehicle_type = self._map(self._TRANSPORT, data.transport_type, "тип ТС")
        client_type = self._map(self._CLIENT, data.client_type, "тип клиента")

        eur_rub = await self._currency.get_rate("EUR")
        taxable_rub = data.price_in_currency * await self._currency.get_rate(data.currency)

        customs_fee = calculate_customs_fees(taxable_rub)

        if client_type == "physical":
            duty = calculate_ets_duty_physical(
                taxable_value_rub=taxable_rub,
                volume_cm3=data.volume_cm3 or 0,
                age_category=age_code,
                engine_type=engine_type,
                eur_rub=eur_rub,
            )
        else:
            duty = calculate_duty_legal(
                taxable_value_rub=taxable_rub,
                volume_cm3=data.volume_cm3 or 0,
                age_category=age_code,
                engine_type=engine_type,
                eur_rub=eur_rub,
            )

        # СТП (совокупный таможенный платеж): акциз + НДС — и для физлица, как в калькуляторе tks.ru
        excise_rub, nds_rub = RussianCustomsCalculator._excise_and_nds(
            taxable_rub, duty, data.power_hp
        )

        recycling_fee = calculate_recycling_fee(
            vehicle_type=vehicle_type,
            engine_volume_cc=data.volume_cm3 or 0,
            power_hp=data.power_hp,
            age_category=age_code,
            engine_type=engine_type,
            client_type=client_type,
        )

        clr = get_customs_formulas().clearance
        clearance_expenses = clr.fixed_rub + clr.percent_of_value * taxable_rub

        return CustomsResultDTO(
            customs_fee=customs_fee,
            duty=duty,
            recycling_fee=recycling_fee,
            clearance_expenses=clearance_expenses,
            excise=excise_rub,
            nds=nds_rub
        )