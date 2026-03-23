from abc import ABC, abstractmethod
from domain.models import CalcInputDTO, FinalCalculationDTO
from domain.interfaces import ICurrencyProvider, ICustomsCalculator
from core.config import settings

class CountryStrategy(ABC):
    target_city: str

    @abstractmethod
    async def calculate_logistics_and_commission(self, price: float, rate: float, currency_provider: ICurrencyProvider) -> tuple[float, float]:
        """Возвращает (Логистика в рублях, Комиссия компании в рублях)"""
        pass

class KoreaStrategy(CountryStrategy):
    target_city = "Владивосток"
    
    async def calculate_logistics_and_commission(self, price: float, rate: float, provider: ICurrencyProvider):
        # Логистика: 1 640 000 KRW (переводим в рубли по курсу KRW)
        krw_rate = await provider.get_rate("KRW")
        logistics_rub = settings.KOREA_LOGISTICS_KRW * krw_rate
        # Комиссия фиксированная в рублях
        commission_rub = settings.KOREA_COMMISSION_RUB
        return logistics_rub, commission_rub

class ChinaStrategy(CountryStrategy):
    target_city = "Уссурийск"

    async def calculate_logistics_and_commission(self, price: float, rate: float, provider: ICurrencyProvider):
        # Логистика: 11 000 CNY -> RUB
        cny_rate = await provider.get_rate("CNY")
        logistics_rub = settings.CHINA_LOGISTICS_CNY * cny_rate
        # Комиссия: 2000 USD -> RUB
        usd_rate = await provider.get_rate("USD")
        commission_rub = settings.CHINA_COMMISSION_USD * usd_rate
        return logistics_rub, commission_rub

class UAEStrategy(CountryStrategy):
    target_city = "Астрахань"

    async def calculate_logistics_and_commission(self, price: float, rate: float, provider: ICurrencyProvider):
        usd_rate = await provider.get_rate("USD")
        # И логистика, и комиссия в USD
        logistics_rub = settings.UAE_LOGISTICS_USD * usd_rate
        commission_rub = settings.UAE_COMMISSION_USD * usd_rate
        return logistics_rub, commission_rub


class BlackDriveCalculator:
    """Фасад для проведения полного расчета"""
    def __init__(self, currency_provider: ICurrencyProvider, customs_calculator: ICustomsCalculator):
        self.currency = currency_provider
        self.customs = customs_calculator
        
        self.strategies: dict[str, CountryStrategy] = {
            "Корея": KoreaStrategy(),
            "Китай": ChinaStrategy(),
            "ОАЭ": UAEStrategy()
        }

    async def process(self, data: CalcInputDTO) -> FinalCalculationDTO:
        strategy = self.strategies.get(data.country)
        if not strategy:
            raise ValueError(f"Неизвестная страна: {data.country}")

        # 1. Получаем курс выбранной валюты и считаем цену авто в рублях
        rate = await self.currency.get_rate(data.currency)
        price_rub = data.price_in_currency * rate

        # 2. Получаем таможенные платежи (сборы, пошлина, утильсбор, оформление)
        customs_data = await self.customs.calculate(data)

        # 3. Считаем специфичные для страны расходы
        logistics_rub, commission_rub = await strategy.calculate_logistics_and_commission(
            price_rub, rate, self.currency
        )

        # Формулы для UI (прозрачность расчётов)
        logistics_formula = ""
        broker_fee_formula = f"Решение: комиссия брокера = {settings.BROKER_FEE_RUB:.2f} ₽ (фикс)."
        company_commission_formula = ""

        if data.country == "Корея":
            krw_rate = await self.currency.get_rate("KRW")
            logistics_formula = (
                "Решение: логистика = KOREA_LOGISTICS_KRW * курс(KRW). "
                f"подстановка: {settings.KOREA_LOGISTICS_KRW:.2f}*{krw_rate:.6f}={logistics_rub:.2f} ₽"
            )
            company_commission_formula = (
                f"Решение: комиссия BlackDrive = KOREA_COMMISSION_RUB = {settings.KOREA_COMMISSION_RUB:.2f} ₽ (фикс)."
            )
        elif data.country == "Китай":
            cny_rate = await self.currency.get_rate("CNY")
            usd_rate = await self.currency.get_rate("USD")
            logistics_formula = (
                "Решение: логистика = CHINA_LOGISTICS_CNY * курс(CNY). "
                f"подстановка: {settings.CHINA_LOGISTICS_CNY:.2f}*{cny_rate:.6f}={logistics_rub:.2f} ₽"
            )
            company_commission_formula = (
                "Решение: комиссия BlackDrive = CHINA_COMMISSION_USD * курс(USD). "
                f"подстановка: {settings.CHINA_COMMISSION_USD:.2f}*{usd_rate:.6f}={commission_rub:.2f} ₽"
            )
        elif data.country == "ОАЭ":
            usd_rate = await self.currency.get_rate("USD")
            logistics_formula = (
                "Решение: логистика = UAE_LOGISTICS_USD * курс(USD). "
                f"подстановка: {settings.UAE_LOGISTICS_USD:.2f}*{usd_rate:.6f}={logistics_rub:.2f} ₽"
            )
            company_commission_formula = (
                "Решение: комиссия BlackDrive = UAE_COMMISSION_USD * курс(USD). "
                f"подстановка: {settings.UAE_COMMISSION_USD:.2f}*{usd_rate:.6f}={commission_rub:.2f} ₽"
            )
        else:
            # на случай новых стратегий
            logistics_formula = f"Решение: логистика рассчитана стратегией для {data.country}."
            company_commission_formula = f"Решение: комиссия рассчитана стратегией для {data.country}."
        
        total_rub = (
            price_rub +
            customs_data.duty +
            customs_data.customs_fee +
            customs_data.recycling_fee +
            customs_data.clearance_expenses +
            customs_data.excise +
            customs_data.nds +
            settings.BROKER_FEE_RUB +
            logistics_rub +
            commission_rub
        )

        return FinalCalculationDTO(
            input_data=data,
            exchange_rate=rate,
            price_rub=price_rub,
            customs=customs_data,
            logistics_rub=logistics_rub,
            broker_fee=settings.BROKER_FEE_RUB,
            company_commission_rub=commission_rub,
            total_rub=total_rub,
            target_city=strategy.target_city,
            logistics_formula=logistics_formula,
            broker_fee_formula=broker_fee_formula,
            company_commission_formula=company_commission_formula,
        )