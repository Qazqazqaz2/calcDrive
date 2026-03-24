import logging
import html

from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

# Импорты бизнес-логики (пути зависят от вашей структуры, берем из предыдущего примера)
from domain.models import CalcInputDTO
# from domain.calculator import BlackDriveCalculator 
# from domain.interfaces import IDatabase

router = Router()
logger = logging.getLogger(__name__)

# ==========================================
# 1. УТИЛИТА ДЛЯ КЛАВИАТУР (чтобы код работал сразу)
# ==========================================
def make_row_keyboard(items: list[str]) -> ReplyKeyboardMarkup:
    """Создает Reply-клавиатуру из списка строк (по 2 кнопки в ряд)"""
    row = [KeyboardButton(text=item) for item in items]
    # Разбиваем по 2 кнопки в ряд для красоты
    keyboard = [row[i:i + 2] for i in range(0, len(row), 2)]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)

# ==========================================
# 2. ОПИСАНИЕ ШАГОВ FSM (МАШИНЫ СОСТОЯНИЙ)
# ==========================================
class CalcForm(StatesGroup):
    country = State()         # 2.1 Страна
    transport_type = State()  # 2.2 Тип транспорта
    currency = State()        # 2.3 Валюта
    price = State()           # 2.4 Стоимость
    client_type = State()     # 2.5 Кто ввозит
    engine = State()          # 2.6 Тип двигателя
    power = State()           # 2.7 Мощность
    volume = State()          # 2.8 Объем
    age = State()             # 2.9 Возраст

# ==========================================
# 3. СЛОВАРЬ UI ДЛЯ ШАГОВ (Нужен для кнопки "Назад")
# ==========================================
STEP_PROMPTS = {
    CalcForm.country: (
        "Шаг 1. Выберите страну ввоза:", 
        ["Корея", "Китай", "ОАЭ", "Начать заново"]
    ),
    CalcForm.transport_type: (
        "Шаг 2. Выберите тип транспорта:", 
        ["Легковой", "Мотоцикл", "Пикап", "Назад", "Начать заново"]
    ),
    CalcForm.currency: (
        "Шаг 3. Выберите валюту цены:", 
        ["Юань", "Вона", "Иена", "Доллар", "Евро", "Рубль", "Дирхам", "Назад", "Начать заново"]
    ),
    CalcForm.price: (
        "Шаг 4. Введите стоимость транспорта.\nНапример: 25000000\n❗️ Только цифры: без точек, пробелов и букв.", 
        ["Назад", "Начать заново"]
    ),
    CalcForm.client_type: (
        "Шаг 5. Кто ввозит автомобиль?", 
        ["физ. лицо", "юр. лицо", "Назад", "Начать заново"]
    ),
    CalcForm.engine: (
        "Шаг 6. Выберите тип двигателя:", 
        ["Бензин", "Дизель", "Электро", "Гибрид параллельный", "Гибрид последовательный", "Назад", "Начать заново"]
    ),
    CalcForm.power: (
        "Шаг 7. Введите суммарную мощность автомобиля в л.с.\nНапример: 249", 
        ["Назад", "Начать заново"]
    ),
    CalcForm.volume: (
        "Шаг 8. Введите объём двигателя в см³\nНапример: 1500", 
        ["Назад", "Начать заново"]
    ),
    CalcForm.age: (
        "Шаг 9. Выберите возраст автомобиля:", 
        ["Меньше 3-х лет", "3–5 лет", "5–7 лет", "Больше 7 лет", "Назад", "Начать заново"]
    ),
}

# ==========================================
# 4. ГЛОБАЛЬНЫЕ ХЭНДЛЕРЫ (НАЗАД / НАЧАТЬ ЗАНОВО)
# ==========================================
@router.message(F.text.in_(["Начать заново", "Вернуться в главное меню"]))
async def cancel_handler(message: types.Message, state: FSMContext, db): # <--- Добавили db в аргументы
    await state.clear()
    
    # Проверяем админа
    is_admin = await db.is_admin(message.from_user.username)
    
    # Генерируем меню
    kb = [
        [KeyboardButton(text="1. Рассчитать стоимость таможни и утильсбора")],
        [KeyboardButton(text="2. Получить курс валют")],
        [KeyboardButton(text="3. Оставить заявку"), KeyboardButton(text="4. Контакты")]
    ]
    if is_admin:
        kb.append([KeyboardButton(text="⚙️ Перейти в админ панель")])
        
    await message.answer(
        "Вы вернулись в главное меню.", 
        reply_markup=ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)
    )

@router.message(F.text == "Назад")
async def go_back_handler(message: types.Message, state: FSMContext, db):
    logger.info(
        "Обработчик 'Назад' вызван: user_id=%s username=%s",
        message.from_user.id,
        message.from_user.username,
    )
    current_state = await state.get_state()
    if not current_state:
        logger.warning(
            "Нажата 'Назад', но FSM state пустой. Пользователь=%s username=%s",
            message.from_user.id,
            message.from_user.username,
        )
        return await cancel_handler(message, state, db)
        
    states_list = list(CalcForm.__all_states__)
    try:
        current_index = states_list.index(current_state)
    except ValueError:
        logger.exception(
            "Нажата 'Назад', но текущий state не найден в __all_states__. current_state=%s",
            current_state,
        )
        return await cancel_handler(message, state, db)
    
    if current_index == 0:
        # Если "Назад" на первом шаге, возвращаемся в главное меню.
        # Важно пробросить `db`, так как cancel_handler использует его для проверки админов.
        return await cancel_handler(message, state, db)
        
    previous_state = states_list[current_index - 1]
    await state.set_state(previous_state)
    
    prompt_text, buttons = STEP_PROMPTS[previous_state]
    await message.answer(prompt_text, reply_markup=make_row_keyboard(buttons))

# ==========================================
# 5. ПОШАГОВЫЕ ХЭНДЛЕРЫ СБОРА ДАННЫХ
# ==========================================

# Вход в калькулятор (Меню 2)
@router.message(F.text.in_(["1. Рассчитать стоимость таможни и утильсбора", "Рассчитать ещё один автомобиль"]))
async def start_calc(message: types.Message, state: FSMContext):
    await state.set_state(CalcForm.country)
    prompt_text, buttons = STEP_PROMPTS[CalcForm.country]
    await message.answer(prompt_text, reply_markup=make_row_keyboard(buttons))

# 2.1 Страна
@router.message(CalcForm.country)
async def process_country(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    _, valid_buttons = STEP_PROMPTS[CalcForm.country]
    if message.text not in valid_buttons:
        return await message.answer("Пожалуйста, используйте кнопки ниже.")
        
    await state.update_data(country=message.text)
    await state.set_state(CalcForm.transport_type)
    prompt, btns = STEP_PROMPTS[CalcForm.transport_type]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.2 Тип транспорта
@router.message(CalcForm.transport_type)
async def process_transport(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    _, valid_buttons = STEP_PROMPTS[CalcForm.transport_type]
    if message.text not in valid_buttons:
        return await message.answer("Пожалуйста, используйте кнопки.")
        
    await state.update_data(transport_type=message.text)
    await state.set_state(CalcForm.currency)
    prompt, btns = STEP_PROMPTS[CalcForm.currency]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.3 Валюта цены
@router.message(CalcForm.currency)
async def process_currency(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    _, valid_buttons = STEP_PROMPTS[CalcForm.currency]
    if message.text not in valid_buttons:
        return await message.answer("Пожалуйста, выберите валюту кнопкой.")
        
    await state.update_data(currency=message.text)
    await state.set_state(CalcForm.price)
    prompt, btns = STEP_PROMPTS[CalcForm.price]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.4 Ввод стоимости (Ручной ввод: валидация на цифры)
@router.message(CalcForm.price)
async def process_price(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    if not message.text.isdigit():
        return await message.answer("❌ Ошибка. Введите стоимость только цифрами, без пробелов, точек и букв.")
    
    val = int(message.text)
    if val <= 0:
        return await message.answer("❌ Стоимость должна быть больше нуля.")
        
    await state.update_data(price=val)
    await state.set_state(CalcForm.client_type)
    prompt, btns = STEP_PROMPTS[CalcForm.client_type]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.5 Кто ввозит
@router.message(CalcForm.client_type)
async def process_client(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    _, valid_buttons = STEP_PROMPTS[CalcForm.client_type]
    if message.text not in valid_buttons:
        return await message.answer("Используйте кнопки.")
        
    await state.update_data(client_type=message.text)
    await state.set_state(CalcForm.engine)
    prompt, btns = STEP_PROMPTS[CalcForm.engine]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.6 Тип двигателя
@router.message(CalcForm.engine)
async def process_engine(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    _, valid_buttons = STEP_PROMPTS[CalcForm.engine]
    if message.text not in valid_buttons:
        return await message.answer("Используйте кнопки.")
        
    await state.update_data(engine=message.text)
    await state.set_state(CalcForm.power)
    prompt, btns = STEP_PROMPTS[CalcForm.power]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.7 Мощность (Ручной ввод: валидация)
@router.message(CalcForm.power)
async def process_power(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    if not message.text.isdigit():
        return await message.answer("❌ Введите мощность только цифрами (например: 150).")
        
    await state.update_data(power=int(message.text))
    await state.set_state(CalcForm.volume)
    prompt, btns = STEP_PROMPTS[CalcForm.volume]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# 2.8 Объем (Ручной ввод: валидация)
@router.message(CalcForm.volume)
async def process_volume(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    if not message.text.isdigit():
        return await message.answer("❌ Введите объём только цифрами (например: 1999).")
        
    await state.update_data(volume=int(message.text))
    await state.set_state(CalcForm.age)
    prompt, btns = STEP_PROMPTS[CalcForm.age]
    await message.answer(prompt, reply_markup=make_row_keyboard(btns))

# ==========================================
# 6. ФИНАЛЬНЫЙ ШАГ И РАСЧЕТ ИТОГО
# ==========================================

# 2.9 Возраст автомобиля + ВЫЗОВ КАЛЬКУЛЯТОРА
@router.message(CalcForm.age)
async def process_age(message: types.Message, state: FSMContext, calculator: 'BlackDriveCalculator', db: 'IDatabase'):
    if message.text and message.text.startswith("/"):
        return  # Игнорируем команды в режиме ввода
    """Финальный этап FSM. Здесь происходит вызов бизнес-логики и форматирование результата"""
    
    _, valid_buttons = STEP_PROMPTS[CalcForm.age]
    if message.text not in valid_buttons:
        return await message.answer("Используйте кнопки.")
        
    await state.update_data(age=message.text)
    
    # 1. Забираем все собранные данные
    data = await state.get_data()
    
    # 2. Формируем DTO объект (Смотри файл domain/models.py из прошлого ответа)
    dto = CalcInputDTO(
        user_id=message.from_user.id,
        country=data['country'],
        transport_type=data['transport_type'],
        currency=data['currency'],
        price_in_currency=float(data['price']),
        client_type=data['client_type'],
        engine_type=data['engine'],
        power_hp=int(data['power']),
        volume_cm3=int(data['volume']),
        age=data['age']
    )
    
    msg = await message.answer("⏳ Произвожу расчёт по актуальным курсам... Это займет пару секунд.")
    
    try:
        # 3. Вызов фасада калькулятора (инъекция зависимости `calculator` происходит в middleware)
        # Если вы не используете DI, просто создайте экземпляр класса здесь `calculator = BlackDriveCalculator(...)`
        result = await calculator.process(dto)
        
        # Сохранение в БД (согласно п. 10.2 ТЗ)
        await db.save_calculation_log(result)
        
        # 4. Форматирование сообщения (красивее + прозрачнее, без HTML)
        # :,.2f - тысячи пробелами и 2 знака
        # :,.0f - тысячи пробелами и округление до целого (для цены в валюте)
        def _fmt_money(v: float) -> str:
            return f"{v:,.0f}".replace(",", " ") + " ₽"

        def _fmt_formula(s: str) -> str:
            if not s:
                return ""
            s = html.escape(s.strip())
            s = s.replace("; ", "\n")
            return f"\n└ {s}"

        final_text = (
            "🚗 <b>Расчёт стоимости автомобиля</b>\n\n"

            "📌 <b>Исходные данные</b>\n"
            f"• Страна: {result.input_data.country}\n"
            f"• Тип: {result.input_data.transport_type.lower()}\n"
            f"• Цена: {result.input_data.price_in_currency:,.0f} {result.input_data.currency}\n".replace(',', ' ') +
            f"• Объём: {result.input_data.volume_cm3} см³\n"
            f"• Мощность: {result.input_data.power_hp} л.с.\n"
            f"• Возраст: {result.input_data.age}\n"
            f"• Двигатель: {result.input_data.engine_type.lower()}\n"
            f"• Клиент: {result.input_data.client_type.lower()}\n\n"

            "💰 <b>Таможенные платежи</b>\n"
            f"• Сбор: {_fmt_money(result.customs.customs_fee)}"
            f"{_fmt_formula(result.customs.customs_fee_formula)}\n\n"

            f"• Пошлина: {_fmt_money(result.customs.duty)}"
            f"{_fmt_formula(result.customs.duty_formula)}\n\n"

            f"• Акциз: {_fmt_money(result.customs.excise)}"
            f"{_fmt_formula(result.customs.excise_formula)}\n\n"

            f"• НДС: {_fmt_money(result.customs.nds)}"
            f"{_fmt_formula(result.customs.nds_formula)}\n\n"

            f"• Утильсбор: {_fmt_money(result.customs.recycling_fee)}"
            f"{_fmt_formula(result.customs.recycling_fee_formula)}\n\n"

            "🚚 <b>Дополнительные расходы</b>\n"
            f"• Оформление: {_fmt_money(result.customs.clearance_expenses)}\n"
            f"• Логистика: {_fmt_money(result.logistics_rub)}\n"
            f"• Брокер: {_fmt_money(result.broker_fee)}\n"
            f"• Комиссия: {_fmt_money(result.company_commission_rub)}\n\n"

            "💱 <b>Курс валют</b>\n"
            f"1 {result.input_data.currency} = {result.exchange_rate:.4f} ₽\n\n"

            "🧾 <b>Проверка суммы</b>\n"
            f"{_fmt_money(result.total_rub)}\n\n"

            "🔥 <b>ИТОГОВАЯ СТОИМОСТЬ</b>\n"
            f"👉 {_fmt_money(result.total_rub)}\n\n"

            "⚠️ Расчёт ориентировочный\n"
            "Для точного расчёта — свяжитесь с менеджером"
        )
        
        # 5. Вывод финальных кнопок действий (согласно п. 11.1)
        markup = make_row_keyboard([
            "Оставить заявку", 
            "Получить консультацию", 
            "Рассчитать ещё один автомобиль", 
            "Вернуться в главное меню"
        ])
        
        # Удаление "Произвожу расчёт..." может падать, если ранее отправка/валидация завершилась с ошибкой
        try:
            await msg.delete()
        except Exception:
            pass

        # Формулы содержат служебные символы; чтобы не ловить HTML-парсинг Telegram (Bot parse_mode=HTML),
        # отправляем как plain text.
        await message.answer(final_text, reply_markup=markup, parse_mode='HTML')
        
        # Завершаем FSM
        await state.clear()
        
    except Exception as e:
        try:
            await msg.delete()
        except Exception:
            pass
        await message.answer(
            f"❌ Ошибка при расчете: {str(e)}\n\n"
            f"Попробуйте нажать «Назад» или «Начать заново»",
            reply_markup=make_row_keyboard(["Назад", "Начать заново"]),
            parse_mode=None
        )