$ErrorActionPreference = "Stop"

$guiRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $guiRoot "..\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "Shared Python environment not found: $python"
    exit 1
}

$src = Join-Path $guiRoot "src"
$repoRoot = (Resolve-Path (Join-Path $guiRoot "..")).Path
$pathParts = @($src, $repoRoot)
if ($env:PYTHONPATH) { $pathParts += $env:PYTHONPATH }
$env:PYTHONPATH = $pathParts -join ";"

& $python -c "from PySide6 import QtCore, QtWidgets; print('PySide6/Qt', QtCore.qVersion())" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "PySide6 is not installed in the shared .venv. This launcher will not install or modify dependencies."
    exit 1
}

& $python -m fireredasr_gui @args
exit $LASTEXITCODE
