import asyncio
import logging
from pathlib import Path
from typing import Final

from domain.interfaces import ICustomsCalculator
from domain.models import CalcInputDTO, CustomsResultDTO
from tks_api_official import CustomsCalculator

logger = logging.getLogger(__name__)


class DummyCustomsCalculator(ICustomsCalculator):
    """
    Реальный расчёт таможенных платежей через `tks_api_official`.

    Имя класса сохранено, чтобы не менять импорт в `main.py`.
    """

    _AGE_TO_TKS: Final[dict[str, str]] = {
        "Меньше 3-х лет": "1-3",
        "3–5 лет": "3-5",
        "5–7 лет": "5-7",
        "Больше 7 лет": "over_7",
    }

    _ENGINE_TO_TKS: Final[dict[str, str]] = {
        "Бензин": "gasoline",
        "Дизель": "diesel",
        "Электро": "electric",
        "Гибрид параллельный": "hybrid",
        "Гибрид последовательный": "hybrid",
    }

    _OWNER_TO_TKS: Final[dict[str, str]] = {
        "физ. лицо": "individual",
        "юр. лицо": "company",
    }

    _CURRENCY_TO_TKS: Final[dict[str, str]] = {
        "Юань": "CNY",
        "Вона": "KRW",
        "Иена": "JPY",
        "Доллар": "USD",
        "Евро": "EUR",
        "Рубль": "RUB",
        "Дирхам": "AED",
    }

    def __init__(self):
        config_path = Path(__file__).resolve().parent.parent / "config.yaml"
        self._calculator = CustomsCalculator(str(config_path))

    @staticmethod
    def _map_value(mapping: dict[str, str], value: str, field_name: str) -> str:
        mapped = mapping.get(value)
        if not mapped:
            raise ValueError(f"Некорректное значение `{field_name}`: `{value}`")
        return mapped

    async def calculate(self, data: CalcInputDTO) -> CustomsResultDTO:
        """
        Запускает синхронный расчёт в фоне.
        Возвращает результат в формате DTO домена.
        """

        def _run() -> CustomsResultDTO:
            self._calculator.reset_fields()

            age = self._map_value(self._AGE_TO_TKS, data.age, "age")
            engine_type = self._map_value(self._ENGINE_TO_TKS, data.engine_type, "engine_type")
            owner_type = self._map_value(self._OWNER_TO_TKS, data.client_type, "client_type")
            currency = self._map_value(self._CURRENCY_TO_TKS, data.currency, "currency")

            self._calculator.set_vehicle_details(
                age=age,
                engine_capacity=data.volume_cm3,
                engine_type=engine_type,
                power=data.power_hp,
                price=data.price_in_currency,
                owner_type=owner_type,
                currency=currency,
            )

            # Для корректной работы на всех возрастных группах
            # используем CTP-метод (он не требует overrides age_groups.overrides).
            results = self._calculator.calculate_ctp()
            recycling_fee = float(self._calculator.calculate_recycling_fee())

            # В домене у нас нет отдельных полей под Excise/VAT.
            # Поэтому агрегируем их в "customs_fee", чтобы итоговая сумма не занижалась.
            customs_fee = (
                float(results["Excise (RUB)"])
                + float(results["VAT (RUB)"])
                + float(results["Util Fee (RUB)"])
            )

            return CustomsResultDTO(
                duty=float(results["Duty (RUB)"]),
                customs_fee=customs_fee,
                recycling_fee=recycling_fee,
                clearance_expenses=float(results["Clearance Fee (RUB)"]),
            )

        try:
            return await asyncio.to_thread(_run)
        except Exception as e:
            logger.exception("Ошибка TKS-расчёта: %s", e)
            raise