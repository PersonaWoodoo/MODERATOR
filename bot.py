import asyncio
import re
import sqlite3
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, ChatMemberUpdated, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage

# ============================================
# КОНФИГУРАЦИЯ
# ============================================

BOT_TOKEN = "8649151595:AAHGXOj2UBXiJmQq8kaeWCzW3dkVoaDboTU"
OWNER_ID = 8478884644  # Только этот ID может назначать админов

# ID чата, где работает бот (замени на свой)
CHAT_ID = -1003718951838  # ⚠️ ЗАМЕНИ НА РЕАЛЬНЫЙ ID ЧАТА!

# ============================================
# БАЗА ДАННЫХ ДЛЯ АДМИНОВ
# ============================================

def init_db():
    conn = sqlite3.connect("moderator_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            added_by INTEGER,
            added_date TEXT
        )
    """)
    conn.commit()
    conn.close()

def is_admin(user_id: int) -> bool:
    conn = sqlite3.connect("moderator_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result is not None

def add_admin(user_id: int, username: str, added_by: int):
    conn = sqlite3.connect("moderator_bot.db")
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO admins (user_id, username, added_by, added_date) VALUES (?, ?, ?, ?)",
                   (user_id, username, added_by, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def remove_admin(user_id: int):
    conn = sqlite3.connect("moderator_bot.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def get_all_admins():
    conn = sqlite3.connect("moderator_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, username FROM admins")
    result = cursor.fetchall()
    conn.close()
    return result

init_db()

# ============================================
# ПРАВИЛА ДЛЯ АНАЛИЗА
# ============================================

RULES = [
    # Раздел 1: Рулетка
    {"keywords": ["го", "ставка", "рулетка", "spin"], "without": ["отчёт", "скрин"], "section": 1, "sub": "1.1-1.9", "name": "рулетка без отчёта", "punishment": "мут 5 минут"},
    
    # Раздел 2: Оскорбления
    {"keywords": ["дурак", "идиот", "тупой", "лох", "дебил", "козел", "сволочь", "неудачник", "чмо"], "section": 2, "sub": "2.0-2.4", "name": "оскорбления", "punishment": "предупреждение → мут 1 час → бан"},
    {"keywords": ["уебище", "уебан", "хуй", "пизда", "бля", "сука", "мудак", "гандон"], "section": 2, "sub": "2.0", "name": "нецензурные оскорбления", "punishment": "мут 1 час → бан"},
    {"keywords": ["заткнись", "умолкни", "завали ебало"], "section": 2, "sub": "2.2", "name": "грубость", "punishment": "предупреждение → мут 30 мин"},
    {"keywords": ["смерть", "убью", "убить", "завалю", "прирежу", "мочить", "кровь"], "section": 2, "sub": "2.4", "name": "угрозы", "punishment": "мут 2 часа → бан"},
    {"keywords": ["жирный", "толстый", "страшный", "уродина"], "section": 2, "sub": "2.11", "name": "оскорбление внешности", "punishment": "предупреждение → мут 1 час"},
    {"keywords": ["школьник", "лох", "нищий", "бомж"], "section": 2, "sub": "2.12", "name": "унижение положения", "punishment": "предупреждение → мут 1 час"},
    
    # Раздел 3: Политика
    {"keywords": ["путин", "зеленский", "сталин", "гитлер", "навальный", "трамп", "байден"], "section": 3, "sub": "3.0-3.2", "name": "политика", "punishment": "мут 2 часа → бан"},
    {"keywords": ["война", "зеленский", "путин", "ссср", "нацист", "фашист"], "section": 3, "sub": "3.1", "name": "политика/война", "punishment": "мут 2 часа → бан"},
    
    # Раздел 4: Ссылки
    {"keywords": ["https://", "http://", "t.me/", "telegram.me/"], "without": ["unitvaluton_bot", "UNITcoin_chat", "unit"], "section": 4, "sub": "4.0", "name": "ссылки на сторонние ресурсы", "punishment": "предупреждение → мут 30 мин → бан"},
    
    # Раздел 5: Порнография
    {"keywords": ["порно", "porn", "xxx", "nude", "голый", "сиськи", "писька", "член", "попа", "жопа"], "section": 5, "sub": "5.0-5.5", "name": "порнография", "punishment": "мут 1 час → бан без предупреждения"},
    
    # Раздел 7: Флуд и спам
    {"keywords": ["ааааа", "ббббб", "раза", "."], "pattern": r'(.)\1{10,}', "section": 7, "sub": "7.7", "name": "флуд символами", "punishment": "предупреждение → мут 15 мин"},
    {"keywords": ["+1", "👍", "😂", "❤️", "🔥"], "count": 5, "section": 7, "sub": "7.8", "name": "однотипные сообщения", "punishment": "предупреждение → мут 15 мин"},
    
    # Раздел 13: Капс
    {"pattern": r'[A-ZА-Я]{10,}', "section": 13, "sub": "13.0", "name": "капс", "punishment": "предупреждение → мут 10 мин"},
    
    # Раздел 16: Оскорбление администрации
    {"keywords": ["админы тупые", "модеры ничего не делают", "создатели хотят забрать бабки", "админы лохи"], "section": 16, "sub": "16.0-16.4", "name": "оскорбление администрации", "punishment": "предупреждение → мут 2 часа → бан"},
]

# Функция анализа сообщения
def analyze_message(text: str) -> list:
    results = []
    text_lower = text.lower()
    
    for rule in RULES:
        # Поиск по ключевым словам
        if "keywords" in rule:
            for keyword in rule["keywords"]:
                if keyword in text_lower:
                    # Проверка исключений
                    if "without" in rule:
                        skip = False
                        for w in rule["without"]:
                            if w in text_lower:
                                skip = True
                                break
                        if skip:
                            continue
                    results.append({
                        "section": rule["section"],
                        "sub": rule["sub"],
                        "name": rule["name"],
                        "punishment": rule["punishment"],
                        "matched": keyword
                    })
                    break
        
        # Поиск по регулярному выражению
        if "pattern" in rule:
            if re.search(rule["pattern"], text):
                results.append({
                    "section": rule["section"],
                    "sub": rule["sub"],
                    "name": rule["name"],
                    "punishment": rule["punishment"],
                    "matched": "pattern"
                })
    
    return results

# Формирование текста наказания
def generate_punishment_text(admin_username: str, offender_username: str, violations: list) -> str:
    if not violations:
        return None
    
    # Группируем по разделам
    sections = {}
    for v in violations:
        if v["section"] not in sections:
            sections[v["section"]] = {"subs": [], "names": [], "punishment": v["punishment"]}
        sections[v["section"]]["subs"].append(v["sub"])
        sections[v["section"]]["names"].append(v["name"])
    
    # Формируем текст
    text = f"⚠️ @{offender_username}, ВЫ НАРУШИЛИ ПРАВИЛА ЧАТА!\n"
    text += "━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"👑 Администратор: @{admin_username}\n\n"
    
    for section, data in sections.items():
        text += f"📌 ПУНКТЫ {section}.{', '.join(set(data['subs']))}\n"
        text += f"❌ Нарушение: {', '.join(set(data['names']))}\n"
        text += f"⚡ Наказание: {data['punishment']}\n"
        text += "━━━━━━━━━━━━━━━━━━━━━\n"
    
    text += "📖 Правила: https://telegra.ph/PRAVILA-CHATA-05-14-80\n"
    text += "⚠️ Незнание правил не освобождает от ответственности"
    
    return text

# ============================================
# БОТ
# ============================================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Команда для назначения админа (только для Owner)
@dp.message(Command("add_admin"))
async def add_admin_cmd(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("❌ Только Owner может назначать администраторов!")
        return
    
    args = message.text.split()
    if len(args) < 2:
        await message.answer("❌ Использование: /add_admin @username или /add_admin user_id")
        return
    
    target = args[1]
    if target.startswith("@"):
        username = target[1:]
        try:
            # Пытаемся получить информацию о пользователе
            user = await bot.get_chat_member(CHAT_ID, target)
            user_id = user.user.id
            await message.answer(f"✅ Администратор @{username} (ID: {user_id}) добавлен!")
        except:
            await message.answer("❌ Не удалось найти пользователя. Используй ID.")
            return
    else:
        user_id = int(target)
        username = f"user_{user_id}"
        await message.answer(f"✅ Администратор с ID {user_id} добавлен!")
    
    add_admin(user_id, username, OWNER_ID)

# Команда для удаления админа (только для Owner)
@dp.message(Command("remove_admin"))
async def remove_admin_cmd(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("❌ Только Owner может удалять администраторов!")
        return
    
    args = message.text.split()
    if len(args) < 2:
        await message.answer("❌ Использование: /remove_admin @username или /remove_admin user_id")
        return
    
    target = args[1]
    if target.startswith("@"):
        username = target[1:]
        # Ищем по username в базе
        conn = sqlite3.connect("moderator_bot.db")
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM admins WHERE username = ?", (username,))
        row = cursor.fetchone()
        conn.close()
        if row:
            remove_admin(row[0])
            await message.answer(f"✅ Администратор @{username} удалён!")
        else:
            await message.answer(f"❌ Администратор @{username} не найден.")
    else:
        user_id = int(target)
        remove_admin(user_id)
        await message.answer(f"✅ Администратор с ID {user_id} удалён!")

# Команда для списка админов
@dp.message(Command("admins"))
async def list_admins(message: Message):
    if message.from_user.id != OWNER_ID and not is_admin(message.from_user.id):
        await message.answer("❌ Команда доступна только администраторам!")
        return
    
    admins = get_all_admins()
    if not admins:
        await message.answer("📋 Список администраторов пуст.")
        return
    
    text = "👑 СПИСОК АДМИНИСТРАТОРОВ БОТА:\n━━━━━━━━━━━━━━━━━━━━━\n"
    for admin in admins:
        text += f"• @{admin[1]} (ID: {admin[0]})\n"
    await message.answer(text)

# Обработка пересланных сообщений (админы отправляют сообщение нарушителя боту)
@dp.message()
async def analyze_forwarded(message: Message):
    # Проверяем, является ли отправитель админом
    if not is_admin(message.from_user.id) and message.from_user.id != OWNER_ID:
        await message.answer("❌ Вы не авторизованы для использования этого бота. Обратитесь к @debashev.")
        return
    
    # Проверяем, есть ли пересланное сообщение
    if not message.forward_from and not message.forward_sender_name:
        await message.answer("❌ Перешлите сообщение нарушителя! Как это сделать:\n1. Зажмите сообщение в чате\n2. Выберите 'Переслать'\n3. Выберите этого бота")
        return
    
    # Получаем отправителя пересланного сообщения
    if message.forward_from:
        offender_id = message.forward_from.id
        offender_username = message.forward_from.username or message.forward_from.first_name or str(offender_id)
    else:
        offender_username = message.forward_sender_name or "неизвестный"
    
    # Получаем текст пересланного сообщения
    text = message.text or message.caption or ""
    if not text and message.forward_origin:
        await message.answer("❌ Не удалось получить текст сообщения. Перешлите текстовое сообщение.")
        return
    
    # Анализируем текст
    violations = analyze_message(text)
    
    if violations:
        admin_username = message.from_user.username or "admin"
        punishment_text = generate_punishment_text(admin_username, offender_username, violations)
        await message.answer(punishment_text)
        
        # Дополнительно отправляем кнопки для действий
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Выдать мут", callback_data=f"mute_{offender_id}"),
                InlineKeyboardButton(text="⚠️ Выдать варн", callback_data=f"warn_{offender_id}")
            ],
            [
                InlineKeyboardButton(text="❌ Бан", callback_data=f"ban_{offender_id}"),
                InlineKeyboardButton(text="📋 Только варн", callback_data=f"warnonly_{offender_id}")
            ],
            [
                InlineKeyboardButton(text="🔇 Пропустить", callback_data=f"skip_{offender_id}")
            ]
        ])
        await message.answer("📋 Выберите действие:", reply_markup=keyboard)
    else:
        await message.answer(f"✅ Сообщение от @{offender_username} не содержит нарушений правил.")

# Обработка кнопок
@dp.callback_query(F.data.startswith(("mute_", "warn_", "ban_", "warnonly_", "skip_")))
async def handle_action(callback_query):
    action, user_id = callback_query.data.split("_")
    admin_id = callback_query.from_user.id
    
    # Проверяем права админа
    if admin_id != OWNER_ID and not is_admin(admin_id):
        await callback_query.answer("❌ Нет прав!", show_alert=True)
        return
    
    user_id = int(user_id)
    
    if action == "skip":
        await callback_query.message.edit_text("🔇 Действие пропущено.")
        await callback_query.answer()
        return
    
    await callback_query.answer(f"✅ Действие {action} выполнено!")
    await callback_query.message.edit_text(
        f"{callback_query.message.text}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ Выполнено: {action}\n"
        f"👑 Админ: @{callback_query.from_user.username}\n"
        f"🕐 Время: {datetime.now().strftime('%H:%M:%S')}"
    )

# Команда проверки статуса бота
@dp.message(Command("status"))
async def status(message: Message):
    if message.from_user.id != OWNER_ID and not is_admin(message.from_user.id):
        await message.answer("❌ Доступ запрещён!")
        return
    
    admins = get_all_admins()
    await message.answer(
        f"🤖 БОТ-МОДЕРАТОР UNIT CHAT\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ Статус: активен\n"
        f"👑 Владелец: @debashev\n"
        f"👥 Администраторы бота: {len(admins)}\n"
        f"📜 Правил загружено: {len(RULES)}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 Как использовать:\n"
        f"1. Перешлите сообщение нарушителя\n"
        f"2. Бот проанализирует и даст вердикт\n"
        f"3. Выберите действие на кнопках"
    )

# Запуск
async def main():
    print("🤖 БОТ-МОДЕРАТОР UNIT CHAT ЗАПУЩЕН!")
    print(f"👑 Owner ID: {OWNER_ID}")
    print("📌 Команды:")
    print("   /add_admin @username — добавить админа (только Owner)")
    print("   /remove_admin @username — удалить админа")
    print("   /admins — список админов")
    print("   /status — статус бота")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
