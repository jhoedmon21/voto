#!/usr/bin/env python3
"""
Download and parse ONPE actas from https://resultadoelectoral.onpe.gob.pe/main/actas

This script:
1. Fetches the ONPE results page
2. Extracts acta download links (by department/province/district)
3. Optionally downloads acta PDFs/ images
4. Prepares data structure for database population

The ONPE results page typically contains actas organized by:
- Departamento (department)
- Provincia (province) 
- Distrito (district)
- Mesa (voting table number)
"""

import json
import os
import re
import sys
from pathlib import Path
from datetime import datetime

# Add backend to path for database models
sys.path.insert(0, 'D:/votacion/backend')

def fetch_onpe_actas_page():
    """Fetch the ONPE actas results page."""
    url = "https://resultadoelectoral.onpe.gob.pe/main/actas"
    print(f"Fetching: {url}")
    
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        with urllib.request.urlopen(req, timeout=30) as response:
            html = response.read().decode('utf-8')
        return html
    except Exception as e:
        print(f"Error fetching page: {e}")
        return None

def extract_acta_links(html):
    """Extract acta download links from the HTML."""
    if not html:
        return []
    
    links = []
    
    # Look for download buttons with class btn_descargar_acta
    # Pattern: <li ...><span class="material-icons version-movil">download</span> Ver Acta De Escrutinio </li>
    pattern = r'btn_descargar_acta[^>]*>(?:.*?<span[^>]*>download<\/span>)?(?:.*?)Ver Acta De Escrutinio'
    
    # Also look for href attributes near these buttons
    # ONPE typically links to PDFs or Excel files
    download_pattern = r'href="([^"]*acta[^"]*)"'
    
    # Find all potential download links
    href_matches = re.findall(download_pattern, html, re.IGNORECASE)
    
    for href in href_matches:
        # Filter for acta-related links
        if any(kw in href.lower() for kw in ['acta', 'escrutinio', 'mesa', '04']):
            # Make relative URLs absolute
            if href.startswith('/'):
                href = f"https://resultadoelectoral.onpe.gob.pe{href}"
            elif not href.startswith('http'):
                href = f"https://resultadoelectoral.onpe.gob.pe/{href}"
            
            # Extract department/province/district info from nearby text
            links.append({
                'url': href,
                'text': href[:100] if href else 'unknown'
            })
    
    # Also try to find department/province/district organization from the page
    # ONPE organizes by ubigeo codes (04 for Arequipa, then province codes)
    ubigeo_pattern = r'04\d{4}'  # Arequipa ubigeos: 040101 to 040899
    ubigeos = re.findall(ubigeo_pattern, html)
    
    # Remove duplicates while preserving order
    seen = set()
    unique_ubigeos = []
    for ub in ubigeos:
        if ub not in seen:
            seen.add(ub)
            unique_ubigeos.append(ub)
    
    return links, unique_ubigeos

def parse_acta_structure(html):
    """Parse the structure of actas from the page.
    
    Returns organized data by department/province/district/mesa.
    """
    if not html:
        return {}
    
    structure = {
        'departamentos': {},
        'total_actas': 0,
        'fecha_consulta': datetime.now().isoformat()
    }
    
    # Look for Arequipa department mentions
    arequipa_pattern = r'Arequipa[^<]*'
    if re.search(arequipa_pattern, html, re.IGNORECASE):
        structure['departamento'] = 'AREQUIPA'
    
    # Look for province names
    provinces = ['AREQUIPA', 'CAMANA', 'CARAVELI', 'CASTILLA', 
                 'CAYLLOMA', 'CONDESUYOS', 'ISLAY', 'LA UNIÓN']
    
    for prov in provinces:
        if re.search(re.escape(prov), html, re.IGNORECASE):
            # Try to find associated districts/actas
            structure['provincias'] = structure.get('provincias', {})
            structure['provincias'][prov] = {
                'distritos': {},
                'total_mesas': 0
            }
    
    # Look for mesa numbers (6-digit codes)
    mesa_pattern = r'mesa[^\d]{0,2}(\d{6})|numero_mesa[^\d]{0,2}(\d{6})|04\d{2}\d{3}[0-9]{3}'
    mesa_matches = re.findall(mesa_pattern, html, re.IGNORECASE)
    
    # Flatten the matches (re.findall with groups returns tuples)
    mesas = []
    for match in mesa_matches:
        for m in match:
            if m and len(m) == 6 and m.isdigit():
                mesas.append(m)
                break
    
    # Deduplicate mesas
    seen_mesas = set()
    unique_mesas = []
    for mesa in mesas:
        if mesa not in seen_mesas:
            seen_mesas.add(mesa)
            unique_mesas.append(mesa)
    
    structure['total_actas'] = len(unique_mesas)
    structure['mesas'] = sorted(unique_mesas)[:50]  # Limit preview
    
    return structure

def main():
    print("=" * 70)
    print("ONPE ACTAS EXTRACTOR")
    print("=" * 70)
    print(f"URL: https://resultadoelectoral.onpe.gob.pe/main/actas")
    print()
    
    # Step 1: Fetch the page
    html = fetch_onpe_actas_page()
    if not html:
        print("❌ No se pudo obtener la página. Verifique la conexión.")
        return
    
    print(f"✓ Página obtenida ({len(html)} caracteres)")
    
    # Step 2: Extract download links
    links, ubigeos = extract_acta_links(html)
    print(f"\n📎 Enlaces de descarga encontrados: {len(links)}")
    for link in links[:10]:  # Show first 10
        print(f"  - {link['text']}")
    if len(links) > 10:
        print(f"  ... y {len(links) - 10} más")
    
    # Step 3: Parse structure
    print("\n" + "=" * 70)
    print("Estructura de Actas")
    print("=" * 70)
    structure = parse_acta_structure(html)
    
    if 'departamento' in structure:
        print(f"\nDepartamento: {structure['departamento']}")
    
    if 'provincias' in structure:
        print(f"\nProvincias encontradas: {list(structure['provincias'].keys())}")
        for prov, data in structure['provincias'].items():
            print(f"  - {prov}: {data.get('total_mesas', 0)} mesas")
    
    if 'total_actas' in structure:
        print(f"\nTotal de actas estimadas: {structure['total_actas']}")
    
    if 'mesas' in structure and structure['mesas']:
        print(f"\nMuestras de números de mesa: {structure['mesas'][:10]}")
    
    # Step 4: Save structured data for database population
    print("\n" + "=" * 70)
    print("Guardando datos estructurados")
    print("=" * 70)
    
    output_path = Path('D:/votacion/onpe_actas_structure.json')
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(structure, f, ensure_ascii=False, indent=2)
    
    # Also save the links for reference
    links_path = Path('D:/votacion/onpe_acta_links.json')
    with open(links_path, 'w', encoding='utf-8') as f:
        json.dump({'links': links, 'ubigeos': ubigeos}, f, ensure_ascii=False, indent=2)
    
    print(f"✓ Datos guardados en: {output_path}")
    print(f"✓ Enlaces guardados en: {links_path}")
    
    # Step 5: Next steps guidance
    print("\n" + "=" * 70)
    print("SIGUIENTES PASOS")
    print("=" * 70)
    print("""
1. Revisar onpe_actas_structure.json para verificar la organización
2. Descargar losactas PDFs individuales (usando los links de la step 2)
3. Colocar imágenes/PDFs en backend/whatsapp_actas_input/
4. Ejecutar: python -m processor.py (OCR processing)
5. O usar los datos directamente con: python -m actualizar_bd --dry-run
""")
    
    return structure

if __name__ == "__main__":
    result = main()
    if result:
        print(json.dumps(result, ensure_ascii=False, indent=2))