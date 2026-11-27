#!/usr/bin/env pwsh
<#
.SYNOPSIS
Script completo para poblar el sistema VotoPaucarpata con datos de actas,
candidatos y padrón ONPE para las Elecciones Regionales y Municipales 2026 de Arequipa.

DESCRIPTION
Ejecuta en orden las siguientes operaciones:
1. Cargar ofertas electorales JNE (candidatos regional y municipal)
2. Sincronizar padrón ONPE (locales y mesas)
3. Verificar estado de la base de datos
4. Opcional: Procesar actas desde el portal ONPE

USO:
    .\poblar_todo.ps1
    .\poblar_todo.ps1 --dry-run   # solo muestra qué haría sin ejecutar
    .\poblar_todo.ps1 --skip-jne   # salta la carga de candidatos JNE
    .\poblar_todo.ps1 --skip-padron  # salta la sincronización de padrón
#>

param(
    [Switch]$DryRun,
    [Switch]$SkipJNE,
    [Switch]$SkipPadron,
    [Switch]$ProcessActas,
    [Switch]$Help
)

if ($Help) {
    "Uso: .\poblar_todo.ps1 [-DryRun] [-SkipJNE] [-SkipPadron] [-ProcessActas]"
    exit 0
}

$backend = "D:/votacion/backend"
$python = "python"

# Verificar que Python esté disponible
try {
    $ver = & "$python" --version 2>&1
    Write-Host "✓ Python encontrado: $ver" -ForegroundColor Green
} catch {
    Write-Warning "⚠ Python no en PATH. Usando ruta completa..."
    $python = "D:\Program Files\Python311\python.exe"
}

function Ejecutar-Paso($nombre, $comando) {
    Write-Host "`n" + "="*60 -ForegroundColor Cyan
    Write-Host "PASO: $nombre" -ForegroundColor Cyan
    Write-Host "="*60 -ForegroundColor Cyan
    
    if ($DryRun) {
        Write-Host "[dry-run] Ejecutaría: $comando"` -ForegroundColor Yellow
        return 0
    }
    
    Write-Host "Ejecutando..." -ForegroundColor White
    $resultado = & "$python" "$comando" 2>&1
    $resultado
}

# -------------------------------------------------------------------------
# PASO 1: Cargar ofertas electorales JNE
# -------------------------------------------------------------------------
if (-not $SkipJNE) {
    $mensaje = if ($DryRun) {"Mostrará los candidatos JNE"} else {"Cargando candidatos JNE (regional + municipal/distrital)"}
    Write-Host "`n$mensaje`n" -ForegroundColor Yellow
    
    $comando = "cd '$backend' && & '$python' -m app.load_jne_data"
    $salida = Ejecutar-Paso "Cargar ofertas JNE" $comando
    
    # Verificar si hubo errores
    if (-not $DryRun) {
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "⚠ app.load_jne_data terminó con código $LASTEXITCODE"
            Write-Host "   Esto podría ser por: API no disponible, usando datos mock" -ForegroundColor DarkYellow
        }
    }
}
else {
    Write-Host "`n⚠ Paso 1 (JNE) omitido por parámetro -SkipJNE`n" -ForegroundColor DarkYellow
}

# -------------------------------------------------------------------------
# PASO 2: Sincronizar padrón ONPE (locales y mesas)
# -------------------------------------------------------------------------
if (-not $SkipPadron) {
    Write-Host "`nCargando padrón ONPE (locales 491 + mesas 4194)..." -ForegroundColor Yellow
    
    $comando = "cd '$backend' && & '$python' -m app.seed_padron_real --reemplazar"
    $salida = Ejecutar-Paso "Sincronizar padrón ONPE" $comando
    
    if (-not $DryRun) {
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "⚠ app.seed_padron_real terminó con código $LASTEXITCODE"
            Write-Host "   Verifique que actas.xlsx existe y es válido" -ForegroundColor DarkYellow
        }
    }
}
else {
    Write-Host "`n⚠ Paso 2 (Padrón) omitido por parámetro -SkipPadron`n" -ForegroundColor DarkYellow
}

# -------------------------------------------------------------------------
# PASO 3: Verificar estado de la base de datos
# -------------------------------------------------------------------------
Write-Host "`nVerificando estado de la base de datos..." -ForegroundColor Yellow
$comando = "cd '$backend' && & '$python' -m actualizar_bd --dry-run"
$salida = Ejecutar-Paso "Verificar base de datos" $comando

# -------------------------------------------------------------------------
# PASO 4: Procesar actas (opcional)
# -------------------------------------------------------------------------
if ($ProcessActas) {
    Write-Host "`nProcesando actas del ONPE portal..." -ForegroundColor Yellow
    
    # Verificar si hay imágenes en la carpeta de entrada
    $carpeta_actas = "$backend\whatsapp_actas_input"
    $archivos_acta = Get-ChildItem -Path $carpeta_acta -Filter "*.jpg,*.png,*.webp" -ErrorAction SilentlyContinue
    
    if ($archivos_acta) {
        Write-Host "Encontrados $($archivos_acta.Count) archivo(s) de acta en whatsapp_actas_input" -ForegroundColor Green
        Write-Host "Ejecutando processor.py..." -ForegroundColor White
        $comando = "cd '$backend' && & '$python' -m processor.py"
        $salida = Ejecutar-Paso "Procesar actas con OCR" $comando
    }
    else {
        Write-Host "No hay imágenes en whatsapp_actas_input" -ForegroundColor DarkYellow
        Write-Host "Para procesar actas desde el portal ONPE:" -ForegroundColor DarkYellow
        Write-Host "1. Descargar actas de https://resultadoelectoral.onpe.gob.pe/main/actas" -ForegroundColor Gray
        Write-Host "2. Colocar imágenes en $carpeta_acta" -ForegroundColor Gray
        Write-Host "3. Ejecutar nuevamente con -ProcessActas" -ForegroundColor Gray
        
        # Alternativa: Extraer estructura de actas
        Write-Host "`nEjecutando download_actas.py para extraer estructura..." -ForegroundColor Cyan
        $scripts = "$scripts/../onpe-scraper/download_actas.py"
        if (Test-Path $scripts) {
            $comando = "cd '$($backend/../onpe-scraper)' && & '$python' download_actas.py"
            Ejecutar-Paso "Extraer estructura ONPE" $comando
        }
    }
}
else {
    Write-Host "`n⚠ Paso 4 (Actas) omitido. Use -ProcessActas para procesar actas.`n" -ForegroundColor DarkYellow
}

# -------------------------------------------------------------------------
# RESUMEN FINAL
# -------------------------------------------------------------------------
Write-Host "`n" + "="*60 -ForegroundColor Cyan
Write-Host "RESUMEN DE POBLACIÓN" -ForegroundColor Cyan
Write-Host "="*60 -ForegroundColor Cyan
Write-Host "Modo: $($if ($DryRun) {'DRY-RUN (solo lectura)'} else {'EJECUCIÓN COMPLETA'})" -ForegroundColor White
Write-Host "JNE candidates: $($if ($SkipJNE) {'OMITIDO' else 'COMPLETADO'})" -ForegroundColor White
Write-Host "ONPE padrón: $($if ($SkipPadron) {'OMITIDO' else 'COMPLETADO'})" -ForegroundColor White
Write-Host "Actas processing: $($if ($ProcessActas) {'SOLICITADO' else 'NO SOLICITADO (use -ProcessActas)'})" -ForegroundColor White
Write-Host "`nPara ejecutar de nuevo sin dry-run: .\\poblar_todo.ps1" -ForegroundColor Green
Write-Host "Para procesar actas: .\\poblar_todo.ps1 -ProcessActas" -ForegroundColor Green
Write-Host "="*60 -ForegroundColor Cyan