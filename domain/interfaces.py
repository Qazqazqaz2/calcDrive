from abc import ABC, abstractmethod
from domain.models import CalcInputDTO, CustomsResultDTO, FinalCalculationDTO

class ICurrencyProvider(ABC):
    @abstractmethod
    async def get_rate(self, currency_code: str) -> float: pass
    @abstractmethod
    async def get_all_rates(self) -> dict[str, float]: pass

class ICustomsCalculator(ABC):
    @abstractmethod
    async def calculate(self, data: CalcInputDTO) -> CustomsResultDTO: pass

class IDatabase(ABC):
    @abstractmethod
    async def save_calculation_log(self, data: FinalCalculationDTO) -> None: pass
    @abstractmethod
    async def get_setting(self, key: str) -> str: pass
    @abstractmethod
    async def set_setting(self, key: str, value: str): pass
    @abstractmethod
    async def is_admin(self, username: str) -> bool: pass
    @abstractmethod
    async def add_admin(self, username: str): pass
    @abstractmethod
    async def remove_admin(self, username: str): pass