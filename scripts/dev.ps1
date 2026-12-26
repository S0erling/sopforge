param(
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

if ($Install) {
    Push-Location $backend
    try { uv sync } finally { Pop-Location }
    Push-Location $frontend
    try { npm.cmd install } finally { Pop-Location }
}

Write-Host 'SOPForge 开发模式'
Write-Host '后端 API: http://127.0.0.1:8000'
Write-Host '前端 Vite: http://127.0.0.1:5173'
Write-Host '按 Ctrl+C 结束两个进程。'

$backendJob = Start-Job -ScriptBlock {
    param($path)
    Set-Location $path
    uv run sopforge serve
} -ArgumentList $backend

try {
    Push-Location $frontend
    try { npm.cmd run dev -- --host 127.0.0.1 } finally { Pop-Location }
} finally {
    Stop-Job $backendJob -ErrorAction SilentlyContinue
    Remove-Job $backendJob -Force -ErrorAction SilentlyContinue
}
