import openpyxl

wb = openpyxl.load_workbook('../actas.xlsx')
ws = wb.active
print(f"Rows: {ws.max_row}, Cols: {ws.max_column}")
for row in ws.iter_rows(min_row=1, max_row=min(10, ws.max_row), values_only=True):
    print(row)