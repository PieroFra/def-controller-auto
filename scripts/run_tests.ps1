# scripts/run_tests.ps1 — runner pubblico per la suite CTRL_DEF (clone da GitHub).
# Esegue Blender headless con ambiente pulito (--factory-startup), carica e
# registra __init__.py dell'addon e lancia tutte le funzioni test_* di
# tests/test_ctrl_def.py.
# Uso:  .\scripts\run_tests.ps1 [-BlenderExe <percorso\blender.exe>]
# Exit: 0 se falliti==0, altrimenti 1.
param(
    [string]$BlenderExe = ""
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Bootstrap = Join-Path $PSScriptRoot "run_ctrl_def_tests.py"
$TempRoot = [System.IO.Path]::GetTempPath()
$LogFile = Join-Path $TempRoot "ctrl_def_run_tests.log"

# Blender: se non passato, autodiscovery (env BLENDER_EXE/BLENDER_BIN, PATH, install standard).
if (-not $BlenderExe) {
    . (Join-Path $PSScriptRoot "..\tools\scripts\find_blender.ps1")
    $blenderInfo = Get-BlenderInstall
    $BlenderExe = $blenderInfo.BlenderExe
}
if (-not (Test-Path -LiteralPath $BlenderExe)) {
    $cmd = Get-Command blender -ErrorAction SilentlyContinue
    if ($null -ne $cmd) {
        $BlenderExe = $cmd.Source
        Write-Host "[run_tests] Default non trovato, uso blender nel PATH: $BlenderExe"
    } else {
        Write-Host "[run_tests] ERRORE: blender.exe non trovato (hint='$BlenderExe', env BLENDER_EXE/BLENDER_BIN assenti, nessun 'blender' nel PATH)."
        exit 1
    }
}

Write-Host "[run_tests] Blender: $BlenderExe"
Write-Host "[run_tests] Repository: $RepoRoot"
Write-Host "[run_tests] Log: $LogFile"

# --factory-startup: nessun addon utente caricato; "--" separa gli argomenti
# passati allo script Python (radice del repository)
$blenderArgs = @(
    "--background",
    "--factory-startup",
    "--python", $Bootstrap,
    "--python-exit-code", "1",
    "--", $RepoRoot
)

$output = & $BlenderExe @blenderArgs 2>&1 | Tee-Object -FilePath $LogFile
$blenderCode = $LASTEXITCODE

# Riverbera su stdout le righe di esito dei test (PASS/FAIL) per il CI
foreach ($line in $output) {
    $s = "$line"
    if ($s -match '^(PASS|FAIL) ') {
        Write-Host $s
    }
}

# Decodifica la riga RISULTATO stampata dal bootstrap Python
$passati = 0; $falliti = -1; $totale = 0; $trovato = $false
foreach ($line in $output) {
    $s = "$line"
    if ($s -match 'RISULTATO passati=(\d+) falliti=(\d+) totale=(\d+)') {
        $passati = [int]$Matches[1]; $falliti = [int]$Matches[2]; $totale = [int]$Matches[3]
        $trovato = $true
    }
}

if (-not $trovato) {
    Write-Host "[run_tests] ERRORE: riga RISULTATO assente (suite non eseguita). Log: $LogFile"
    Write-Host "VERDETTO: FAIL (nessun risultato)"
    exit 1
}

Write-Host "[run_tests] Exit code Blender: $blenderCode"
if ($falliti -eq 0) {
    Write-Host "VERDETTO: OK passati=$passati falliti=$falliti totale=$totale"
    exit 0
}
Write-Host "VERDETTO: FAIL passati=$passati falliti=$falliti totale=$totale"
exit 1
