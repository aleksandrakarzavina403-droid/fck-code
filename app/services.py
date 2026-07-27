"""
Бизнес-логика CRM — то, что отличает настоящую систему от таблицы.

Здесь реализованы ключевые требования из БТ:
  - BR-11: автоматический уникальный номер платежа (без дублей)
  - BR-02: поиск дублей донора по email / телефону / ФИО
  - BR-16: пересчёт показателей донора из истории платежей
  - BR-13/BR-27: агрегаты по капиталам и общая аналитика

Показатели донора НИГДЕ не хранятся как поле — они всегда вычисляются
из платежей. Поэтому средний чек не может разойтись с суммой: та самая
ошибка «101 999 / 23 ≠ 4 683,97» здесь невозможна в принципе.
"""
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from . import models


# ---------- BR-11: уникальный номер платежа ----------

def next_payment_number(db: Session) -> str:
    """Возвращает следующий уникальный номер платежа: П-100001, П-100002, ...

    Берётся максимальный существующий номер и увеличивается на 1.
    Присвоение на сервере => двух одинаковых номеров быть не может.
    """
    start = 100000
    last = (
        db.query(models.Payment.unique_number)
        .order_by(models.Payment.id.desc())
        .first()
    )
    if last and last[0] and last[0].startswith("П-"):
        try:
            start = int(last[0].split("-")[1])
        except (IndexError, ValueError):
            pass
    # на случай, если нумерация сбилась — берём максимум из всех
    count = db.query(func.count(models.Payment.id)).scalar() or 0
    number = max(start, 100000 + count) + 1
    return f"П-{number}"


# ---------- BR-02: поиск дублей донора ----------

def find_duplicate(db: Session, name: str, email: str = "", phone: str = "",
                   exclude_id: int = None):
    """Ищет возможный дубль донора по email, телефону или ФИО.

    Возвращает найденного донора и признак совпадения, либо None.
    Используется, чтобы предупредить оператора ДО создания дубля.
    """
    conditions = []
    if email:
        conditions.append(func.lower(models.Donor.email) == email.lower())
    if phone:
        conditions.append(models.Donor.phone == phone)
    if name:
        conditions.append(func.lower(models.Donor.name) == name.lower())
    if not conditions:
        return None

    query = db.query(models.Donor).filter(or_(*conditions))
    if exclude_id:
        query = query.filter(models.Donor.id != exclude_id)
    dup = query.first()
    if not dup:
        return None

    if email and dup.email and dup.email.lower() == email.lower():
        reason = "email"
    elif phone and dup.phone == phone:
        reason = "телефону"
    else:
        reason = "ФИО"
    return {"donor": dup, "reason": reason}


# ---------- BR-16: показатели донора из платежей ----------

def donor_stats(db: Session, donor_id: int) -> dict:
    """Считает показатели донора из его платежей (не из хранимых полей).

    total  — сумма всех учтённых платежей
    count  — их количество
    avg    — средний чек = total / count (всегда сходится)
    is_recurrent — есть ли хоть один рекуррентный платёж
    """
    payments = (
        db.query(models.Payment)
        .filter(models.Payment.donor_id == donor_id,
                models.Payment.status == "Учтён")
        .all()
    )
    total = sum(p.amount for p in payments)
    count = len(payments)
    avg = round(total / count) if count else 0
    last = max(payments, key=lambda p: p.payment_date) if payments else None
    return {
        "total": total,
        "count": count,
        "avg": avg,
        "is_recurrent": any(p.is_recurrent for p in payments),
        "last_date": last.payment_date.isoformat() if last else None,
    }


# ---------- BR-13 / BR-27: аналитика ----------

def capital_raised(db: Session, capital_id: int) -> float:
    """Сколько собрано в конкретный целевой капитал (из платежей)."""
    total = (
        db.query(func.sum(models.Payment.amount))
        .filter(models.Payment.capital_id == capital_id,
                models.Payment.status == "Учтён")
        .scalar()
    )
    return total or 0


def dashboard_stats(db: Session) -> dict:
    """Сводные показатели для дашборда и аналитики."""
    total_raised = db.query(func.sum(models.Payment.amount)).filter(
        models.Payment.status == "Учтён").scalar() or 0
    donors_count = db.query(func.count(models.Donor.id)).scalar() or 0
    payments_count = db.query(func.count(models.Payment.id)).scalar() or 0

    # активные доноры — те, у кого есть платежи
    active = (
        db.query(func.count(func.distinct(models.Payment.donor_id)))
        .filter(models.Payment.status == "Учтён")
        .scalar() or 0
    )
    # рекурренты — доноры хотя бы с одним рекуррентным платежом
    rec = (
        db.query(func.count(func.distinct(models.Payment.donor_id)))
        .filter(models.Payment.is_recurrent == True)  # noqa: E712
        .scalar() or 0
    )
    return {
        "total_raised": total_raised,
        "donors_count": donors_count,
        "payments_count": payments_count,
        "active_donors": active,
        "recurrent_donors": rec,
    }


def top_donors(db: Session, limit: int = 10) -> list:
    """Рейтинг доноров по сумме пожертвований (BR-27, BR-28)."""
    rows = (
        db.query(
            models.Payment.donor_id,
            func.sum(models.Payment.amount).label("total"),
            func.count(models.Payment.id).label("cnt"),
        )
        .filter(models.Payment.status == "Учтён")
        .group_by(models.Payment.donor_id)
        .order_by(func.sum(models.Payment.amount).desc())
        .limit(limit)
        .all()
    )
    result = []
    for donor_id, total, cnt in rows:
        donor = db.query(models.Donor).get(donor_id)
        if donor:
            result.append({
                "id": donor.id,
                "name": "Анонимный даритель" if donor.is_anonymous else donor.name,
                "faculty": donor.faculty,
                "total": total,
                "count": cnt,
            })
    return result
