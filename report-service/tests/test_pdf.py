"""PDF rendering: fixtures, extreme input, French formatting."""

import copy
import json
import re
from datetime import datetime
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app.formatting import NBSP, NNBSP, esc, fmt_metric, fmt_money, french_date, metric_label, ordered_sections
from app.pdf import render_report

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text(encoding="utf-8"))


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf))


def text_of(pdf: bytes) -> str:
    """Extract the text of every page with pypdfium2."""
    document = pdfium.PdfDocument(pdf)
    try:
        return "\n".join(document[i].get_textpage().get_text_range() for i in range(len(document)))
    finally:
        document.close()


@pytest.mark.parametrize("name", ["full", "partial"])
def test_fixtures_render(name):
    pdf = render_report(copy.deepcopy(FIXTURES[name]))
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 5 * 1024


def test_full_report_has_several_pages():
    assert page_count(render_report(copy.deepcopy(FIXTURES["full"]))) >= 2


def test_full_report_content_and_french_characters():
    text = text_of(render_report(copy.deepcopy(FIXTURES["full"])))
    for expected in ("Rapport de faisabilité", "Favorable sous conditions", "Synthèse exécutive",
                     "Scores par dimension", "Analyse financière", "Analyse technique", "Analyse de marché",
                     "Analyse des risques", "Risques identifiés", "Mesures de réduction", "Risques clés",
                     "Prochaines étapes", "Élevé", "Moyen", "Faible", "Généré le"):
        assert expected in text, expected
    for char in "éèàçôœ€’«»≈→":
        assert char in text, char
    assert f"85{NNBSP}000{NBSP}TND" in text or "85 000 TND" in text
    assert re.search(r"page 1 / \d+", text)
    assert "Analyse partielle" not in text


def test_partial_report_notice_and_escaping():
    text = text_of(render_report(copy.deepcopy(FIXTURES["partial"])))
    assert "Analyse partielle : les agents suivants n'ont pas répondu : Financier, Marché." in text
    assert "Drones agricoles & capteurs <IoT> pour oliveraies" in text
    assert "Défavorable" in text
    # contract order even though the fixture lists risk before technical
    assert text.index("Analyse technique") < text.index("Analyse des risques")


def test_extreme_input_renders():
    data = copy.deepcopy(FIXTURES["full"])
    data["executiveSummary"] = ("Une synthèse très longue. " * 200)[:5000]
    data["projectTitle"] = "<script>alert('x')</script> & <b>gras</b> " + "T" * 120
    data["projectDescription"] = "Mot" * 800  # one 2400-character word, must wrap
    risk = data["section"][3]
    risk["summary"] = "<script>document.cookie</script> & </para> <br> " * 50
    risk["finding"] = [
        {"title": f"Risque <{i}> & co", "detail": "Détail " * (40 + i * 10), "severity": ("HIGH", "MEDIUM", "LOW", "??")[i % 4]}
        for i in range(30)
    ]
    risk["finding"].append({"title": "Énorme", "detail": "Très long détail. " * 400, "severity": "HIGH"})
    risk["recommendation"] = [f"Mesure {i} <b>non interprétée</b>" for i in range(40)]
    risk["metric"].append({"name": "unknown_metric_name", "value": 1234567.891, "unit": "m²"})
    data["keyRisk"] = ["<i>" + "x" * 300 + "</i>"]
    pdf = render_report(data)
    assert pdf.startswith(b"%PDF")
    assert page_count(pdf) >= 5
    text = text_of(pdf)
    assert "<script>alert('x')</script>" in text
    assert "<b>non interprétée</b>" in text


def test_empty_lists_and_no_sections_do_not_crash():
    data = copy.deepcopy(FIXTURES["partial"])
    data.update(section=[], keyRisk=[], nextStep=[], missingAgent=["financial", "technical", "market", "risk"],
                executiveSummary="", projectDescription="")
    text = text_of(render_report(data))
    assert "—" in text
    data["section"] = [{"agent": "market", "score": 60, "summary": "", "confidence": 0.5,
                        "finding": [], "recommendation": [], "metric": []}]
    assert render_report(data).startswith(b"%PDF")


# --------------------------------------------------------------------------- formatting

def test_fmt_money_and_metrics():
    assert fmt_money(50000, "TND") == f"50{NNBSP}000{NBSP}TND"
    assert fmt_money(1234567.6, "EUR") == f"1{NNBSP}234{NNBSP}568{NBSP}EUR"
    assert fmt_metric(48_000_000, "TND", "TND") == f"48{NNBSP}000{NNBSP}000{NBSP}TND"
    assert fmt_metric(38.5, "%", "TND") == f"38,5{NBSP}%"
    assert fmt_metric(85, "%", "TND") == f"85{NBSP}%"
    assert fmt_metric(22, "months", "TND") == f"22{NBSP}mois"
    assert fmt_metric(4, "people", "TND") == f"4{NBSP}personnes"
    assert fmt_metric(1, "people", "TND") == f"1{NBSP}personne"
    assert fmt_metric(3, "1-5", "TND") == f"3{NBSP}/{NBSP}5"
    assert fmt_metric(9, "count", "TND") == "9"
    assert fmt_metric(-12.4, "%", "TND") == f"-12,4{NBSP}%"
    assert fmt_metric(1234.5, "m²", "TND") == f"1{NNBSP}234,5{NBSP}m²"


def test_labels_dates_escaping_and_order():
    assert metric_label("break_even_months") == "Point mort"
    assert metric_label("some_new_metric") == "Some new metric"
    assert french_date(datetime(2026, 11, 30)) == "30 novembre 2026"
    assert french_date(datetime(2026, 12, 1)) == "1er décembre 2026"
    assert esc("a < b & c > d\nligne") == "a &lt; b &amp; c &gt; d<br/>ligne"
    agents = [s["agent"] for s in ordered_sections([{"agent": a} for a in ("risk", "zeta", "market", "financial")])]
    assert agents == ["financial", "market", "risk", "zeta"]
