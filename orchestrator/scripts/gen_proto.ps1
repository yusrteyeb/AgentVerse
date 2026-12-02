# Regenerates the gRPC stubs in app/grpc_gen/ from ../contracts/agents.proto.
# Usage (from orchestrator/):  .\scripts\gen_proto.ps1
# Re-runnable: output is deterministic, so a second run produces no diff.
$ErrorActionPreference = 'Stop'

$serviceDir = Split-Path -Parent $PSScriptRoot
$contracts  = Join-Path (Split-Path -Parent $serviceDir) 'contracts'
$outDir     = Join-Path $serviceDir 'app\grpc_gen'
$python     = Join-Path $serviceDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }

New-Item -ItemType Directory -Force $outDir | Out-Null

& $python -m grpc_tools.protoc "-I$contracts" "--python_out=$outDir" "--pyi_out=$outDir" "--grpc_python_out=$outDir" (Join-Path $contracts 'agents.proto')
if ($LASTEXITCODE -ne 0) { throw "protoc failed with exit code $LASTEXITCODE" }

# grpc_tools emits an absolute "import agents_pb2"; make it package-relative.
$grpcFile = Join-Path $outDir 'agents_pb2_grpc.py'
$content  = [System.IO.File]::ReadAllText($grpcFile)
$fixed    = $content -replace '(?m)^import agents_pb2 as agents__pb2', 'from . import agents_pb2 as agents__pb2'
[System.IO.File]::WriteAllText($grpcFile, $fixed, (New-Object System.Text.UTF8Encoding($false)))

$init = Join-Path $outDir '__init__.py'
if (-not (Test-Path $init)) {
    [System.IO.File]::WriteAllText($init, "`"`"`"Generated gRPC code from contracts/agents.proto - do not edit; run scripts/gen_proto.ps1.`"`"`"`n", (New-Object System.Text.UTF8Encoding($false)))
}

Write-Host "Generated stubs in $outDir"
