# AgentVerse — Architecture, Contracts & Conventions

> **Source of truth for every ticket.** Read this whole file before executing any ticket.
> If a ticket and this file disagree, this file wins — report the mismatch instead of guessing.

---

## 0. Team, identities, paths

| Person | Role | Owns folders |
|---|---|---|
| Chedly Belkhiria | Backend + UI | `projects-service/`, `report-service/`, `frontend/` |
| Yusr Teyeb | AI + orchestration | `orchestrator/`, `agents/` |

- **Project folder (both conversations work here):** `C:\dev\agentverse`
- **No Git during development.** Git is installed and used only at the very end (FIN-01 + manual push). Tickets never run `git`.
- Tickets live in `C:\Users\chedl\OneDrive\Desktop\soa project\tickets\` — outside the project folder.
- The project is **outside OneDrive** on purpose (sync locks files and duplicates them; it will also hold `.git` later).
- Product language: **UI text, prompts and PDF in French**. Code, identifiers, commits and comments in English.

---

## 1. Overview & end-to-end flow

AgentVerse lets a project owner submit a startup idea; four specialised AI agents (financial, technical, market, risk) analyse it in parallel; an orchestrator synthesises their outputs and a report service produces a PDF feasibility report.

```
 Web UI (React, :5173) ──REST /api──► Projects Service (:8001) ──REST──► Orchestrator (:8002)
                                         ▲     │                          │  │
                          callback PATCH ┘     │ SOAP GetReport     gRPC  │  │ SOAP GenerateReport
                                               ▼                          ▼  ▼
                                         Report Service (:8003) ◄──── 4 Agents (:50051-50054)
```

1. UI → `POST /projects` → Projects Service stores the project (`DRAFT`).
2. UI → `POST /projects/{id}/analyze` → Projects Service → `POST /analyses` on Orchestrator → `202 {analysis_id}`. Project becomes `ANALYZING`.
3. Orchestrator calls the 4 agents **in parallel** over gRPC (`AgentService.Analyze`), storing each result as it arrives.
4. Orchestrator computes the synthesis (§6) and calls Report Service SOAP `GenerateReport` → `reportId`.
5. Orchestrator → `PATCH /projects/{id}/analysis` (callback) with status, score, verdict, report_id.
6. UI polls `GET /projects/{id}` + `GET /projects/{id}/analysis` (proxied to Orchestrator) and downloads the PDF via `GET /projects/{id}/report` (Projects Service → SOAP `GetReport`).

The **UI only ever talks to the Projects Service**.

---

## 2. Services, ports, ownership

| Service | Folder | Owner | Exposes | Port |
|---|---|---|---|---|
| Web UI | `frontend/` | Chedly | HTTP (Vite dev / nginx) | 5173 |
| Projects Service | `projects-service/` | Chedly | REST | 8001 |
| Report Service | `report-service/` | Chedly | SOAP 1.1 | 8003 |
| Orchestrator | `orchestrator/` | Yusr | REST | 8002 |
| Financial agent | `agents/` (module `financial`) | Yusr | gRPC | 50051 |
| Technical agent | `agents/` (module `technical`) | Yusr | gRPC | 50052 |
| Market agent | `agents/` (module `market`) | Yusr | gRPC | 50053 |
| Risk agent | `agents/` (module `risk`) | Yusr | gRPC | 50054 |
| PostgreSQL | compose only | shared | — | 5432 |

**Path ownership (strict):**
- Chedly only: `projects-service/**`, `report-service/**`, `frontend/**`
- Yusr only: `orchestrator/**`, `agents/**`
- Shared (only modified by `CT-xx` tickets): `contracts/**`, `docker-compose.yml`, `.env.example`, `scripts/**`, `docs/**`, root `README.md`, `.gitignore`
- Exception: **every** ticket appends its entry to `docs/WORKLOG.md` (append only, never edit other entries).

A conversation must never edit files outside the ticket's **Allowed paths**. Because both conversations write into the same folder at the same time, this rule is what prevents them from overwriting each other.

---

## 3. Tech stack & per-service layout

- Python **3.11–3.13**, FastAPI, uvicorn, pydantic v2, pydantic-settings, httpx, pytest.
- Projects: SQLAlchemy 2 + Alembic; PostgreSQL in compose, SQLite fallback for local dev/tests.
- Report: FastAPI + lxml (hand-implemented SOAP, contract-first WSDL), reportlab for PDF, SQLite metadata.
- Orchestrator: FastAPI, SQLite job store, grpcio (aio), zeep (SOAP client), httpx.
- Agents: one Python project, one Docker image, 4 entrypoints; grpcio (aio); `anthropic` SDK.
- Frontend: Node 20+, React 18 + TypeScript + Vite, react-router-dom, plain CSS with variables.
- LLM: Anthropic Claude, default model `claude-sonnet-5-5` (env `LLM_MODEL`). **Every LLM-using service has a `mock` mode that is the default**, so everything runs without an API key.

Each Python service folder contains: `app/` (package), `tests/`, `requirements.txt`, `Dockerfile`, `.env.example`, `README.md`, and a local `.venv/` (gitignored). Run pattern (PowerShell, from the service folder):
```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m uvicorn app.main:app --port 8001 --reload
```

Agents layout:
```
agents/
  agentverse_agents/
    proto/            # generated from contracts/agents.proto (kept in the project)
    common/           # base agent, gRPC server, LLM client, models
    financial/ technical/ market/ risk/   # each: __main__.py, agent.py, prompts.py, mock.py
  tests/  scripts/gen_proto.ps1  requirements.txt  Dockerfile  README.md
```
Run one agent: `.\.venv\Scripts\python -m agentverse_agents.financial` (port from `GRPC_PORT`).

Generated gRPC code is kept in the project (not regenerated at build time). Each consumer (agents, orchestrator) generates its own copy from `contracts/agents.proto` via its own `scripts/gen_proto.ps1`, fixing the generated `import agents_pb2` to a relative import.

---

## 4. Domain model — Project (Projects Service)

| Field | Type | Rules |
|---|---|---|
| `id` | string (UUID4) | server-generated |
| `title` | string | required, 3–120 chars |
| `description` | string | required, 20–5000 chars |
| `sector` | string | required, 2–60 chars (e.g. "FinTech", "Agritech") |
| `target_market` | string | required, 2–200 chars (e.g. "PME tunisiennes") |
| `budget` | number | required, ≥ 0 |
| `currency` | string | 3 uppercase letters, default `TND` |
| `horizon_months` | integer | 1–120, default 12 |
| `assumptions` | string \| null | optional, ≤ 3000 chars — the owner's own hypotheses |
| `status` | enum | `DRAFT` \| `ANALYZING` \| `DONE` \| `FAILED` |
| `analysis_id` | string \| null | current/last analysis |
| `report_id` | string \| null | last report |
| `overall_score` | integer \| null | 0–100 |
| `verdict` | enum \| null | `GO` \| `GO_WITH_CONDITIONS` \| `NO_GO` |
| `last_error` | string \| null | |
| `created_at`, `updated_at` | ISO-8601 datetime (UTC) | |

Lifecycle: `DRAFT → ANALYZING → DONE | FAILED`; from `DONE`/`FAILED` an analysis can be re-run (→ `ANALYZING`). Edit and delete are refused (409) while `ANALYZING`.

**ProjectBrief** (what is sent to the Orchestrator and agents) = `title, description, sector, target_market, budget, currency, horizon_months, assumptions`.

---

## 5. Contracts

Contract files in `contracts/` are created by CT-02 / CT-03 **from this section**. Changing a contract after that requires stopping and telling the user; once agreed, the change is made and logged in `docs/WORKLOG.md` as `docs(contracts): ...`.

### 5.1 Projects Service REST — owner Chedly — `contracts/projects.openapi.yaml`

Base URL `http://localhost:8001` (UI reaches it through `/api` proxy which strips the prefix). Errors use FastAPI's `{"detail": ...}`; validation errors are 422.

| Method & path | Body | Success | Errors |
|---|---|---|---|
| `GET /health` | — | 200 `{"status":"ok","service":"projects-service"}` | |
| `GET /projects?status=&q=&limit=50&offset=0` | — | 200 `{"items":[Project],"total":int}` sorted `updated_at` desc; `q` searches title+description (case-insensitive) | 422 |
| `POST /projects` | ProjectCreate | 201 Project | 422 |
| `GET /projects/{id}` | — | 200 Project | 404 |
| `PUT /projects/{id}` | ProjectCreate (full replace of editable fields) | 200 Project | 404, 409 if ANALYZING, 422 |
| `DELETE /projects/{id}` | — | 204 | 404, 409 if ANALYZING |
| `POST /projects/{id}/analyze` | — | 202 `{"project_id","analysis_id","status":"ANALYZING"}` | 404, 409 if ANALYZING, 502 orchestrator unreachable |
| `GET /projects/{id}/analysis` | — | 200 AnalysisView (§5.2, proxied as-is) | 404 no analysis, 502 |
| `PATCH /projects/{id}/analysis` (**internal callback**) | AnalysisCallback | 200 Project | 401 bad/missing `X-Internal-Token`, 404, 409 if `analysis_id` ≠ project's current `analysis_id` |
| `GET /projects/{id}/report` | — | 200 `application/pdf`, `Content-Disposition: attachment; filename="<fileName>"` | 404 no report / report not found, 502 report service down |

ProjectCreate = editable fields of §4 (`title, description, sector, target_market, budget, currency, horizon_months, assumptions`).

**AnalysisCallback** (sent by Orchestrator):
```json
{ "analysis_id": "uuid", "status": "DONE|FAILED", "overall_score": 72, "verdict": "GO",
  "report_id": "uuid-or-null", "error": "string-or-null" }
```
Header: `X-Internal-Token: <INTERNAL_TOKEN>`.

### 5.2 Orchestrator REST — owner Yusr — `contracts/orchestrator.openapi.yaml`

Base URL `http://localhost:8002`.

| Method & path | Body | Success | Errors |
|---|---|---|---|
| `GET /health` | — | 200 `{"status":"ok","service":"orchestrator","agents":{"financial":"up\|down",...}}` | |
| `POST /analyses` | AnalysisCreate | 202 `{"analysis_id","status":"PENDING"}` | 422 |
| `GET /analyses/{analysis_id}` | — | 200 AnalysisView | 404 |
| `GET /analyses?project_id=` | — | 200 `{"items":[{"analysis_id","project_id","status","created_at"}]}` | |

**AnalysisCreate**
```json
{ "project_id": "uuid", "callback_url": "http://localhost:8001/projects/<id>/analysis",
  "project": { "title": "...", "description": "...", "sector": "...", "target_market": "...",
               "budget": 50000, "currency": "TND", "horizon_months": 12, "assumptions": null } }
```

**AnalysisView** (its JSON Schema is `contracts/synthesis.schema.json`)
```json
{
  "analysis_id": "uuid", "project_id": "uuid",
  "status": "PENDING|RUNNING|DONE|FAILED",
  "created_at": "...", "updated_at": "...",
  "agents": {
    "financial": AgentResult, "technical": AgentResult, "market": AgentResult, "risk": AgentResult
  },
  "synthesis": Synthesis | null,
  "report_id": "uuid" | null,
  "error": "string" | null
}
```
**AgentResult**
```json
{ "agent": "financial", "status": "PENDING|OK|FAILED",
  "score": 0-100 | null, "summary": "..." | null, "confidence": 0.0-1.0 | null,
  "findings": [ {"title":"...","detail":"...","severity":"LOW|MEDIUM|HIGH"} ],
  "recommendations": ["..."],
  "metrics": [ {"name":"break_even_months","value":18,"unit":"months"} ],
  "error": "..." | null, "duration_ms": 1234 | null }
```
**Synthesis**
```json
{ "overall_score": 0-100, "verdict": "GO|GO_WITH_CONDITIONS|NO_GO",
  "executive_summary": "...", "key_risks": ["..."], "next_steps": ["..."],
  "missing_agents": ["market"], "weights_used": {"financial":0.3,"technical":0.25,"risk":0.2} }
```
Status rules: `DONE` with `report_id: null` is allowed (report generation failed → `error` explains). `FAILED` = fewer than `MIN_AGENTS_OK` agents succeeded, or an unexpected error.

Callback: when an analysis reaches `DONE` or `FAILED` the orchestrator sends AnalysisCallback (§5.1) to `callback_url` with `X-Internal-Token`, retrying 3× (1 s, 2 s, 4 s backoff). Callback failure is logged, never fails the analysis.

### 5.3 Agents gRPC — owner Yusr — `contracts/agents.proto`

All four agents implement the same service, each on its own port.

```proto
syntax = "proto3";

package agentverse.agents.v1;

service AgentService {
  rpc Analyze (AnalyzeRequest) returns (AnalyzeResponse);
  rpc Health (HealthRequest) returns (HealthResponse);
}

message ProjectBrief {
  string project_id = 1;
  string title = 2;
  string description = 3;
  string sector = 4;
  string target_market = 5;
  double budget = 6;
  string currency = 7;
  int32 horizon_months = 8;
  string assumptions = 9;      // empty string when none
}

message AnalyzeRequest {
  string analysis_id = 1;
  ProjectBrief project = 2;
  string language = 3;         // "fr"
}

enum Severity {
  SEVERITY_UNSPECIFIED = 0;
  LOW = 1;
  MEDIUM = 2;
  HIGH = 3;
}

message Finding {
  string title = 1;
  string detail = 2;
  Severity severity = 3;
}

message Metric {
  string name = 1;
  double value = 2;
  string unit = 3;
}

message AnalyzeResponse {
  string agent = 1;            // "financial" | "technical" | "market" | "risk"
  int32 score = 2;             // 0-100, higher = more favourable
  string summary = 3;
  repeated Finding findings = 4;
  repeated string recommendations = 5;
  repeated Metric metrics = 6;
  double confidence = 7;       // 0.0-1.0
  string model = 8;            // e.g. "claude-sonnet-5-5" or "mock"
}

message HealthRequest {}

message HealthResponse {
  string agent = 1;
  string status = 2;           // "SERVING"
}
```
gRPC errors: `INVALID_ARGUMENT` for an empty title/description, `INTERNAL` for LLM/parsing failures (message = short reason).

**Mandatory metrics per agent** (names are exact; currency unit = project currency):

| Agent | Metrics (`name` → `unit`) | Score meaning |
|---|---|---|
| financial | `initial_investment`→currency, `monthly_operating_cost`→currency, `revenue_year1`→currency, `break_even_months`→`months`, `roi_3y`→`%` | financial viability |
| technical | `complexity`→`1-5`, `team_size`→`people`, `mvp_duration`→`months`, `tech_readiness`→`%` | technical feasibility |
| market | `tam`→currency, `sam`→currency, `som`→currency, `competitors_count`→`count`, `demand_level`→`1-5` | market attractiveness |
| risk | `high_risks`→`count`, `medium_risks`→`count`, `low_risks`→`count`, `residual_risk`→`1-5` | **higher = safer** (risks well mitigable) |

Risk agent: `findings` = identified risks (with severity), `recommendations` = mitigation measures.

### 5.4 Report Service SOAP — owner Chedly — `contracts/report.wsdl`

- SOAP 1.1, **document/literal wrapped**, target namespace `http://agentverse.local/report/v1` (prefix `tns`).
- Service `ReportService`, port `ReportServicePort`, endpoint `http://localhost:8003/soap`, WSDL served at `GET http://localhost:8003/soap?wsdl`.
- SOAPAction = `http://agentverse.local/report/v1/<OperationName>`.

XSD types (all elements in `tns`; `[]` = element repeated with `minOccurs="0" maxOccurs="unbounded"`):
```
Finding       { title:string, detail:string, severity:string }            // LOW|MEDIUM|HIGH
Metric        { name:string, value:double, unit:string }
AgentSection  { agent:string, score:int, summary:string, confidence:double,
                finding:Finding[], recommendation:string[], metric:Metric[] }
ReportInfo    { reportId:string, analysisId:string, fileName:string, sizeBytes:long, createdAt:dateTime }

GenerateReportRequest  { analysisId:string, projectId:string, projectTitle:string,
                         projectDescription:string, sector:string, targetMarket:string,
                         budget:double, currency:string, horizonMonths:int,
                         overallScore:int, verdict:string, executiveSummary:string,
                         section:AgentSection[], keyRisk:string[], nextStep:string[],
                         missingAgent:string[] }
GenerateReportResponse { reportId:string, fileName:string, sizeBytes:long, createdAt:dateTime }

GetReportRequest       { reportId:string }
GetReportResponse      { reportId:string, projectId:string, fileName:string,
                         content:base64Binary, createdAt:dateTime }

ListReportsRequest     { projectId:string }
ListReportsResponse    { report:ReportInfo[] }
```
Operations: `GenerateReport`, `GetReport`, `ListReports`.
Faults: standard SOAP 1.1 `soap:Fault`, HTTP 500. `faultcode` `soap:Client` + `faultstring` `REPORT_NOT_FOUND` for an unknown id; `soap:Client` + `INVALID_REQUEST: <reason>` for bad input; `soap:Server` for unexpected errors.
`GenerateReport` is idempotent per `analysisId`: a second call with the same `analysisId` regenerates the PDF and returns the **same** `reportId`.
File name pattern: `agentverse-<slug-of-title>-<yyyyMMdd>.pdf`.

---

## 6. Scoring & synthesis rules (Orchestrator)

- Weights: financial **0.30**, technical **0.25**, market **0.25**, risk **0.20**.
- Only agents with status `OK` count; weights are renormalised over them (`weights_used`); the others go into `missing_agents`.
- If fewer than `MIN_AGENTS_OK` (default **3**) agents are `OK` → analysis `FAILED` (no report).
- `overall_score = round(Σ weight × score)`.
- Verdict: `≥ 70` → `GO`; `50–69` → `GO_WITH_CONDITIONS`; `< 50` → `NO_GO`.
  Cap: if the risk agent reported **≥ 2 HIGH findings**, a `GO` becomes `GO_WITH_CONDITIONS`.
- `key_risks`: up to 5 finding titles across all agents, HIGH first then MEDIUM, risk agent first on ties, deduplicated (case-insensitive).
- `next_steps`: up to 6 recommendations, risk agent's mitigations first, deduplicated.
- `executive_summary`: 4–6 sentences in French, written by the LLM from the agent summaries (template fallback in mock mode or on LLM error).
- French verdict labels (UI + PDF): `GO` = « Favorable », `GO_WITH_CONDITIONS` = « Favorable sous conditions », `NO_GO` = « Défavorable ».

---

## 7. Configuration (env vars) & mock modes

Every service reads env vars via pydantic-settings and ships a `.env.example`. Defaults are for local dev **without** Docker; compose overrides them.

| Service | Variable | Default |
|---|---|---|
| projects | `DATABASE_URL` | `sqlite:///./data/projects.db` (compose: `postgresql+psycopg://agentverse:agentverse@postgres:5432/agentverse`) |
| projects | `ORCHESTRATOR_MODE` | `mock` (`mock`\|`http`) |
| projects | `ORCHESTRATOR_URL` | `http://localhost:8002` |
| projects | `CALLBACK_BASE_URL` | `http://localhost:8001` |
| projects | `REPORT_WSDL_URL` | `http://localhost:8003/soap?wsdl` |
| projects | `INTERNAL_TOKEN` | `dev-internal-token` |
| projects | `CORS_ORIGINS` | `http://localhost:5173` |
| report | `REPORTS_DIR` | `./data/reports` |
| report | `REPORTS_DB` | `./data/reports.db` |
| report | `PUBLIC_SOAP_URL` | `http://localhost:8003/soap` |
| orchestrator | `ORCH_DB` | `./data/orchestrator.db` |
| orchestrator | `AGENTS_MODE` | `mock` (`mock`\|`grpc`) |
| orchestrator | `AGENT_FINANCIAL_ADDR` … `AGENT_RISK_ADDR` | `localhost:50051` … `localhost:50054` |
| orchestrator | `AGENT_TIMEOUT_S` | `90` |
| orchestrator | `MIN_AGENTS_OK` | `3` |
| orchestrator | `REPORT_MODE` | `mock` (`mock`\|`soap`) |
| orchestrator | `REPORT_WSDL_URL` | `http://localhost:8003/soap?wsdl` |
| orchestrator | `INTERNAL_TOKEN` | `dev-internal-token` |
| orchestrator, agents | `LLM_PROVIDER` | `mock` (`mock`\|`anthropic`) |
| orchestrator, agents | `ANTHROPIC_API_KEY` | — (never committed) |
| orchestrator, agents | `LLM_MODEL` | `claude-sonnet-5-5` |
| agents | `AGENT_NAME` | set per entrypoint |
| agents | `GRPC_PORT` | 50051/50052/50053/50054 per agent |
| frontend | `VITE_API_BASE` | `/api` |

Mock modes let each person build their lane alone:
- Chedly's Projects Service uses a mock orchestrator (`ORCHESTRATOR_MODE=mock`) that fakes a progressive analysis and calls the real Report Service if it is running.
- Yusr's orchestrator uses mock agents/report (`AGENTS_MODE=mock`, `REPORT_MODE=mock`) until real ones exist; agents use `LLM_PROVIDER=mock` (deterministic heuristics) until an API key is set.

`data/` folders, `*.db`, `.env`, `.venv*` are gitignored.

---

## 8. Working without Git (one PC, two conversations, one folder)

- Both conversations work directly in `C:\dev\agentverse`. Each one only touches its own folders (§2), so they can run at the same time. Work done by one side is immediately visible to the other — no merging needed.
- **No `git` commands in any ticket** (except FIN-01). No commits, no branches, no push.
- Instead of commits, each ticket appends an entry to `docs/WORKLOG.md`:
  ```markdown
  ## [BE-02] Projects CRUD endpoints — Chedly — 2026-12-01
  - feat(projects): add project schemas and repository
  - feat(projects): add CRUD endpoints with tests
  Files: projects-service/app/schemas.py, projects-service/app/repository.py, ...
  Verified: pytest 18 passed; manual CRUD via Invoke-RestMethod
  ```
  The lines are the ones listed in the ticket's "Work log" section. This log becomes the history and commit messages at the end.
- At the end of the project, FIN-01 initialises Git and creates the commits **by folder ownership** (Chedly's folders with Chedly's identity, Yusr's with Yusr's, shared files split as listed in FIN-01). The team then pushes manually.

---

## 9. Rules for every ticket (Definition of Done)

1. Read this file, then the ticket. Check the ticket's **Depends on** items are done (their entries exist in `docs/WORKLOG.md` and their files exist). If not, stop and say what is missing.
2. Work in `C:\dev\agentverse`; edit only **Allowed paths** (+ append to `docs/WORKLOG.md`). Never run `git`.
3. Follow the contracts in §5 exactly. If one is wrong or insufficient, stop and explain — do not silently change it.
4. Tests for the service pass (`pytest` / `npm run build` + `npm run lint`). Don't leave failing or skipped-without-reason tests.
5. No secrets committed. `.env.example` updated when you add a variable.
6. The service's `README.md` documents how to install, run and test what was added.
7. Append the ticket's entry to `docs/WORKLOG.md` (format in §8, lines from the ticket's "Work log" section, adapted if the work was split differently), and finish with a short report: what was built, how it was verified, anything the other person needs to know.
