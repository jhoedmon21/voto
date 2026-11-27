import openpyxl

wb = openpyxl.load_workbook('../actas.xlsx')
ws = wb.active

# Filter Arequipa rows (ubigeo starts with 04)
arequipa_rows = []
for row in ws.iter_rows(min_row=1, max_row=ws.max_row, values_only=True):
    if row[0] and str(row[0]).startswith('04'):
        arequipa_rows.append(row)

print(f"Total Arequipa rows: {len(arequipa_rows)}")
for row in arequipa_rows[:10]:
    print(row)

# Write filtered CSV for crawler_locales_mesas.py --importar
import csv
with open('../onpe-scraper/data/onpe/erm2026/padron_arequipa_oficial.csv', 'w', newline='', encoding='utf-8') as f:
    writer = csv.writer(f)
    writer.writerow(['ubigeo', 'distrito', 'local_codigo', 'local_nombre', 'local_direccion', 'mesa', 'electores'])
    for row in arequipa_rows[1:]:  # skip header
        ubigeo, dept, prov, dist, ccpp, id_local, nombre, direccion, mesa = row
        writer.writerow([ubigeo, dist, id_local, nombre, direccion, mesa, ''])  # electores unknown
        
print(f"Written {len(arequipa_rows)-1} rows to padron_arequipa_oficial.csv")