param(
    [string]$DistRoot = (Join-Path $PSScriptRoot "dist"),
    [string]$WorkRoot = (Join-Path $env:TEMP "fireredasr-gui-pyinstaller")
)

$ErrorActionPreference = "Stop"

$guiRoot = $PSScriptRoot
$repoRoot = (Resolve-Path (Join-Path $guiRoot "..")).Path
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$spec = Join-Path $guiRoot "packaging\FireRedASR2S-GUI.spec"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Shared Python environment not found: $python"
}
& $python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed in the shared .venv."
}

$ffmpeg = & $python -c "import shutil; print(shutil.which('ffmpeg') or '')"
if (-not $ffmpeg -or -not (Test-Path -LiteralPath $ffmpeg)) {
    throw "ffmpeg was not found on PATH. Set up ffmpeg before building."
}

$distPath = [System.IO.Path]::GetFullPath($DistRoot)
$workPath = [System.IO.Path]::GetFullPath($WorkRoot)
New-Item -ItemType Directory -Force -Path $distPath | Out-Null
New-Item -ItemType Directory -Force -Path $workPath | Out-Null

$oldPythonPath = $env:PYTHONPATH
$oldFfmpeg = $env:FIREREDASR_GUI_FFMPEG
try {
    $env:PYTHONPATH = ((Join-Path $guiRoot "src"), $repoRoot, $oldPythonPath | Where-Object { $_ }) -join ";"
    $env:FIREREDASR_GUI_FFMPEG = $ffmpeg
    & $python -m PyInstaller --noconfirm --clean --distpath $distPath --workpath $workPath $spec
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:PYTHONPATH = $oldPythonPath
    $env:FIREREDASR_GUI_FFMPEG = $oldFfmpeg
}

$release = Join-Path $distPath "FireRedASR2S-GUI"
$executable = Join-Path $release "FireRedASR2S-GUI.exe"
if (-not (Test-Path -LiteralPath $executable)) {
    throw "Binary build did not produce: $executable"
}
if (Test-Path -LiteralPath (Join-Path $release "pretrained_models")) {
    throw "Model weights directory was unexpectedly included in the release."
}

Copy-Item -LiteralPath (Join-Path $guiRoot "BINARY_README.md") -Destination (Join-Path $release "README.md") -Force
$licenseRoot = Join-Path $release "licenses"
New-Item -ItemType Directory -Force -Path $licenseRoot | Out-Null
Copy-Item -LiteralPath (Join-Path $guiRoot "LICENSE") -Destination (Join-Path $release "LICENSE") -Force
Copy-Item -LiteralPath (Join-Path $repoRoot "LICENSE") -Destination (Join-Path $licenseRoot "FireRedASR2S-Apache-2.0.txt") -Force
Copy-Item -LiteralPath (Join-Path $guiRoot "THIRD_PARTY_NOTICES.md") -Destination (Join-Path $release "THIRD_PARTY_NOTICES.md") -Force
$runtimeReport = Join-Path $release "RUNTIME-CHECK.json"
$runtimeArguments = "--runtime-check `"$runtimeReport`""
$runtimeProcess = Start-Process -FilePath $executable -ArgumentList $runtimeArguments -WindowStyle Hidden -PassThru -Wait
if ($runtimeProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $runtimeReport)) {
    throw "Packaged runtime check failed with exit code $($runtimeProcess.ExitCode)."
}
$runtimeResult = Get-Content -LiteralPath $runtimeReport -Raw | ConvertFrom-Json
if (-not $runtimeResult.ok) {
    throw "Packaged runtime check reported a failure: $($runtimeResult.error)"
}

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $executable).Hash
$totalBytes = (Get-ChildItem -LiteralPath $release -File -Recurse | Measure-Object Length -Sum).Sum
$buildInfo = @(
    "Product=FireRedASR2S GUI",
    "Version=0.6.0",
    "Architecture=x64",
    "Layout=PyInstaller onedir",
    "ModelWeightsIncluded=false",
    "ExecutableSHA256=$hash",
    "TotalBytes=$totalBytes"
)
Set-Content -LiteralPath (Join-Path $release "BUILD-INFO.txt") -Value $buildInfo -Encoding UTF8

Write-Host "Binary release: $release"
Write-Host "Size: $([math]::Round($totalBytes / 1GB, 2)) GB"
Write-Host "Executable SHA256: $hash"
