param(
    [ValidateRange(1024, 65535)][int]$Port = 3000,
    [switch]$Production
)
$ErrorActionPreference = 'Stop'
$repoPath = Split-Path -Parent $PSScriptRoot
$dashboardPath = Join-Path $repoPath 'Dashboard'
if (-not (Test-Path -LiteralPath (Join-Path $repoPath '.venv\Scripts\python.exe'))) {
    throw 'Python .venv is missing. Prepare the project Python environment first.'
}
if (-not (Test-Path -LiteralPath (Join-Path $dashboardPath 'node_modules'))) {
    throw 'Run npm.cmd ci inside Dashboard first.'
}
Get-Command node -ErrorAction Stop | Out-Null
Get-Command npm.cmd -ErrorAction Stop | Out-Null
$savedPort = $env:PORT
$savedNodeEnv = $env:NODE_ENV
Push-Location -LiteralPath $dashboardPath
try {
    $env:PORT = [string]$Port
    if ($Production) {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Dashboard build failed.' }
        $env:NODE_ENV = 'production'
        & npm.cmd start
    } else {
        $env:NODE_ENV = 'development'
        & npm.cmd run dev
    }
} finally {
    $env:PORT = $savedPort
    $env:NODE_ENV = $savedNodeEnv
    Pop-Location
}
