param(
    # Finestre di suite passate dal gate (-Suites): filtro sui nomi delle funzioni test_*.
    [string]$Suites = "",
    [string]$BlenderExe = ""
)

$ErrorActionPreference = "Stop"

# Autodiscovery cross-platform di Blender (zero path assoluti hardcoded).
. (Join-Path $PSScriptRoot "find_blender.ps1")
$blenderInfo = Get-BlenderInstall -HintExe $BlenderExe
$blender = $blenderInfo.BlenderExe

$root = (Get-Item "$PSScriptRoot\..\..").FullName
$testFile = Join-Path $root "tests\test_ctrl_def.py"
$testSnapshot = Join-Path $root "tests\test_ctrl_def_snapshot.py"
$outFile = Join-Path $root "tests\test_out.txt"
$pyRunner = Join-Path $root "tests\run_blender.py"

# Runner temporaneo per Blender: carica e registra l'addon, poi importa ed esegue i test
$runner = @'
import sys, os
# L'addon non modifica sys.path (policy Blender Extensions): la radice del repo
# e la cartella dei test le aggiunge il runner, prima di ogni import.
_tests_dir = os.path.dirname(os.path.abspath(__file__))
_root = os.path.dirname(_tests_dir)
_test_file = os.path.join(_tests_dir, "test_ctrl_def.py")
_test_snapshot = os.path.join(_tests_dir, "test_ctrl_def_snapshot.py")
sys.path.append(_root)
sys.path.append(_tests_dir)
import importlib.util

# Carica e registra l'addon (entry point multi-modulo) prima di eseguire i test
addon_path = os.path.join(_root, "__init__.py")
# Caricamento come package: senza submodule_search_locations __init__.py prende
# il ramo degli import relativi e fallisce con ModuleNotFoundError 'ctrl_def_addon'.
addon_spec = importlib.util.spec_from_file_location(
    "ctrl_def_addon", addon_path,
    submodule_search_locations=[os.path.dirname(addon_path)])
mod = importlib.util.module_from_spec(addon_spec)
# Necessario: i sottoimport relativi (from .ctrl_def_mods...) cercano prima il
# genitore "ctrl_def_addon" in sys.modules; senza registrazione va su sys.path
# e fallisce con ModuleNotFoundError.
sys.modules["ctrl_def_addon"] = mod
addon_spec.loader.exec_module(mod)
mod.register()

passati = 0
falliti = 0
try:
    spec = importlib.util.spec_from_file_location("test_ctrl_def", _test_file)
    tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tests)
    suites = [s.strip().lower() for s in os.environ.get("CTRLDEF_SUITES", "").split(",") if s.strip()]
    for name in sorted(dir(tests)):
        obj = getattr(tests, name)
        if callable(obj) and name.startswith("test_"):
            if suites and not any(s in name.lower() for s in suites):
                continue
            try:
                obj()
                print("PASS", name)
                passati += 1
            except Exception as e:
                print("FAIL", name, repr(e))
                falliti += 1
    # Secondo file: test snapshot/diff/rollback/atomic (feature v0.5)
    if os.path.exists(_test_snapshot):
        spec2 = importlib.util.spec_from_file_location("test_ctrl_def_snapshot", _test_snapshot)
        tests2 = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(tests2)
        for name in sorted(dir(tests2)):
            obj = getattr(tests2, name)
            if callable(obj) and name.startswith("test_"):
                if suites and not any(s in name.lower() for s in suites):
                    continue
                try:
                    obj()
                    print("PASS", name)
                    passati += 1
                except Exception as e:
                    print("FAIL", name, repr(e))
                    falliti += 1
finally:
    try:
        mod.unregister()
    except Exception as e:
        print("WARN unregister:", repr(e))

print("RISULTATO passati={} falliti={} totale={}".format(passati, falliti, passati + falliti))
sys.exit(1 if falliti > 0 else 0)
'@
# BOM vietato: UTF8 di PowerShell 5.1 (Set-Content/out-file) scrive la sequenza
# EF BB BF in testa al sorgente Python.
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText($pyRunner, $runner, $utf8NoBom)

# --factory-startup: gli addon utente (es. blendkit) scrivono su stderr e, con
# $ErrorActionPreference = "Stop", PowerShell interrompe la pipe 2>&1 prima che
# lo script Python parta. Con "Continue" e l'exit code riportato, il verdetto resta corretto.
$prevEA = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$env:CTRLDEF_SUITES = $Suites
$outBl = @(& $blender --background --factory-startup --python "$pyRunner" 2>&1)
Remove-Item Env:CTRLDEF_SUITES -ErrorAction SilentlyContinue
$exitCode = $LASTEXITCODE
$ErrorActionPreference = $prevEA

# Tee-Object in PowerShell 5.1 scrive UTF-16 LE (FF FE): verify.ps1 e gli agenti
# rileggono test_out.txt, che deve essere UTF-8 senza BOM.
$lines = @($outBl | ForEach-Object { "$_" })
[IO.File]::WriteAllLines($outFile, $lines, $utf8NoBom)
$outBl | Write-Output

# Blender restituisce 0 anche se lo script Python e' andato in Traceback: la
# riga RISULTATO e' l'unica fonte di verita' (verify.ps1 la cerca su stdout).
$risultato = $lines | Where-Object { $_ -match '^RISULTATO\s+passati=(\d+)\s+falliti=(\d+)\s+totale=(\d+)\s*$' } | Select-Object -Last 1
if ($risultato -match 'falliti=(\d+)') { $falliti = [int]$Matches[1] } else { $falliti = 1 }
if (-not $risultato -or $falliti -gt 0 -or $exitCode -ne 0) { exit 1 }
exit 0
