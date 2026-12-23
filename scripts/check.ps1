# Runs every check the project relies on, in the order CI runs them, and
# stops at the first failure. Use before merging to master.
#
#   powershell -ExecutionPolicy Bypass -File scripts\check.ps1          # unit tests, types, lint, build
#   powershell -ExecutionPolicy Bypass -File scripts\check.ps1 -E2E     # also Playwright (builds itself)
#
# Expects backend\venv with requirements installed and frontend\node_modules.
# Playwright's backend runs on whatever `python` is on PATH, so that
# interpreter needs the backend requirements too.
param([switch]$E2E)

# Not "Stop": Windows PowerShell 5.1 turns a native tool's stderr into a
# terminating error under it. Failures are detected by exit code instead.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$results = @()

function Invoke-Step([string]$name, [string]$dir, [scriptblock]$cmd) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    Push-Location (Join-Path $root $dir)
    $start = Get-Date
    # Pre-set to failure so a step whose tool is missing (no exit code of
    # its own) can't inherit the previous step's 0.
    $global:LASTEXITCODE = 1
    try {
        & $cmd
        $ok = ($LASTEXITCODE -eq 0)
    } finally {
        Pop-Location
    }
    $secs = [int]((Get-Date) - $start).TotalSeconds
    $script:results += [pscustomobject]@{ Step = $name; Result = $(if ($ok) { "pass" } else { "FAIL" }); Seconds = $secs }
    if (-not $ok) {
        $script:results | Format-Table -AutoSize | Out-Host
        Write-Host "$name failed (exit $LASTEXITCODE)" -ForegroundColor Red
        exit 1
    }
}

Invoke-Step "backend: pytest" "backend" { .\venv\Scripts\python -m pytest -q -p no:cacheprovider }
Invoke-Step "frontend: typegen" "frontend" { npx next typegen }
Invoke-Step "frontend: tsc" "frontend" { npx tsc --noEmit }
Invoke-Step "frontend: eslint" "frontend" { npx eslint --max-warnings=0 src }
Invoke-Step "frontend: vitest" "frontend" { npx vitest run }
if ($E2E) {
    Invoke-Step "frontend: playwright (includes next build)" "frontend" { npx playwright test }
} else {
    Invoke-Step "frontend: next build" "frontend" { npx next build }
}

$results | Format-Table -AutoSize | Out-Host
Write-Host "All checks passed." -ForegroundColor Green
