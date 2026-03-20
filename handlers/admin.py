from aiogram import Router, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

import logging

admin_router = Router()
logger = logging.getLogger(__name__)

class AdminStates(StatesGroup):
    waiting_channel_id = State()
    waiting_channel_link = State()
    waiting_manager = State()
    waiting_new_admin = State()
    waiting_del_admin = State()
    waiting_edit_admin_old = State()
    waiting_edit_admin_new = State()

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Изменить Канал", callback_data="adm_ch")],
        [InlineKeyboardButton(text="👨‍💻 Изменить Менеджера", callback_data="adm_mgr")],
        [InlineKeyboardButton(text="👥 Управление Админами", callback_data="adm_users")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="adm_close")]
    ])

def main_menu_kb_for_admin():
    kb = [
        [KeyboardButton(text="1. Рассчитать стоимость таможни и утильсбора")],
        [KeyboardButton(text="2. Получить курс валют")],
        [KeyboardButton(text="3. Оставить заявку"), KeyboardButton(text="4. Контакты")],
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

def users_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕ Добавить", callback_data="adm_add"),
            InlineKeyboardButton(text="➖ Удалить", callback_data="adm_del"),
        ],
        [InlineKeyboardButton(text="📝 Изменить", callback_data="adm_edit")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="adm_main")]
    ])

def back_to_admin_kb():
    """Кнопка возврата в админ-панель на шаге ввода."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data="adm_main")]]
    )

@admin_router.message(F.text == "⚙️ Перейти в админ панель")  # <--- Добавили реакцию на кнопку
@admin_router.message(Command("admin"))
async def open_admin(message: types.Message, db, state: FSMContext):
    await state.clear()
    
    username = message.from_user.username
    if not username or not await db.is_admin(username): 
        return
        
    text = f"⚙️ <b>Панель управления</b>\n\nКанал: {await db.get_setting('CHANNEL_ID')}\nСсылка: {await db.get_setting('CHANNEL_LINK')}\nМенеджер: {await db.get_setting('MANAGER_USERNAME')}"
    await message.answer(
        text,
        reply_markup=main_menu_kb_for_admin(),
        parse_mode="HTML",
    )

    controls_msg = await message.answer(
        "Управление админкой:",
        reply_markup=admin_kb(),
    )
    await state.update_data(admin_controls_message_id=controls_msg.message_id)
    

@admin_router.callback_query(F.data == "adm_main")
async def back_adm(call: types.CallbackQuery, db, state: FSMContext):
    username = call.from_user.username
    try:
        is_admin = await db.is_admin(username)
    except Exception:
        logger.exception("adm_main: ошибка db.is_admin. username=%s", username)
        is_admin = False

    logger.info("adm_main callback: username=%s is_admin=%s", username, is_admin)

    # Всегда отвечаем на callback, иначе Telegram может показывать “loading”.
    await call.answer()

    if not is_admin:
        await call.message.answer("❌ Доступ запрещен.")
        return

    try:
        # Важно: возвращаемся в админ-панель редактированием ТЕКУЩЕГО сообщения,
        # чтобы пользователь видел результат сразу (а не “новое сообщение вверху/внизу”).
        prev_data = await state.get_data()
        prev_controls_message_id = prev_data.get("admin_controls_message_id")

        await state.clear()
        text = (
            "⚙️ <b>Панель управления</b>\n\n"
            f"Канал: {await db.get_setting('CHANNEL_ID')}\n"
            f"Ссылка: {await db.get_setting('CHANNEL_LINK')}\n"
            f"Менеджер: {await db.get_setting('MANAGER_USERNAME')}"
        )

        if prev_controls_message_id:
            try:
                await call.message.bot.delete_message(
                    chat_id=call.message.chat.id,
                    message_id=prev_controls_message_id,
                )
            except Exception:
                logger.exception("adm_main: не удалось удалить предыдущее сообщение управления")

        await call.message.edit_text(
            text,
            reply_markup=main_menu_kb_for_admin(),
            parse_mode="HTML",
        )

        controls_msg = await call.message.answer(
            "Управление админкой:",
            reply_markup=admin_kb(),
        )
        await state.update_data(admin_controls_message_id=controls_msg.message_id)
    except Exception:
        logger.exception("adm_main: ошибка при открытии админ-панели.")
        await call.message.answer("❌ Ошибка при открытии админ-панели.")

@admin_router.callback_query(F.data == "adm_close")
async def cls_adm(call: types.CallbackQuery, state: FSMContext):
    prev_data = await state.get_data()
    admin_controls_message_id = prev_data.get("admin_controls_message_id")

    await state.clear()
    try:
        await call.message.delete()
    except Exception:
        pass

    if admin_controls_message_id:
        try:
            await call.message.bot.delete_message(
                chat_id=call.message.chat.id,
                message_id=admin_controls_message_id,
            )
        except Exception:
            logger.exception("adm_close: не удалось удалить сообщение управления админкой")

@admin_router.callback_query(F.data == "adm_mgr")
async def ed_mgr(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    try:
        await call.message.edit_text(
            "Отправьте @username менеджера:",
            reply_markup=back_to_admin_kb(),
        )
    except Exception:
        logger.exception("adm_mgr: не удалось обновить сообщение с inline-кнопкой назад.")
        await call.message.answer("❌ Ошибка при открытии шага ввода менеджера.")
    await state.set_state(AdminStates.waiting_manager)

@admin_router.message(
    AdminStates.waiting_manager,
    F.text.regexp(r"^@[A-Za-z0-9_]{5,32}$"),
)
async def sv_mgr(message: types.Message, state: FSMContext, db):
    await db.set_setting("MANAGER_USERNAME", message.text.strip())
    await message.answer("✅ Сохранено!")
    await open_admin(message, db, state)

@admin_router.callback_query(F.data == "adm_ch")
async def ed_ch(call: types.CallbackQuery, state: FSMContext):
    await call.answer()
    try:
        await call.message.edit_text(
            "Отправьте @id_канала:",
            reply_markup=back_to_admin_kb(),
        )
    except Exception:
        logger.exception("adm_ch: не удалось обновить сообщение с inline-кнопкой назад.")
        await call.message.answer("❌ Ошибка при открытии шага ввода канала.")
    await state.set_state(AdminStates.waiting_channel_id)

@admin_router.message(
    AdminStates.waiting_channel_id,
    F.text.regexp(r"^(@[A-Za-z0-9_]{5,32}|-100\d+)$"),
)
async def sv_ch1(message: types.Message, state: FSMContext, db):
    await db.set_setting("CHANNEL_ID", message.text.strip())
    await message.answer("Теперь отправьте ссылку https://t.me/...")
    await state.set_state(AdminStates.waiting_channel_link)

@admin_router.message(
    AdminStates.waiting_channel_link,
    F.text.regexp(r"^(https://t\.me/[A-Za-z0-9_]{3,32}|@[A-Za-z0-9_]{5,32})$"),
)
async def sv_ch2(message: types.Message, state: FSMContext, db):
    await db.set_setting("CHANNEL_LINK", message.text.strip())
    await message.answer("✅ Сохранено!")
    await open_admin(message, db, state)

@admin_router.callback_query(F.data == "adm_users")
async def mng_usrs(call: types.CallbackQuery, db):
    admins = await db.get_all_admins()
    await call.message.edit_text("👥 Админы:\n" + "\n".join(admins), reply_markup=users_kb())

@admin_router.callback_query(F.data == "adm_add")
async def add_a(call: types.CallbackQuery, state: FSMContext):
    await call.message.edit_text("Отправьте юзернейм нового администратора (например, @ivan):")
    await state.set_state(AdminStates.waiting_new_admin)

@admin_router.message(
    AdminStates.waiting_new_admin,
    F.text.regexp(r"^@[A-Za-z0-9_]{5,32}$"),
)
async def sv_a(message: types.Message, state: FSMContext, db):
    new_admin = message.text.strip()
    await db.add_admin(new_admin)
    await message.answer(f"✅ Администратор {new_admin} добавлен!")
    await open_admin(message, db, state)

@admin_router.callback_query(F.data == "adm_del")
async def rm_a(call: types.CallbackQuery, state: FSMContext):
    await call.message.edit_text("Отправьте юзернейм для удаления (например, @ivan):")
    await state.set_state(AdminStates.waiting_del_admin)

@admin_router.message(
    AdminStates.waiting_del_admin,
    F.text.regexp(r"^@[A-Za-z0-9_]{5,32}$"),
)
async def dl_a(message: types.Message, state: FSMContext, db):
    del_admin = message.text.strip()
    await db.remove_admin(del_admin)
    await message.answer(f"✅ Администратор {del_admin} удален!")
    await open_admin(message, db, state)

@admin_router.callback_query(F.data == "adm_edit")
async def edit_a(call: types.CallbackQuery, state: FSMContext):
    await call.message.edit_text(
        "Отправьте юзернейм админа для замены (например, @ivan):"
    )
    await state.set_state(AdminStates.waiting_edit_admin_old)

@admin_router.message(
    AdminStates.waiting_edit_admin_old,
    F.text.regexp(r"^@[A-Za-z0-9_]{5,32}$"),
)
async def edit_old(message: types.Message, state: FSMContext, db):
    old_admin = message.text.strip()
    await state.update_data(edit_old_admin=old_admin)
    await message.answer("Теперь отправьте новый юзернейм (например, @petr):")
    await state.set_state(AdminStates.waiting_edit_admin_new)

@admin_router.message(
    AdminStates.waiting_edit_admin_new,
    F.text.regexp(r"^@[A-Za-z0-9_]{5,32}$"),
)
async def edit_new(message: types.Message, state: FSMContext, db):
    data = await state.get_data()
    old_admin = data.get("edit_old_admin", "").strip()
    new_admin = message.text.strip()
    if not old_admin:
        await message.answer("❌ Не удалось определить старого админа. Попробуйте ещё раз.")
        await state.clear()
        return

    await db.remove_admin(old_admin)
    await db.add_admin(new_admin)
    await message.answer(f"✅ Администратор {old_admin} заменён на {new_admin}!")
    await open_admin(message, db, state)