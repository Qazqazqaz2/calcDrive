import asyncio
import logging
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import CommandStart
# В ЭТОЙ СТРОКЕ ДОБАВЛЕН CallbackQuery, InlineKeyboardMarkup и InlineKeyboardButton
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

# === Импорты из наших модулей ===
from core.config import settings
from core.customs_formulas import init_customs_formulas
from core.single_instance import SingleInstanceLock
from tg_bot.middlewares.subscribe import SubscriptionMiddleware
from tg_bot.handlers import calc_fsm

from infrastructure.currency import CBRCurrencyProvider
from infrastructure.tks_client import RussianCustomsCalculator
from domain.calculator import BlackDriveCalculator
from domain.interfaces import IDatabase, ICurrencyProvider

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==========================================
# 1. ПРОСТАЯ БАЗА ДАННЫХ ДЛЯ ЛОГОВ (п. 10.2 ТЗ)
# ==========================================
import aiosqlite

class SQLiteDatabase(IDatabase):
    def __init__(self, db_path="blackdrive.db"): self.db_path = db_path
    
    # Вспомогательный метод для форматирования username
    def _format_username(self, username: str) -> str:
        if not username: return ""
        username = username.strip().lower()
        if not username.startswith("@"): username = "@" + username
        return username

    async def init_db(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("CREATE TABLE IF NOT EXISTS bot_settings (key TEXT PRIMARY KEY, value TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS admins (username TEXT PRIMARY KEY)")
            await db.execute("CREATE TABLE IF NOT EXISTS calc_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date_time TEXT, country TEXT, transport_type TEXT, currency TEXT, price REAL, total_rub REAL)")
            
            root_admins = settings.get_admin_usernames()
            for root_admin in root_admins:
                root_admin = self._format_username(root_admin)
                if root_admin:
                    await db.execute("INSERT OR IGNORE INTO admins (username) VALUES (?)", (root_admin,))
            
            defaults = {"CHANNEL_ID": settings.CHANNEL_ID, "CHANNEL_LINK": settings.CHANNEL_LINK, "MANAGER_USERNAME": settings.MANAGER_USERNAME}
            for k, v in defaults.items(): await db.execute("INSERT OR IGNORE INTO bot_settings (key, value) VALUES (?, ?)", (k, v))
            await db.commit()

    async def get_setting(self, key: str) -> str:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT value FROM bot_settings WHERE key = ?", (key,)) as cur:
                row = await cur.fetchone()
                return row[0] if row else ""

    async def set_setting(self, key: str, value: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE bot_settings SET value = ? WHERE key = ?", (value, key))
            await db.commit()

    async def is_admin(self, username: str) -> bool:
        if not username: return False
        username = self._format_username(username)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT 1 FROM admins WHERE username = ?", (username,)) as cur:
                return await cur.fetchone() is not None

    async def add_admin(self, username: str):
        username = self._format_username(username)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("INSERT OR IGNORE INTO admins (username) VALUES (?)", (username,))
            await db.commit()

    async def remove_admin(self, username: str):
        username = self._format_username(username)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM admins WHERE username = ?", (username,))
            await db.commit()

    async def get_all_admins(self):
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT username FROM admins") as cur:
                return [r[0] for r in await cur.fetchall()]

    async def save_calculation_log(self, data):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("INSERT INTO calc_logs (user_id, date_time, country, transport_type, currency, price, total_rub) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (data.input_data.user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), data.input_data.country, data.input_data.transport_type, data.input_data.currency, data.input_data.price_in_currency, data.total_rub))
            await db.commit()

# ==========================================
# 2. ХЭНДЛЕРЫ ГЛАВНОГО МЕНЮ (Меню 1)
# ==========================================
menu_router = Router()

def get_main_menu_keyboard(is_admin: bool = False):
    kb = [
        [KeyboardButton(text="1. Рассчитать стоимость таможни и утильсбора")],
        [KeyboardButton(text="2. Получить курс валют")],
        [KeyboardButton(text="3. Оставить заявку"), KeyboardButton(text="4. Контакты")]
    ]
    if is_admin:
        kb.append([KeyboardButton(text="⚙️ Перейти в админ панель")])
        
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

@menu_router.message(CommandStart())
async def cmd_start(message: Message, db: SQLiteDatabase):
    link = await db.get_setting("CHANNEL_LINK")
    is_admin = await db.is_admin(message.from_user.username)
    logger.info(f"START from @{message.from_user.username}, is_admin={is_admin}")

    await message.answer(
        f"Вас приветствует бот-калькулятор компании BlackDrive.\nПодпишитесь на наш Telegram-канал: {link}", 
        reply_markup=get_main_menu_keyboard(is_admin)
    )

@menu_router.callback_query(F.data == "check_sub")
async def check_sub_cb(callback: CallbackQuery, bot: Bot, db: SQLiteDatabase):
    channel = await db.get_setting("CHANNEL_ID")
    try:
        member = await bot.get_chat_member(chat_id=channel, user_id=callback.from_user.id)
        if member.status in ['member', 'administrator', 'creator']:
            await callback.message.delete()
            is_admin = await db.is_admin(callback.from_user.username)
            await callback.message.answer("✅ Подписка подтверждена!", reply_markup=get_main_menu_keyboard(is_admin))
        else: 
            await callback.answer("❌ Вы всё ещё не подписаны!", show_alert=True)
    except Exception as e: 
        logger.error(f"Ошибка проверки подписки: {e}")
        await callback.answer("❌ Ошибка проверки. Бот не является админом канала!", show_alert=True)

@menu_router.message(F.text.in_(["3. Оставить заявку", "Оставить заявку"]))
async def request_handler(message: Message, db: SQLiteDatabase):
    manager = await db.get_setting("MANAGER_USERNAME")
    url = f"https://t.me/{manager.replace('@', '')}?text=Здравствуйте.%20Хотел%20бы%20узнать%20стоимость%20привоза%20автомобиля."
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Написать менеджеру", url=url)]
    ])
    await message.answer("Нажмите на кнопку ниже, чтобы перейти в диалог с нашим менеджером:", reply_markup=markup)

@menu_router.message(F.text.in_(["4. Контакты", "Получить консультацию"]))
async def contacts_handler(message: Message, db: SQLiteDatabase):
    manager = await db.get_setting("MANAGER_USERNAME")
    text = (
        "<b>Остались вопросы?\nСвяжитесь с нами!</b>\n\n"
        "Контакты нашей компании:"
    )
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Telegram MAX", url=f"https://t.me/{manager.replace('@', '')}")],
        [InlineKeyboardButton(text="What’s App", url="https://wa.me/79991234567")] 
    ])
    await message.answer(text, reply_markup=markup, parse_mode=ParseMode.HTML)


# ==========================================
# 3. ТОЧКА ВХОДА (Инициализация приложения)
# ==========================================
async def main():
    if not settings.BOT_TOKEN:
        logger.error("BOT_TOKEN не найден в .env файле!")
        return

    _root = Path(__file__).resolve().parent

    # Guard: avoid running multiple polling instances with the same BOT_TOKEN.
    try:
        lock = SingleInstanceLock.acquire(_root / ".bot.lock")
    except OSError:
        logger.error("Бот уже запущен (не удалось получить lock-файл %s). Остановите второй процесс и попробуйте снова.", _root / ".bot.lock")
        return

    _formulas_path = Path(settings.CUSTOMS_FORMULAS_YAML)
    if not _formulas_path.is_absolute():
        _formulas_path = _root / _formulas_path
    init_customs_formulas(_formulas_path)
    logger.info("Константы расчёта таможни загружены из %s", _formulas_path)

    currency_provider = CBRCurrencyProvider()
    customs_calculator = RussianCustomsCalculator(currency_provider) 
    
    db = SQLiteDatabase()
    
    calculator = BlackDriveCalculator(
        currency_provider=currency_provider,
        customs_calculator=customs_calculator
    )
    
    await db.init_db()

    bot = Bot(token=settings.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    dp.workflow_data.update({
        "calculator": calculator,
        "currency_provider": currency_provider,
        "db": db
    })

    sub_middleware = SubscriptionMiddleware()
    dp.message.middleware(sub_middleware)
    dp.callback_query.middleware(sub_middleware)

    # ИМПОРТ АДМИН РОУТЕРА
    from handlers.admin import admin_router
    dp.include_router(admin_router)
    
    dp.include_router(menu_router)
    dp.include_router(calc_fsm.router)

    logger.info("Бот успешно запущен!")
    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot)
    finally:
        lock.release()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Бот остановлен.")