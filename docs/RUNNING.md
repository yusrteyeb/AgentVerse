# Running AgentVerse

Two ways to run the whole platform in **real modes** (gRPC agents, SOAP report service, HTTP orchestrator, callbacks):
with **Docker Compose** (one command, PostgreSQL) or **without Docker** (local processes, SQLite).
Both use the mock LLM by default, so no API key is needed.

## Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| Docker Desktop (with Compose v2) | recent | the Docker way |
| Python | 3.11–3.13 on `PATH` (`python --version`) | the no-Docker way |
| Node.js + npm | Node 20+ | the no-Docker way (Vite dev server) |
| PowerShell | Windows PowerShell 5.1 or PowerShell 7 | the scripts |

Configuration lives in the root `.env` (optional): `copy .env.example .env`, then edit it. `.env` is gitignored.

## Ports

| Port | Service | Protocol | Notes |
|---|---|---|---|
| 5173 | Web UI | HTTP | Docker: nginx; local: Vite dev server. `/api/*` is proxied to the Projects Service |
| 8001 | Projects Service | REST | `/docs` (Swagger) |
| 8002 | Orchestrator | REST | `/docs`, `/health` shows each agent `up`/`down` |
| 8003 | Report Service | SOAP 1.1 | WSDL: `/soap?wsdl` |
| 50051–50054 | Agents financial / technical / market / risk | gRPC | |
| 5432 | PostgreSQL | — | Docker only |

## The Docker way

```powershell
cd C:\dev\agentverse
docker compose up --build -d          # first build takes a few minutes
docker compose ps                     # every service should be "(healthy)"
start http://localhost:5173
```

- Startup order is enforced by healthchecks: agents and report-service → orchestrator → projects-service (after
  PostgreSQL) → frontend.
- The four agents share one image (`agentverse-agents`, built by `agent-financial`).
- Data is kept in named volumes (`pgdata`, `reports-data`, `orch-data`).
- Logs: `docker compose logs -f orchestrator` (or any service name).
- Stop: `docker compose down`. Add `-v` to also delete the data volumes.

## The no-Docker way

```powershell
cd C:\dev\agentverse
.\scripts\run-local.ps1               # add -NoFrontend to skip the Vite dev server
.\scripts\stop-local.ps1              # stops everything
```

`run-local.ps1` does the following:
- Loads the root `.env` if there is one.
- Refuses to start if a port is already busy.
- Starts each service in its own PowerShell window, titled `agentverse-local: <name>`, from its folder and with its
  own `.venv`. On the first run it creates the venv and installs `requirements.txt`, and runs `npm install` if
  `node_modules` is missing.
- Starts the services in order and waits for each to answer:
  1. report-service
  2. the 4 agents
  3. orchestrator (`AGENTS_MODE=grpc`, `REPORT_MODE=soap`)
  4. projects-service (`ORCHESTRATOR_MODE=http`, SQLite, `alembic upgrade head` first)
  5. Vite on 5173

Services talk to each other on `127.0.0.1`. Using `localhost` on Windows tries IPv6 first and adds about 2 s per
connection.

Data stays in each service's own `data/` folder (gitignored):
- `projects-service/data/projects.db`
- `report-service/data/`
- `orchestrator/data/orchestrator.db`

`stop-local.ps1` stops whatever listens on 8001–8003, 50051–50054 and 5173, then closes the `agentverse-local` windows.

## Try an analysis without the UI

```powershell
$api = 'http://localhost:5173/api'
$body = @{ title = 'Plateforme de livraison agricole'; sector = 'Agritech'; target_market = 'Restaurants du Grand Tunis'
           description = 'Une application qui relie les petits agriculteurs aux restaurants de Tunis.'
           budget = 50000; currency = 'TND'; horizon_months = 12 } | ConvertTo-Json
$p = Invoke-RestMethod -Method Post "$api/projects" -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
Invoke-RestMethod -Method Post "$api/projects/$($p.id)/analyze"
Invoke-RestMethod "$api/projects/$($p.id)"                       # repeat until status = DONE
Invoke-WebRequest "$api/projects/$($p.id)/report" -OutFile report.pdf
```

## Switching to a real LLM (Claude)

In the root `.env`:

```
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...      # never commit it
LLM_MODEL=claude-sonnet-5-5
```

Then restart:
- Docker: `docker compose up -d`. This recreates the agents and the orchestrator with the new environment.
- No Docker: `.\scripts\stop-local.ps1; .\scripts\run-local.ps1`.

What changes:
- The agents write their analyses with Claude. Each one logs `LLM mode: anthropic` at startup.
- The orchestrator writes the executive summary with Claude.

Without a key, everything falls back to the mock mode. An LLM error on one agent marks only that agent `FAILED`. The
analysis still succeeds as long as 3 agents succeed (`MIN_AGENTS_OK`). Real analyses take longer, up to
`AGENT_TIMEOUT_S` (90 s) per agent.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `run-local.ps1`: "Port(s) already in use" / Docker: "port is already allocated" | Another run is still up. Run `.\scripts\stop-local.ps1` and `docker compose down`. To find the owner: `Get-NetTCPConnection -LocalPort 8001 -State Listen` then `Get-Process -Id <OwningProcess>`. |
| `docker compose` fails with "cannot connect to the Docker daemon" / `dockerDesktopLinuxEngine` | Start Docker Desktop, wait until it says "Engine running", then retry. |
| A container stays `(health: starting)` or `unhealthy` | `docker compose logs <service>`. The orchestrator only starts once the agents and report-service are healthy; projects-service waits for PostgreSQL. |
| "running scripts is disabled on this system" | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or `powershell -ExecutionPolicy Bypass -File .\scripts\run-local.ps1`. |
| venv problems (wrong Python, broken install, `No module named ...`) | Delete the service's `.venv` folder and run `run-local.ps1` again: it recreates it. Check `python --version` is 3.11–3.13. |
| A service window closes or shows a traceback | Read its `agentverse-local: <name>` window. Then run that service alone as described in its README. |
| Orchestrator `/health` shows an agent `down` | That agent's window or container is not running. The analysis still completes with 3 agents. |
| Accents look like `Ã©` when you call the API from Windows PowerShell 5.1 | It's a client-side display issue, the data is fine. Send bodies as UTF-8 bytes (see above). A `.ps1` containing accents must be saved **with a BOM**, otherwise PowerShell 5.1 reads it as ANSI. Or use PowerShell 7. |
| Analysis stays `ANALYZING` in the UI | Check that orchestrator → projects-service callbacks work: same `INTERNAL_TOKEN` on both, and in the orchestrator log look for `callback ok` / `callback failed`. |
