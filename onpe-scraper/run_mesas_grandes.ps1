# Corre los distritos de Arequipa de mayor a menor, uno detras de otro.
#
# Por que un archivo y no cinco comandos: `buscar_mesas_locales.py` acepta un
# solo `--distrito` por corrida, y el trabajo son horas. Este archivo las encadena
# y deja el avance por si hay que cortar.
#
# Reanudable por construccion: el scraper solo consulta las mesas que NO estan
# en `data/mesas_onpe.jsonl`, asi que relanzar este script sigue donde quedo.
#
# Uso (desde la raiz del repo):
#     powershell -ExecutionPolicy Bypass -File onpe-scraper\run_mesas_grandes.ps1
#     powershell -ExecutionPolicy Bypass -File onpe-scraper\run_mesas_grandes.ps1 -Solo 040112
#
# La ventana de Chrome se abre sola. Si el WAF pide CAPTCHA, el script PARA y
# espera a que lo resuelvas a mano: no se puede automatizar.
[CmdletBinding()]
param(
    # Distritos a procesar, en orden. Por defecto: los 5 mas grandes.
    [string[]]$Distritos = @('040104', '040112', '040103', '040101', '040102'),
    # Maximo de mesas por tanda (0 = todas las pendientes del distrito).
    [int]$Limite = 0,
    # Espera maxima por CAPTCHA antes de cortar y guardar el avance.
    [int]$EsperaCaptcha = 900,
    # Importar a la BD cada N mesas (0 = solo al final de cada distrito).
    [int]$ImportarCada = 100,
    # Ritmo entre llamadas. NO subir de 0.6 a proposito: esta medido que el WAF
    # reparte el MISMO numero de llamadas por CAPTCHA vaya lento o rapido, asi
    # que acelerar solo quema el presupuesto antes.
    [double]$Pausa = 0.6
)

$ErrorActionPreference = 'Continue'
# El scraper imprime en UTF-8; sin esto PowerShell decodifica la tuberia con
# cp1252 y los acentos llegan al log como "PER�s". Con esto, se leen bien.
$OutputEncoding = [Console]::OutputEncoding = [Text.Encoding]::UTF8

$raiz = Split-Path -Parent $PSScriptRoot
$py = Join-Path $raiz 'backend\venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'buscar_mesas_locales.py'
$log = Join-Path $PSScriptRoot 'data\corrida_mesas.log'

function Say($m) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

Say "=== Corrida de mesas: $($Distritos -join ', ') ==="

$total = 0
foreach ($d in $Distritos) {
    Say "--- Distrito $d ---"

    $args = @($script, '--distrito', $d, '--auto-importar',
              '--importar-cada', $ImportarCada,
              '--pausa', $Pausa, '--espera-captcha', $EsperaCaptcha)
    if ($Limite -gt 0) { $args += @('--limite', $Limite) }

    # El scraper devuelve 1 aunque termine bien: al cerrar, asyncio deja
    # transports sin cerrar y el interpreter avisa por stderr. El avance ya
    # esta en el JSONL, asi que NO se corta la cadena por ese codigo.
    #
    # Se escribe linea a linea con Out-File en UTF-8, y no con Tee-Object, que
    # en PowerShell 5.1 graba en UTF-16 y deja el log a medias con dos
    # codificaciones que no se pueden leer.
    & $py @args 2>&1 | ForEach-Object {
        Write-Host $_
        Add-Content -Path $log -Value $_ -Encoding utf8
    }
    $code = $LASTEXITCODE

    $hechas = (Get-Content (Join-Path $PSScriptRoot 'data\mesas_onpe.jsonl') |
               Measure-Object -Line).Lines
    Say "Distrito $d terminado (exit $code). Acumulado: $hechas mesas en mesas_onpe.jsonl"
    $total = $hechas
}

Say "=== Fin de la corrida. $total mesas acumuladas ==="
Say "Para cargar a la BD lo que falte:  cd backend; venv\Scripts\python.exe -m app.importar_onpe_mesas --actualizar-electores"