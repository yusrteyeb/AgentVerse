"""French feasibility report rendered with reportlab platypus.

`render_report(data)` receives the parsed GenerateReportRequest (keys = XSD element names, see
app/soap/envelope.py) and returns the PDF bytes. Every piece of user/LLM text goes through `esc()`.
"""

import io
from datetime import UTC, datetime

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.formatting import (
    AGENT_SECTION_TITLES,
    SEVERITY_LABELS,
    SEVERITY_ORDER,
    VERDICT_LABELS,
    agent_label,
    esc,
    fmt_metric,
    fmt_money,
    fmt_number,
    french_date,
    metric_label,
    ordered_sections,
)
from app.styles import (
    FONT,
    FONT_BOLD,
    GREY,
    GREY_LIGHT,
    PAGE_MARGIN,
    RULE,
    SEVERITY_COLORS,
    TEAL,
    TEXT,
    VERDICT_COLORS,
    register_fonts,
    score_color,
    stylesheet,
    tint,
)

PAGE_WIDTH, PAGE_HEIGHT = A4
FRAME_PADDING = 6  # platypus Frame default left/right padding
CONTENT_WIDTH = PAGE_WIDTH - 2 * PAGE_MARGIN - 2 * FRAME_PADDING
FOOTER_LEFT = "AgentVerse — Rapport de faisabilité"


# --------------------------------------------------------------------------- page frame

class NumberedCanvas(Canvas):
    """Canvas that knows the total page count when drawing footers ("page X / Y")."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_pages: list[dict] = []

    def showPage(self):
        self._saved_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_pages)
        for state in self._saved_pages:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        y = 1.2 * PAGE_MARGIN / 2
        self.saveState()
        self.setStrokeColor(RULE)
        self.setLineWidth(0.5)
        self.line(PAGE_MARGIN, y + 10, PAGE_WIDTH - PAGE_MARGIN, y + 10)
        self.setFont(FONT, 8)
        self.setFillColor(GREY)
        self.drawString(PAGE_MARGIN, y, FOOTER_LEFT)
        self.drawRightString(PAGE_WIDTH - PAGE_MARGIN, y, f"page {self._pageNumber} / {total}")
        self.restoreState()


# --------------------------------------------------------------------------- building blocks

def rule(color=TEAL, thickness: float = 1.2, space_after: float = 6) -> HRFlowable:
    return HRFlowable(width="100%", thickness=thickness, color=color, spaceBefore=1, spaceAfter=space_after)


def heading(text: str) -> list[Flowable]:
    s = stylesheet()
    return [CondPageBreak(3 * cm), Paragraph(esc(text), s["h1"]), rule()]


def bullets(items: list[str]) -> list[Flowable]:
    s = stylesheet()
    clean = [item for item in items if str(item).strip()]
    if not clean:
        return [Paragraph("—", s["empty"])]
    return [Paragraph(esc(item), s["bullet"], bulletText="•") for item in clean]


def severity_tag(severity: str) -> str:
    color = SEVERITY_COLORS.get(severity, GREY).hexval().replace("0x", "#")
    label = SEVERITY_LABELS.get(severity, esc(severity) or "—")
    return f'<font backColor="{color}" color="#FFFFFF"><b>&nbsp;{label}&nbsp;</b></font>'


def findings_block(findings: list[dict]) -> list[Flowable]:
    """Paragraphs (not table rows), so very long findings still split across pages."""
    s = stylesheet()
    if not findings:
        return [Paragraph("—", s["empty"])]
    ordered = sorted(findings, key=lambda f: SEVERITY_ORDER.get(f.get("severity"), 3))
    flowables: list[Flowable] = []
    for finding in ordered:
        block = [Paragraph(f"{severity_tag(finding.get('severity', ''))}&nbsp;&nbsp;<b>{esc(finding.get('title'))}</b>",
                           s["finding"])]
        if str(finding.get("detail", "")).strip():
            block.append(Paragraph(esc(finding["detail"]), s["finding_detail"]))
        # Title stays with its detail; KeepTogether still splits a block taller than a page.
        flowables.append(KeepTogether(block))
    return flowables


def table(rows: list[list], col_widths: list[float], header: bool = True, zebra: bool = True) -> Table:
    t = Table(rows, colWidths=col_widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
    ]
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), TEAL)]
    if zebra:
        start = 1 if header else 0
        commands += [("BACKGROUND", (0, i), (-1, i), GREY_LIGHT) for i in range(start + 1, len(rows), 2)]
    t.setStyle(TableStyle(commands))
    return t


# --------------------------------------------------------------------------- report parts

def header_block(data: dict, generated: datetime) -> list[Flowable]:
    s = stylesheet()
    meta = " · ".join([
        esc(data["sector"]),
        esc(data["targetMarket"]),
        f"Budget : {esc(fmt_money(data['budget'], data['currency']))}",
        f"Horizon : {data['horizonMonths']} mois",
    ])
    return [
        Paragraph("A G E N T V E R S E", s["brand"]),
        Spacer(1, 4),
        Paragraph("Rapport de faisabilité", s["title"]),
        Paragraph(esc(data["projectTitle"]), s["project"]),
        Paragraph(meta, s["meta"]),
        Paragraph(f"Généré le {french_date(generated)}", s["meta"]),
        Paragraph(f"Analyse {esc(data['analysisId'])}", s["small"]),
        Spacer(1, 6),
        rule(thickness=2, space_after=10),
    ]


def verdict_box(data: dict) -> Flowable:
    s = stylesheet()
    verdict = data["verdict"]
    color = VERDICT_COLORS.get(verdict, TEAL)
    label = VERDICT_LABELS.get(verdict, esc(verdict))
    hex_color = color.hexval().replace("0x", "#")
    score = Paragraph(f'{data["overallScore"]}<font size="14" color="#6B7280"> / 100</font>', s["score_big"])
    verdict_cell = [
        Paragraph("Avis global", s["verdict_caption"]),
        Paragraph(f'<font color="{hex_color}">« {label} »</font>', s["verdict"]),
    ]
    box = Table(
        [[[Paragraph("Score global", s["verdict_caption"]), score], verdict_cell]],
        colWidths=[5.5 * cm, CONTENT_WIDTH - 5.5 * cm],
        hAlign="LEFT",
    )
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), tint(color)),
        ("BOX", (0, 0), (-1, -1), 1.2, color),
        ("LINEAFTER", (0, 0), (0, 0), 0.6, color),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
    ]))
    return box


def score_chart(sections: list[dict]) -> Drawing:
    """Horizontal bars, one per agent, coloured with the verdict bands; first agent on top."""
    rows = list(reversed(sections))  # HorizontalBarChart draws the first category at the bottom
    bar_height, padding = 22, 24
    height = padding * 2 + bar_height * len(rows)
    drawing = Drawing(CONTENT_WIDTH, height)
    chart = HorizontalBarChart()
    chart.x, chart.y = 2.8 * cm, padding
    chart.width, chart.height = CONTENT_WIDTH - 4 * cm, bar_height * len(rows)
    chart.data = [[max(0, min(100, int(sec["score"]))) for sec in rows]]
    chart.categoryAxis.categoryNames = [agent_label(sec["agent"]) for sec in rows]
    chart.categoryAxis.labels.fontName = FONT_BOLD
    chart.categoryAxis.labels.fontSize = 9
    chart.categoryAxis.labels.fillColor = TEXT
    chart.categoryAxis.labels.dx = -6
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 100, 25
    chart.valueAxis.labels.fontName = FONT
    chart.valueAxis.labels.fontSize = 8
    chart.valueAxis.labels.fillColor = GREY
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = GREY_LIGHT
    chart.barWidth = bar_height * 0.6
    chart.groupSpacing = bar_height * 0.4
    chart.bars.strokeColor = None
    for index, value in enumerate(chart.data[0]):
        chart.bars[(0, index)].fillColor = score_color(value)
    chart.barLabelFormat = "%d"
    chart.barLabels.fontName = FONT_BOLD
    chart.barLabels.fontSize = 8.5
    chart.barLabels.fillColor = TEXT
    chart.barLabels.nudge = 10
    drawing.add(chart)
    return drawing


def scores_section(sections: list[dict]) -> list[Flowable]:
    s = stylesheet()
    if not sections:
        return heading("Scores par dimension") + [Paragraph("—", s["empty"])]
    rows = [[Paragraph("Dimension", s["cell_head"]), Paragraph("Score", s["cell_head"]),
             Paragraph("Confiance", s["cell_head"])]]
    for sec in sections:
        hex_color = score_color(sec["score"]).hexval().replace("0x", "#")
        rows.append([
            Paragraph(agent_label(sec["agent"]), s["cell_bold"]),
            Paragraph(f'<font color="{hex_color}"><b>{sec["score"]}</b></font> / 100', s["cell"]),
            Paragraph(f"{fmt_number(round(float(sec['confidence']) * 100), 0)} %", s["cell"]),
        ])
    # The heading never stays alone at the bottom of a page: it moves with the chart.
    return [
        KeepTogether(heading("Scores par dimension") + [score_chart(sections)]),
        Spacer(1, 6),
        table(rows, [CONTENT_WIDTH * 0.5, CONTENT_WIDTH * 0.25, CONTENT_WIDTH * 0.25]),
    ]


def agent_section(section: dict, currency: str) -> list[Flowable]:
    s = stylesheet()
    agent = section["agent"]
    is_risk = agent == "risk"
    title = AGENT_SECTION_TITLES.get(agent, f"Analyse {agent_label(agent).lower()}")
    hex_color = score_color(section["score"]).hexval().replace("0x", "#")

    flowables = heading(title)
    flowables.append(Paragraph(
        f'Score : <font color="{hex_color}"><b>{section["score"]} / 100</b></font>'
        f'&nbsp;&nbsp;·&nbsp;&nbsp;Confiance : {fmt_number(round(float(section["confidence"]) * 100), 0)} %',
        s["meta"],
    ))
    flowables.append(Spacer(1, 4))
    flowables.append(Paragraph(esc(section.get("summary")) or "—", s["body"]))

    flowables.append(Paragraph("Indicateurs clés", s["h2"]))
    metrics = section.get("metric") or []
    if metrics:
        rows = [[Paragraph("Indicateur", s["cell_head"]), Paragraph("Valeur", s["cell_head"])]]
        rows += [[Paragraph(esc(metric_label(m["name"])), s["cell"]),
                  Paragraph(esc(fmt_metric(m["value"], m["unit"], currency)), s["cell_bold"])] for m in metrics]
        flowables.append(table(rows, [CONTENT_WIDTH * 0.62, CONTENT_WIDTH * 0.38]))
    else:
        flowables.append(Paragraph("—", s["empty"]))

    flowables.append(Paragraph("Risques identifiés" if is_risk else "Constats", s["h2"]))
    flowables += findings_block(section.get("finding") or [])
    flowables.append(Paragraph("Mesures de réduction" if is_risk else "Recommandations", s["h2"]))
    flowables += bullets(section.get("recommendation") or [])
    return flowables


# --------------------------------------------------------------------------- entry point

def render_report(data: dict) -> bytes:
    """Render the feasibility report.

    `data` is the parsed GenerateReportRequest; keys are the XSD element names
    (projectTitle, overallScore, verdict, section[...], keyRisk[...], ...).
    """
    register_fonts()
    s = stylesheet()
    generated = datetime.now(UTC)
    sections = ordered_sections(data.get("section") or [])

    story: list[Flowable] = header_block(data, generated)
    story.append(verdict_box(data))
    if str(data.get("projectDescription", "")).strip():
        story += [Paragraph("Le projet", s["h2"]), Paragraph(esc(data["projectDescription"]), s["body"])]

    missing = [agent_label(a) for a in data.get("missingAgent") or [] if str(a).strip()]
    if missing:
        story.append(Paragraph(
            "<b>Analyse partielle</b> : les agents suivants n'ont pas répondu : " + esc(", ".join(missing)) + ".",
            s["notice"],
        ))

    story += heading("Synthèse exécutive")
    story.append(Paragraph(esc(data.get("executiveSummary")) or "—", s["body"]))
    story += scores_section(sections)

    for section in sections:
        story += agent_section(section, data["currency"])

    story += heading("Risques clés")
    story += bullets(data.get("keyRisk") or [])
    story += heading("Prochaines étapes")
    story += bullets(data.get("nextStep") or [])

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=PAGE_MARGIN,
        rightMargin=PAGE_MARGIN,
        topMargin=PAGE_MARGIN,
        bottomMargin=PAGE_MARGIN,
        title=f"AgentVerse — {data['projectTitle']}",
        author="AgentVerse",
        subject="Rapport de faisabilité",
        lang="fr-FR",
    )
    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
