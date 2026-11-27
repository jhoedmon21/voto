from app.core.database import SessionLocal
from app.core.models import Usuario

db = SessionLocal()
users = db.query(Usuario).all()
for u in users:
    print(f"{u.email} | {u.rol} | {u.dni}")
db.close()