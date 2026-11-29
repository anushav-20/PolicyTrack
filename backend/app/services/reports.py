"""PDF report generation for watchlists."""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def watchlist_pdf(org_name: str, name: str, description: str | None, items: list[dict]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm, title=f"{name} – PolicyTrack")
    styles = getSampleStyleSheet()
    cell = styles["BodyText"]
    cell.fontSize = 8.5
    cell.leading = 11
    story = [
        Paragraph(f"{name}", styles["Title"]),
        Paragraph(f"{org_name} · generated {date.today().isoformat()} · {len(items)} bills", styles["Normal"]),
    ]
    if description:
        story.append(Paragraph(description, styles["Italic"]))
    story.append(Spacer(1, 6 * mm))

    by_status: dict[str, int] = {}
    for i in items:
        by_status[i["status"]] = by_status.get(i["status"], 0) + 1
    story.append(Paragraph("Status summary: " + ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(by_status.items())),
                           styles["Normal"]))
    story.append(Spacer(1, 4 * mm))

    rows = [["Bill", "Title", "Category", "Status", "Priority", "Position", "Assignee"]]
    rows += [[f"{i['state']} {i['number']}", Paragraph(i["title"], cell), i["category"].replace("_", " "),
              i["status"].replace("_", " "), i["priority"], i["position"] or "–", i["assignee"] or "–"] for i in items]
    table = Table(rows, colWidths=[24 * mm, 90 * mm, 34 * mm, 32 * mm, 20 * mm, 22 * mm, 34 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#065f46")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0fdf4")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
    ]))
    story.append(table)
    doc.build(story)
    return buf.getvalue()
