# AgentVerse - stop the services started by scripts\run-local.ps1.
# Stops the processes listening on 8001-8003, 50051-50054 and 5173, then closes the
# "agentverse-local: ..." PowerShell windows opened by run-local.ps1.
# Usage (repo root):  .\scripts\stop-local.ps1
$ErrorActionPreference = 'Continue'
$ports = 8001, 8002, 8003, 50051, 50052, 50053, 50054, 5173
$marker = 'agentverse-local'
$stopped = 0

foreach ($port in $ports) {
    $owners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($procId in $owners) {
        if ($procId -le 4) { continue }  # System / Idle
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($null -eq $proc) { continue }
        Write-Host ("port {0,-5} -> stopping {1} (pid {2})" -f $port, $proc.ProcessName, $procId)
        & taskkill /PID $procId /T /F *> $null
        $stopped++
    }
}

# The windows opened by run-local.ps1 (title/command line carry the marker).
$windows = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like "*${marker}:*" -and $_.ProcessId -ne $PID }
foreach ($w in $windows) {
    & taskkill /PID $w.ProcessId /T /F *> $null
    $stopped++
}
if ($windows) { Write-Host "closed $(@($windows).Count) '$marker' window(s)" }

if ($stopped -eq 0) { Write-Host 'Nothing to stop.' } else { Write-Host 'AgentVerse local services stopped.' }
