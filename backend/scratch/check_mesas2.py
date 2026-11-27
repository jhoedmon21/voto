from app.core.database import SessionLocal
from app.core.models import Table

db = SessionLocal()
mesas = db.query(Table.numero_mesa).limit(30).all()
print([m[0] for m in mesas])
# count total
total = db.query(Table).count()
print(f"Total mesas: {total}")
db.close()