"""
Схемы данных для API (Pydantic).

Описывают, что приходит в запросах и что уходит в ответах —
с автоматической проверкой типов. Это защищает от «мусора» на входе.
"""
from datetime import date
from typing import Optional
from pydantic import BaseModel


# ---------- Капиталы ----------

class CapitalIn(BaseModel):
    number: int
    code: Optional[str] = None
    name: str
    body: float = 0
    status: str = "Активен"


class CapitalOut(CapitalIn):
    id: int
    raised: float = 0

    class Config:
        from_attributes = True


# ---------- Доноры ----------

class DonorIn(BaseModel):
    name: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    donor_type: str = "Физлицо"
    segment: Optional[str] = ""
    faculty: Optional[str] = ""
    grad_year: Optional[str] = ""
    job: Optional[str] = ""
    is_anonymous: bool = False
    comment: Optional[str] = ""
    force: bool = False   # подтвердить сохранение несмотря на дубль


class DonorOut(BaseModel):
    id: int
    name: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    donor_type: str
    segment: Optional[str] = ""
    faculty: Optional[str] = ""
    grad_year: Optional[str] = ""
    job: Optional[str] = ""
    is_anonymous: bool
    # показатели — считаются, а не хранятся
    total: float = 0
    count: int = 0
    avg: float = 0
    is_recurrent: bool = False
    last_date: Optional[str] = None

    class Config:
        from_attributes = True


# ---------- Платежи ----------

class PaymentIn(BaseModel):
    donor_id: int
    amount: float
    payment_date: Optional[date] = None
    capital_id: Optional[int] = None
    source: str = "ЮKassa"
    is_recurrent: bool = False


class PaymentOut(BaseModel):
    id: int
    unique_number: str
    amount: float
    payment_date: date
    source: str
    is_recurrent: bool
    status: str
    donor_id: Optional[int] = None
    capital_id: Optional[int] = None
    donor_name: Optional[str] = None
    capital_name: Optional[str] = None

    class Config:
        from_attributes = True
