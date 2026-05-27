# bot.py

import logging
import os
import re

from dotenv import load_dotenv

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from database import (
    init_db,
    SessionLocal,
    Bill,
    BillItem,
    ItemConsumer,
    Debt,
    GiftFund,
    GiftContribution,
    PiggyBank,
)

from utils import (
    compute_debts,
    get_user_name,
    active_debts_text,
)

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CURRENCY = "бел.руб"

(
    BILL_TITLE,
    BILL_ITEMS,
    ITEM_PRICE,
    PAY_CHOICE,
    CONFIRM_CHOICE,
    DELETE_BILL_CHOICE,
    GIFT_NAME,
    GIFT_TARGET,
    PIGGY_NAME,
    PIGGY_TARGET,
) = range(10)


# =========================================================
# KEYBOARD
# =========================================================

def keyboard():
    kb = [
        ["🧾 Новый счёт", "📂 Списки"],
        ["📋 Позиции", "💰 Рассчитать"],
        ["📋 Долги", "💸 Я оплатил"],
        ["✅ Подтвердить", "❌ Удалить счёт"],
        ["🎁 Новый подарок", "🎁 Подарки"],
        ["🐷 Новая копилка", "🐷 Копилки"],
        ["🏠 Меню", "❌ Отмена"],
    ]

    return ReplyKeyboardMarkup(kb, resize_keyboard=True)


# =========================================================
# HELPERS
# =========================================================

def parse_number(text: str) -> float:
    text = text.replace(",", ".")
    text = re.sub(r"[^\d.]", "", text)

    return float(text)


def active_bill_key(chat_id):
    return f"active_bill_{chat_id}"


# =========================================================
# START
# =========================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Добро пожаловать в Entre",
        reply_markup=keyboard(),
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❌ Действие отменено",
        reply_markup=keyboard(),
    )

    return ConversationHandler.END


# =========================================================
# NEW BILL
# =========================================================

async def new_bill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "Введите название счёта"
    )

    return BILL_TITLE


async def bill_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["bill_title"] = update.message.text
    context.user_data["items"] = []

    await update.message.reply_text(
        "Введите позиции\n\n"
        "Можно сразу:\n"
        "Пицца 25\n\n"
        "Когда закончите — /done"
    )

    return BILL_ITEMS


async def add_item(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "/done":
        if not context.user_data["items"]:
            await update.message.reply_text("Добавьте хотя бы одну позицию")
            return BILL_ITEMS

        session = SessionLocal()

        bill = Bill(
            chat_id=update.effective_chat.id,
            title=context.user_data["bill_title"],
            created_by=update.effective_user.id,
        )

        session.add(bill)
        session.commit()

        for name, price in context.user_data["items"]:
            item = BillItem(
                bill_id=bill.id,
                name=name,
                price=price,
            )

            session.add(item)

        session.commit()

        context.bot_data[active_bill_key(update.effective_chat.id)] = bill.id

        session.close()

        await update.message.reply_text(
            f"✅ Счёт '{bill.title}' создан и активирован",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    match = re.search(r"(.+)\s+(\d+(?:[.,]\d+)?)$", text)

    if match:
        name = match.group(1)
        price = parse_number(match.group(2))

        context.user_data["items"].append((name, price))

        await update.message.reply_text(
            f"✅ {name} — {price} {CURRENCY}"
        )

        return BILL_ITEMS

    context.user_data["temp_item"] = text

    await update.message.reply_text("Введите цену")

    return ITEM_PRICE


async def item_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        price = parse_number(update.message.text)

        name = context.user_data["temp_item"]

        context.user_data["items"].append((name, price))

        await update.message.reply_text(
            f"✅ {name} — {price} {CURRENCY}"
        )

        return BILL_ITEMS

    except:
        await update.message.reply_text("Введите число")
        return ITEM_PRICE


# =========================================================
# LISTS
# =========================================================

async def lists(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    bills = session.query(Bill).filter(
        Bill.chat_id == update.effective_chat.id
    ).all()

    if not bills:
        await update.message.reply_text("Списков нет")
        session.close()
        return

    text = "📂 Списки:\n\n"

    active_id = context.bot_data.get(
        active_bill_key(update.effective_chat.id)
    )

    for bill in bills:
        active = ""

        if bill.id == active_id:
            active = " ✅"

        text += f"{bill.id}. {bill.title}{active}\n"

    text += "\n/use ID"

    session.close()

    await update.message.reply_text(text)


async def use_bill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("/use ID")
        return

    bill_id = int(context.args[0])

    session = SessionLocal()

    bill = session.query(Bill).filter(
        Bill.id == bill_id,
        Bill.chat_id == update.effective_chat.id,
    ).first()

    if not bill:
        await update.message.reply_text("Список не найден")
        session.close()
        return

    context.bot_data[active_bill_key(update.effective_chat.id)] = bill.id

    session.close()

    await update.message.reply_text(
        f"✅ Активный список: {bill.title}"
    )


# =========================================================
# ITEMS
# =========================================================

async def show_items(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bill_id = context.bot_data.get(
        active_bill_key(update.effective_chat.id)
    )

    if not bill_id:
        await update.message.reply_text("Нет активного списка")
        return

    session = SessionLocal()

    items = session.query(BillItem).filter(
        BillItem.bill_id == bill_id
    ).all()

    if not items:
        await update.message.reply_text("Пусто")
        session.close()
        return

    text = "📋 Позиции:\n\n"

    for idx, item in enumerate(items, start=1):
        text += (
            f"{idx}. {item.name} — "
            f"{item.price} {CURRENCY}\n"
        )

    text += "\n/assign номер"

    session.close()

    await update.message.reply_text(text)


# =========================================================
# ASSIGN
# =========================================================

async def assign(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bill_id = context.bot_data.get(
        active_bill_key(update.effective_chat.id)
    )

    if not bill_id:
        await update.message.reply_text("Нет активного списка")
        return

    match = re.search(r"(\d+)", update.message.text)

    if not match:
        await update.message.reply_text("/assign 1")
        return

    index = int(match.group(1)) - 1

    session = SessionLocal()

    items = session.query(BillItem).filter(
        BillItem.bill_id == bill_id
    ).all()

    if index < 0 or index >= len(items):
        await update.message.reply_text("Неверный номер")
        session.close()
        return

    item = items[index]

    exists = session.query(ItemConsumer).filter(
        ItemConsumer.item_id == item.id,
        ItemConsumer.user_id == update.effective_user.id,
    ).first()

    if exists:
        await update.message.reply_text("Уже выбрано")
        session.close()
        return

    consumer = ItemConsumer(
        item_id=item.id,
        user_id=update.effective_user.id,
    )

    session.add(consumer)
    session.commit()
    session.close()

    await update.message.reply_text(
        f"✅ Вы выбрали: {item.name}"
    )


# =========================================================
# CALCULATE
# =========================================================

async def calculate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bill_id = context.bot_data.get(
        active_bill_key(update.effective_chat.id)
    )

    if not bill_id:
        await update.message.reply_text("Нет активного списка")
        return

    debts = compute_debts(bill_id)

    if not debts:
        await update.message.reply_text("Нет долгов")
        return

    text = "💰 Результат:\n\n"

    for debt in debts:
        from_name = await get_user_name(
            update.effective_chat.id,
            debt["from_user"],
            context.bot,
        )

        to_name = await get_user_name(
            update.effective_chat.id,
            debt["to_user"],
            context.bot,
        )

        text += (
            f"{from_name} → {to_name}\n"
            f"{debt['amount']} {CURRENCY}\n\n"
        )

    await update.message.reply_text(text)


# =========================================================
# DEBTS
# =========================================================

async def debts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = await active_debts_text(
        update.effective_chat.id,
        context.bot,
    )

    await update.message.reply_text(text)


# =========================================================
# PAY
# =========================================================

async def pay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    debts = session.query(Debt).join(Bill).filter(
        Bill.chat_id == update.effective_chat.id,
        Debt.from_user == update.effective_user.id,
        Debt.confirmed == False,
    ).all()

    if not debts:
        await update.message.reply_text("У вас нет долгов")
        session.close()
        return ConversationHandler.END

    context.user_data["pay_debts"] = debts

    text = "💸 Выберите долг:\n\n"

    for idx, debt in enumerate(debts, start=1):
        to_name = await get_user_name(
            update.effective_chat.id,
            debt.to_user,
            context.bot,
        )

        text += (
            f"{idx}. {to_name} — "
            f"{debt.amount} {CURRENCY}\n"
        )

    await update.message.reply_text(text)

    session.close()

    return PAY_CHOICE


async def pay_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        index = int(update.message.text) - 1

        debt = context.user_data["pay_debts"][index]

        session = SessionLocal()

        db_debt = session.query(Debt).filter(
            Debt.id == debt.id
        ).first()

        db_debt.paid_by_debtor = True

        session.commit()
        session.close()

        await update.message.reply_text(
            "✅ Отмечено как оплачено",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    except Exception as e:
        logger.error(e)

        await update.message.reply_text("Введите номер")

        return PAY_CHOICE


# =========================================================
# CONFIRM
# =========================================================

async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    debts = session.query(Debt).join(Bill).filter(
        Bill.chat_id == update.effective_chat.id,
        Debt.to_user == update.effective_user.id,
        Debt.paid_by_debtor == True,
        Debt.confirmed == False,
    ).all()

    if not debts:
        await update.message.reply_text("Нет подтверждений")
        session.close()
        return ConversationHandler.END

    context.user_data["confirm_debts"] = debts

    text = "✅ Подтвердить:\n\n"

    for idx, debt in enumerate(debts, start=1):
        from_name = await get_user_name(
            update.effective_chat.id,
            debt.from_user,
            context.bot,
        )

        text += (
            f"{idx}. {from_name} — "
            f"{debt.amount} {CURRENCY}\n"
        )

    await update.message.reply_text(text)

    session.close()

    return CONFIRM_CHOICE


async def confirm_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        index = int(update.message.text) - 1

        debt = context.user_data["confirm_debts"][index]

        session = SessionLocal()

        db_debt = session.query(Debt).filter(
            Debt.id == debt.id
        ).first()

        db_debt.confirmed = True

        session.commit()
        session.close()

        await update.message.reply_text(
            "✅ Долг закрыт",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    except:
        await update.message.reply_text("Введите номер")

        return CONFIRM_CHOICE


# =========================================================
# DELETE BILL
# =========================================================

async def delete_bill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    bills = session.query(Bill).filter(
        Bill.chat_id == update.effective_chat.id
    ).all()

    if not bills:
        await update.message.reply_text("Списков нет")
        session.close()
        return ConversationHandler.END

    context.user_data["delete_bills"] = bills

    text = "❌ Какой счёт удалить?\n\n"

    for idx, bill in enumerate(bills, start=1):
        text += f"{idx}. {bill.title}\n"

    await update.message.reply_text(text)

    session.close()

    return DELETE_BILL_CHOICE


async def delete_bill_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        index = int(update.message.text) - 1

        bill = context.user_data["delete_bills"][index]

        session = SessionLocal()

        db_bill = session.query(Bill).filter(
            Bill.id == bill.id
        ).first()

        session.delete(db_bill)
        session.commit()
        session.close()

        await update.message.reply_text(
            f"✅ Счёт '{bill.title}' удалён",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    except:
        await update.message.reply_text("Введите номер")
        return DELETE_BILL_CHOICE


# =========================================================
# GIFTS
# =========================================================

async def new_gift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введите название подарка")
    return GIFT_NAME


async def gift_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["gift_name"] = update.message.text

    await update.message.reply_text("Введите сумму")

    return GIFT_TARGET


async def gift_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = parse_number(update.message.text)

        session = SessionLocal()

        gift = GiftFund(
            chat_id=update.effective_chat.id,
            name=context.user_data["gift_name"],
            target_amount=amount,
            current_amount=0,
            completed=False,
            created_by=update.effective_user.id,
        )

        session.add(gift)
        session.commit()
        session.close()

        await update.message.reply_text(
            f"✅ Подарок '{gift.name}' создан",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    except:
        await update.message.reply_text("Введите число")
        return GIFT_TARGET


async def show_gifts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    gifts = session.query(GiftFund).filter(
        GiftFund.chat_id == update.effective_chat.id,
        GiftFund.completed == False,
    ).all()

    if not gifts:
        await update.message.reply_text("Активных подарков нет")
        session.close()
        return

    text = "🎁 Подарки:\n\n"

    for gift in gifts:
        left = gift.target_amount - gift.current_amount

        text += (
            f"{gift.name}\n"
            f"{gift.current_amount}/{gift.target_amount} {CURRENCY}\n"
            f"Осталось: {left} {CURRENCY}\n\n"
        )

    text += "/contribute сумма"

    session.close()

    await update.message.reply_text(text)


async def contribute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("/contribute 20")
        return

    amount = parse_number(context.args[0])

    session = SessionLocal()

    gift = session.query(GiftFund).filter(
        GiftFund.chat_id == update.effective_chat.id,
        GiftFund.completed == False,
    ).order_by(GiftFund.id.desc()).first()

    if not gift:
        await update.message.reply_text("Нет активного подарка")
        session.close()
        return

    gift.current_amount += amount

    contribution = GiftContribution(
        fund_id=gift.id,
        user_id=update.effective_user.id,
        amount=amount,
    )

    session.add(contribution)

    if gift.current_amount >= gift.target_amount:
        gift.completed = True

        await update.message.reply_text(
            f"🎉 Сбор '{gift.name}' завершён!"
        )

    session.commit()
    session.close()

    await update.message.reply_text(
        f"✅ Добавлено {amount} {CURRENCY}",
        reply_markup=keyboard(),
    )


# =========================================================
# PIGGIES
# =========================================================

async def new_piggy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введите название копилки")
    return PIGGY_NAME


async def piggy_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["piggy_name"] = update.message.text

    await update.message.reply_text("Введите сумму")

    return PIGGY_TARGET


async def piggy_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = parse_number(update.message.text)

        session = SessionLocal()

        piggy = PiggyBank(
            chat_id=update.effective_chat.id,
            goal_name=context.user_data["piggy_name"],
            target_amount=amount,
            current_amount=0,
            completed=False,
        )

        session.add(piggy)
        session.commit()
        session.close()

        await update.message.reply_text(
            "✅ Копилка создана",
            reply_markup=keyboard(),
        )

        return ConversationHandler.END

    except:
        await update.message.reply_text("Введите число")
        return PIGGY_TARGET


async def show_piggies(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = SessionLocal()

    piggies = session.query(PiggyBank).filter(
        PiggyBank.chat_id == update.effective_chat.id,
        PiggyBank.completed == False,
    ).all()

    if not piggies:
        await update.message.reply_text("Копилок нет")
        session.close()
        return

    text = "🐷 Копилки:\n\n"

    for piggy in piggies:
        left = piggy.target_amount - piggy.current_amount

        text += (
            f"{piggy.goal_name}\n"
            f"{piggy.current_amount}/{piggy.target_amount} {CURRENCY}\n"
            f"Осталось: {left} {CURRENCY}\n\n"
        )

    text += "/piggyadd сумма"

    session.close()

    await update.message.reply_text(text)


async def piggy_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("/piggyadd 20")
        return

    amount = parse_number(context.args[0])

    session = SessionLocal()

    piggy = session.query(PiggyBank).filter(
        PiggyBank.chat_id == update.effective_chat.id,
        PiggyBank.completed == False,
    ).order_by(PiggyBank.id.desc()).first()

    if not piggy:
        await update.message.reply_text("Нет активной копилки")
        session.close()
        return

    piggy.current_amount += amount

    if piggy.current_amount >= piggy.target_amount:
        piggy.completed = True

        await update.message.reply_text(
            f"🎉 Копилка '{piggy.goal_name}' закрыта!"
        )

    session.commit()
    session.close()

    await update.message.reply_text(
        f"✅ Добавлено {amount} {CURRENCY}",
        reply_markup=keyboard(),
    )


# =========================================================
# MAIN
# =========================================================

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("assign", assign))
    app.add_handler(CommandHandler("use", use_bill))
    app.add_handler(CommandHandler("contribute", contribute))
    app.add_handler(CommandHandler("piggyadd", piggy_add))

    app.add_handler(MessageHandler(filters.Regex("^📂 Списки$"), lists))
    app.add_handler(MessageHandler(filters.Regex("^📋 Позиции$"), show_items))
    app.add_handler(MessageHandler(filters.Regex("^💰 Рассчитать$"), calculate))
    app.add_handler(MessageHandler(filters.Regex("^📋 Долги$"), debts))
    app.add_handler(MessageHandler(filters.Regex("^🎁 Подарки$"), show_gifts))
    app.add_handler(MessageHandler(filters.Regex("^🐷 Копилки$"), show_piggies))
    app.add_handler(MessageHandler(filters.Regex("^🏠 Меню$"), start))

    bill_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^🧾 Новый счёт$"), new_bill)
        ],
        states={
            BILL_TITLE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, bill_title)
            ],
            BILL_ITEMS: [
                MessageHandler(filters.TEXT, add_item)
            ],
            ITEM_PRICE: [
                MessageHandler(filters.TEXT, item_price)
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    pay_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^💸 Я оплатил$"), pay)
        ],
        states={
            PAY_CHOICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, pay_choice)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    confirm_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^✅ Подтвердить$"), confirm)
        ],
        states={
            CONFIRM_CHOICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_choice)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    delete_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^❌ Удалить счёт$"), delete_bill)
        ],
        states={
            DELETE_BILL_CHOICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, delete_bill_choice)
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    gift_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^🎁 Новый подарок$"), new_gift)
        ],
        states={
            GIFT_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, gift_name)
            ],
            GIFT_TARGET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, gift_target)
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    piggy_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^🐷 Новая копилка$"), new_piggy)
        ],
        states={
            PIGGY_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, piggy_name)
            ],
            PIGGY_TARGET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, piggy_target)
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
        ],
    )

    app.add_handler(bill_conv)
    app.add_handler(pay_conv)
    app.add_handler(confirm_conv)
    app.add_handler(delete_conv)
    app.add_handler(gift_conv)
    app.add_handler(piggy_conv)

    print("🤖 Бот запущен")

    app.run_polling()


if __name__ == "__main__":
    main()