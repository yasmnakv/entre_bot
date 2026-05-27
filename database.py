from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from dotenv import load_dotenv
import os

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

Base = declarative_base()
engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Bill(Base):
    __tablename__ = "bills"
    id = Column(Integer, primary_key=True)
    chat_id = Column(Integer)
    title = Column(String)
    created_by = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)
    items = relationship("BillItem", back_populates="bill", cascade="all, delete-orphan")


class BillItem(Base):
    __tablename__ = "bill_items"
    id = Column(Integer, primary_key=True)
    bill_id = Column(Integer, ForeignKey("bills.id"))
    name = Column(String)
    price = Column(Float)
    bill = relationship("Bill", back_populates="items")
    consumers = relationship("ItemConsumer", back_populates="item", cascade="all, delete-orphan")


class ItemConsumer(Base):
    __tablename__ = "item_consumers"
    id = Column(Integer, primary_key=True)
    item_id = Column(Integer, ForeignKey("bill_items.id"))
    user_id = Column(Integer)
    item = relationship("BillItem", back_populates="consumers")


class Debt(Base):
    __tablename__ = "debts"
    id = Column(Integer, primary_key=True)
    bill_id = Column(Integer, ForeignKey("bills.id"))
    from_user = Column(Integer)
    to_user = Column(Integer)
    amount = Column(Float)
    paid_by_debtor = Column(Boolean, default=False)
    confirmed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class GiftFund(Base):
    __tablename__ = "gift_funds"
    id = Column(Integer, primary_key=True)
    chat_id = Column(Integer)
    name = Column(String)
    target_amount = Column(Float)
    current_amount = Column(Float, default=0)
    completed = Column(Boolean, default=False)
    created_by = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)


class GiftContribution(Base):
    __tablename__ = "gift_contributions"
    id = Column(Integer, primary_key=True)
    fund_id = Column(Integer, ForeignKey("gift_funds.id"))
    user_id = Column(Integer)
    amount = Column(Float)
    created_at = Column(DateTime, default=datetime.utcnow)


class PiggyBank(Base):
    __tablename__ = "piggy_banks"
    id = Column(Integer, primary_key=True)
    chat_id = Column(Integer)
    goal_name = Column(String)
    target_amount = Column(Float)
    current_amount = Column(Float, default=0)
    completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)