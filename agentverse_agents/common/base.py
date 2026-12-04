"""BaseAgent: what each concrete agent (financial, technical, market, risk) builds on."""

from __future__ import annotations

import hashlib
import logging
import random
from abc import ABC, abstractmethod
from typing import ClassVar

from .llm import LLMClient
from .models import AgentOutput, Metric, ProjectBrief
from .prompting import build_system_prompt

logger = logging.getLogger(__name__)

# Unit placeholder in `required_metrics`, replaced by the project's currency code (e.g. "TND").
CURRENCY = "{currency}"
MOCK_MODEL = "mock"


def seed_from(brief: ProjectBrief) -> random.Random:
    """Deterministic RNG per project: mock outputs vary between projects but are reproducible."""
    key = f"{brief.title}|{brief.description}|{brief.budget:.2f}".encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def resolve_unit(unit: str, brief: ProjectBrief) -> str:
    return brief.currency if unit == CURRENCY else unit


def format_amount(value: float, currency: str) -> str:
    """French-style amount: 50000 -> '50 000 TND'."""
    return f"{value:,.0f}".replace(",", " ") + f" {currency}"


class BaseAgent(ABC):
    """Subclasses set `name`, `system_prompt`, `required_metrics` and implement `mock_analyze`."""

    name: ClassVar[str]
    system_prompt: ClassVar[str]  # agent-specific part; the shared French block is appended
    required_metrics: ClassVar[dict[str, str]] = {}  # metric name -> unit (CURRENCY placeholder allowed)

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm

    @property
    def full_system_prompt(self) -> str:
        return build_system_prompt(self.system_prompt)

    @property
    def model_name(self) -> str:
        return self.llm.model if self.llm is not None else MOCK_MODEL

    def build_user_prompt(self, brief: ProjectBrief) -> str:
        """Well-structured French brief of every project field plus the mandatory metrics."""
        metrics = "\n".join(
            f"- {name} (unité : {resolve_unit(unit, brief)})" for name, unit in self.required_metrics.items()
        )
        lines = [
            "Voici le projet à analyser.",
            "",
            f"Titre : {brief.title}",
            f"Secteur : {brief.sector or 'non précisé'}",
            f"Marché cible : {brief.target_market or 'non précisé'}",
            f"Budget disponible : {format_amount(brief.budget, brief.currency)}",
            f"Devise : {brief.currency}",
            f"Horizon d'analyse : {brief.horizon_months} mois",
            "",
            "Description :",
            brief.description,
            "",
            "Hypothèses du porteur de projet :",
            brief.assumptions or "Aucune hypothèse fournie.",
        ]
        if metrics:
            lines += ["", "Indicateurs obligatoires (champ metrics, noms exacts) :", metrics]
        return "\n".join(lines)

    @abstractmethod
    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        """Deterministic heuristic analysis (use `seed_from(brief)` for variation)."""

    async def analyze(self, brief: ProjectBrief) -> tuple[AgentOutput, str]:
        """Run the analysis (LLM if configured, else mock) and return (output, model name)."""
        if self.llm is not None:
            output = await self.llm.complete_json(
                self.full_system_prompt, self.build_user_prompt(brief), AgentOutput
            )
        else:
            output = self.mock_analyze(brief)
        return self.post_process(self.ensure_metrics(output, brief), brief), self.model_name

    def post_process(self, output: AgentOutput, brief: ProjectBrief) -> AgentOutput:
        """Agent-specific consistency rules, applied after ensure_metrics (default: none)."""
        return output

    def ensure_metrics(self, output: AgentOutput, brief: ProjectBrief) -> AgentOutput:
        """Guarantee every mandatory metric is present with its contract unit.

        Missing metrics are taken from the mock output (logged as a warning); units of the
        mandatory metrics are normalised to the contract units.
        """
        if not self.required_metrics:
            return output
        by_name = {m.name: m for m in output.metrics}
        missing = [name for name in self.required_metrics if name not in by_name]
        mock_by_name: dict[str, Metric] = {}
        if missing:
            logger.warning("[%s] missing mandatory metrics %s; filling from mock", self.name, missing)
            mock_by_name = {m.name: m for m in self.mock_analyze(brief).metrics}

        metrics: list[Metric] = []
        for name, unit in self.required_metrics.items():
            source = by_name.get(name) or mock_by_name.get(name)
            value = source.value if source is not None else 0.0
            metrics.append(Metric(name=name, value=value, unit=resolve_unit(unit, brief)))
        extras = [m for m in output.metrics if m.name not in self.required_metrics]
        return output.model_copy(update={"metrics": metrics + extras})
