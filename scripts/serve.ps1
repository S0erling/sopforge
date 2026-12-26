$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$dist = Join-Path $frontend 'dist'

if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
    Push-Location $frontend
    try { npm.cmd install } finally { Pop-Location }
}

Push-Location $frontend
try { npm.cmd run build } finally { Pop-Location }

Write-Host 'SOPForge 单端口演示服务: http://127.0.0.1:8000'
Write-Host '前端静态文件: frontend/dist'
Push-Location $backend
try { uv run sopforge serve --static-dir $dist } finally { Pop-Location }
