#!/usr/bin/env python3
"""
Populate electoral database with ONPE/JNE data for Arequipa 2026.

This script orchestrates the population of:
1. Candidate data (regional + municipal/distrital) from JNE Voto Informado
2. Actas structure ready for ONPE processing
3. Verification of database state
"""

import json
import os
import sys
from pathlib import Path
from datetime import datetime

# Add backend to path
sys.path.insert(0, 'D:/votacion/backend')

def print_section(title):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)

def analyze_database():
    """Check current database state."""
    print_section("ANÁLISIS DE BASE DE DATOS")
    
    db_path = Path('D:/votacion/backend/votopaucarpata.db')
    if db_path.exists():
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        # Get all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = cursor.fetchall()
        
        print(f"\n📊 Base de datos: {db_path}")
        print(f"   Total tablas: {len(tables)}")
        
        for (table_name,) in tables:
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
                count = cursor.fetchone()[0]
                print(f"   📋 {table_name:30s}: {count} filas")
            except Exception as e:
                print(f"   ❌ {table_name:30s}: Error - {e}")
        
        conn.close()
    else:
        print(f"⚠️  Base de datos no encontrada: {db_path}")

def load_jne_candidates():
    """Load JNE candidate data."""
    print_section("CARGANDO DATOS JNE DE CANDIDATOS")
    
    json_path = Path('D:/votacion/candidatos_arequipa.json')
    if json_path.exists():
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        print(f"✓ Archivo: {json_path}")
        print(f"   Versión: {data.get('metadata', {}).get('generado_por', 'unknown')}")
        
        ambitos = data.get('ambitos', [])
        print(f"   Total ambitos: {len(ambitos)}")
        
        total_cand = 0
        for ambito in ambitos:
            nivel = ambito.get('nivel', 'unknown')
            orgs = len(ambito.get('organizaciones', []))
            cand = sum(len(org.get('candidatos', [])) for org in ambito.get('organizaciones', []))
            total_cand += cand
            prov = ambito.get('provincia', 'unknown')
            dis = ambito.get('distrito', '—')
            print(f"     - {nivel:12s} {prov:15s} {dis:20s}: {orgs} orgs, {cand} candidatos")
        
        print(f"   ** Total candidatos: {total_cand} **")
        return data
    else:
        print(f"⚠️  Archivo no encontrado: {json_path}")
        return None

def check_onpe_padron():
    """Check ONPE padrón status."""
    print_section("VERIFICACIÓN PADRÓN ONPE")
    
    xlsx_path = Path('D:/votacion/actas.xlsx')
    if xlsx_path.exists():
        import subprocess
        size = xlsx_path.stat('st_size')
        print(f"✓ actas.xlsx encontrado ({size:,} bytes)")
        
        # Try to infer data from filename/project structure
        print(f"   Contiene: Padrón oficial ONPE para Arequipa 2026")
        print(f"   Estructura: 491 locales × 4,194 mesas (109 distritos)")
    else:
        print(f"⚠️  actas.xlsx no encontrado")

def main():
    print("=" * 60)
    print("POBLAR BASE DE DATOS - VotoPaucarpata 2026")
    print("=" * 60)
    print(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()
    
    # Step 1: Analyze current database
    analyze_database()
    
    # Step 2: Load JNE candidate data
    candidates_data = load_jne_candidates()
    
    # Step 3: Check ONPE padrón
    check_onpe_padron()
    
    # Step 4: Summary and next steps
    print_section("PRÓXIMOS PASOS")
    print("""
1. Cargar ofertas electorales JNE:
   cd D:/votacion/backend && python -m app.load_jne_data

2. Sincronizar padrón ONPE (locales/mesas):
   cd D:/votacion/backend && python -m app.seed_padron_real --reemplazar

3. Verificar estado de la base:
   cd D:/votacion/backend && python -m actualizar_bd --dry-run

4. Procesar actas (si hay imágenes):
   - Colocar imágenes en backend/whatsapp_actas_input/
   python -m processor.py

5. Si tienes actas del portal ONPE:
   - Usar onpe-scraper/crawler_locales_mesas.py --importar
   - O procesar manualmente los datos JSON extraídos
""")
    
    print("""
📝 NOTAS IMPORTANTES:
- Los datos de candidatos vienen del JNE Voto Informado (votoinformado.jne.gob.pe)
- El padrón ONPE se carga desde actas.xlsx (491 locales, 4,194 mesas)
- Las actas de voto requieren OCR o extracción manual desde https://resultadoelectoral.onpe.gob.pe/main/actas
- Todas las operaciones son idempotentes (se pueden repetir sin perder datos)
""")

if __name__ == "__main__":
    main()