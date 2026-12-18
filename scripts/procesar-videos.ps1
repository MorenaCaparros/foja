# Prepara un entorno aparte (solo la primera vez) y procesa los videos en esta PC.
# Los parametros se pasan al script de Python, por ejemplo: --modelo medium --cada 3
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
$entorno = Join-Path $raiz ".venv-videos"
$python = Join-Path $entorno "Scripts\python.exe"
$listo = Join-Path $entorno "instalado.ok"

if (-not (Test-Path $listo)) {
    Write-Host "Instalando herramientas (solo la primera vez)..."
    py -3.12 -m venv $entorno
    if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el entorno con Python 3.12" }
    & $python -m pip install --quiet --disable-pip-version-check "faster-whisper==1.2.1" "av>=16,<18" pillow
    if ($LASTEXITCODE -ne 0) { throw "Fallo la instalacion" }
    New-Item -ItemType File $listo | Out-Null
}

& $python (Join-Path $PSScriptRoot "procesar_videos.py") @args
exit $LASTEXITCODE
