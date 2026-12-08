<#
.SYNOPSIS
Runs AgentOS verification checks: frontend typecheck + build, backend pytest suite, and backend self-check.
#>
[CmdletBinding()]
param(
    [switch]$SkipBuild,
    [switch]$IncludeSmoke
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$appDir = Join-Path $root 'app'
$backendDir = Join-Path $root 'backend'

function Invoke-Step {
    param([string]$Name, [scriptblock]$Action)
    Write-Host "`n=== $Name ==="
    & $Action
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

Invoke-Step 'Frontend TypeScript check (npm run typecheck)' {
    Push-Location $appDir
    try { & npm run typecheck } finally { Pop-Location }
}

if (-not $SkipBuild) {
    Invoke-Step 'Frontend production build (npm run build)' {
        Push-Location $appDir
        try { & npm run build } finally { Pop-Location }
    }
}

Invoke-Step 'Backend test suite (uv run pytest -q)' {
    Push-Location $backendDir
    try { & uv run pytest -q } finally { Pop-Location }
}

Invoke-Step 'Backend module self-check (uv run python -m agentos --self-check)' {
    Push-Location $backendDir
    try { & uv run python -m agentos --self-check } finally { Pop-Location }
}

if ($IncludeSmoke) {
    Invoke-Step 'Electron headless smoke check (npm run smoke)' {
        Push-Location $appDir
        try { & npm run smoke } finally { Pop-Location }
    }
}

Write-Host "`nALL VERIFICATION CHECKS PASSED"
