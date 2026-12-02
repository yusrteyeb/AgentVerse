# AgentVerse

**Analyse collaborative de la faisabilité de projets startup par des agents IA.**

Un porteur de projet décrit son idée : titre, description, secteur, marché cible, budget, horizon et hypothèses.
Quatre agents IA spécialisés l'analysent **en parallèle** :
- financier
- technique
- marché
- risques

Un **orchestrateur** combine leurs résultats en un score global sur 100 et un verdict : « Favorable », « Favorable
sous conditions » ou « Défavorable ». Un **service de rapports** produit ensuite un rapport de faisabilité en PDF,
téléchargeable depuis l'interface web.

AgentVerse is a service-oriented architecture (SOA) project. It deliberately uses **three integration styles** (REST,
gRPC, SOAP/WSDL), each where it fits best, with machine-readable contracts written before any code.

## Team & split

| Member | Role | Owns |
|---|---|---|
| **Chedly Belkhiria** | Backend + UI | Projects Service (REST), Report Service (SOAP + PDF), Web UI (React) |
| **Yusr Teyeb** | AI + orchestration | Orchestrator (REST, synthesis), the 4 AI agents (gRPC, Claude) |

Shared: the contracts (`contracts/`), Docker Compose, run scripts and documentation.

## Architecture

```mermaid
flowchart LR
    UI["Web UI<br/>React + TS · :5173"]
    PS["Projects Service<br/>FastAPI · :8001<br/>PostgreSQL / SQLite"]
    OR["Orchestrator<br/>FastAPI · :8002<br/>synthesis (§6)"]
    RS["Report Service<br/>SOAP 1.1 · :8003<br/>PDF (reportlab)"]
    subgraph Agents["AI agents (Claude or mock)"]
        A1["Financier :50051"]
        A2["Technique :50052"]
        A3["Marché :50053"]
        A4["Risques :50054"]
    end

    UI -- "REST /api (JSON)" --> PS
    PS -- "REST POST /analyses, GET /analyses/{id}" --> OR
    OR -- "REST callback PATCH /projects/{id}/analysis<br/>(X-Internal-Token)" --> PS
    OR -- "gRPC AgentService.Analyze (×4, parallel)" --> Agents
    OR -- "SOAP GenerateReport" --> RS
    PS -- "SOAP GetReport" --> RS
```

End-to-end flow:
1. The UI creates a project (`POST /projects`), then starts an analysis (`POST /projects/{id}/analyze`).
2. The Projects Service asks the Orchestrator for an analysis (`POST /analyses`, 202).
3. The Orchestrator calls the 4 agents **in parallel over gRPC** and stores each result as it arrives.
4. It computes the synthesis (weights 0.30 / 0.25 / 0.25 / 0.20, verdict thresholds 70 / 50, a cap when the risk
   agent reports 2 or more HIGH risks) and asks the Report Service for the PDF (**SOAP `GenerateReport`**).
5. The Orchestrator notifies the Projects Service through a **REST callback**, carrying the score, verdict and report
   id.
6. The UI follows progress live (polling every 3 s) and downloads the PDF. The Projects Service fetches it with
   **SOAP `GetReport`**.

## Why three protocols

| Link | Protocol | Why |
|---|---|---|
| UI ↔ Projects Service, Projects ↔ Orchestrator | **REST + JSON** (OpenAPI 3.1) | CRUD on resources and asynchronous job orchestration (`202` + polling + callback) map naturally onto HTTP verbs and status codes. Easy to consume from a browser and to explore with Swagger. |
| Orchestrator → 4 agents | **gRPC** (Protocol Buffers) | Internal, typed, high-frequency calls between services we control. One `.proto` gives all four agents the same strictly-typed interface. Binary HTTP/2 transport, deadlines and status codes (`INVALID_ARGUMENT`, `INTERNAL`) suit parallel fan-out. |
| Orchestrator / Projects → Report Service | **SOAP 1.1 / WSDL** (document/literal) | A reusable, self-describing document service. The WSDL is a formal contract any client can generate code from (we use zeep), with typed faults (`REPORT_NOT_FOUND`, `INVALID_REQUEST`) and binary content (`base64Binary`). This is the classic enterprise integration style for document generation. |

## Contracts (`contracts/`)

| File | Describes | Implemented by | Used by |
|---|---|---|---|
| `projects.openapi.yaml` | Projects Service REST API (+ internal callback) | Projects Service | Web UI, Orchestrator |
| `orchestrator.openapi.yaml` | Orchestrator REST API | Orchestrator | Projects Service |
| `synthesis.schema.json` | `AnalysisView` JSON Schema (agents + synthesis) | Orchestrator | Projects Service (proxied as-is), UI |
| `agents.proto` | `AgentService` gRPC (`Analyze`, `Health`) | 4 agents | Orchestrator |
| `report.wsdl` | `ReportService` SOAP (`GenerateReport`, `GetReport`, `ListReports`) | Report Service | Orchestrator, Projects Service |

Every service is tested against its contract:
- OpenAPI operations are compared with the running app.
- Mock analyses are validated against the JSON Schema.
- The WSDL is byte-compared with the served copy and used by zeep clients in the tests.

The single source of truth for the design is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Services & ports

| Service | Folder | Owner | Protocol | Port | Docs |
|---|---|---|---|---|---|
| Web UI | `frontend/` | Chedly | HTTP (Vite dev / nginx) | 5173 | [frontend/README.md](frontend/README.md) |
| Projects Service | `projects-service/` | Chedly | REST | 8001 | `/docs` · [README](projects-service/README.md) |
| Report Service | `report-service/` | Chedly | SOAP 1.1 | 8003 | `/soap?wsdl` · [README](report-service/README.md) |
| Orchestrator | `orchestrator/` | Yusr | REST | 8002 | `/docs` · [README](orchestrator/README.md) |
| Agents (financial, technical, market, risk) | `agents/` | Yusr | gRPC | 50051–50054 | [README](agents/README.md) |
| PostgreSQL | Docker only | shared | — | 5432 | |

## How to run

Everything runs with the **mock LLM** by default, so no API key is needed. Two options:

```powershell
# Docker (PostgreSQL, nginx)
docker compose up --build -d
# No Docker (SQLite, Vite dev server)
.\scripts\run-local.ps1      # stop with .\scripts\stop-local.ps1
```

Then open **http://localhost:5173**.

Details are in [docs/RUNNING.md](docs/RUNNING.md): prerequisites, ports, switching to Claude (`LLM_PROVIDER=anthropic`
+ `ANTHROPIC_API_KEY` in `.env`), troubleshooting. A 5-minute demo script is in [docs/DEMO.md](docs/DEMO.md).

## How to test

Each Python service has its own venv and pytest suite. Run these from the service folder:

```powershell
cd projects-service; .\.venv\Scripts\python -m pytest      # CRUD, analysis, callback, report download, contract
cd report-service;   .\.venv\Scripts\python -m pytest      # SOAP via zeep on a live server, XML safety, PDF
cd orchestrator;     .\.venv\Scripts\python -m pytest      # API, gRPC fan-out, synthesis rules, SOAP client, callback
cd agents;           .\.venv\Scripts\python -m pytest      # 4 agents (mock), gRPC server; -m live needs a key
cd frontend;         npm run build; npm run lint            # type-check + build, oxlint
```

**End-to-end**, with the whole stack running:

```powershell
.\projects-service\.venv\Scripts\python scripts\e2e_test.py                                  # Projects API :8001
.\projects-service\.venv\Scripts\python scripts\e2e_test.py --base http://localhost:5173/api # through the UI proxy
```

The E2E test runs two scenarios:
- **Full flow:** create a project → analyze → follow the 4 agents → DONE, valid score and verdict → download the PDF
  (saved to `out/e2e-report.local.pdf`) → check that the project matches what the callback carried.
- **Conflicts:** `409` on a second analyze, an edit or a delete while the project is analyzing.

Known integration issues and their status are listed in [docs/integration-issues.md](docs/integration-issues.md).

## Screenshots

> _Placeholders: add PNGs under `docs/screenshots/` before the presentation._

| | |
|---|---|
| Project list (search, filters, status / verdict badges) | `docs/screenshots/projects-list.png` |
| Project form with validation messages | `docs/screenshots/project-form.png` |
| Live analysis: 4 agents progressing | `docs/screenshots/analysis-progress.png` |
| Synthesis: score gauge, verdict, key risks, next steps | `docs/screenshots/synthesis.png` |
| Generated PDF report (page 1) | `docs/screenshots/report-pdf.png` |

## Repository layout

```
contracts/         OpenAPI, JSON Schema, .proto, WSDL (written first, shared)
projects-service/  REST · FastAPI · SQLAlchemy/Alembic        (Chedly)
report-service/    SOAP · FastAPI + lxml · reportlab           (Chedly)
frontend/          React 18 + TypeScript + Vite                (Chedly)
orchestrator/      REST · FastAPI · gRPC client · zeep          (Yusr)
agents/            gRPC · 4 agents · Anthropic Claude / mock    (Yusr)
scripts/           run-local.ps1, stop-local.ps1, e2e_test.py
docs/              ARCHITECTURE, RUNNING, DEMO, WORKLOG, integration-issues
docker-compose.yml full stack (9 containers)
```

Development history: [docs/WORKLOG.md](docs/WORKLOG.md). There was no Git during development; the work log becomes the
commit history at the end.
