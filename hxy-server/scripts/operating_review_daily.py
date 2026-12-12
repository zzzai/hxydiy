"""Read one consistent aggregate snapshot for the local operations archive."""
import json
from datetime import UTC, datetime

from sqlalchemy import text

from app.db.session import SessionLocal
from app.services.operating_review import operating_review


def main():
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '8s'"))
        result = operating_review(db, datetime.now(UTC))
        db.rollback()
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
