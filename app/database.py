"""
Подключение к базе данных.

По умолчанию — SQLite (файл crm.db рядом с проектом). Ничего устанавливать
не нужно, база создаётся сама при первом запуске.

Для продакшена достаточно поменять DATABASE_URL на строку PostgreSQL —
остальной код не меняется. Это и есть «место стыковки» для подрядчика:
    DATABASE_URL = "postgresql://user:pass@host/dbname"
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from .models import Base

# Файловая база SQLite. Для PostgreSQL поменять только эту строку
# (можно через переменную окружения, не трогая код).
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./crm.db")

# connect_args нужен только для SQLite (разрешает доступ из разных потоков)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Создаёт таблицы, если их ещё нет."""
    Base.metadata.create_all(bind=engine)


def get_db():
    """Отдаёт сессию БД одному запросу и закрывает после."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
