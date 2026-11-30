# run_ui_probe.ps1 — verifica UI dell'addon Ctrl Def in un colpo solo.
#
# 1. avvia Blender in modalita' GUI con il ponte TCP (dietro le altre finestre);
# 2. esegue ctrl_def_ui_probe.py dentro Blender;
# 3. chiude il ponte (solo il PID avviato qui).
#
# Contratto del probe (ctrl_def_ui_probe.py, nei bridge scripts):
# - addon caricato da `__init__.py` alla radice del repo (pacchetto `ctrl_def_mods`);
# - pannello `CTRLDEF_PT_panel`, tab sidebar categoria `DEF Ctrl`;
# - scrittura in %TEMP%\ctrl_def_gui\ : ui_report.txt + PNG
#   ctrl-def-ui-it.png e ctrl-def-ui-en.png (max 1024 px di larghezza);
# - riga di riepilogo `UI_SUMMARY ... flagged=N` per lingua nel report.
#
# Output: report UI_TEXT/UI_SUMMARY (misure deterministiche) + 2 PNG ritagliati
# in %TEMP%\ctrl_def_gui\ e, come ultime righe, il verdetto del check
# geometrico e la riga finale `flagged=N`.
# Porta separata dalla 9878 di ACTD: due probe non vanno mai in conflitto.
param([int]$Port = 9879)

$ErrorActionPreference = 'Stop'
$env:BLENDER_BRIDGE_PORT = "$Port"
$env:PYTHONIOENCODING = 'utf-8'

# Autodiscovery cross-platform di Blender (zero path assoluti hardcoded).
. (Join-Path $PSScriptRoot 'find_blender.ps1')
$install = Get-BlenderInstall
$blender = $install.BlenderExe
$py = $install.BlenderPython
if (-not $blender) { throw "BLENDER_NOT_FOUND | BlenderExe vuoto" }
if (-not $py) { throw "BLENDER_NOT_FOUND | BlenderPython vuoto" }

# Cartella degli script del bridge: qui e' $PSScriptRoot stesso (blender_bridge.py,
# bridge_call.py e ctrl_def_ui_probe.py vivono in tools\scripts). Solo se mancano
# si risale ai parent cercando skills\blender-bridge\scripts (schema ACTD globale).
$scripts = $PSScriptRoot
if (-not (Test-Path (Join-Path $scripts 'blender_bridge.py'))) {
  $scripts = $null
  $base = $PSScriptRoot
  for ($i = 0; $i -lt 5; $i++) {
    $parent = Split-Path -Parent $base
    if (-not $parent) { break }
    $candidate = Join-Path $parent 'skills\blender-bridge\scripts'
    if (Test-Path (Join-Path $candidate 'blender_bridge.py')) { $scripts = $candidate; break }
    $base = $parent
  }
  if (-not $scripts) { $scripts = Join-Path (Split-Path -Parent $PSScriptRoot) 'skills\blender-bridge\scripts' }
}

# Ancora per i moduli Python eseguiti dentro Blender (che non hanno __file__)
$env:CTRL_DEF_SCRIPTS_DIR = $scripts

# Output in area temporanea dedicata a questo addon
$outDir = Join-Path ([IO.Path]::GetTempPath()) 'ctrl_def_gui'
$env:CTRL_DEF_GUI_OUT = $outDir

if (-not (Test-Path $blender)) { throw "Blender non trovato: $blender" }

$proc = Start-Process -FilePath $blender `
  -ArgumentList @('--factory-startup', '--no-window-focus', '--python', ('"' + (Join-Path $scripts 'blender_bridge.py') + '"')) `
  -PassThru -WindowStyle Hidden

$probeExit = 0
try {
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { $ready = $true; break }
  }
  if (-not $ready) { throw "Ponte Blender non in ascolto sulla porta $Port" }
  & $py (Join-Path $scripts 'bridge_call.py') (Join-Path $scripts 'ctrl_def_ui_probe.py')
  $probeExit = $LASTEXITCODE
}
finally {
  # si chiude solo il Blender avviato da questo script
  Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
}

# --- check geometrico deterministico (0 token di visione) --------------------
# Il Visualizzatore deve potersi fermare PRIMA di guardare i PNG: se il
# report ha righe TIGHT o i PNG sono neri/corrotti, il verdetto e' gia' FAIL
# e i token di vision sono sprecati. Il codice decide, non il modello.
# NOTA: usare una versione generica di ui_math_check.py che legga i PNG
# ctrl-def-ui-it.png / ctrl-def-ui-en.png (quella di ACTD cerca actd-ui-*).
$mathCheck = Join-Path $PSScriptRoot 'ui_math_check.py'
if (Test-Path $mathCheck) {
  & $py $mathCheck $outDir
  $mathExit = $LASTEXITCODE
  if ($mathExit -ne 0) {
    Write-Output 'UI_PROBE_FAIL | stage=math_check'
    exit 1
  }
}

# --- riga finale: flagged=N ---------------------------------------------------
# Estratta dall'ultima UI_SUMMARY del report: il verdetto lo danno probe e
# math check, qui il numero viene solo riportato, non interpretato.
try {
  $reportPath = Join-Path $outDir 'ui_report.txt'
  if (Test-Path $reportPath) {
    $summary = (Get-Content $reportPath | Where-Object { $_ -match '^UI_SUMMARY ' } |
      Select-Object -Last 1)
    if ($summary -match 'flagged=(\d+)') {
      Write-Output ('flagged=' + $Matches[1])
    }
  }
} catch {
  # il report manca per un fallimento a monte: il probeExit dice gia' FAIL
}
exit $probeExit
