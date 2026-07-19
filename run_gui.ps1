$ErrorActionPreference = "Stop"

$guiRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $guiRoot "..\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "Shared Python environment not found: $python"
    exit 1
}

& $python -c "import PySide6" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "PySide6 is not installed in the shared .venv. This launcher will not install or modify dependencies."
    exit 1
}

$src = Join-Path $guiRoot "src"
if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$src;$env:PYTHONPATH"
} else {
    $env:PYTHONPATH = $src
}

& $python -m fireredasr_gui @args
exit $LASTEXITCODE
