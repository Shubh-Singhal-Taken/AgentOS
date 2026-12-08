<#
.SYNOPSIS
Validates local AgentOS development prerequisites and configuration files without exposing secrets.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$failed = $false

function Write-Check {
    param([string]$Label, [bool]$Ok, [string]$Detail)
    $status = if ($Ok) { 'PASS' } else { 'FAIL' }
    Write-Host ("[{0}] {1}: {2}" -f $status, $Label, $Detail)
    if (-not $Ok) { $script:failed = $true }
}

# 1. Node.js & npm
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCmd) {
    $nodeVer = (& node -v).Trim()
    $major = [int]($nodeVer.TrimStart('v').Split('.')[0])
    Write-Check 'Node.js' ($major -ge 22) "$nodeVer (requires >= 22)"
} else {
    Write-Check 'Node.js' $false 'node not found on PATH'
}

$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if ($npmCmd) {
    $npmVer = (& npm -v).Trim()
    Write-Check 'npm' $true "v$npmVer"
} else {
    Write-Check 'npm' $false 'npm not found on PATH'
}

# 2. uv & backend venv
$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCmd) {
    $uvVer = (& uv --version).Trim()
    Write-Check 'uv' $true $uvVer
} else {
    Write-Check 'uv' $false 'uv not found on PATH'
}

$venvPython = Join-Path $root 'backend\.venv\Scripts\python.exe'
Write-Check 'Backend venv' (Test-Path $venvPython) $(if (Test-Path $venvPython) { $venvPython } else { 'Run "uv sync" in backend/' })

$nodeModules = Join-Path $root 'app\node_modules'
Write-Check 'Frontend dependencies' (Test-Path $nodeModules) $(if (Test-Path $nodeModules) { $nodeModules } else { 'Run "npm ci" in app/' })

# 3. Configuration and manifest JSON sanity (never print secret values)
$envExample = Join-Path $root 'backend\.env.example'
$envLocal = Join-Path $root 'backend\.env'
Write-Check 'backend/.env.example' (Test-Path $envExample) $envExample
if (Test-Path $envLocal) {
    Write-Host '[INFO] backend/.env: Present (values intentionally not inspected)'
} else {
    Write-Host '[INFO] backend/.env: Not present (optional if keys are saved via Settings in Windows Credential Manager)'
}

$jsonFiles = @(
    'app\package.json',
    'app\tsconfig.json',
    'docs\testing\slack-app-manifest.json'
)
foreach ($rel in $jsonFiles) {
    $full = Join-Path $root $rel
    try {
        $null = Get-Content -Raw -Path $full | ConvertFrom-Json
        Write-Check "JSON ($rel)" $true 'Valid JSON'
    } catch {
        Write-Check "JSON ($rel)" $false $_.Exception.Message
    }
}

if ($failed) {
    Write-Error 'Environment validation failed. See [FAIL] items above.'
    exit 1
}
Write-Host 'Environment validation passed.'
