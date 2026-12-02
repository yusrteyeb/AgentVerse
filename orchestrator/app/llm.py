"""Executive-summary writer.

`get_summarizer(settings)` returns an `AnthropicSummarizer` when `LLM_PROVIDER=anthropic` and a key is set,
else a `TemplateSummarizer` (mock mode). The Anthropic summarizer never raises: on any error, refusal,
truncation or empty answer it falls back to `template_summary`.
"""

from __future__ import annotations

import logging

import anthropic

from .config import Settings
from .synthesis import AGENT_LABELS, VERDICT_LABELS, Agents, ok_agents, template_summary
from .schemas import ProjectBrief, Verdict

logger = logging.getLogger(__name__)

TIMEOUT_S = 45.0
MAX_TOKENS = 4000  # room for the model's adaptive thinking + a short paragraph
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """\
Tu rédiges la synthèse exécutive d'un rapport de faisabilité de startup, à partir des analyses de quatre agents spécialisés (financier, technique, marché, risques).

Consignes :
- Écris en français, en 4 à 6 phrases, dans un seul paragraphe de texte brut (pas de titre, pas de liste, pas de Markdown).
- Ton neutre, factuel et orienté action.
- Mentionne explicitement l'avis final (verdict) et les deux risques les plus importants.
- N'invente aucun chiffre : n'utilise que les scores et les informations fournis.
- Termine par la priorité d'action la plus utile au porteur de projet."""


class TemplateSummarizer:
    async def summarize(
        self, project: ProjectBrief, agents: Agents, overall: int, verdict: Verdict, key_risks: list[str]
    ) -> str:
        return template_summary(project, agents, overall, verdict)


def build_user_prompt(project: ProjectBrief, agents: Agents, overall: int, verdict: Verdict, key_risks: list[str]) -> str:
    lines = [
        f"Projet : {project.title}",
        f"Secteur : {project.sector} — Marché cible : {project.target_market}",
        f"Description : {project.description}",
        "",
        f"Score global : {overall}/100 — Avis : « {VERDICT_LABELS[verdict]} »",
        "Deux risques les plus importants : " + (" ; ".join(key_risks[:2]) or "aucun risque majeur signalé"),
        "",
        "Analyses des agents :",
    ]
    ok = ok_agents(agents)
    for name, result in ok.items():
        lines.append(f"- Analyse {AGENT_LABELS[name]} (score {result.score}/100) : {result.summary or ''}")
        if result.recommendations:
            lines.append(f"  Recommandation principale : {result.recommendations[0]}")
    missing = [AGENT_LABELS[n] for n in agents if n not in ok]
    if missing:
        lines.append(f"Analyses indisponibles : {', '.join(missing)}.")
    return "\n".join(lines)


class AnthropicSummarizer:
    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.model = settings.llm_model
        self.fallbacks = settings.llm_fallbacks
        if client is None:
            if settings.anthropic_api_key is None:
                raise ValueError("ANTHROPIC_API_KEY is required for AnthropicSummarizer")
            client = anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key.get_secret_value(), timeout=TIMEOUT_S, max_retries=1
            )
        self._client = client

    def __repr__(self) -> str:  # never expose the client (and its key)
        return f"AnthropicSummarizer(model={self.model!r})"

    async def summarize(
        self, project: ProjectBrief, agents: Agents, overall: int, verdict: Verdict, key_risks: list[str]
    ) -> str:
        try:
            text = await self._complete(build_user_prompt(project, agents, overall, verdict, key_risks))
        except Exception as exc:  # noqa: BLE001 - any failure falls back to the template
            logger.warning("LLM summary failed (%s: %s); using the template", type(exc).__name__, exc)
            text = None
        return text or template_summary(project, agents, overall, verdict)

    async def _complete(self, user: str) -> str | None:
        kwargs: dict = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": "low"},
        }
        if self.fallbacks:
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"
        response = await self._client.beta.messages.create(**kwargs)
        if response.stop_reason != "end_turn":
            logger.warning("LLM summary unusable (stop_reason=%s); using the template", response.stop_reason)
            return None
        text = " ".join(b.text.strip() for b in response.content if b.type == "text").strip()
        logger.info("LLM summary ok model=%s out_tokens=%s", response.model, response.usage.output_tokens)
        return text or None


def get_summarizer(settings: Settings) -> TemplateSummarizer | AnthropicSummarizer:
    if settings.llm_provider == "anthropic":
        key = settings.anthropic_api_key
        if key is not None and key.get_secret_value().strip():
            logger.info("executive summary: anthropic (model=%s)", settings.llm_model)
            return AnthropicSummarizer(settings)
        logger.warning("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set; using the template summary")
    logger.info("executive summary: template (mock mode)")
    return TemplateSummarizer()
