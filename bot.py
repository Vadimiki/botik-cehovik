import logging
import asyncio
import json
import os
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters, ConversationHandler
)

import asyncio
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─── НАСТРОЙКИ ───────────────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "8384665311:AAEwTGvPg_ZaEoRGywNXfM_VBGSjsf5kUUE")
MANAGER_CHAT_ID = os.getenv("MANAGER_CHAT_ID", "426493206")
KP_URL = "https://cehovik.pro"  # Ссылка на КП или сайт

# ─── СОСТОЯНИЯ ДИАЛОГА ───────────────────────────────────────
(
    ASK_MACHINE,
    ASK_BUDGET,
    ASK_DEADLINE,
    ASK_CONTACT,
    DONE
) = range(5)

# ─── ХРАНИЛИЩЕ ЛИДОВ (в памяти + файл) ──────────────────────
LEADS_FILE = "leads.json"

def load_leads():
    if os.path.exists(LEADS_FILE):
        with open(LEADS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_leads(leads):
    with open(LEADS_FILE, "w", encoding="utf-8") as f:
        json.dump(leads, f, ensure_ascii=False, indent=2)

leads_db = load_leads()

# ─── КЛАВИАТУРЫ ──────────────────────────────────────────────
MACHINE_KEYBOARD = ReplyKeyboardMarkup([
    [KeyboardButton("🔧 Фрезерный с ЧПУ"), KeyboardButton("📐 Форматно-раскроечный")],
    [KeyboardButton("🪵 Ленточная пилорама"), KeyboardButton("⚙️ Токарный с ЧПУ")],
    [KeyboardButton("🔩 Металлообработка"), KeyboardButton("💡 Другой станок")],
], resize_keyboard=True, one_time_keyboard=True)

BUDGET_KEYBOARD = ReplyKeyboardMarkup([
    [KeyboardButton("До 500 000 ₽"), KeyboardButton("500 000 – 1 500 000 ₽")],
    [KeyboardButton("1 500 000 – 5 000 000 ₽"), KeyboardButton("Свыше 5 000 000 ₽")],
    [KeyboardButton("Бюджет не определён")],
], resize_keyboard=True, one_time_keyboard=True)

DEADLINE_KEYBOARD = ReplyKeyboardMarkup([
    [KeyboardButton("Срочно — до 2 недель"), KeyboardButton("1–3 месяца")],
    [KeyboardButton("3–6 месяцев"), KeyboardButton("Планируем на следующий год")],
    [KeyboardButton("Пока только изучаем рынок")],
], resize_keyboard=True, one_time_keyboard=True)

# ─── КОМАНДА /start ───────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"👋 Добрый день, {user.first_name}!\n\n"
        "Я помогу подобрать станок и подготовить коммерческое предложение под ваши задачи.\n\n"
        "Это займёт всего 3 вопроса — давайте начнём!\n\n"
        "Какое оборудование вас интересует?",
        reply_markup=MACHINE_KEYBOARD
    )
    return ASK_MACHINE

# ─── ШАГ 1: Тип станка ───────────────────────────────────────
async def ask_budget(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["machine"] = update.message.text
    await update.message.reply_text(
        f"Отлично, записал: *{update.message.text}*\n\n"
        "Какой бюджет вы рассматриваете?",
        reply_markup=BUDGET_KEYBOARD
    )
    return ASK_BUDGET

# ─── ШАГ 2: Бюджет ───────────────────────────────────────────
async def ask_deadline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["budget"] = update.message.text
    await update.message.reply_text(
        "Понял! В какие сроки планируете приобрести оборудование?",
        reply_markup=DEADLINE_KEYBOARD
    )
    return ASK_DEADLINE

# ─── ШАГ 3: Сроки ────────────────────────────────────────────
async def ask_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["deadline"] = update.message.text

    contact_kb = ReplyKeyboardMarkup([
        [KeyboardButton("📱 Отправить мой номер", request_contact=True)],
    ], resize_keyboard=True, one_time_keyboard=True)

    await update.message.reply_text(
        "Почти готово! Поделитесь номером телефона — менеджер свяжется с вами и уточнит детали:\n\n"
        "_(или напишите номер вручную)_",
        reply_markup=contact_kb
    )
    return ASK_CONTACT

# ─── ШАГ 4: Контакт → сохранить лид + отправить КП ──────────
async def finish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    # Получить номер (через кнопку или текстом)
    if update.message.contact:
        phone = update.message.contact.phone_number
    else:
        phone = update.message.text

    context.user_data["phone"] = phone
    context.user_data["name"] = user.full_name
    context.user_data["username"] = f"@{user.username}" if user.username else "нет username"
    context.user_data["chat_id"] = user.id
    context.user_data["created_at"] = datetime.now().isoformat()
    context.user_data["reminded"] = False
    context.user_data["status"] = "new"

    # Сохранить лид
    leads_db[str(user.id)] = context.user_data.copy()
    save_leads(leads_db)

    # Отправить КП клиенту
    kp_keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📄 Открыть каталог cehovik.pro", url=KP_URL)],
        [InlineKeyboardButton("💬 Написать менеджеру", url="https://t.me/Alyohin_Vadim")],
    ])

    machine = context.user_data.get("machine", "")
    budget = context.user_data.get("budget", "")

    await update.message.reply_text(
        f"✅ *Спасибо, {user.first_name}!*\n\n"
        f"Ваша заявка принята. Вот что мы зафиксировали:\n"
        f"• Оборудование: {machine}\n"
        f"• Бюджет: {budget}\n"
        f"• Сроки: {context.user_data.get('deadline', '')}\n\n"
        f"Наш менеджер свяжется с вами в течение *1 рабочего часа* и пришлёт персональное предложение.\n\n"
        f"А пока — изучите наш каталог 👇",
        reply_markup=kp_keyboard
    )

    # Уведомить менеджера
    manager_text = (
        f"🔔 Новый лид!\n\n"
        f"👤 {user.full_name} ({context.user_data['username']})\n"
        f"📞 {phone}\n"
        f"🔧 Станок: {machine}\n"
        f"💰 Бюджет: {budget}\n"
        f"⏰ Сроки: {context.user_data.get('deadline', '')}\n"
        f"🕐 {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
        
    )

    manager_kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Взял в работу", callback_data=f"taken:{user.id}")],
        [InlineKeyboardButton("❌ Не целевой", callback_data=f"trash:{user.id}")],
    ])

    try:
        await context.bot.send_message(
            chat_id=MANAGER_CHAT_ID,
            text=manager_text,
            reply_markup=manager_kb
        )
    except Exception as e:
        logger.error(f"Не удалось отправить уведомление менеджеру: {e}")

    # Запланировать напоминание через 24 часа
    context.job_queue.run_once(
        remind_client,
        when=timedelta(hours=24),
        data={"chat_id": user.id, "name": user.first_name},
        name=f"remind_{user.id}"
    )

    return DONE

# ─── НАПОМИНАНИЕ КЛИЕНТУ ─────────────────────────────────────
async def remind_client(context: ContextTypes.DEFAULT_TYPE):
    data = context.job.data
    chat_id = data["chat_id"]
    name = data["name"]

    lead = leads_db.get(str(chat_id))
    if not lead or lead.get("status") == "taken":
        return  # Уже взяли в работу — не беспокоим

    if lead.get("reminded"):
        return  # Уже напоминали

    try:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📞 Хочу консультацию", callback_data=f"want_call:{chat_id}")],
            [InlineKeyboardButton("❓ У меня вопрос", callback_data=f"has_question:{chat_id}")],
        ])

        await context.bot.send_message(
            chat_id=chat_id,
            text=f"Добрый день, {name}! 👋\n\n"
                 f"Хотели уточнить — удалось ли вам изучить наши предложения?\n\n"
                 f"Если остались вопросы или нужна консультация — мы готовы помочь прямо сейчас.",
            reply_markup=kb
        )

        leads_db[str(chat_id)]["reminded"] = True
        save_leads(leads_db)

        # Уведомить менеджера
        await context.bot.send_message(
            chat_id=MANAGER_CHAT_ID,
            text=f"⏰ *Напоминание отправлено клиенту*\n"
                 f"👤 {name} (chat_id: {chat_id})\n"
                 f"Реакции пока нет — возможно стоит позвонить.",
            
        )
    except Exception as e:
        logger.error(f"Ошибка напоминания: {e}")

# ─── КНОПКИ МЕНЕДЖЕРА ────────────────────────────────────────
async def manager_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data
    action, lead_id = data.split(":")

    if action == "taken":
        leads_db[lead_id]["status"] = "taken"
        save_leads(leads_db)
        await query.edit_message_reply_markup(None)
        await query.message.reply_text(f"✅ Лид {lead_id} взят в работу")

    elif action == "trash":
        leads_db[lead_id]["status"] = "trash"
        save_leads(leads_db)
        await query.edit_message_reply_markup(None)
        await query.message.reply_text(f"🗑 Лид {lead_id} помечен как нецелевой")

    elif action in ("want_call", "has_question"):
        lead = leads_db.get(lead_id, {})
        label = "хочет консультацию" if action == "want_call" else "задал вопрос"
        await context.bot.send_message(
            chat_id=MANAGER_CHAT_ID,
            text=f"🔥 *Клиент отреагировал!*\n"
                 f"👤 {lead.get('name', '')} — {label}\n"
                 f"[Написать клиенту](tg://user?id={lead_id})",
            
        )
        await query.message.reply_text("Отлично! Наш менеджер свяжется с вами в ближайшее время. 👍")

# ─── КОМАНДА /leads — список лидов для менеджера ─────────────
async def show_leads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_user.id) != str(MANAGER_CHAT_ID):
        return

    if not leads_db:
        await update.message.reply_text("Лидов пока нет.")
        return

    text = "📋 *Все лиды:*\n\n"
    for uid, lead in list(leads_db.items())[-10:]:
        status_emoji = {"new": "🆕", "taken": "✅", "trash": "🗑"}.get(lead.get("status", "new"), "🆕")
        text += (
            f"{status_emoji} *{lead.get('name', '—')}* {lead.get('username', '')}\n"
            f"   📞 {lead.get('phone', '—')}\n"
            f"   🔧 {lead.get('machine', '—')}\n"
            f"   💰 {lead.get('budget', '—')}\n\n"
        )

    await update.message.reply_text(text, )

# ─── FALLBACK ─────────────────────────────────────────────────
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Хорошо, отменяем. Если захотите вернуться — напишите /start"
    )
    return ConversationHandler.END

# ─── ЗАПУСК ───────────────────────────────────────────────────
def main():
    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            ASK_MACHINE: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_budget)],
            ASK_BUDGET:  [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_deadline)],
            ASK_DEADLINE:[MessageHandler(filters.TEXT & ~filters.COMMAND, ask_contact)],
            ASK_CONTACT: [
                MessageHandler(filters.CONTACT, finish),
                MessageHandler(filters.TEXT & ~filters.COMMAND, finish),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(CallbackQueryHandler(manager_callback))
    app.add_handler(CommandHandler("leads", show_leads))

    logger.info("Бот запущен ✅")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
