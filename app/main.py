"""
CRM фонда целевого капитала — сервер (API).

Запуск:  uvicorn app.main:app --reload
Открыть: http://127.0.0.1:8000

Здесь собраны все эндпоинты: доноры, платежи, капиталы, аналитика.
Бизнес-логика вынесена в services.py, модели — в models.py.

МЕСТА СТЫКОВКИ ДЛЯ ПОДРЯДЧИКА (реализуются на этапе разработки):
  - приём вебхука от платёжного агрегатора  → POST /api/webhook/payment
  - загрузка банковской выписки              → POST /api/import/bank
  - интеграция с формой сайта fund.mipt.ru   → тот же webhook с capital_id
  - авторизация и роли (оператор/бухгалтер)  → middleware перед роутами
Эти точки помечены в коде комментарием STUB.
"""
from datetime import date
from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import os

from . import models, schemas, services
from .database import init_db, get_db, engine, SessionLocal

app = FastAPI(title="CRM ФЦК МФТИ", version="1.0")

# создаём таблицы при старте
init_db()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


# ==================== ДОНОРЫ ====================

@app.get("/api/donors", response_model=list[schemas.DonorOut])
def list_donors(q: str = "", db: Session = Depends(get_db)):
    """Список доноров с показателями, посчитанными из платежей."""
    query = db.query(models.Donor)
    if q:
        like = f"%{q.lower()}%"
        query = query.filter(
            models.Donor.name.ilike(like) | models.Donor.email.ilike(like)
        )
    donors = query.order_by(models.Donor.created_at.desc()).all()
    result = []
    for d in donors:
        stats = services.donor_stats(db, d.id)
        out = schemas.DonorOut.model_validate(d)
        out.total = stats["total"]
        out.count = stats["count"]
        out.avg = stats["avg"]
        out.is_recurrent = stats["is_recurrent"]
        out.last_date = stats["last_date"]
        result.append(out)
    return result


@app.get("/api/donors/{donor_id}", response_model=schemas.DonorOut)
def get_donor(donor_id: int, db: Session = Depends(get_db)):
    d = db.query(models.Donor).get(donor_id)
    if not d:
        raise HTTPException(404, "Донор не найден")
    stats = services.donor_stats(db, d.id)
    out = schemas.DonorOut.model_validate(d)
    out.total, out.count, out.avg = stats["total"], stats["count"], stats["avg"]
    out.is_recurrent, out.last_date = stats["is_recurrent"], stats["last_date"]
    return out


@app.post("/api/donors")
def create_donor(data: schemas.DonorIn, db: Session = Depends(get_db)):
    """Создаёт донора. BR-02: если найден дубль и не подтверждено — предупреждает."""
    if not data.force:
        dup = services.find_duplicate(db, data.name, data.email or "", data.phone or "")
        if dup:
            return {
                "duplicate": True,
                "reason": dup["reason"],
                "existing_name": dup["donor"].name,
            }
    d = models.Donor(**data.model_dump(exclude={"force"}))
    db.add(d)
    db.commit()
    db.refresh(d)
    return {"duplicate": False, "id": d.id}


@app.put("/api/donors/{donor_id}")
def update_donor(donor_id: int, data: schemas.DonorIn, db: Session = Depends(get_db)):
    d = db.query(models.Donor).get(donor_id)
    if not d:
        raise HTTPException(404, "Донор не найден")
    for k, v in data.model_dump(exclude={"force"}).items():
        setattr(d, k, v)
    db.commit()
    return {"id": d.id}


@app.delete("/api/donors/{donor_id}")
def delete_donor(donor_id: int, db: Session = Depends(get_db)):
    d = db.query(models.Donor).get(donor_id)
    if not d:
        raise HTTPException(404, "Донор не найден")
    db.delete(d)          # платежи удалятся каскадно
    db.commit()
    return {"ok": True}


# ==================== ПЛАТЕЖИ ====================

def _payment_out(p: models.Payment) -> schemas.PaymentOut:
    out = schemas.PaymentOut.model_validate(p)
    if p.donor:
        out.donor_name = "Анонимный даритель" if p.donor.is_anonymous else p.donor.name
    if p.capital:
        out.capital_name = f"ЦК №{p.capital.number} · {p.capital.name}"
    return out


@app.get("/api/payments", response_model=list[schemas.PaymentOut])
def list_payments(q: str = "", db: Session = Depends(get_db)):
    payments = db.query(models.Payment).order_by(
        models.Payment.payment_date.desc()).all()
    result = [_payment_out(p) for p in payments]
    if q:
        ql = q.lower()
        result = [r for r in result if r.donor_name and ql in r.donor_name.lower()]
    return result


@app.post("/api/payments")
def create_payment(data: schemas.PaymentIn, db: Session = Depends(get_db)):
    """Вносит платёж. BR-11: уникальный номер присваивается автоматически."""
    donor = db.query(models.Donor).get(data.donor_id)
    if not donor:
        raise HTTPException(404, "Донор не найден")
    number = services.next_payment_number(db)   # BR-11
    p = models.Payment(
        unique_number=number,
        amount=data.amount,
        payment_date=data.payment_date or date.today(),
        capital_id=data.capital_id,
        source=data.source,
        is_recurrent=data.is_recurrent,
        donor_id=data.donor_id,
        status="Учтён",
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    # показатели донора пересчитаются автоматически при следующем чтении (BR-16)
    return {"id": p.id, "number": number}


@app.delete("/api/payments/{payment_id}")
def delete_payment(payment_id: int, db: Session = Depends(get_db)):
    p = db.query(models.Payment).get(payment_id)
    if not p:
        raise HTTPException(404, "Платёж не найден")
    db.delete(p)
    db.commit()
    return {"ok": True}


# ==================== КАПИТАЛЫ ====================

@app.get("/api/capitals", response_model=list[schemas.CapitalOut])
def list_capitals(db: Session = Depends(get_db)):
    caps = db.query(models.Capital).order_by(models.Capital.number).all()
    result = []
    for c in caps:
        out = schemas.CapitalOut.model_validate(c)
        out.raised = services.capital_raised(db, c.id)   # BR-13
        result.append(out)
    return result


@app.post("/api/capitals")
def create_capital(data: schemas.CapitalIn, db: Session = Depends(get_db)):
    """BR-17: Фонд заводит целевой капитал сам."""
    c = models.Capital(**data.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": c.id}


@app.put("/api/capitals/{capital_id}")
def update_capital(capital_id: int, data: schemas.CapitalIn, db: Session = Depends(get_db)):
    c = db.query(models.Capital).get(capital_id)
    if not c:
        raise HTTPException(404, "Капитал не найден")
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return {"id": c.id}


@app.delete("/api/capitals/{capital_id}")
def delete_capital(capital_id: int, db: Session = Depends(get_db)):
    c = db.query(models.Capital).get(capital_id)
    if not c:
        raise HTTPException(404, "Капитал не найден")
    db.delete(c)
    db.commit()
    return {"ok": True}


# ==================== АНАЛИТИКА ====================

@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    stats = services.dashboard_stats(db)
    caps = db.query(models.Capital).order_by(models.Capital.number).all()
    stats["capitals"] = [
        {"number": c.number, "name": c.name, "raised": services.capital_raised(db, c.id)}
        for c in caps
    ]
    return stats


@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)):
    stats = services.dashboard_stats(db)
    stats["top_donors"] = services.top_donors(db, 10)
    return stats


# ==================== МЕСТА СТЫКОВКИ (STUB) ====================

@app.post("/api/webhook/payment")
def payment_webhook(db: Session = Depends(get_db)):
    """STUB. Сюда агрегатор (ЮKassa) и форма сайта fund.mipt.ru будут
    присылать платежи автоматически (BR-12, BR-39).
    Подрядчик реализует: разбор данных, поиск донора по email/capital_id,
    дедупликацию, создание платежа. Каркас логики — в services.py."""
    raise HTTPException(501, "Интеграция реализуется на этапе разработки")


@app.post("/api/import/bank")
def import_bank(db: Session = Depends(get_db)):
    """STUB. Загрузка банковской выписки (BR-12) и автосверка (BR-13).
    Подрядчик реализует разбор файла выписки и сопоставление."""
    raise HTTPException(501, "Импорт выписки реализуется на этапе разработки")


# ==================== ФРОНТЕНД ====================

@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))

# отдаём статику (css/js), если появится
if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ==================== ДЕМО-ДАННЫЕ ====================

def seed_demo():
    """Наполняет базу примером при первом запуске, чтобы было что показать.
    Вызывается один раз при старте приложения (см. вызов в конце файла)."""
    db = SessionLocal()
    if db.query(models.Capital).count() == 0:
        caps = [
            models.Capital(number=6, code="ck6", name="Математика и информатика", body=59288359),
            models.Capital(number=1, code="ck1", name="Для развития МФТИ", body=388747838),
            models.Capital(number=10, code="ck10", name="Преподаватели Физтеха", body=221134131),
        ]
        db.add_all(caps)
        db.commit()
        d1 = models.Donor(name="Ленский Александр Анатольевич",
                          email="a.lensky@phystech.edu", donor_type="Физлицо",
                          segment="Синий", faculty="ФПМИ", grad_year="2005")
        d2 = models.Donor(name="Кокорин Евгений", email="kokorin@example.ru",
                          donor_type="Физлицо", segment="Зелёный", faculty="ФПМИ")
        db.add_all([d1, d2])
        db.commit()
        db.add_all([
            models.Payment(unique_number="П-100001", amount=3703, source="ЮKassa",
                          is_recurrent=True, donor_id=d1.id, capital_id=caps[0].id),
            models.Payment(unique_number="П-100002", amount=50000, source="Банк",
                          donor_id=d1.id, capital_id=caps[2].id),
            models.Payment(unique_number="П-100003", amount=350000, source="Банк",
                          donor_id=d2.id, capital_id=caps[0].id),
        ])
        db.commit()
    db.close()


# наполняем демо-данными при импорте приложения (один раз, если база пуста)
seed_demo()
