# AgentVerse — 5-minute demo

Before you start (do this well before the demo):

1. Start the stack with `docker compose up --build -d` (or `.\scripts\run-local.ps1`). Check that
   `docker compose ps` shows every service as **healthy**.
2. Open these browser tabs, in this order:
   1. http://localhost:5173 (UI)
   2. http://localhost:8001/docs (Projects Service Swagger)
   3. http://localhost:8002/docs (Orchestrator Swagger)
   4. http://localhost:8003/soap?wsdl (Report Service WSDL)
3. Open a terminal for the agents' logs: `docker compose logs -f agent-financial agent-technical agent-market agent-risk orchestrator`.
   Without Docker, use the `agentverse-local: agent-*` windows instead.
4. Mock LLM (default): answers come in a few seconds and are deterministic. With Claude (`LLM_PROVIDER=anthropic`
   in `.env`), allow 30–90 s per analysis and run one before the demo to warm up.
5. Optional: delete old test projects so the list looks clean.

## Sample project (copy-paste)

| Field | Value |
|---|---|
| Titre | Covoiturage universitaire « RoulEnsemble » |
| Description | Application mobile de covoiturage réservée aux étudiants et au personnel des universités de Tunis, avec paiement intégré, notation des conducteurs et trajets récurrents entre campus. |
| Secteur | Mobilité |
| Marché cible | Étudiants du Grand Tunis |
| Budget | 60000 — Devise TND |
| Horizon (mois) | 12 |
| Hypothèses | Commission de 10 % par trajet, 2 000 utilisateurs actifs à 12 mois, coût d'acquisition de 8 TND par utilisateur. |

## Scenario

| Time | Show | Say |
|---|---|---|
| **0:00 – 0:30** | UI, list page « Mes projets » | AgentVerse evaluates startup ideas with 4 AI agents. The UI only talks to the Projects Service (REST). Show the search box and the status filter; they are kept in the URL. |
| **0:30 – 1:15** | « + Nouveau projet ». Click « Créer le projet » with an empty form, then paste the sample project | French inline validation that mirrors the server rules (lengths, budget ≥ 0, horizon 1–120). Submit → detail page, status « Brouillon ». |
| **1:15 – 2:30** | « Lancer l'analyse ». Point at the terminal with the agent logs | The Projects Service called the Orchestrator over REST (202). The Orchestrator fans out to the **4 agents in parallel over gRPC**: watch the 4 `Analyze` log lines. In the UI the agent cards fill in live (« 2/4 agents ont répondu »), then the synthesis appears. |
| **2:30 – 3:15** | Synthesis panel. Expand « Risques » with « Voir le détail » | Score gauge and verdict (« Favorable sous conditions »). The weighted score uses the §6 rules, with a cap if the risk agent finds 2 or more high risks. Risk details: risks with severity, mitigation measures, confidence. Key risks and next steps. |
| **3:15 – 3:45** | « Télécharger le rapport (PDF) », then open the PDF | The Orchestrator generated it through **SOAP `GenerateReport`**; the download goes through **SOAP `GetReport`**. 5–6 pages in French: verdict box, scores chart, one section per agent, footer « page X / Y ». |
| **3:45 – 4:30** | Swagger tabs (8001, 8002), then the WSDL tab | REST contracts: `POST /analyze`, `GET /analyses/{id}`, and the internal callback `PATCH /projects/{id}/analysis` protected by `X-Internal-Token`. The WSDL is the SOAP contract (document/literal, `tns:GenerateReportRequest`, typed faults); it is byte-identical to `contracts/report.wsdl`. |
| **4:30 – 5:00** | `contracts/` folder, or the README architecture diagram | Contract-first: OpenAPI ×2, JSON Schema, `.proto`, WSDL, written before the code and checked by the tests. Close with the protocol table: REST for CRUD and orchestration, gRPC for typed internal agent calls, SOAP for the reusable document service. |

## If something goes wrong

- **An agent is down:** the analysis still finishes as long as 3 agents succeed (`MIN_AGENTS_OK`). The UI shows the
  missing agent in red and a « Analyse partielle » notice. This is a good resilience talking point.
- **The Report Service is stopped:** the analysis still ends « Terminé » with its score, and the UI explains
  « Rapport non généré : service de rapports indisponible ». « Relancer l'analyse » works once it's back.
- **The analysis hangs:** look at the orchestrator log. The Projects Service also recovers a finished analysis whose
  callback was lost, on the next UI poll.
- **Accents garbled in a PowerShell window:** it's a display issue in Windows PowerShell 5.1; the UI and the PDF are
  fine. See `docs/RUNNING.md`.
