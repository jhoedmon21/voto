from app.core.database import SessionLocal
from sqlalchemy import text

with open("sql/seed_locales_mesas_arequipa.sql", "r", encoding="utf-8") as f:
    sql = f.read()

db = SessionLocal()
try:
    # Split by semicolon and execute each statement
    statements = [s.strip() for s in sql.split(";") if s.strip() and not s.strip().startswith("--")]
    for stmt in statements:
        if stmt:
            db.execute(text(stmt))
    db.commit()
    print("Seed executed successfully!")
except Exception as e:
    db.rollback()
    print(f"Error: {e}")
finally:
    db.close()