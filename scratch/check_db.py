from app.core.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
tables = db.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
print("Tables:", [t[0] for t in tables])
for t in tables:
    name = t[0]
    count = db.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
    print(f"  {name}: {count} rows")
db.close()