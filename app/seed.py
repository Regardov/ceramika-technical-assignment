"""Load the demonstration data into a migrated local database."""

import os

from sqlalchemy import create_engine
from sqlmodel import Session

from app.config import database_url
from app.database import Database, lock_writes
from app.services.fixtures import seed


def main() -> None:
    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 8:
        raise SystemExit("Установите DEMO_PASSWORD длиной от 8 символов.")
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
