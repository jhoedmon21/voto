@echo off
:: ============================================================================
:: Script: Poblar sistema VotoPaucarpata - Elecciones Arequipa 2026
:: ============================================================================
:: Poblado en orden: candidatos JNE -> padrón ONPE -> verificación -> actas
:: ============================================================================

set BACKEND_DIR=D:\votacion\backend
set PYTHON=python

echo.
echo ============================================================================
echo POBLANDO BASE DE DATOS - VotoPaucarpata - Arequipa 2026
echo ============================================================================
echo.

:: Paso 1: Cargar ofertas electorales JNE (candidatos regional + municipal)
echo 1/5 - Cargando ofertas electorales JNE (candidatos regional y municipal)
cd %BACKEND_DIR%
%PYTHON% -m app.load_jne_data
if %errorlevel% neq 0 (
    echo.
    echo WARNING: app.load_jne_data terminó con errorlevel %errorlevel%
    echo "   Puede que la API JNE no esté disponible (usando datos mock)"
    echo "   Los datos mock ya vienen en: D:\votacion\candidatos_arequipa.json"
) else (
    echo   ✓ Carga JNE completada
)

echo.

:: Paso 2: Sincronizar padrón ONPE (locales y mesas from actas.xlsx)
echo 2/5 - Sincronizando padrón ONPE (locales y mesas)
cd %BACKEND_DIR%
%PYTHON% -m app.seed_padron_real --reemplazar
if %errorlevel% neq 0 (
    echo.
    echo WARNING: app.seed_padron_real terminó con errorlevel %errorlevel%
    echo "   Verifique que D:\votacion\actas.xlsx existe"
) else (
    echo   ✓ Padrón ONPE sincronizado
)

echo.

:: Paso 3: Verificar estado de la base de datos
echo 3/5 - Verificando estado de la base de datos
cd %BACKEND_DIR%
%PYTHON% -m actualizar_bd --dry-run
echo.

:: Paso 4: Información sobre procesamiento de actas
echo 4/5 - Procesamiento de actas
echo.
echo "Para procesar actas (requiere imágenes o datos del portal ONPE):"
echo "   Opción A: Colocar imágenes en D:\votacion\backend\whatsapp_actas_input%"
echo "   y ejecutar: python -m processor.py"
echo.
echo "   Opción B: Extraer estructura del portal ONPE:"
echo "   python ..\onpe-scraper\download_actas.py"
echo.

echo 5/5 - Resumen completado
echo.
echo ============================================================================
echo POBLACIÓN TERMINADA
echo ============================================================================
echo.
echo "Próximos pasos:"
echo "1. Revisar resultados con: python -m actualizar_bd"
echo "2. Procesar actas si tiene imágenes: python -m processor.py"
echo "3. Iniciar frontend: cd D:\votacion\frontend && npm run dev"
echo.
pause