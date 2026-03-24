import logging
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from typing import Callable, Dict, Any, Awaitable
from core.config import settings

# Инициализируем логгер для этого файла
logger = logging.getLogger(__name__)

class SubscriptionMiddleware(BaseMiddleware):
    """Проверка подписки на канал с логированием"""
    async def __call__(
        self,
        handler: Callable[[Message | CallbackQuery, Dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: Dict[str, Any]
    ) -> Any:
        
        # 1. Пропускаем нажатие на кнопку "Проверить подписку", чтобы её обработал хэндлер
        if isinstance(event, CallbackQuery) and event.data == "check_sub":
            logger.info(f"Пользователь {event.from_user.id} нажал кнопку проверки подписки. Пропускаем middleware.")
            return await handler(event, data)

        bot = data.get('bot')
        db = data.get('db')
        user_id = event.from_user.id
        if isinstance(event, CallbackQuery) and event.data and event.data.startswith("adm_"):
            logger.info(
                "Middleware получил admin callback: data=%s user_id=%s username=%s db_present=%s",
                event.data,
                user_id,
                event.from_user.username,
                db is not None,
            )
        if isinstance(event, Message) and event.text == "Назад":
            logger.info("Middleware получил 'Назад': user_id=%s", user_id)
        # Админ-панель меняет настройки в SQLite, поэтому middleware тоже должен читать их оттуда.
        # Если db ещё не внедрён — используем значения из .env как fallback.
        if db:
            channel_id = await db.get_setting("CHANNEL_ID")
            channel_link = await db.get_setting("CHANNEL_LINK")
        else:
            channel_id = ""
            channel_link = ""

        if not channel_id:
            channel_id = settings.CHANNEL_ID
        if not channel_link:
            channel_link = settings.CHANNEL_LINK
        
        # Админы должны иметь доступ к управлению без привязки к подписке.
        # Это важно, чтобы по `/start` у админов появлялась кнопка "⚙️ Перейти в админ панель"
        # и чтобы они могли открывать админ-панель даже если не подписаны на канал.
        if db:
            is_admin = await db.is_admin(event.from_user.username)
            if is_admin:
                return await handler(event, data)

        logger.info(f"Проверка подписки: Юзер {user_id} -> Канал {channel_id}")

        try:
            # Запрос к Telegram API
            member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
            logger.info(f"Ответ API Telegram для юзера {user_id}: статус '{member.status}'")

            if member.status in ['member', 'administrator', 'creator']:
                logger.info(f"✅ Доступ разрешен. Юзер {user_id} подписан.")
                return await handler(event, data)
            else:
                logger.warning(f"❌ Доступ запрещен. Юзер {user_id} отписан (статус: {member.status}).")

        except Exception as e:
            # СЮДА УПАДЕТ ОШИБКА, ЕСЛИ БОТ НЕ АДМИН ИЛИ КАНАЛ УКАЗАН НЕВЕРНО
            logger.error(f"🚨 КРИТИЧЕСКАЯ ОШИБКА API при проверке подписки: {e}")

        # 2. Если дошли сюда — пользователь не подписан или произошла ошибка API. Показываем заглушку.
        logger.info(f"Отправляем сообщение-заглушку с кнопками юзеру {user_id}.")
        
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Подписаться на канал", url=channel_link)],
            [InlineKeyboardButton(text="Проверить подписку", callback_data="check_sub")]
        ])
        
        text = "❗️ Для использования бота необходимо подписаться на наш канал."
        
        if isinstance(event, Message):
            await event.answer(text, reply_markup=markup)
        elif isinstance(event, CallbackQuery):
            await event.message.answer(text, reply_markup=markup)
            await event.answer()
            
        return # Блокируем дальнейшее выполнение команд бота