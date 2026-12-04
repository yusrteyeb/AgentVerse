# agents/

**Owner:** Yusr Teyeb

The four AI agents (financial, technical, market, risk): one Python project, one Docker image,
four gRPC entrypoints (ports 50051–50054). Contract: `contracts/agents.proto`, see
`docs/ARCHITECTURE.md` §5.3.

## Agents

| Agent | Module | Port | Mandatory metrics (unit) | Score meaning | Run |
|---|---|---|---|---|---|
| financial | `agentverse_agents.financial` | 50051 | `initial_investment` (currency), `monthly_operating_cost` (currency), `revenue_year1` (currency), `break_even_months` (months), `roi_3y` (%) | financial viability | `.\.venv\Scripts\python -m agentverse_agents.financial` |
| technical | `agentverse_agents.technical` | 50052 | `complexity` (1-5), `team_size` (people), `mvp_duration` (months), `tech_readiness` (%) | technical feasibility | `.\.venv\Scripts\python -m agentverse_agents.technical` |
| market | `agentverse_agents.market` | 50053 | `tam`, `sam`, `som` (currency), `competitors_count` (count), `demand_level` (1-5) | market attractiveness | `.\.venv\Scripts\python -m agentverse_agents.market` |
| risk | `agentverse_agents.risk` | 50054 | `high_risks`, `medium_risks`, `low_risks` (count), `residual_risk` (1-5) | **higher = safer** (risks well mitigable) | `.\.venv\Scripts\python -m agentverse_agents.risk` |

Technical mock: complexity comes from keywords in the title/description/sector/assumptions (IA, blockchain,
mobile, marketplace/mise en relation, IoT/capteurs, paiement, temps réel/livraison, santé), then drives team
size (2–12) and MVP duration (2–18 months); tech readiness drops only for immature tech (IA, blockchain, IoT).

Market agent: invariant `tam ≥ sam ≥ som` is enforced in `MarketAgent.post_process` for both LLM and mock
output (values reordered, warning logged). Mock: sector keywords give the TAM order of magnitude and typical
competition, target-market breadth (locale / nationale / internationale) gives the SAM share, the budget
drives the SOM (0.5–10 % of SAM), competitors 2–25, demand 1–5.

Risk agent: findings = risks (detail states likelihood/impact), recommendations = mitigations, one per
HIGH/MEDIUM risk in the same order. `high_risks` / `medium_risks` / `low_risks` are always recomputed from
the findings' severities in `RiskAgent.post_process` (model values are ignored, a warning is logged).
Mock: risk catalogue (financial, market, technical, data protection, sector-specific regulation/operations,
team, third-party platforms, schedule) selected by sector keywords, budget vs. a typical sector need and
horizon; score = 92 − 15·HIGH − 6·MEDIUM − 1·LOW (±3), residual risk derived from the score.

## Calibration

CT-06 quality pass. It was done on **mock output**, because no `ANTHROPIC_API_KEY` was available. The lessons were
also written into the LLM prompts. Three contrasting projects, with overall scores from the orchestrator's §6
synthesis:

| Project | Budget / horizon | Financial / Technical / Market / Risk | Overall | Verdict |
|---|---|---|---|---|
| A — Atelier de réparation de vélos à Sousse (local, non-digital; « 120 réparations par mois à 25 TND ») | 15 000 TND / 12 mois | 41 / 84 / 60 / 76 | **64** | GO_WITH_CONDITIONS |
| B — Plateforme d'IA de diagnostic médical (IA + mobile + capteurs, Afrique) | 5 000 TND / 6 mois | 10 / 32 / 64 / 33 | **34** | NO_GO |
| C — Boutique en ligne d'artisanat tunisien (diaspora; « 180 TND ; 300 commandes par mois la deuxième année ») | 120 000 TND / 18 mois | 82 / 73 / 62 / 69 | **72** | GO |

What changed after the first review:
- **Coherence across agents:** `common/heuristics.py` (`typical_need`, `is_digital`, `is_small_local`, `deep_tech`)
  is now shared.
  - Before, the financial agent scaled the investment to the declared *budget*. B got a 5 800 TND investment while
    technical said the MVP costs 275 000 TND.
  - Now financial, technical and risk use the same need estimate. The financial score is penalised in steps for
    under-funding.
- **Owner hypotheses first:**
  - The financial mock reads « N … par mois » + « X TND » volume × price hypotheses.
  - It applies a ramp-up: 60 % in year 1, or 35 % when the figure is for year 2.
  - It applies a 30 % prudence haircut, and adds variable costs (35 %) on top of fixed costs.
  - Break-even and ROI follow from the revenue level instead of a random draw.
- **Non-digital projects:**
  - Technical recommends off-the-shelf SaaS tools: complexity 1, 2–3 people, 2–3 months. It no longer suggests a
    React/FastAPI stack or a dev team.
  - Risk swaps the platform dependency for a supplier dependency.
  - Market uses a small TAM (≈ 5 M) for local businesses.
- **Severity:**
  - Assumption statements (« Hypothèses … ») are LOW, so they no longer appear among the key risks.
  - A break-even beyond the horizon is MEDIUM up to 1.5 × horizon / 24 months, and HIGH beyond.
- **Declared sector wins** in the market mock (integration issue fixed in CT-06).
- **Prompts:** owner volumes and prices first, fixed vs variable costs, investment from real needs, non-software
  projects, the project's real scale, the declared sector, and LOW severity for assumption statements.

Regression tests: `tests/test_calibration.py`.

## Run all four agents

```powershell
.\scripts\run_all.ps1           # one console window per agent (50051-50054)
.\scripts\run_all.ps1 -Hidden   # no windows, logs in data\logs\<agent>.log
.\.venv\Scripts\python scripts\call_agent.py 50054   # check any of them
Stop-Process -Id <pids printed by run_all>           # stop them
```

Or by hand, one terminal each (from `agents/`):

```powershell
$env:GRPC_PORT=50051; .\.venv\Scripts\python -m agentverse_agents.financial
$env:GRPC_PORT=50052; .\.venv\Scripts\python -m agentverse_agents.technical
$env:GRPC_PORT=50053; .\.venv\Scripts\python -m agentverse_agents.market
$env:GRPC_PORT=50054; .\.venv\Scripts\python -m agentverse_agents.risk
```

Call a running agent with a sample brief (prints Health + the Analyze response as JSON):

```powershell
.\.venv\Scripts\python scripts\call_agent.py 50051   # 50052 for technical, etc.
```

## Install, test, run (PowerShell, from `agents/`)

```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest                 # live tests are skipped without a key
.\.venv\Scripts\python -m pytest -m live         # real API call (needs ANTHROPIC_API_KEY)
.\.venv\Scripts\python -m agentverse_agents.financial   # port from GRPC_PORT (default 50051)
```

Regenerate the gRPC stubs after a change to `contracts/agents.proto` (the output is kept in the project;
re-running without a proto change produces no diff):

```powershell
.\scripts\gen_proto.ps1
```

Docker (one image, `AGENT_NAME` picks the agent):

```powershell
docker build -t agentverse-agents .
docker run -e AGENT_NAME=financial -e GRPC_PORT=50051 -p 50051:50051 agentverse-agents
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `AGENT_NAME` | set per entrypoint | `financial` \| `technical` \| `market` \| `risk` (Docker CMD) |
| `GRPC_PORT` | 50051 / 50052 / 50053 / 50054 | listening port |
| `LLM_PROVIDER` | `mock` | `mock` (deterministic heuristics) or `anthropic` |
| `ANTHROPIC_API_KEY` | — | required for `anthropic`; without it the agent falls back to mock |
| `LLM_MODEL` | `claude-sonnet-5-5` | Claude model |
| `LLM_MAX_TOKENS` | `2000` | output token cap per call |
| `LLM_TIMEOUT_S` | `60` | HTTP timeout per call |
| `LLM_EFFORT` | `low` | model effort (`low`…`max`); higher = deeper but longer answers, raise `LLM_MAX_TOKENS` with it |
| `LLM_FALLBACKS` | `true` | server-side refusal fallback (`fallbacks="default"`); set `false` for a model that doesn't support it |

See `.env.example`. The active mode is logged at startup (`LLM mode: mock` / `LLM mode: anthropic`);
the key is never logged.

## Package architecture

```
agentverse_agents/
  proto/        generated from contracts/agents.proto (agents_pb2, agents_pb2_grpc, .pyi) — don't edit
  common/
    settings.py   pydantic-settings (env vars above)
    models.py     Severity, Finding, Metric, ProjectBrief, AgentOutput — lenient validators
                  (score clamped/rounded to 0-100, confidence to 0-1, text trimmed, ≤ 8 findings/recs)
    convert.py    proto ProjectBrief <-> model; AgentOutput + agent + model name -> AnalyzeResponse
    prompting.py  shared French rules appended to every system prompt
    llm.py        LLMClient protocol, AnthropicLLMClient, get_llm_client(settings), LLMError
    base.py       BaseAgent, seed_from(brief), CURRENCY unit placeholder
    server.py     AgentServicer, start_server / serve (graceful Ctrl+C / SIGTERM), run(factory, port)
  financial/ technical/ market/ risk/   one per agent
```

**Request flow:** gRPC `Analyze` → empty title/description → `INVALID_ARGUMENT` → `brief_from_proto`
→ `agent.analyze(brief)` → LLM (`complete_json(system, user, AgentOutput)`) if configured, else
`mock_analyze(brief)` → `ensure_metrics` (missing mandatory metrics filled from the mock output with a
warning; contract units enforced) → `AnalyzeResponse` (`model` = `LLM_MODEL` or `"mock"`).
`LLMError` and any other exception → `INTERNAL` with a short message. Each call logs `analysis_id`,
score, model and duration.

**LLM client:** `client.beta.messages.parse(output_format=AgentOutput, ...)` — structured outputs
constrain the reply to the model's JSON schema and the SDK validates it with pydantic. Invalid or
truncated output is retried once (transient HTTP errors are retried by the SDK, 2×); then `LLMError`.
A refusal raises `LLMError`; `fallbacks="default"` (beta `server-side-fallback-2026-07-01`) first lets
the API re-run a declined request on a substitute model.

## Adding an agent

1. Create `agentverse_agents/<name>/` with `__init__.py`, `prompts.py`, `mock.py`, `agent.py`, `__main__.py`.
2. `agent.py`:
   ```python
   from ..common.base import CURRENCY, BaseAgent
   from . import mock, prompts

   class FinancialAgent(BaseAgent):
       name = "financial"
       system_prompt = prompts.SYSTEM_PROMPT   # French, agent-specific; shared rules are appended
       required_metrics = {"initial_investment": CURRENCY, "break_even_months": "months", ...}

       def mock_analyze(self, brief):
           return mock.analyze(brief)          # use seed_from(brief) for reproducible variation
   ```
   Override `build_user_prompt(brief)` only if the default French brief is not enough, and
   `post_process(output, brief)` for agent-specific consistency rules (runs after `ensure_metrics`,
   e.g. the market agent's `tam ≥ sam ≥ som`).
3. `__main__.py`:
   ```python
   from ..common.server import run
   from .agent import FinancialAgent

   run(FinancialAgent, default_port=50051)
   ```
4. Tests in `tests/test_<name>.py` (mock output deterministic, mandatory metrics present, gRPC call).
