from collections import defaultdict
from database import SessionLocal, Bill, BillItem, ItemConsumer, Debt


async def get_user_name(chat_id, user_id, bot):
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.user.first_name
    except:
        return str(user_id)


def compute_debts(bill_id):
    session = SessionLocal()
    bill = session.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        session.close()
        return []
    payer = bill.created_by
    items = session.query(BillItem).filter(BillItem.bill_id == bill_id).all()
    user_share = defaultdict(float)
    for item in items:
        consumers = session.query(ItemConsumer).filter(ItemConsumer.item_id == item.id).all()
        if not consumers:
            continue
        ids = [c.user_id for c in consumers]
        per_person = item.price / len(ids)
        for uid in ids:
            user_share[uid] += per_person
    debts = []
    for uid, amount in user_share.items():
        if uid == payer:
            continue
        amount = round(amount, 2)
        existing = session.query(Debt).filter(
            Debt.bill_id == bill_id,
            Debt.from_user == uid,
            Debt.to_user == payer
        ).first()
        if existing:
            existing.amount = amount
            existing.paid_by_debtor = False
            existing.confirmed = False
        else:
            debt = Debt(bill_id=bill_id, from_user=uid, to_user=payer, amount=amount)
            session.add(debt)
        debts.append({"from_user": uid, "to_user": payer, "amount": amount})
    session.commit()
    session.close()
    return debts


async def active_debts_text(chat_id, bot):
    session = SessionLocal()
    debts = session.query(Debt).join(Bill).filter(Bill.chat_id == chat_id, Debt.confirmed == False).all()
    if not debts:
        session.close()
        return "🎉 Нет активных долгов"
    text = "📋 Активные долги:\n\n"
    for idx, debt in enumerate(debts, start=1):
        from_name = await get_user_name(chat_id, debt.from_user, bot)
        to_name = await get_user_name(chat_id, debt.to_user, bot)
        status = "⏳ Ожидает оплаты"
        if debt.paid_by_debtor:
            status = "💸 Ожидает подтверждения"
        text += f"{idx}. {from_name} → {to_name}\n{debt.amount} бел.руб\n{status}\n\n"
    session.close()
    return text