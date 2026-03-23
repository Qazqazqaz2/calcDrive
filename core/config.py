from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List

class Settings(BaseSettings):
    BOT_TOKEN: str
    ROOT_ADMIN_USERNAME: str | None = None
    # Список админов для вставки в БД при старте (через запятую или переносы строк).
    # Пример: "@admin1,@admin2" или "@admin1\n@admin2"
    ADMINS_USERNAME: str | None = None
    
    CHANNEL_ID: str = "@tesinbotz"
    CHANNEL_LINK: str = "https://t.me/tesinbotz"
    MANAGER_USERNAME: str = "@blackdriveauto1"
    
    BROKER_FEE_RUB: float = 120000.0
    KOREA_LOGISTICS_KRW: float = 1640000.0
    KOREA_COMMISSION_RUB: float = 90000.0
    CHINA_LOGISTICS_CNY: float = 11000.0
    CHINA_COMMISSION_USD: float = 2000.0
    UAE_LOGISTICS_USD: float = 2000.0
    UAE_COMMISSION_USD: float = 2500.0

    # Путь к YAML с константами таможни (относительно каталога проекта или абсолютный)
    CUSTOMS_FORMULAS_YAML: str = "config/customs_formulas.yaml"

    model_config = SettingsConfigDict(env_file=".env")

    def get_admin_usernames(self) -> List[str]:
        """
        Возвращает список админов из env.
        Приоритет: ADMINS_USERNAME -> ROOT_ADMIN_USERNAME (fallback).
        Нормализует username: trim + lowercase + добавляет '@' если отсутствует.
        """
        raw: list[str] = []
        if self.ADMINS_USERNAME:
            parts = self.ADMINS_USERNAME.replace(";", ",").replace("\n", ",").split(",")
            raw.extend([p.strip() for p in parts if p.strip()])
        if self.ROOT_ADMIN_USERNAME:
            raw.append(self.ROOT_ADMIN_USERNAME.strip())

        normalized: list[str] = []
        for u in raw:
            u = u.lower()
            if not u:
                continue
            if not u.startswith("@"):
                u = "@" + u
            if u not in normalized:
                normalized.append(u)
        return normalized

settings = Settings()