"""Import real ONPE padron data into existing venues/tables models."""
import csv
from sqlalchemy import text
from app.core.database import SessionLocal
from app.core.models import Venue, Table

db = SessionLocal()

try:
    with open('../onpe-scraper/data/onpe/erm2026/padron_arequipa_oficial.csv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    
    print(f"Total rows: {len(rows)}")
    
    # Group by local
    locales = {}
    for row in rows:
        key = (row['ubigeo'], row['local_codigo'])
        if key not in locales:
            locales[key] = {
                'ubigeo': row['ubigeo'],
                'distrito': row['distrito'],
                'local_codigo': row['local_codigo'],
                'local_nombre': row['local_nombre'],
                'local_direccion': row['local_direccion'],
                'mesas': []
            }
        locales[key]['mesas'].append(row['mesa'])
    
    print(f"Unique locales: {len(locales)}")
    
    # Create/update venues and tables
    locales_created = 0
    mesas_created = 0
    
    for (ubigeo, local_codigo), data in locales.items():
        # Find or create venue
        venue = db.query(Venue).filter(
            Venue.ubigeo == ubigeo,
            Venue.name == data['local_nombre']
        ).first()
        
        if not venue:
            venue = Venue(
                name=data['local_nombre'],
                sector=data['distrito'],
                address=data['local_direccion'] or f"{data['distrito']}, Arequipa",
                latitude=-16.409047,
                longitude=-71.537451,
                ubigeo=ubigeo,
                total_tables=0
            )
            db.add(venue)
            db.flush()
            locales_created += 1
        
        # Create mesas
        for mesa_num in data['mesas']:
            existing = db.query(Table).filter(Table.numero_mesa == mesa_num).first()
            if not existing:
                mesa = Table(
                    numero_mesa=mesa_num,
                    venue_id=venue.id,
                    electores_habiles=250  # default, will be updated with real data if available
                )
                db.add(mesa)
                mesas_created += 1
    
    # Update venue total_tables
    db.execute(text("""
        UPDATE venues SET total_tables = (
            SELECT COUNT(*) FROM tables WHERE tables.venue_id = venues.id
        )
    """))
    
    db.commit()
    print(f"Created: {locales_created} locales, {mesas_created} mesas")
    
finally:
    db.close()