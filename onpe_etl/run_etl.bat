@echo off
REM ============================================================
REM  ETL ONPE Arequipa - ERM 2026 (orquestador paso a paso)
REM  Ejecutar desde la raiz del repo: D:\votacion
REM ============================================================
set VENV=backend\venv\Scripts\python.exe

echo.
echo [PASO 1/4] Grabadora de endpoints (resuelve el CAPTCHA tu, una vez)...
%VENV% onpe_etl\discover_endpoints.py
if errorlevel 1 goto fin

echo.
echo [PASO 2/4] Extraccion masiva (reanudable por checkpoint)...
%VENV% onpe_etl\extract_actas.py
if errorlevel 1 goto fin

echo.
echo [PASO 3/4] Carga idempotente en la base de datos...
%VENV% onpe_etl\load_database.py
if errorlevel 1 goto fin

echo.
echo [PASO 4/4] Validacion y reporte final...
%VENV% onpe_etl\validate_results.py

:fin
echo.
echo Reporte: onpe_etl\data\reporte_final.md
pause
