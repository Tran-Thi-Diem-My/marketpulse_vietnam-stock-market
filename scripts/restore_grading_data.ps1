param(
    [string]$BundlePath = "marketpulse_grading_data.zip"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $ResolvedBundle = if ([System.IO.Path]::IsPathRooted($BundlePath)) {
        $BundlePath
    } else {
        Join-Path $RepoRoot $BundlePath
    }

    if (-not (Test-Path $ResolvedBundle)) {
        Write-Host "Khong tim thay goi du lieu cham bai tai: $ResolvedBundle" -ForegroundColor Red
        Write-Host "Vui long dat file marketpulse_grading_data.zip vao thu muc goc du an (hoac truyen -BundlePath <duong_dan>)." -ForegroundColor Yellow
        exit 1
    }

    $PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $PythonExe)) {
        $PythonExe = "python"
    }

    Write-Host "Dang giai nen va kiem tra toan ven SHA-256 goi du lieu cham bai..." -ForegroundColor Cyan
    & $PythonExe -X utf8 (Join-Path $RepoRoot "scripts\pack_grading_data.py") restore --bundle $ResolvedBundle --target $RepoRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Khoi phuc goi du lieu that bai (exit code $LASTEXITCODE)."
    }

    Write-Host ""
    Write-Host "HOAN TAT! Du lieu da san sang cho Dashboard." -ForegroundColor Green
    Write-Host "Buoc tiep theo: chay lenh sau de mo Dashboard tai http://127.0.0.1:3000" -ForegroundColor Cyan
    Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_dashboard.ps1" -ForegroundColor White
}
finally {
    Pop-Location
}
