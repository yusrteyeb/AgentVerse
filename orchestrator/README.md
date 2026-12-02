# orchestrator/

**Owner:** Yusr Teyeb

Orchestrator: REST service (FastAPI, port 8002) that runs the four agents in parallel over gRPC, computes
the synthesis and asks the Report Service (SOAP) for the PDF. Contract: `contracts/orchestrator.openapi.yaml`
(AnalysisView schema: `contracts/synthesis.schema.json`). See `docs/ARCHITECTURE.md` §5.2 and §6.

## Install, test, run (PowerShell, from `orchestrator/`)

```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m uvicorn app.main:app --port 8002 --reload
```

Swagger UI: http://localhost:8002/docs. Try it:

```powershell
$body = @{ project_id = 'p-1'; callback_url = 'http://localhost:8001/projects/p-1/analysis'
  project = @{ title = 'Plateforme de livraison agricole'; description = 'Une application qui relie les agriculteurs aux restaurants.'
               sector = 'Agritech'; target_market = 'Restaurants du Grand Tunis'; budget = 50000; currency = 'TND'; horizon_months = 12 } } | ConvertTo-Json
$a = Invoke-RestMethod -Method Post http://localhost:8002/analyses -ContentType 'application/json' -Body $body
Invoke-RestMethod http://localhost:8002/analyses/$($a.analysis_id)      # poll until status = DONE
```

Regenerate the gRPC stubs after a change to `contracts/agents.proto` (kept in `app/grpc_gen/`, no diff on re-run):
`.\scripts\gen_proto.ps1`

Docker: `docker build -t agentverse-orchestrator .` then
`docker run -p 8002:8002 -v orch-data:/data agentverse-orchestrator` (`ORCH_DB=/data/orchestrator.db`).

## Run with the real agents (`AGENTS_MODE=grpc`)

```powershell
# 1. start the four agents (from agents/): financial 50051, technical 50052, market 50053, risk 50054
..\agents\scripts\run_all.ps1            # or -Hidden; prints the Stop-Process command
# 2. start the orchestrator (from orchestrator/) in grpc mode
$env:AGENTS_MODE = 'grpc'; .\.venv\Scripts\python -m uvicorn app.main:app --port 8002
# 3. check: every agent should be "up", then POST /analyses as above
Invoke-RestMethod http://localhost:8002/health
```

`GrpcAgentsGateway`: one long-lived insecure channel per `AGENT_*_ADDR` (created lazily, closed on shutdown);
`Analyze` with deadline `AGENT_TIMEOUT_S`, **one retry after 1 s on `UNAVAILABLE` or `DEADLINE_EXCEEDED` only**
(so one agent can take up to 2 × `AGENT_TIMEOUT_S` + 1 s); any final error → that agent `FAILED` with
`error = "<CODE>: <short message>"` (e.g. `UNAVAILABLE: failed to connect to all addresses`, `INTERNAL: LLM timeout`).
The gateway never raises; the runner keeps an outer safety timeout of 2 × `AGENT_TIMEOUT_S` + 5 s.
`GET /health` calls each agent's `Health` RPC in parallel (2 s deadline) → `up` / `down`.
Each agent result is logged: `agent_result analysis_id=… agent=… status=… duration_ms=…` (+ `agent_retry` warnings).

## Configuration (`.env.example`)

| Variable | Default | Meaning |
|---|---|---|
| `ORCH_DB` | `./data/orchestrator.db` | SQLite job store (folder created on startup) |
| `AGENTS_MODE` | `mock` | `mock` (fake in-process agents) \| `grpc` (real agents) |
| `AGENT_FINANCIAL_ADDR` … `AGENT_RISK_ADDR` | `localhost:50051` … `50054` | agent addresses (grpc mode) |
| `AGENT_TIMEOUT_S` | `90` | gRPC deadline per attempt (1 retry); a timed-out agent is `FAILED` |
| `MIN_AGENTS_OK` | `3` | fewer OK agents → analysis `FAILED`, no report |
| `REPORT_MODE` | `mock` | `mock` (`report_id = "mock-<uuid>"`) \| `soap` (real Report Service) |
| `REPORT_WSDL_URL` | `http://localhost:8003/soap?wsdl` | Report Service WSDL (soap mode) |
| `INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` sent on the callback (must match the Projects Service) |
| `LLM_PROVIDER` / `ANTHROPIC_API_KEY` / `LLM_MODEL` | `mock` / — / `claude-sonnet-5-5` | executive summary: template (mock) or Claude |
| `LLM_FALLBACKS` | `true` | server-side refusal fallback for the summary call; `false` for a model that doesn't support it |
| `MOCK_AGENT_DELAY_MIN_S` / `MAX_S` | `0.5` / `2.5` | mock agents' random latency |

## Architecture

```
app/
  main.py      create_app(settings, agents=, report=, callback=) — FastAPI routes, lifespan (store + runner)
  config.py    Settings (pydantic-settings)
  schemas.py   pydantic models = the contracts (extra fields forbidden, like additionalProperties: false)
  store.py     AnalysisStore — SQLite, one connection behind a lock; update_agent is an atomic
               read-modify-write so progress is visible per agent; recover_interrupted() at startup
  synthesis.py §6 rules as pure functions: compute_scores, decide_verdict, select_key_risks,
               select_next_steps, template_summary, build_synthesis (None when OK agents < MIN_AGENTS_OK)
  llm.py       TemplateSummarizer / AnthropicSummarizer (falls back to the template on any error), get_summarizer
  runner.py    AnalysisRunner — pipeline stages as separate methods:
               run_agents (asyncio.gather of run_agent, each stored as it finishes, timeout → FAILED)
               → MIN_AGENTS_OK check → synthesize → generate_report → DONE → notify (callback)
  gateways/    agents.py (AgentsGateway, MockAgentsGateway, GrpcAgentsGateway)
               report.py (ReportGateway, MockReportGateway, SoapReportGateway, build_report_request)
               callback.py (CallbackSender, HttpCallbackSender, LoggingCallbackSender) + get_* factories
  grpc_gen/    generated from contracts/agents.proto — don't edit
```

Status rules: `PENDING` → `RUNNING` → `DONE` | `FAILED`. A failed agent is recorded as `FAILED` with its
error and the analysis continues; fewer than `MIN_AGENTS_OK` OK agents → `FAILED` (no synthesis, no report).
A report failure gives `DONE` with `report_id: null` and `error` set. Any unexpected error → `FAILED`.
On startup, analyses left `PENDING`/`RUNNING` are marked `FAILED` (« Interrompue par un redémarrage du service »).
The callback is sent for every `DONE`/`FAILED`; its failure never fails the analysis.

## Synthesis (ARCHITECTURE §6, `app/synthesis.py`)

- Weights financial 0.30 / technical 0.25 / market 0.25 / risk 0.20, renormalised over the `OK` agents
  (`weights_used`, rounded to 4 decimals); the others go to `missing_agents`.
- `overall_score = round(Σ weight × score)`, rounding **half-up** (50.5 → 51; Python's `round` would give 50).
- Verdict ≥ 70 `GO`, 50–69 `GO_WITH_CONDITIONS`, < 50 `NO_GO`; a `GO` becomes `GO_WITH_CONDITIONS` when the
  **risk agent** reported ≥ 2 HIGH findings.
- `key_risks`: ≤ 5 titles, HIGH then MEDIUM (LOW never), risk agent first then financial/technical/market,
  case-insensitive dedupe. `next_steps`: ≤ 6 recommendations, risk mitigations first, same dedupe.
- Fewer than `MIN_AGENTS_OK` OK agents → analysis `FAILED`, error
  « Analyse incomplète : seulement N agents sur 4 ont répondu (minimum 3) », callback `FAILED`, no report.
- `executive_summary`: with `LLM_PROVIDER=anthropic` + key, Claude writes 4–6 French sentences (verdict + 2 main
  risks, no invented numbers; plain text, 45 s timeout, effort `low`). Mock mode, any error, refusal, truncation
  or empty answer → `template_summary` (4–6 sentences from the agents' scores, risks and first next step).

## Report & callback

- `SoapReportGateway` (`REPORT_MODE=soap`): zeep client built lazily from `REPORT_WSDL_URL`
  (`Transport(timeout=10, operation_timeout=60)`), calls run in `asyncio.to_thread`.
  `build_report_request(project, view)` maps to `GenerateReportRequest` (§5.4): project fields, synthesis
  (`overallScore`, `verdict`, `executiveSummary`, `keyRisk[]`, `nextStep[]`, `missingAgent[]`) and one `section`
  per OK agent in the order financial, technical, market, risk.
  SOAP faults, connection errors and timeouts → `ReportGenerationError` → analysis **DONE** with `report_id: null`
  and `error` « Rapport non généré : <raison courte> » (e.g. `Report Service injoignable`); results stay visible.
- `HttpCallbackSender`: `PATCH callback_url` with the AnalysisCallback JSON and `X-Internal-Token`, sent on
  `DONE` and `FAILED`; 3 retries with 1 s / 2 s / 4 s backoff on connection errors, timeouts and 5xx; a 4xx
  (401 bad token, 404 unknown project, 409 stale analysis) is final. Logs the outcome, never raises.

## Real mode: agents + Report Service + orchestrator

Each service in its own terminal, from its own folder and venv:

```powershell
# 1. Report Service (Chedly) — from report-service/
.\.venv\Scripts\python -m uvicorn app.main:app --port 8003
# 2. the four agents — from agents/  (financial 50051 … risk 50054)
.\scripts\run_all.ps1
# 3. orchestrator — from orchestrator/
$env:AGENTS_MODE = 'grpc'; $env:REPORT_MODE = 'soap'
.\.venv\Scripts\python -m uvicorn app.main:app --port 8002
# 4. (optional) Projects Service on 8001 receives the callbacks; same INTERNAL_TOKEN on both sides
```

Check: `Invoke-RestMethod http://localhost:8002/health` → all agents `up`; `POST /analyses` (see above) → `DONE`
with a `report_id`; fetch the PDF with `GetReport` (see report-service/README.md) or through the Projects Service.
Integration test against a running Report Service: `.\.venv\Scripts\python -m pytest -m integration`
(skipped when `localhost:8003` is not reachable).

Current state (AI-09): complete pipeline — mock or gRPC agents, §6 synthesis with LLM/template summary,
mock or SOAP report, HTTP callback with retries.
