# projects-service/

**Owner:** Chedly Belkhiria

Projects Service: REST API (FastAPI, port 8001) that stores startup projects, triggers analyses on the Orchestrator and serves the PDF report. It is the only service the Web UI talks to.
Contract: `contracts/projects.openapi.yaml`. Spec: `docs/ARCHITECTURE.md` §4 and §5.1.

## Layout

```
app/
  main.py          create_app() factory + app (CORS, logging, routers)
  config.py        Settings (pydantic-settings, reads .env) + get_settings()
  db.py            engine, SessionLocal, Base, get_db dependency
  models.py        Project ORM model, ProjectStatus / Verdict enums
  schemas.py       ProjectCreate (validation), ProjectOut, ProjectList
  repository.py    all DB queries (list/get/create/update/delete)
  routers/health.py    GET /health
  routers/projects.py  CRUD /projects
  routers/analysis.py  POST /projects/{id}/analyze, GET + PATCH /projects/{id}/analysis
  services/analysis.py start_analysis / apply_callback (shared by PATCH and the mock's in-process callback)
  clients/orchestrator.py   OrchestratorClient protocol, HttpOrchestratorClient, MockOrchestratorClient
  clients/mock_analysis.py  fake French agent results + §6 synthesis used by the mock
  clients/report.py         SoapReportClient (zeep: GetReport / GenerateReport) + build_report_request()
  routers/report.py         GET /projects/{id}/report (PDF download)
alembic/           migrations (0001_create_projects)
tests/             pytest (in-memory SQLite)
```

## Configuration

Env vars (or a `.env` file in this folder, see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/projects.db` | SQLAlchemy URL. The `data/` folder is created automatically. Compose uses `postgresql+psycopg://agentverse:agentverse@postgres:5432/agentverse`. |
| `ORCHESTRATOR_MODE` | `mock` | `mock` (fake progressive analysis) or `http` (real Orchestrator) |
| `ORCHESTRATOR_URL` | `http://localhost:8002` | Orchestrator base URL |
| `CALLBACK_BASE_URL` | `http://localhost:8001` | Base of the callback URL sent to the Orchestrator |
| `REPORT_WSDL_URL` | `http://localhost:8003/soap?wsdl` | Report Service WSDL |
| `INTERNAL_TOKEN` | `dev-internal-token` | Expected `X-Internal-Token` on the Orchestrator callback |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |

## Install

```powershell
cd C:\dev\agentverse\projects-service
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
```

## Migrate

```powershell
.\.venv\Scripts\alembic upgrade head      # creates data\projects.db with the projects table
.\.venv\Scripts\alembic downgrade base    # drops it again
```

## Run

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --port 8001 --reload
Invoke-RestMethod http://localhost:8001/health
```

Interactive API docs: http://localhost:8001/docs

## API examples (PowerShell)

```powershell
$base = 'http://localhost:8001'
$h = @{ 'Content-Type' = 'application/json; charset=utf-8' }

# Create (201). currency defaults to TND, horizon_months to 12, status is DRAFT.
$body = @{
  title = 'Drone agricole'
  description = 'Surveillance des cultures par drones autonomes.'
  sector = 'Agritech'
  target_market = 'Agriculteurs tunisiens'
  budget = 120000
} | ConvertTo-Json
$p = Invoke-RestMethod "$base/projects" -Method Post -Headers $h -Body ([Text.Encoding]::UTF8.GetBytes($body))

# List (updated_at desc), search title+description, filter by status, paginate
Invoke-RestMethod "$base/projects"
Invoke-RestMethod "$base/projects?q=drone&status=DRAFT&limit=10&offset=0"

# Get one (404 {"detail":"Project not found"} if unknown)
Invoke-RestMethod "$base/projects/$($p.id)"

# Full replace of the editable fields (409 while ANALYZING)
$body = @{
  title = 'Drone agricole v2'; description = 'Surveillance des cultures par drones autonomes.'
  sector = 'Agritech'; target_market = 'Agriculteurs tunisiens'; budget = 150000; horizon_months = 18
} | ConvertTo-Json
Invoke-RestMethod "$base/projects/$($p.id)" -Method Put -Headers $h -Body ([Text.Encoding]::UTF8.GetBytes($body))

# Delete (204; 409 while ANALYZING)
Invoke-RestMethod "$base/projects/$($p.id)" -Method Delete
```

Send the body as UTF-8 bytes (as above). Windows PowerShell 5.1 otherwise mangles accented characters.

Notes:
- `GET /projects` query parameters: `status` (`DRAFT|ANALYZING|DONE|FAILED`), `q`, `limit` 1–100 (default 50), `offset` ≥ 0. `total` is the full count of matching projects.
- `q` is case-insensitive, accents included. On SQLite, `app/db.py` replaces the ASCII-only `lower()` with a Unicode-aware one.
- `PUT` and `POST` silently ignore server-managed fields (`status`, `analysis_id`, scores…).

## Analysis & orchestrator modes

`ORCHESTRATOR_MODE` selects how analyses are run (`app/clients/orchestrator.py`):

| Mode | Behaviour |
|---|---|
| `mock` (default) | In-memory fake orchestrator inside this process; nothing else needs to run. |
| `http` | Real Orchestrator at `ORCHESTRATOR_URL`: `POST /analyses`, then `GET /analyses/{id}` (timeout 10 s). It reports the result through `PATCH /projects/{id}/analysis` with `X-Internal-Token`. |

In `mock` mode, the fake analysis is driven by elapsed time:

| Time after `POST /analyze` | `GET /projects/{id}/analysis` |
|---|---|
| 0–1 s | `PENDING` |
| 1–7 s | `RUNNING`; agents switch to `OK` at 2.0 s (financial), 3.5 s (technical), 5.0 s (market) and 6.5 s (risk) |
| ≥ 7 s | `DONE`, with a synthesis computed with the ARCHITECTURE §6 rules and a `report_id` (see below) |

- **Fake agent results:** plausible French text with the mandatory metrics of §5.3. They are deterministic per project (seeded by title + budget), so different projects get different scores and verdicts.
- **Report generation:** like the real orchestrator, the mock only says `DONE` after the report step. At 7 s the run is finalised exactly once, by the background task or the first `GET /analysis`, whichever comes first:
  - It builds a `GenerateReportRequest` with `build_report_request()` (`app/clients/report.py`) and calls SOAP `GenerateReport` on the Report Service (`REPORT_WSDL_URL`). The `reportId` goes into the AnalysisView and the callback.
  - If the Report Service is down, the analysis is still `DONE` with its score and verdict, `report_id: null`, and `error` / `last_error` = « Rapport non généré : service de rapports indisponible ».
- **Completion:** the background task then applies the callback in-process, through the same `apply_callback` service as the PATCH endpoint, so `GET /projects/{id}` shows `DONE`, `overall_score`, `verdict` and `report_id`.
- **Restarts:** mock analyses live in memory. If the server restarts mid-analysis, `GET /analysis` returns 404 and the project stays `ANALYZING`. To recover, run it again, or delete and recreate the dev database.

Errors:
- `POST /analyze` returns 409 while `ANALYZING`, and 502 `{"detail":"Orchestrator unavailable"}` if the orchestrator is unreachable or answers 5xx. In both cases the project is left unchanged.
- `GET /analysis` returns 404 when the project has no analysis or the orchestrator doesn't know it, and 502 when the orchestrator is down.
- `PATCH /analysis` returns 401 for a missing or wrong `X-Internal-Token` (constant-time compare, checked before the body), 404 for an unknown project, and 409 when `analysis_id` isn't the project's current one.

Watch a mock analysis progress (server running in mock mode, `$p` created as above):

```powershell
Invoke-RestMethod "$base/projects/$($p.id)/analyze" -Method Post      # 202 {project_id, analysis_id, status: ANALYZING}
1..9 | ForEach-Object {
  Start-Sleep 1
  $v = Invoke-RestMethod "$base/projects/$($p.id)/analysis"
  $ok = 'financial','technical','market','risk' | Where-Object { $v.agents.$_.status -eq 'OK' }
  "{0}s {1} agents OK: {2} {3}" -f $_, $v.status, ($ok -join ','), $v.synthesis.verdict
}
Invoke-RestMethod "$base/projects/$($p.id)"                            # status DONE, overall_score, verdict
```

Simulate the orchestrator callback by hand (e.g. in `http` mode with no orchestrator running):

```powershell
$cb = @{ analysis_id = '<current analysis_id>'; status = 'DONE'; overall_score = 72; verdict = 'GO'; report_id = $null; error = $null } | ConvertTo-Json
Invoke-RestMethod "$base/projects/$($p.id)/analysis" -Method Patch -Headers @{ 'X-Internal-Token' = 'dev-internal-token'; 'Content-Type' = 'application/json' } -Body $cb
```

Windows PowerShell 5.1 decodes JSON responses as Latin-1, so French accents look garbled in `Invoke-RestMethod` output. The service does send UTF-8. To see the text correctly, decode the bytes yourself: `[Text.Encoding]::UTF8.GetString((Invoke-WebRequest $url -UseBasicParsing).RawContentStream.ToArray()) | ConvertFrom-Json`, or use PowerShell 7.

## Report download

`GET /projects/{id}/report` fetches the PDF from the Report Service with SOAP `GetReport` and returns it as `application/pdf` with `Content-Disposition: attachment; filename="<fileName>"`.

Errors:
- 404 `Project not found` / `No report for this project` (no `report_id`) / `Report not found` (`REPORT_NOT_FOUND` fault).
- 502 `Report service unavailable` (unreachable, timeout, or a `soap:Server` fault).

The client (`app/clients/report.py`, `SoapReportClient`) builds its zeep client lazily from `REPORT_WSDL_URL`, with timeouts of 10 s for the WSDL and 30 s per operation. It caches the client once the WSDL has loaded; a failed load is retried on the next call.

`build_report_request(project, analysis_view)` documents the AnalysisView → `GenerateReportRequest` mapping (ARCHITECTURE §5.4). It is the same mapping the Orchestrator implements in AI-09.

## Run my lane end-to-end

This needs only the Projects Service and the Report Service, no orchestrator or agents. Use two terminals:

```powershell
# Terminal 1: Report Service (SOAP, :8003)
cd C:\dev\agentverse\report-service
.\.venv\Scripts\python -m uvicorn app.main:app --port 8003

# Terminal 2: Projects Service (:8001, mock orchestrator is the default)
cd C:\dev\agentverse\projects-service
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --port 8001
```

Then, in a third terminal:

```powershell
$base = 'http://localhost:8001'
$h = @{ 'Content-Type' = 'application/json; charset=utf-8' }
$body = @{ title = 'Épicerie fine en ligne'; description = 'Produits du terroir tunisien livrés en 24 h dans le Grand Sfax.'
           sector = 'E-commerce'; target_market = 'Ménages sfaxiens'; budget = 85000; horizon_months = 18 } | ConvertTo-Json
$p = Invoke-RestMethod "$base/projects" -Method Post -Headers $h -Body ([Text.Encoding]::UTF8.GetBytes($body))   # 1. create
Invoke-RestMethod "$base/projects/$($p.id)/analyze" -Method Post                                                   # 2. analyze
do { Start-Sleep 1; $p = Invoke-RestMethod "$base/projects/$($p.id)" } while ($p.status -eq 'ANALYZING')            # 3. wait ~7-10 s
$p | Select-Object status, overall_score, verdict, report_id, last_error
Invoke-WebRequest "$base/projects/$($p.id)/report" -OutFile .\rapport.local.pdf -UseBasicParsing                   # 4. download
Start-Process .\rapport.local.pdf
```

- **Report Service stopped?** The analysis still ends `DONE`, with `report_id` empty and `last_error` « Rapport non généré : service de rapports indisponible ». The download then returns 404 (no report). For a project that already has a report, the download returns 502.
- **Accents in scripts:** if you save these commands in a `.ps1` file, save it as **UTF-8 with BOM**. Windows PowerShell 5.1 reads BOM-less files as ANSI, so « Épicerie » would be sent as « Ã‰picerie ». Typed at the console, they work as-is.
- **Timing:** on Windows, `localhost` is tried over IPv6 first while uvicorn listens on IPv4. Each new connection can take about 2 s longer, so the first analysis after startup may take 9–10 s instead of 7.

## Test

```powershell
.\.venv\Scripts\python -m pytest
```

Tests use an in-memory SQLite database (`Base.metadata.create_all`); they do not touch `data/`.
Each test gets its own `MockOrchestratorClient` with a fake clock (`fake_clock.advance(s)`), never the process-wide mock. It also gets an in-memory `FakeReportClient` (`fake_reports`), so no test needs the Report Service running.
Mock AnalysisViews are validated against `contracts/synthesis.schema.json` (needs `jsonschema`). `build_report_request()` output is validated with zeep against `contracts/report.wsdl`.
`tests/test_contract.py` checks that the app serves exactly the paths and methods of `contracts/projects.openapi.yaml`, with the same operationIds.

## Docker

```powershell
docker build -t agentverse-projects projects-service    # from C:\dev\agentverse
```

The container runs `alembic upgrade head` then uvicorn on port 8001.
