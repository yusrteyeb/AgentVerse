# Starts the four agents (financial 50051, technical 50052, market 50053, risk 50054).
# Usage (from agents/):
#   .\scripts\run_all.ps1           # one console window per agent
#   .\scripts\run_all.ps1 -Hidden   # no windows; logs in data\logs\<agent>.log
# Stop them with the command printed at the end (or close the windows).
param([switch]$Hidden)
$ErrorActionPreference = 'Stop'

$agentsDir = Split-Path -Parent $PSScriptRoot
$python    = Join-Path $agentsDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "venv not found: run 'python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt' in $agentsDir" }

$agents = [ordered]@{ financial = 50051; technical = 50052; market = 50053; risk = 50054 }
$logDir = Join-Path $agentsDir 'data\logs'
if ($Hidden) { New-Item -ItemType Directory -Force $logDir | Out-Null }

$pids = @()
foreach ($name in $agents.Keys) {
    $env:AGENT_NAME = $name
    $env:GRPC_PORT  = [string]$agents[$name]
    $spec = @{ FilePath = $python; ArgumentList = @('-m', "agentverse_agents.$name"); WorkingDirectory = $agentsDir; PassThru = $true }
    if ($Hidden) {
        $spec.WindowStyle = 'Hidden'
        $spec.RedirectStandardError = Join-Path $logDir "$name.log"
        $spec.RedirectStandardOutput = Join-Path $logDir "$name.out.log"
    }
    $proc = Start-Process @spec
    $pids += $proc.Id
    Write-Host ("{0,-10} port {1}  pid {2}" -f $name, $agents[$name], $proc.Id)
}
Remove-Item Env:AGENT_NAME, Env:GRPC_PORT -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Check:  .\.venv\Scripts\python scripts\call_agent.py 50051   (50052 / 50053 / 50054)"
Write-Host ("Stop:   Stop-Process -Id {0}" -f ($pids -join ','))
