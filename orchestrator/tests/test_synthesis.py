import re

import pytest

from app.schemas import AgentResult, AgentStatus, Finding, ProjectBrief, Severity, Verdict
from app.synthesis import (
    build_synthesis,
    compute_scores,
    decide_verdict,
    select_key_risks,
    select_next_steps,
    template_summary,
)

from .conftest import SAMPLE_BODY

BRIEF = ProjectBrief.model_validate(SAMPLE_BODY["project"])
NAMES = ("financial", "technical", "market", "risk")


def ok(name: str, score: int, findings=(), recommendations=(), summary: str = "Résumé.") -> AgentResult:
    return AgentResult(
        agent=name, status=AgentStatus.OK, score=score, summary=summary, confidence=0.6,
        findings=[Finding(title=t, detail="d", severity=s) for t, s in findings],
        recommendations=list(recommendations),
    )


def failed(name: str, status: AgentStatus = AgentStatus.FAILED) -> AgentResult:
    return AgentResult(agent=name, status=status, error="UNAVAILABLE: down" if status is AgentStatus.FAILED else None)


def agents(**scores) -> dict[str, AgentResult]:
    """agents(financial=80, market=None) -> OK agents for ints, FAILED for None, others PENDING."""
    out = {}
    for name in NAMES:
        if name not in scores:
            out[name] = failed(name, AgentStatus.PENDING)
        elif scores[name] is None:
            out[name] = failed(name)
        else:
            out[name] = ok(name, scores[name])
    return out


def sentence_count(text: str) -> int:
    return len(re.findall(r"[.!?](?:\s|$)", text))


# --------------------------------------------------------------------------- scores


@pytest.mark.parametrize(
    ("scores", "overall", "weights", "missing"),
    [
        (dict(financial=80, technical=60, market=70, risk=50), 67,  # 24 + 15 + 17.5 + 10 = 66.5 -> 67 (half-up)
         {"financial": 0.3, "technical": 0.25, "market": 0.25, "risk": 0.2}, []),
        (dict(financial=80, technical=60, market=None, risk=50), 65,  # 49 / 0.75 = 65.33
         {"financial": 0.4, "technical": 0.3333, "risk": 0.2667}, ["market"]),
        (dict(financial=None, technical=70, market=90), 80,  # risk PENDING: 0.5/0.5
         {"technical": 0.5, "market": 0.5}, ["financial", "risk"]),
        (dict(financial=50, technical=51, market=51, risk=50), 51,  # exactly 50.5 -> 51, not banker's 50
         {"financial": 0.3, "technical": 0.25, "market": 0.25, "risk": 0.2}, []),
        (dict(financial=100, technical=100, market=100, risk=100), 100,
         {"financial": 0.3, "technical": 0.25, "market": 0.25, "risk": 0.2}, []),
        (dict(financial=0, technical=0, market=0, risk=0), 0,
         {"financial": 0.3, "technical": 0.25, "market": 0.25, "risk": 0.2}, []),
        (dict(risk=73), 73, {"risk": 1.0}, ["financial", "technical", "market"]),
    ],
)
def test_compute_scores(scores, overall, weights, missing):
    got_overall, got_weights, got_missing = compute_scores(agents(**scores))
    assert (got_overall, got_weights, got_missing) == (overall, weights, missing)
    assert sum(got_weights.values()) == pytest.approx(1.0, abs=1e-3)


def test_compute_scores_needs_one_ok_agent():
    with pytest.raises(ValueError):
        compute_scores(agents(financial=None))


# --------------------------------------------------------------------------- verdict


@pytest.mark.parametrize(
    ("score", "verdict"),
    [(0, Verdict.NO_GO), (49, Verdict.NO_GO), (50, Verdict.GO_WITH_CONDITIONS), (69, Verdict.GO_WITH_CONDITIONS),
     (70, Verdict.GO), (100, Verdict.GO)],
)
def test_verdict_thresholds(score, verdict):
    assert decide_verdict(score, ok("risk", 80)) is verdict
    assert decide_verdict(score, None) is verdict


TWO_HIGH = [("A", Severity.HIGH), ("B", Severity.HIGH), ("C", Severity.MEDIUM)]


@pytest.mark.parametrize(
    ("score", "risk", "verdict"),
    [
        (70, ok("risk", 40, TWO_HIGH), Verdict.GO_WITH_CONDITIONS),  # cap applies
        (95, ok("risk", 40, TWO_HIGH + [("D", Severity.HIGH)]), Verdict.GO_WITH_CONDITIONS),
        (70, ok("risk", 40, [("A", Severity.HIGH), ("C", Severity.MEDIUM)]), Verdict.GO),  # only 1 HIGH
        (60, ok("risk", 40, TWO_HIGH), Verdict.GO_WITH_CONDITIONS),  # cap only lowers GO
        (40, ok("risk", 40, TWO_HIGH), Verdict.NO_GO),
        (70, failed("risk"), Verdict.GO),  # no risk result: no cap
    ],
)
def test_high_risk_cap(score, risk, verdict):
    assert decide_verdict(score, risk) is verdict


def test_cap_counts_risk_agent_only():
    other_high = ok("financial", 90, TWO_HIGH)
    assert decide_verdict(75, ok("risk", 80, [("x", Severity.MEDIUM)])) is Verdict.GO
    assert select_key_risks({"financial": other_high, "risk": ok("risk", 80)})[:2] == ["A", "B"]


# --------------------------------------------------------------------------- key risks / next steps

MIXED = {
    "financial": ok("financial", 60, [("Trésorerie", Severity.HIGH), ("Prix", Severity.MEDIUM), ("Marge", Severity.LOW)],
                    ["Lever des fonds", "Revoir les prix"]),
    "technical": ok("technical", 60, [("Stack", Severity.MEDIUM), ("Sécurité", Severity.MEDIUM)],
                    ["Limiter le MVP", "lever des fonds"]),
    "market": ok("market", 60, [("Concurrence", Severity.MEDIUM), ("Saturation", Severity.HIGH)],
                 ["Pilote client", "Tester les prix", "Partenariats"]),
    "risk": ok("risk", 60, [("Agrément", Severity.HIGH), (" trésorerie ", Severity.MEDIUM), ("Fournisseur", Severity.LOW)],
               ["Partenaire agréé", "Plan de trésorerie"]),
}


def test_key_risks_order_dedupe_limit():
    # HIGH tier (risk first): Agrément, Trésorerie, Saturation; MEDIUM tier: " trésorerie " is a duplicate,
    # then Prix, Stack... limited to 5. LOW findings are never key risks.
    assert select_key_risks(MIXED) == ["Agrément", "Trésorerie", "Saturation", "Prix", "Stack"]


def test_key_risks_ignore_failed_agents():
    data = dict(MIXED) | {"risk": failed("risk")}
    assert select_key_risks(data)[0] == "Trésorerie"


def test_next_steps_risk_first_dedupe_limit():
    assert select_next_steps(MIXED) == [
        "Partenaire agréé", "Plan de trésorerie", "Lever des fonds", "Revoir les prix", "Limiter le MVP", "Pilote client",
    ]


# --------------------------------------------------------------------------- summary & build


@pytest.mark.parametrize(
    "data",
    [MIXED, dict(MIXED) | {"market": failed("market")}, agents(financial=80, technical=60, market=70, risk=50),
     agents(technical=70, market=90, risk=None)],
)
def test_template_summary_has_4_to_6_sentences(data):
    text = template_summary(BRIEF, data, 66, Verdict.GO_WITH_CONDITIONS)
    assert 4 <= sentence_count(text) <= 6, text
    assert BRIEF.title in text and "Favorable sous conditions" in text


def test_template_summary_content():
    text = template_summary(BRIEF, dict(MIXED) | {"market": failed("market")}, 60, Verdict.GO_WITH_CONDITIONS)
    assert "« Agrément » et « Trésorerie »" in text
    assert "marché n'a pas pu être réalisée" in text
    assert "Première action recommandée : Partenaire agréé." in text


async def test_build_synthesis_full():
    data = {
        "financial": ok("financial", 80, [("Trésorerie", Severity.MEDIUM)], ["Lever des fonds"]),
        "technical": ok("technical", 75),
        "market": ok("market", 72),
        "risk": ok("risk", 60, TWO_HIGH, ["Partenaire agréé"]),
    }
    syn = await build_synthesis(BRIEF, data)
    assert syn.overall_score == 73  # 24 + 18.75 + 18 + 12 = 72.75
    assert syn.verdict is Verdict.GO_WITH_CONDITIONS  # GO capped by 2 HIGH risks
    assert syn.key_risks == ["A", "B", "C", "Trésorerie"]
    assert syn.next_steps == ["Partenaire agréé", "Lever des fonds"]
    assert syn.missing_agents == [] and syn.executive_summary


async def test_build_synthesis_needs_min_agents():
    assert await build_synthesis(BRIEF, agents(financial=80, technical=60, market=None, risk=None)) is None
    assert await build_synthesis(BRIEF, agents(financial=80, technical=60, market=70)) is not None  # 3 = minimum
    assert await build_synthesis(BRIEF, agents(financial=80, technical=60), min_agents_ok=2) is not None


class RaisingSummarizer:
    async def summarize(self, *args):
        raise RuntimeError("LLM down")


class FixedSummarizer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = []

    async def summarize(self, project, data, overall, verdict, key_risks):
        self.calls.append((overall, verdict, key_risks))
        return self.text


async def test_summarizer_used_and_fallback_on_error():
    data = agents(financial=80, technical=60, market=70, risk=50)
    fixed = FixedSummarizer("  Synthèse rédigée par le modèle.  ")
    syn = await build_synthesis(BRIEF, data, fixed)
    assert syn.executive_summary == "Synthèse rédigée par le modèle."
    assert fixed.calls == [(67, Verdict.GO_WITH_CONDITIONS, [])]

    fallback = await build_synthesis(BRIEF, data, RaisingSummarizer())
    assert fallback.executive_summary == template_summary(BRIEF, data, 67, Verdict.GO_WITH_CONDITIONS)
    empty = await build_synthesis(BRIEF, data, FixedSummarizer("   "))
    assert empty.executive_summary == fallback.executive_summary
