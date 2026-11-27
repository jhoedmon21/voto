from app.core.database import SessionLocal
from app.core.models import Usuario

db = SessionLocal()
u = db.query(Usuario).filter(Usuario.email == 'admin@computoarequipa.gob.pe').first()
if u:
    print(f"email: {u.email}")
    print(f"hash: {u.password_hash}")
db.close()