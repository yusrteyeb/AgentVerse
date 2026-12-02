# AgentVerse - run the whole platform WITHOUT Docker, in real modes:
#   report-service (SOAP, 8003), 4 agents (gRPC, 50051-50054), orchestrator (grpc + soap, 8002),
#   projects-service (http mode, SQLite, 8001) and the Vite dev server (5173).
# Each service opens in its own PowerShell window (title "agentverse-local: <name>"), from its folder,
# with its own .venv (created + requirements installed if missing; npm install if node_modules is missing).
# Loads the root .env if present (LLM provider/key, INTERNAL_TOKEN, ...). Stop everything with scripts\stop-local.ps1.
#
# Usage (repo root):  .\scripts\run-local.ps1            # all services
#                     .\scripts\run-local.ps1 -NoFrontend
param([switch]$NoFrontend, [int]$TimeoutSeconds = 120)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$marker = 'agentverse-local'

# ------------------------------------------------------------------ root .env
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile -Encoding UTF8) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$' -and $line -notmatch '^\s*#') {
            $value = $Matches[2].Trim('"').Trim("'")
            [Environment]::SetEnvironmentVariable($Matches[1], $value, 'Process')  # inherited by the child windows
        }
    }
    Write-Host "Loaded $envFile (LLM_PROVIDER=$($env:LLM_PROVIDER))"
} else {
    Write-Host "No root .env: defaults (mock LLM). Copy .env.example to .env to change them."
}
$token = if ($env:INTERNAL_TOKEN) { $env:INTERNAL_TOKEN } else { 'dev-internal-token' }

# ------------------------------------------------------------------ helpers
$ports = @(8001, 8002, 8003, 50051, 50052, 50053, 50054) + $(if ($NoFrontend) { @() } else { @(5173) })
$busy = $ports | Where-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue }
if ($busy) { throw "Port(s) already in use: $($busy -join ', '). Run .\scripts\stop-local.ps1 (or 'docker compose down') first." }

function Initialize-Venv([string]$dir) {
    $python = Join-Path $dir '.venv\Scripts\python.exe'
    if (-not (Test-Path $python)) {
        Write-Host "[$(Split-Path -Leaf $dir)] creating .venv and installing requirements (first run only)..."
        & python -m venv (Join-Path $dir '.venv')
        if ($LASTEXITCODE -ne 0) { throw "python -m venv failed in $dir (is Python 3.11-3.13 on PATH?)" }
        & $python -m pip install --disable-pip-version-check -q -r (Join-Path $dir 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw "pip install failed in $dir" }
    }
}

function Start-AgentverseService([string]$name, [string]$dir, [hashtable]$vars, [string]$command) {
    $sets = ($vars.GetEnumerator() | ForEach-Object { "`$env:$($_.Key)='$(([string]$_.Value).Replace("'", "''"))'" }) -join '; '
    $script = "`$Host.UI.RawUI.WindowTitle = '${marker}: $name'; $sets; $command"
    Start-Process powershell -WorkingDirectory $dir -ArgumentList '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $script | Out-Null
    Write-Host ("started {0,-17} ({1})" -f $name, $dir)
}

function Wait-Http([string]$name, [string]$url) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3 | Out-Null; Write-Host ("  {0,-17} up    {1}" -f $name, $url); return } catch { Start-Sleep -Milliseconds 700 }
    }
    throw "$name did not answer $url within $TimeoutSeconds s - look at its window."
}

function Wait-Tcp([string]$name, [int]$port) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $client = New-Object System.Net.Sockets.TcpClient
        try { $client.Connect('127.0.0.1', $port); Write-Host ("  {0,-17} up    127.0.0.1:{1}" -f $name, $port); return } catch { Start-Sleep -Milliseconds 700 } finally { $client.Dispose() }
    }
    throw "$name is not listening on $port within $TimeoutSeconds s - look at its window."
}

$uvicorn = '.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port'

# ------------------------------------------------------------------ report-service
$dir = Join-Path $root 'report-service'; Initialize-Venv $dir
Start-AgentverseService 'report-service' $dir @{ PUBLIC_SOAP_URL = 'http://127.0.0.1:8003/soap' } "$uvicorn 8003"

# ------------------------------------------------------------------ agents
$dir = Join-Path $root 'agents'; Initialize-Venv $dir
$agents = [ordered]@{ financial = 50051; technical = 50052; market = 50053; risk = 50054 }
foreach ($name in $agents.Keys) {
    Start-AgentverseService "agent-$name" $dir @{ AGENT_NAME = $name; GRPC_PORT = $agents[$name] } ".\.venv\Scripts\python -m agentverse_agents.$name"
}

Write-Host 'waiting for report-service and agents...'
Wait-Http 'report-service' 'http://127.0.0.1:8003/health'
foreach ($name in $agents.Keys) { Wait-Tcp "agent-$name" $agents[$name] }

# ------------------------------------------------------------------ orchestrator
$dir = Join-Path $root 'orchestrator'; Initialize-Venv $dir
Start-AgentverseService 'orchestrator' $dir @{
    AGENTS_MODE = 'grpc'; REPORT_MODE = 'soap'; REPORT_WSDL_URL = 'http://127.0.0.1:8003/soap?wsdl'
    AGENT_FINANCIAL_ADDR = '127.0.0.1:50051'; AGENT_TECHNICAL_ADDR = '127.0.0.1:50052'
    AGENT_MARKET_ADDR = '127.0.0.1:50053'; AGENT_RISK_ADDR = '127.0.0.1:50054'
    INTERNAL_TOKEN = $token
} "$uvicorn 8002"
Wait-Http 'orchestrator' 'http://127.0.0.1:8002/health'

# ------------------------------------------------------------------ projects-service (SQLite, migrations first)
$dir = Join-Path $root 'projects-service'; Initialize-Venv $dir
Start-AgentverseService 'projects-service' $dir @{
    ORCHESTRATOR_MODE = 'http'; ORCHESTRATOR_URL = 'http://127.0.0.1:8002'; CALLBACK_BASE_URL = 'http://127.0.0.1:8001'
    REPORT_WSDL_URL = 'http://127.0.0.1:8003/soap?wsdl'; INTERNAL_TOKEN = $token
} ".\.venv\Scripts\alembic upgrade head; if (`$LASTEXITCODE -eq 0) { $uvicorn 8001 }"
Wait-Http 'projects-service' 'http://127.0.0.1:8001/health'

# ------------------------------------------------------------------ frontend (Vite dev server, proxies /api -> 8001)
if (-not $NoFrontend) {
    $dir = Join-Path $root 'frontend'
    if (-not (Test-Path (Join-Path $dir 'node_modules'))) {
        Write-Host '[frontend] npm install (first run only)...'
        Push-Location $dir; try { & npm install --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'npm install failed' } } finally { Pop-Location }
    }
    Start-AgentverseService 'frontend' $dir @{} 'npm run dev'
    Wait-Http 'frontend' 'http://localhost:5173/'
}

Write-Host ''
Write-Host 'AgentVerse is running (no Docker):'
Write-Host '  UI                http://localhost:5173'
Write-Host '  Projects API      http://localhost:8001/docs'
Write-Host '  Orchestrator API  http://localhost:8002/docs'
Write-Host '  Report WSDL       http://localhost:8003/soap?wsdl'
Write-Host '  Agents (gRPC)     localhost:50051-50054'
Write-Host 'Stop everything:    .\scripts\stop-local.ps1'
