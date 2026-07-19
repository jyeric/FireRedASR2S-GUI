$ErrorActionPreference = "Stop"

$guiRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $guiRoot "..\.venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "Shared Python environment not found: $python"
    exit 1
}

$env:PYTHONPATH = Join-Path $guiRoot "src"
& $python -m compileall -q (Join-Path $guiRoot "src") (Join-Path $guiRoot "tests")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m unittest discover -s (Join-Path $guiRoot "tests") -v
exit $LASTEXITCODE
