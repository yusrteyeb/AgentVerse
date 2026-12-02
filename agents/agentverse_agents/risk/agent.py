from __future__ import annotations

import logging

from ..common.base import BaseAgent
from ..common.models import AgentOutput, Metric, ProjectBrief, Severity
from . import mock, prompts

logger = logging.getLogger(__name__)

COUNT_METRICS = {Severity.HIGH: "high_risks", Severity.MEDIUM: "medium_risks", Severity.LOW: "low_risks"}


def recompute_risk_counts(output: AgentOutput) -> AgentOutput:
    """The three counts always come from the findings' severities, never from the model.

    residual_risk is kept (rounded and clamped to 1-5).
    """
    counts = {name: float(sum(f.severity is sev for f in output.findings)) for sev, name in COUNT_METRICS.items()}
    metrics: list[Metric] = []
    for m in output.metrics:
        if m.name in counts:
            if m.value != counts[m.name]:
                logger.warning("[risk] %s=%s from model overridden by findings count %s", m.name, m.value, counts[m.name])
            metrics.append(Metric(name=m.name, value=counts[m.name], unit="count"))
        elif m.name == "residual_risk":
            metrics.append(Metric(name=m.name, value=float(min(5, max(1, round(m.value)))), unit="1-5"))
        else:
            metrics.append(m)
    present = {m.name for m in metrics}
    metrics += [Metric(name=name, value=value, unit="count") for name, value in counts.items() if name not in present]
    return output.model_copy(update={"metrics": metrics})


class RiskAgent(BaseAgent):
    name = "risk"
    system_prompt = prompts.SYSTEM_PROMPT
    required_metrics = {
        "high_risks": "count",
        "medium_risks": "count",
        "low_risks": "count",
        "residual_risk": "1-5",
    }

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        return mock.analyze(brief)

    def post_process(self, output: AgentOutput, brief: ProjectBrief) -> AgentOutput:
        return recompute_risk_counts(output)
