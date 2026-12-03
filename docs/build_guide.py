"""Build the print guide from the project's Markdown and optional safe screenshots."""

import argparse
import re
import textwrap
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Flowable, Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
    Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents


DOCS = Path(__file__).resolve().parent
OUTPUT = DOCS / "VLESS_VPN_MANAGER_COMPLETE_GUIDE.pdf"
NAVY = colors.HexColor("#172336")
TEAL = colors.HexColor("#10796f")
MINT = colors.HexColor("#b7eee0")
TEXT = colors.HexColor("#213247")
MUTED = colors.HexColor("#506177")
PALE = colors.HexColor("#eef5f5")
GRID = colors.HexColor("#dae5ed")
PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 49
WIDTH = PAGE_WIDTH - MARGIN * 2
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
SANS, BOLD, MONO = "Helvetica", "Helvetica-Bold", "Courier"
font_files = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf")
if all((FONT_DIR / name).is_file() for name in font_files):
    SANS, BOLD, MONO = "GuideSans", "GuideBold", "GuideMono"
    for face, name in zip((SANS, BOLD, MONO), font_files):
        pdfmetrics.registerFont(TTFont(face, str(FONT_DIR / name)))
    pdfmetrics.registerFontFamily(SANS, normal=SANS, bold=BOLD, italic=SANS, boldItalic=BOLD)

STYLES = {
    "body": ParagraphStyle("body", fontName=SANS, fontSize=10.1, leading=14.4, textColor=TEXT, spaceAfter=7),
    "kicker": ParagraphStyle("kicker", fontName=BOLD, fontSize=9, leading=12, textColor=TEAL, spaceAfter=7),
    "title": ParagraphStyle("title", fontName=BOLD, fontSize=24, leading=28, textColor=NAVY, spaceAfter=12),
    "heading": ParagraphStyle("heading", fontName=BOLD, fontSize=14, leading=17, textColor=NAVY, spaceBefore=9, spaceAfter=5, keepWithNext=True),
    "code": ParagraphStyle("code", fontName=MONO, fontSize=8, leading=10.7, textColor=NAVY),
    "table": ParagraphStyle("cell", fontName=SANS, fontSize=8.7, leading=12, textColor=TEXT),
    "thead": ParagraphStyle("header", fontName=BOLD, fontSize=8.9, leading=12, textColor=colors.white),
    "cover_label": ParagraphStyle("cover label", fontName=BOLD, fontSize=11, leading=14, textColor=MINT),
    "cover_title": ParagraphStyle("cover title", fontName=BOLD, fontSize=40, leading=46, textColor=colors.white, spaceAfter=15),
    "cover_text": ParagraphStyle("cover text", fontName=SANS, fontSize=14, leading=21, textColor=colors.HexColor("#dce8f3"), spaceAfter=14),
    "caption": ParagraphStyle("caption", fontName=SANS, fontSize=9.2, leading=13, textColor=MUTED, spaceBefore=7, spaceAfter=12, alignment=TA_LEFT),
}
INLINE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))")
HEADER_RULE = re.compile(r"^\|(?:\s*:?-+:?\s*\|)+$")
LIST_ITEM = re.compile(r"^(- |[0-9]+\. )(.+)")


def inline(value):
    fragments = []
    position = 0
    for match in INLINE.finditer(value):
        fragments.append(escape(value[position:match.start()]))
        item = match.group()
        if item.startswith("`"):
            fragments.append(f'<font name="{MONO}" color="#175f59">{escape(item[1:-1])}</font>')
        elif item.startswith("**"):
            fragments.append(f"<b>{escape(item[2:-2])}</b>")
        else:
            label, url = item[1:-1].split("](", 1)
            if url.startswith("https://"):
                fragments.append(f'<link href="{escape(url, quote=True)}" color="#10796f">{escape(label)}</link>')
            else:
                fragments.append(escape(label))
        position = match.end()
    fragments.append(escape(value[position:]))
    return "".join(fragments)


class Divider(Flowable):
    def __init__(self):
        super().__init__()
        self.width, self.height = WIDTH, 7

    def draw(self):
        self.canv.setFillColor(TEAL)
        self.canv.roundRect(0, 4, 41, 3, 1.5, stroke=0, fill=1)


class Guide(SimpleDocTemplate):
    def afterFlowable(self, flowable):
        if hasattr(flowable, "chapter"):
            number, title = flowable.chapter
            key = f"chapter-{number}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(title, key)
            self.notify("TOCEntry", (0, title, self.page, key))


def first_page(canvas, document):
    canvas.setTitle("VLESS VPN Manager - Complete Guide")
    canvas.setAuthor("VLESS VPN Manager project")
    canvas.setFillColor(NAVY)
    canvas.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, stroke=0, fill=1)
    canvas.setFillColor(TEAL)
    canvas.rect(0, PAGE_HEIGHT - 14, PAGE_WIDTH, 14, stroke=0, fill=1)
    canvas.setStrokeColor(colors.HexColor("#29495b"))
    for index in range(5):
        canvas.circle(PAGE_WIDTH - 24, 50, 58 + index * 32, stroke=1, fill=0)
    canvas.setFillColor(MINT)
    canvas.setFont(BOLD, 9)
    canvas.drawString(MARGIN, 46, "UBUNTU DESKTOP  /  TECHNICAL AND LEARNING GUIDE")


def later_page(canvas, document):
    canvas.setStrokeColor(GRID)
    canvas.line(MARGIN, PAGE_HEIGHT - 38, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 38)
    canvas.line(MARGIN, 36, PAGE_WIDTH - MARGIN, 36)
    canvas.setFillColor(MUTED)
    canvas.setFont(BOLD, 8)
    canvas.drawString(MARGIN, PAGE_HEIGHT - 28, "VLESS VPN MANAGER")
    canvas.setFont(SANS, 8)
    canvas.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 28, "UBUNTU TECHNICAL GUIDE")
    canvas.drawString(MARGIN, 23, "INSTALLATION  /  NETWORKING  /  PYTHON")
    canvas.drawRightString(PAGE_WIDTH - MARGIN, 23, str(document.page))


def box(lines):
    wrapped = []
    for line in lines:
        wrapped.extend(textwrap.wrap(
            line.expandtabs(4), width=92, replace_whitespace=False, drop_whitespace=False,
            break_on_hyphens=False, subsequent_indent="  ",
        ) or [""])
    block = Table([[Preformatted("\n".join(wrapped), STYLES["code"])]], colWidths=[WIDTH])
    block.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.45, GRID),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return block


def render_table(lines):
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines if not HEADER_RULE.fullmatch(line)]
    widths = [WIDTH * factor for factor in ([0.29, 0.71] if len(rows[0]) == 2 else [0.22, 0.31, 0.47])]
    cells = [
        [Paragraph(inline(cell), STYLES["thead" if index == 0 else "table"]) for cell in row]
        for index, row in enumerate(rows)
    ]
    grid = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    grid.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return grid


def markdown(text):
    lines = text.splitlines()
    cursor = 0
    output = []
    while cursor < len(lines):
        line = lines[cursor]
        if line.startswith("```"):
            cursor += 1
            code = []
            while cursor < len(lines) and not lines[cursor].startswith("```"):
                code.append(lines[cursor])
                cursor += 1
            output.extend((box(code), Spacer(1, 10)))
        elif line.startswith("|"):
            table = []
            while cursor < len(lines) and lines[cursor].startswith("|"):
                table.append(lines[cursor])
                cursor += 1
            output.extend((render_table(table), Spacer(1, 10)))
            continue
        elif LIST_ITEM.match(line):
            items = []
            numbered = not line.startswith("- ")
            while cursor < len(lines) and (item := LIST_ITEM.match(lines[cursor])):
                items.append(ListItem(Paragraph(inline(item[2]), STYLES["body"]), spaceAfter=0))
                cursor += 1
            output.append(ListFlowable(
                items, bulletType="1" if numbered else "bullet", bulletFontName=SANS,
                bulletFontSize=8.5, leftIndent=18, bulletColor=TEAL,
            ))
            continue
        elif line.startswith("##"):
            output.append(Paragraph(inline(line.lstrip("#").strip()), STYLES["heading"]))
        elif line.strip() and not line.startswith("# "):
            output.append(Paragraph(inline(line), STYLES["body"]))
        cursor += 1
    return output


def chapter(story, number, title, section):
    story.append(PageBreak() if number == 1 else CondPageBreak(355))
    story.append(Spacer(1, 12))
    heading = Paragraph(inline(title), STYLES["title"])
    heading.chapter = (number, title)
    story.extend((
        Paragraph(f"{section.upper()}  /  {number:02d}", STYLES["kicker"]), heading, Divider(),
    ))


def screenshots(story, image_dir):
    if image_dir is None:
        return
    for name, caption in (
        ("dashboard.png", "Dashboard with synthetic service, interface and IP observations."),
        ("settings.png", "Settings page with diagnostic targets, refresh interval and startup preferences."),
    ):
        path = image_dir / name
        if path.is_file():
            image = Image(str(path))
            scale = min(WIDTH / image.imageWidth, 225 / image.imageHeight)
            image.drawWidth = image.imageWidth * scale
            image.drawHeight = image.imageHeight * scale
            story.append(KeepTogether([image, Paragraph(caption, STYLES["caption"])]))


def build(screenshot_directory):
    story = [
        Spacer(1, 75),
        Paragraph("COMPLETE APPLICATION AND STUDY GUIDE", STYLES["cover_label"]),
        Spacer(1, 28),
        Paragraph("VLESS VPN<br/>Manager", STYLES["cover_title"]),
        Spacer(1, 10),
        Paragraph("Ubuntu Desktop, Xray and Python", STYLES["cover_text"]),
        Spacer(1, 52),
        Paragraph(
            "Install the application, trace a VPN connection from the GUI to Linux, "
            "and learn to verify changes through examples and tests.",
            STYLES["cover_text"],
        ),
        PageBreak(),
        Paragraph("Contents", STYLES["title"]),
    ]
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle(
        "contents", fontName=SANS, fontSize=11, leading=22, leftIndent=4, textColor=NAVY,
        spaceBefore=0, spaceAfter=0,
    )]
    story.append(toc)
    index = 1
    chapter(story, index, "Project introduction", "Guide")
    story.extend(markdown(
        "VLESS VPN Manager is a native Ubuntu desktop application for an existing Xray TUN service. "
        "Its five pages cover connection status, profiles, configuration, activity and settings.\n\n"
        "The GUI handles input and displays information. The helper handles the few operations requiring permission. "
        "Xray and Linux continue to carry traffic through the configured TUN interface.\n\n"
        "Start with installation and the user guide. Then work through the technical lessons in this guide and use the "
        "reference chapters while debugging or extending the app."
    ))
    screenshots(story, screenshot_directory)

    for filename, title in (
        ("INSTALLATION_GUIDE.md", "Installation"),
        ("USER_GUIDE.md", "Using the application"),
        ("ARCHITECTURE.md", "System architecture"),
    ):
        index += 1
        chapter(story, index, title, "Guide")
        story.extend(markdown((DOCS / filename).read_text()))
    for part in (DOCS / "LEARNING_CENTER.md").read_text().split("\n## ")[1:]:
        title, _, content = part.partition("\n")
        index += 1
        chapter(story, index, title.split(". ", 1)[-1], "Learning module")
        story.extend(markdown(content))
    for filename, title in (
        ("NETWORKING_GUIDE.md", "Networking field guide"),
        ("PYTHON_LEARNING_GUIDE.md", "Python learning roadmap"),
        ("LIBRARIES_AND_FUNCTIONS.md", "Libraries and functions"),
        ("AUTOMATION_WORKFLOW.md", "Automation workflows"),
        ("SECURITY_GUIDE.md", "Security and privilege separation"),
        ("TESTING_GUIDE.md", "Testing and verification"),
        ("TROUBLESHOOTING.md", "Troubleshooting"),
        ("DEVELOPER_GUIDE.md", "Developer guide"),
        ("GLOSSARY.md", "Glossary"),
    ):
        index += 1
        chapter(story, index, title, "Reference")
        story.extend(markdown((DOCS / filename).read_text()))
    Guide(
        str(OUTPUT), pagesize=A4, topMargin=54, bottomMargin=48,
        leftMargin=MARGIN, rightMargin=MARGIN, allowSplitting=True,
    ).multiBuild(story, onFirstPage=first_page, onLaterPages=later_page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path, help="directory with synthetic dashboard.png and settings.png")
    options = parser.parse_args()
    build(options.screenshots)
    print(OUTPUT)
