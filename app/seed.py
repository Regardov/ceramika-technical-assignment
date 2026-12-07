"""Load the demonstration data into a migrated local database."""

from sqlalchemy import create_engine
from sqlmodel import Session

from app.config import database_url, setting
from app.database import Database, lock_writes
from app.services.fixtures import seed


def main() -> None:
    password = setting("DEMO_PASSWORD") or ""
    if len(password) < 8:
        raise SystemExit(
            "Укажите DEMO_PASSWORD длиной от 8 символов в .env или в переменных окружения."
        )
    engine = create_engine(database_url())
    try:
        with Session(engine) as session:
            db = Database(session)
            lock_writes(db)
            seed(db, password)
            session.commit()
    finally:
        engine.dispose()
    print("Демонстрационные данные готовы.")


if __name__ == "__main__":
    main()
