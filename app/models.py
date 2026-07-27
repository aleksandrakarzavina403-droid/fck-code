"""
Модели базы данных для CRM фонда целевого капитала.

Здесь описано, как устроены таблицы: доноры, целевые капиталы, платежи.
Связи между ними отражают логику из бизнес-требований (BR-01, BR-16, BR-17, BR-18).

Используется SQLAlchemy — это позволяет легко переключить хранилище
с SQLite (файл) на PostgreSQL для продакшена, не переписывая код.
"""
from datetime import datetime, date
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Date, DateTime, ForeignKey, Text
)
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


class Capital(Base):
    """Целевой капитал (эндаумент). BR-17, BR-20.

    Тело капитала (body) не расходуется — оно передаётся в управляющую
    компанию. Сумма сборов считается из связанных платежей.
    """
    __tablename__ = "capitals"

    id = Column(Integer, primary_key=True)
    number = Column(Integer, nullable=False)          # порядковый номер (1..16 и далее)
    code = Column(String(20), unique=True)            # код для интеграции, напр. "ck6"
    name = Column(String(300), nullable=False)        # название
    body = Column(Float, default=0)                   # тело капитала, ₽ (не расходуется)
    status = Column(String(30), default="Активен")    # Активен / Формируется / Закрыт
    created_at = Column(DateTime, default=datetime.utcnow)

    payments = relationship("Payment", back_populates="capital")


class Donor(Base):
    """Донор (даритель). BR-01, BR-04, BR-05.

    Показатели (сумма, средний чек, количество) НЕ хранятся в этой таблице,
    а считаются из платежей — так их нельзя рассогласовать вручную (BR-16).
    """
    __tablename__ = "donors"

    id = Column(Integer, primary_key=True)
    name = Column(String(300), nullable=False)
    email = Column(String(200), index=True)
    phone = Column(String(50), index=True)
    donor_type = Column(String(20), default="Физлицо")  # Физлицо / Юрлицо (BR-04)
    segment = Column(String(50))                          # сегмент (BR-06)
    faculty = Column(String(100))                         # факультет (из базы выпускников, BR-09)
    grad_year = Column(String(10))                        # год выпуска
    job = Column(String(300))                             # работа, должность
    is_anonymous = Column(Boolean, default=False)         # анонимный донор (BR-05)
    comment = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    payments = relationship("Payment", back_populates="donor",
                            cascade="all, delete-orphan")


class Payment(Base):
    """Платёж (пожертвование). BR-11, BR-13, BR-15.

    Уникальный номер (unique_number) присваивается автоматически на сервере,
    последовательно, без дублей — это закрывает главную боль ручного учёта.
    """
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True)
    unique_number = Column(String(30), unique=True, nullable=False)  # П-100001 (BR-11)
    amount = Column(Float, nullable=False)                           # сумма, ₽
    payment_date = Column(Date, default=date.today)
    source = Column(String(30), default="ЮKassa")                    # ЮKassa / Банк / Наличные
    is_recurrent = Column(Boolean, default=False)                    # рекуррент (BR-15)
    subscription_id = Column(String(50))                             # id подписки у агрегатора
    status = Column(String(20), default="Учтён")                     # Учтён / Неопознан / Дубль / Возврат
    external_id = Column(String(100))                                # id транзакции в источнике
    created_at = Column(DateTime, default=datetime.utcnow)

    donor_id = Column(Integer, ForeignKey("donors.id"))
    capital_id = Column(Integer, ForeignKey("capitals.id"))

    donor = relationship("Donor", back_populates="payments")
    capital = relationship("Capital", back_populates="payments")
