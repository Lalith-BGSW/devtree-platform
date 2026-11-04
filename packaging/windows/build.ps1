param(
    [string]$Python = "",
    [switch]$SkipInstall,
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
if (-not $Python) {
    $Python = Join-Path $Root "backend/.venv/Scripts/python.exe"
}
if (-not (Test-Path $Python)) {
    throw "Python environment not found: $Python. Create backend/.venv and install backend/requirements.txt first."
}
$Python = (Resolve-Path $Python).Path

Push-Location $Root
try {
    if (-not $SkipInstall) {
        & $Python -m pip install -r packaging/windows/requirements.txt
        if ($LASTEXITCODE -ne 0) { throw "Packaging dependency installation failed." }
    }
    if (-not $SkipFrontendBuild) {
        & npm.cmd --prefix frontend run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    }
    & $Python backend/scripts/runtime_paths_test.py
    if ($LASTEXITCODE -ne 0) { throw "Runtime path tests failed." }
    & $Python -m PyInstaller --noconfirm --clean --distpath dist/windows --workpath build/windows packaging/windows/DevtreePlatform.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
    $Package = Join-Path $Root "dist/windows/DevtreePlatform"
    Copy-Item packaging/windows/README.md (Join-Path $Package "README.md")
    & $Python packaging/windows/smoke_test.py (Join-Path $Package "DevtreePlatform.exe")
    if ($LASTEXITCODE -ne 0) { throw "Packaged application smoke test failed. ZIP was not created." }
    $Zip = Join-Path $Root "dist/windows/DevtreePlatform-windows.zip"
    Compress-Archive -Path $Package -DestinationPath $Zip -Force
    Write-Host "Package ready: $Zip"
}
finally {
    Pop-Location
}