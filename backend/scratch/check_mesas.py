from app.core.database import SessionLocal
from app.core.models import Table

db = SessionLocal()
mesas = [m.numero_mesa for m in db.query(Table.numero_mesa).limit(20)]
print(mesas)
db.close()