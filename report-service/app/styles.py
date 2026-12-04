"""Fonts, colours and paragraph styles of the PDF report."""

from functools import lru_cache
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONTS_DIR = Path(__file__).parent / "fonts"

# DejaVuSans (bundled, see fonts/LICENSE-DejaVu.txt): covers French typography (é è à ç ô œ € ’ « »),
# the narrow no-break space used as thousands separator, and symbols LLMs like (≈ → ≥ …),
# which the built-in Helvetica (WinAnsi only) cannot render.
FONT = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
FONT_ITALIC = "DejaVuSans-Oblique"
FONT_BOLD_ITALIC = "DejaVuSans-BoldOblique"

TEAL = colors.HexColor("#1F7A8C")
TEAL_LIGHT = colors.HexColor("#E8F2F4")
TEXT = colors.HexColor("#2B2D2F")
GREY = colors.HexColor("#6B7280")
GREY_LIGHT = colors.HexColor("#F2F3F5")
RULE = colors.HexColor("#D5DADF")

GREEN = colors.HexColor("#2E8B57")
AMBER = colors.HexColor("#D68910")
RED = colors.HexColor("#C0392B")

VERDICT_COLORS = {"GO": GREEN, "GO_WITH_CONDITIONS": AMBER, "NO_GO": RED}
SEVERITY_COLORS = {"LOW": GREEN, "MEDIUM": AMBER, "HIGH": RED}

PAGE_MARGIN = 2 * cm


def score_color(score: float) -> colors.Color:
    """Same bands as the verdict thresholds (ARCHITECTURE §6)."""
    if score >= 70:
        return GREEN
    if score >= 50:
        return AMBER
    return RED


def tint(color: colors.Color, amount: float = 0.88) -> colors.Color:
    """Light background version of a colour (mix with white)."""
    return colors.Color(
        color.red + (1 - color.red) * amount,
        color.green + (1 - color.green) * amount,
        color.blue + (1 - color.blue) * amount,
    )


@lru_cache
def register_fonts() -> None:
    """Register DejaVuSans once per process."""
    for name, file in (
        (FONT, "DejaVuSans.ttf"),
        (FONT_BOLD, "DejaVuSans-Bold.ttf"),
        (FONT_ITALIC, "DejaVuSans-Oblique.ttf"),
        (FONT_BOLD_ITALIC, "DejaVuSans-BoldOblique.ttf"),
    ):
        pdfmetrics.registerFont(TTFont(name, str(FONTS_DIR / file)))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT_ITALIC, boldItalic=FONT_BOLD_ITALIC)


@lru_cache
def stylesheet() -> dict[str, ParagraphStyle]:
    register_fonts()
    base = ParagraphStyle("base", fontName=FONT, fontSize=10, leading=14, textColor=TEXT, alignment=TA_LEFT)

    def style(name: str, **kwargs) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base, **kwargs)

    return {
        "body": base,
        "brand": style("brand", fontName=FONT_BOLD, fontSize=9, leading=12, textColor=TEAL),
        "title": style("title", fontName=FONT_BOLD, fontSize=24, leading=30, spaceAfter=4),
        "project": style("project", fontName=FONT_BOLD, fontSize=15, leading=20, textColor=TEAL, spaceAfter=4),
        "meta": style("meta", fontSize=9.5, leading=13, textColor=GREY),
        "small": style("small", fontSize=8, leading=10, textColor=GREY),
        "h1": style("h1", fontName=FONT_BOLD, fontSize=14, leading=18, textColor=TEAL, spaceBefore=14, spaceAfter=4,
                    keepWithNext=1),
        "h2": style("h2", fontName=FONT_BOLD, fontSize=11, leading=15, textColor=TEXT, spaceBefore=8, spaceAfter=3,
                    keepWithNext=1),
        "bullet": style("bullet", leftIndent=14, bulletIndent=3, spaceAfter=2),
        "finding": style("finding", spaceAfter=1),
        "finding_detail": style("finding_detail", leftIndent=14, textColor=TEXT, spaceAfter=5),
        "cell": style("cell", fontSize=9.5, leading=12.5),
        "cell_bold": style("cell_bold", fontName=FONT_BOLD, fontSize=9.5, leading=12.5),
        "cell_head": style("cell_head", fontName=FONT_BOLD, fontSize=9, leading=12, textColor=colors.white),
        "score_big": style("score_big", fontName=FONT_BOLD, fontSize=30, leading=34),
        "verdict": style("verdict", fontName=FONT_BOLD, fontSize=16, leading=20),
        "verdict_caption": style("verdict_caption", fontSize=8.5, leading=11, textColor=GREY),
        # borderPadding grows outward: indent by the same amount so the grey box matches the column.
        "notice": style("notice", fontSize=9.5, leading=13, textColor=GREY, backColor=GREY_LIGHT,
                        borderPadding=(6, 8, 6, 8), leftIndent=8, rightIndent=8, spaceBefore=12, spaceAfter=12),
        "empty": style("empty", textColor=GREY),
    }
