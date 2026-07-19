param(
    [string]$ReleaseRoot = "D:\FireRedASR2S-GUI-Release\FireRedASR2S-GUI",
    [string]$OutputRoot = "D:\FireRedASR2S-GUI-Installer"
)

$ErrorActionPreference = "Stop"

$guiRoot = $PSScriptRoot
$repoRoot = (Resolve-Path (Join-Path $guiRoot "..")).Path
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$builder = Join-Path $guiRoot "packaging\build_msi.py"
$source = [System.IO.Path]::GetFullPath($ReleaseRoot)
$output = [System.IO.Path]::GetFullPath($OutputRoot)

if (-not (Test-Path -LiteralPath $python)) { throw "Shared Python environment not found: $python" }
if (-not (Test-Path -LiteralPath $source)) { throw "Binary release not found: $source" }
New-Item -ItemType Directory -Force -Path $output | Out-Null

& $python $builder --source $source --output $output
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Copy-Item -LiteralPath (Join-Path $guiRoot "INSTALLER_README.md") -Destination (Join-Path $output "README.md") -Force
$msiPath = Join-Path $output "FireRedASR2S-GUI-0.6.0.msi"
if (-not (Test-Path -LiteralPath $msiPath)) { throw "MSI was not produced: $msiPath" }
$msi = Get-Item -LiteralPath $msiPath
$cabinets = @(Get-ChildItem -LiteralPath $output -Filter "data*.cab" | Sort-Object Name)
if ($cabinets.Count -eq 0) { throw "External CAB files were not produced in $output" }
$artifacts = @($msi) + $cabinets
$hashLines = foreach ($artifact in $artifacts) {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $artifact.FullName).Hash
    "$hash  $($artifact.Name)"
}
Set-Content -LiteralPath (Join-Path $output "INSTALLER-SHA256.txt") -Value $hashLines -Encoding UTF8
$totalBytes = ($artifacts | Measure-Object Length -Sum).Sum
$packageInfo = @(
    "Product=FireRedASR2S GUI",
    "Version=0.6.0",
    "Architecture=x64",
    "Layout=MSI with external CAB files",
    "ModelWeightsIncluded=false",
    "ArtifactCount=$($artifacts.Count)",
    "TotalBytes=$totalBytes"
)
Set-Content -LiteralPath (Join-Path $output "INSTALLER-INFO.txt") -Value $packageInfo -Encoding UTF8
Write-Host "Installer: $($msi.FullName)"
Write-Host "Cabinets: $($cabinets.Count)"
Write-Host "Size: $([math]::Round($totalBytes / 1GB, 2)) GB"
Write-Host "Checksums: $(Join-Path $output 'INSTALLER-SHA256.txt')"
