"""PDF export of a test report (ReportLab)."""
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .config import FILES_DIR

INK = colors.HexColor("#1d1d1f")
MUTED = colors.HexColor("#6e6e73")
LINE = colors.HexColor("#e5e5ea")
GREEN = colors.HexColor("#1f8a3b")
RED = colors.HexColor("#d70015")
AMBER = colors.HexColor("#b25000")
BLUE = colors.HexColor("#0071e3")
STATUS_HEX = {"Pass": "#1f8a3b", "Fail": "#d70015", "Error": "#b25000"}


def _styles():
    ss = getSampleStyleSheet()
    return {
        "h1": ParagraphStyle("h1", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=22, alignment=0,
                             textColor=INK, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=13,
                             textColor=INK, spaceBefore=10, spaceAfter=6),
        "body": ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13,
                               textColor=INK),
        "muted": ParagraphStyle("muted", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12,
                                textColor=MUTED),
        "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.5, leading=11, textColor=INK),
        "cellb": ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=INK),
    }


def _esc(s) -> str:
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def build_pdf(run, project, results, author: str = "") -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"Test Report - {project.name}", author=author)
    m = run.metrics or {}
    s = run.settings or {}
    when = (run.finished_at or run.created_at or datetime.utcnow()).strftime("%d %b %Y, %H:%M UTC")
    story = [
        Paragraph("Test Report", st["h1"]),
        Paragraph(f"{_esc(project.name)} · {_esc(project.url)} · {when}", st["muted"]),
        Paragraph(f"Browsers: {', '.join(x.title() for x in s.get('browsers', []))} · "
                  f"Screens: {', '.join(x.title() for x in s.get('sizes', []))} · "
                  f"Types: {', '.join(s.get('types', []))}", st["muted"]),
        Spacer(1, 8),
    ]
    verdict = m.get("verdict") or run.verdict or "-"
    kpi = Table([[f"{run.pass_rate:g}%", str(m.get("executed", 0)), str(run.passed), str(run.failed + run.errors), verdict],
                 ["Pass rate", "Executed", "Passed", "Failed / Error", "Release verdict"]],
                colWidths=[35 * mm] * 5)
    kpi.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 18), ("FONT", (0, 1), (-1, 1), "Helvetica", 8.5),
        ("TEXTCOLOR", (0, 1), (-1, 1), MUTED), ("TEXTCOLOR", (2, 0), (2, 0), GREEN),
        ("TEXTCOLOR", (3, 0), (3, 0), RED), ("TEXTCOLOR", (4, 0), (4, 0), GREEN if verdict == "Go" else RED),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fafafa")),
    ]))
    story += [kpi, Spacer(1, 10)]
    if run.summary:
        story += [Paragraph("AI summary", st["h2"]), Paragraph(_esc(run.summary), st["body"])]

    if m.get("targets"):
        story.append(Paragraph("Quality targets", st["h2"]))
        rows = [["Metric", "Value", "Target", "Met"]]
        for t in m["targets"]:
            rows.append([t["name"], t["value"], t["target"], "Yes" if t["met"] else "No"])
        tt = Table(rows, colWidths=[60 * mm, 35 * mm, 50 * mm, 25 * mm])
        style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("TOPPADDING", (0, 0), (-1, -1), 4),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        for i, t in enumerate(m["targets"], start=1):
            style.append(("TEXTCOLOR", (3, i), (3, i), GREEN if t["met"] else RED))
        tt.setStyle(TableStyle(style))
        story.append(tt)
        sev = m.get("failed_by_severity") or {}
        story.append(Paragraph(f"Failed by severity: High {sev.get('High', 0)}, Medium {sev.get('Medium', 0)}, "
                               f"Low {sev.get('Low', 0)}", st["muted"]))

    story.append(Paragraph("Results", st["h2"]))
    rows = [[Paragraph(h, st["cellb"]) for h in ("ID", "Scenario", "Run on", "Status", "Reason", "Time")]]
    style = [("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    for i, r in enumerate(results, start=1):
        on = " · ".join(x for x in (r.browser, r.screen) if x)
        rows.append([Paragraph(_esc(r.case_id), st["cell"]), Paragraph(_esc(r.scenario), st["cell"]),
                     Paragraph(_esc(on), st["cell"]),
                     Paragraph(f'<font color="{STATUS_HEX.get(r.status, "#6e6e73")}"><b>{r.status}</b></font>'
                               + (" *" if r.overridden else ""), st["cell"]),
                     Paragraph(_esc(r.reason), st["cell"]), Paragraph(f"{r.duration_ms / 1000:.1f} s", st["cell"])])
        if r.status != "Pass":
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff5f5")))
    rt = Table(rows, colWidths=[14 * mm, 32 * mm, 26 * mm, 16 * mm, 76 * mm, 14 * mm], repeatRows=1)
    rt.setStyle(TableStyle(style))
    story.append(rt)
    if any(r.overridden for r in results):
        story.append(Paragraph("* result changed by the tester after reviewing the screenshot", st["muted"]))

    bad = [r for r in results if r.status != "Pass" and r.screenshot]
    if bad:
        story += [PageBreak(), Paragraph("Failed cases with screenshots", st["h2"])]
        for r in bad[:12]:
            path = FILES_DIR / r.screenshot
            block = [Paragraph(f"<b>{_esc(r.case_id)} {_esc(r.scenario)}</b> · {_esc(r.browser)} {_esc(r.screen)}",
                               st["body"]),
                     Paragraph(_esc(r.reason), st["muted"])]
            if path.exists():
                img = Image(str(path))
                ratio = img.imageHeight / img.imageWidth
                img.drawWidth = 120 * mm
                img.drawHeight = min(120 * mm * ratio, 150 * mm)
                block += [Spacer(1, 4), img]
            block.append(Spacer(1, 10))
            story.append(KeepTogether(block))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 9 * mm, f"AI Test Runner · {project.name}" + (f" · prepared by {author}" if author else ""))
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
