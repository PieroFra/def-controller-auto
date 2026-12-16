# package_release.ps1 - packaging release CTRL_DEF (edizione nativa Blender Extensions).
# Legge la versione da bl_info (__init__.py) e da blender_manifest.toml, verifica la
# coincidenza, mette in staging i soli file runtime in una cartella temporanea unica,
# costruisce lo ZIP con `blender --command extension build`, lo valida con
# `blender --command extension validate` e ne verifica il contenuto reale.
# Output: dist\ctrl_def-<versione>.zip + .sha256 + .files.txt
# Riga finale: PACKAGE_OK | zip=<path> | sha256=<hash> | files=<N>  oppure  PACKAGE_FAIL | reason=...
# Nessuna scrittura fuori da dist\ e dalla cartella temporanea di staging.
# Lo staging serve perche' extension build impacchetta la cartella sorgente: solo i
# file runtime entrano nello ZIP, docs/tests/tools/_esperimenti restano fuori.

param(
    [string]$ProjectRoot = (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSCommandPath)))
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $ProjectRoot

function Fail([string]$reason) {
    Write-Output "PACKAGE_FAIL | reason=$reason"
    exit 1
}

# --- 1) Versioni: bl_info vs blender_manifest.toml ----------------------------
$initPath = Join-Path $ProjectRoot '__init__.py'
$manifestPath = Join-Path $ProjectRoot 'blender_manifest.toml'
if (-not (Test-Path $initPath)) { Fail 'init_missing' }
if (-not (Test-Path $manifestPath)) { Fail 'manifest_missing' }

$initText = Get-Content $initPath -Raw
if ($initText -match '"version"\s*:\s*\((\d+)\s*,\s*(\d+)\s*,\s*(\d+)\)') {
    $blInfoVersion = "{0}.{1}.{2}" -f $Matches[1], $Matches[2], $Matches[3]
} else { Fail 'bl_info_version_not_found' }

$manifestText = Get-Content $manifestPath -Raw
if ($manifestText -match '(?m)^\s*version\s*=\s*"([^"]+)"') {
    $manifestVersion = $Matches[1]
} else { Fail 'manifest_version_not_found' }

if ($blInfoVersion -ne $manifestVersion) {
    Fail "version_mismatch bl_info=$blInfoVersion manifest=$manifestVersion"
}
$version = $blInfoVersion
Write-Output "versione=$version (bl_info e manifest coincidono)"

# --- 2) Blender: autodiscovery cross-platform --------------------------------
. (Join-Path $PSScriptRoot 'find_blender.ps1')
try {
    $blender = (Get-BlenderInstall).BlenderExe
} catch {
    Fail ("blender_not_found: " + $_.Exception.Message)
}
if (-not $blender) { Fail 'blender_not_found' }
Write-Output "blender=$blender"

# --- 3) Percorsi di output e staging temporaneo ------------------------------
$distDir = Join-Path $ProjectRoot 'dist'
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$zipPath = Join-Path $distDir "ctrl_def-$version.zip"
$shaPath = Join-Path $distDir "ctrl_def-$version.sha256"
$filesPath = Join-Path $distDir "ctrl_def-$version.files.txt"

$modsDir = Join-Path $ProjectRoot 'ctrl_def_mods'
if (-not (Test-Path -LiteralPath $modsDir)) { Fail 'ctrl_def_mods_missing' }

# Cartella di staging unica (GUID) dentro %TEMP%: mai riusata tra release
$stageDir = Join-Path ([IO.Path]::GetTempPath()) ("ctrl_def_stage_" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$runtimeFiles = @('__init__.py', 'blender_manifest.toml', 'README.md', 'LICENSE')
$stagedModules = New-Object System.Collections.Generic.List[string]

try {
    # --- 4) Staging dei soli file runtime ------------------------------------
    foreach ($rel in $runtimeFiles) {
        $src = Join-Path $ProjectRoot $rel
        if (Test-Path -LiteralPath $src -PathType Leaf) {
            Copy-Item -LiteralPath $src -Destination (Join-Path $stageDir $rel) -Force
        }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stageDir '__init__.py'))) { Fail 'init_not_staged' }
    if (-not (Test-Path -LiteralPath (Join-Path $stageDir 'blender_manifest.toml'))) { Fail 'manifest_not_staged' }

    # Moduli: tutti i .py di ctrl_def_mods (niente __pycache__, niente .pyc)
    $stageMods = Join-Path $stageDir 'ctrl_def_mods'
    New-Item -ItemType Directory -Force -Path $stageMods | Out-Null
    foreach ($py in (Get-ChildItem -LiteralPath $modsDir -Filter '*.py' -File)) {
        Copy-Item -LiteralPath $py.FullName -Destination (Join-Path $stageMods $py.Name) -Force
        $stagedModules.Add($py.Name)
    }
    if ($stagedModules.Count -lt 1) { Fail 'ctrl_def_mods_empty' }
    Write-Output "staging=$stageDir moduli=$($stagedModules.Count)"

    # --- 5) Build e validate dell'estensione --------------------------------
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }

    $buildOutput = & $blender --command extension build --source-dir $stageDir --output-filepath $zipPath 2>&1 | Out-String
    $buildExit = $LASTEXITCODE
    if ($buildExit -ne 0) {
        Write-Output ([string]$buildOutput).TrimEnd()
        Fail "extension_build_failed exit=$buildExit"
    }
    if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
        Write-Output ([string]$buildOutput).TrimEnd()
        Fail 'extension_build_no_zip'
    }
    Write-Output 'extension build: exit=0'

    $validateOutput = & $blender --command extension validate $zipPath 2>&1 | Out-String
    $validateExit = $LASTEXITCODE
    if ($validateExit -ne 0) {
        Write-Output ([string]$validateOutput).TrimEnd()
        Fail "extension_validate_failed exit=$validateExit"
    }
    Write-Output 'extension validate: exit=0'

    # --- 6) Verifica integrita' reale dello ZIP -----------------------------
    $zip = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $names = @($zip.Entries | ForEach-Object { $_.FullName })
        $dupes = $names | Group-Object | Where-Object { $_.Count -gt 1 }
        if ($dupes) { Fail ("zip_duplicate_names: " + (($dupes | ForEach-Object { $_.Name }) -join ', ')) }

        $rootInit = $zip.Entries | Where-Object { $_.FullName -eq '__init__.py' }
        if (-not $rootInit) { Fail 'zip_init_missing_at_root' }
        $reader = New-Object System.IO.StreamReader($rootInit.Open())
        $initContent = $reader.ReadToEnd()
        $reader.Close()
        if ($initContent -notmatch 'bl_info') { Fail 'zip_init_no_bl_info' }
        if ($initContent -notmatch '\bregister\b') { Fail 'zip_init_no_register' }

        if (-not ($names -contains 'blender_manifest.toml')) { Fail 'zip_manifest_missing' }

        $modsEntries = @($names | Where-Object { $_ -match '^ctrl_def_mods/[^/]+\.py$' })
        if ($modsEntries.Count -lt 1) { Fail 'zip_ctrl_def_mods_missing' }
        foreach ($nome in $stagedModules) {
            if (-not ($names -contains "ctrl_def_mods/$nome")) { Fail "zip_module_missing: $nome" }
        }

        # Inventario esatto: nomi delle entry ordinati, base di .files.txt
        $entries = @($names | Sort-Object)
        $fileCount = $entries.Count
    } finally { $zip.Dispose() }

    # --- 7) Hash e inventario del pacchetto ---------------------------------
    $hash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($shaPath, $hash, $utf8)
    [System.IO.File]::WriteAllLines($filesPath, [string[]]$entries, $utf8)
} finally {
    Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
}

# --- 8) Esito ------------------------------------------------------------------
Write-Output "PACKAGE_OK | zip=$zipPath | sha256=$hash | files=$fileCount"
