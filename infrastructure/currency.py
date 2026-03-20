import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, Optional

from currency_converter_free import CurrencyConverter

from domain.interfaces import ICurrencyProvider

logger = logging.getLogger(__name__)


class CBRCurrencyProvider(ICurrencyProvider):
    """
    Провайдер курсов валют через Центральный банк РФ.

    Реализация использует `currency_converter_free`, чтобы:
    - получать курсы из CBR,
    - не поддерживать ручной парсинг XML,
    - иметь кэширование на диске.
    """

    # Маппинг для связи кнопок FSM и кодов валют ЦБ
    UI_TO_CODE: dict[str, str] = {
        "Юань": "CNY",
        "Вона": "KRW",
        "Иена": "JPY",
        "Доллар": "USD",
        "Евро": "EUR",
        "Дирхам": "AED",
        "Рубль": "RUB",
    }

    # Что показываем в меню "Получить курс валют"
    REQUIRED_CODES: list[str] = ["JPY", "KRW", "AED", "CNY", "EUR", "USD"]

    def __init__(self, cache_ttl: timedelta = timedelta(hours=1)):
        self._converter = CurrencyConverter(source="CBR")
        self._cache: Dict[str, float] = {}
        self._last_fetch_time: Optional[datetime] = None
        self._cache_ttl = cache_ttl
        self._lock = asyncio.Lock()

    async def _refresh_if_needed(self) -> None:
        if self._cache and self._last_fetch_time:
            if datetime.now() - self._last_fetch_time < self._cache_ttl:
                return

        async with self._lock:
            # Проверка под локом на случай гонки
            if self._cache and self._last_fetch_time:
                if datetime.now() - self._last_fetch_time < self._cache_ttl:
                    return

            try:
                rates = await asyncio.to_thread(self._converter.get_combined_rates, "CBR")
                # rates обычно уже в формате "RUB per 1 unit" и включает RUB=1.0
                self._cache = {k: float(v) for k, v in rates.items()}
                self._last_fetch_time = datetime.now()
                logger.info("Курсы валют обновлены (CBR).")
            except Exception as e:
                logger.error("Ошибка обновления курсов (CBR): %s", e)
                if not self._cache:
                    raise

    async def get_rate(self, currency_name_or_code: str) -> float:
        """Получить курс 1 единицы валюты к рублю."""
        await self._refresh_if_needed()

        code = self.UI_TO_CODE.get(currency_name_or_code, currency_name_or_code)
        code = code.upper()

        rate = self._cache.get(code)
        if rate is None or rate == 0.0:
            raise ValueError(f"Валюта {code} не найдена в данных ЦБ.")

        return rate

    async def get_all_rates(self) -> dict[str, float]:
        """Возвращает словарь с курсами валют для меню."""
        await self._refresh_if_needed()
        return {code: self._cache.get(code, 0.0) for code in self.REQUIRED_CODES}