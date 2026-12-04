# contracts/

**Owner:** shared (modified only by `CT-xx` tickets)

Machine-readable service contracts, created from `docs/ARCHITECTURE.md` §4–§5. Every service codes against these files.

| File | Format | Owner | Implemented by | Consumed by |
|---|---|---|---|---|
| `projects.openapi.yaml` | OpenAPI 3.1 (REST) | Chedly | Projects Service (:8001) | Web UI; Orchestrator (`PATCH /projects/{id}/analysis` callback) |
| `report.wsdl` | WSDL 1.1, SOAP 1.1 document/literal | Chedly | Report Service (:8003) | Orchestrator (`GenerateReport`); Projects Service (`GetReport`) |
| `orchestrator.openapi.yaml` | OpenAPI 3.1 (REST) | Yusr | Orchestrator (:8002) | Projects Service |
| `agents.proto` | Protocol Buffers 3 (gRPC) | Yusr | 4 agents (:50051–50054) | Orchestrator |
| `synthesis.schema.json` | JSON Schema (AnalysisView) | Yusr | Orchestrator | Projects Service (proxied as-is), Web UI |

## Change rule

These files are created by CT-02 / CT-03 from `docs/ARCHITECTURE.md` §5. Changing a contract after that requires **stopping and telling the user**. Once both team members agree, the change is made and logged in `docs/WORKLOG.md` as `docs(contracts): ...`. If a contract and `docs/ARCHITECTURE.md` disagree, ARCHITECTURE wins: report the mismatch instead of guessing.
