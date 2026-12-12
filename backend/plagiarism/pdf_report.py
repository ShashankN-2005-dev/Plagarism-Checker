"""Build a friendly, purple-and-white PDF report with reportlab."""
import datetime
import io
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .config import (DISCLAIMER, LABEL_EXACT, LABEL_NONE, LABEL_PARAPHRASE, LABEL_SIMILAR,
                     VERDICT_COLORS)
from .pipeline import ComparisonResult
from .report import GLOSSARY, next_steps, plain_language_summary, verdict_explanation

# Colour palette (hex codes) so the PDF matches the purple-and-white app.
PURPLE_DARK = colors.HexColor("#4c1d95")
PURPLE = colors.HexColor("#7c3aed")
PURPLE_MID = colors.HexColor("#a78bfa")
PURPLE_LIGHT = colors.HexColor("#ede9fe")
PURPLE_PALE = colors.HexColor("#f5f3ff")
INK = colors.HexColor("#1f1235")
# One colour per sentence type, used in the stacked bar and the table colour chips.
SEG = {LABEL_EXACT: colors.HexColor("#5b21b6"), LABEL_PARAPHRASE: colors.HexColor("#8b5cf6"),
       LABEL_SIMILAR: colors.HexColor("#c4b5fd"), LABEL_NONE: colors.HexColor("#ede9fe")}
# Usable page width in points: A4 width minus the left and right margins.
PAGE_W = A4[0] - 36 * mm


# Looks for a Unicode font on your computer so accented letters display correctly.
# Falls back to built-in Helvetica (Latin-1 characters only) if none is found.
def _register_fonts():
    """Prefer a Unicode TrueType font; fall back to built-in Helvetica (Latin-1 only)."""
    pairs = []
    try:
        import matplotlib
        d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
        pairs.append((os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")))
    except Exception:
        pass
    pairs += [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ]
    for reg, bold in pairs:
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("Body", reg))
                pdfmetrics.registerFont(TTFont("Body-Bold", bold))
                pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold",
                                              italic="Body", boldItalic="Body-Bold")
                return "Body", "Body-Bold", True
            except Exception:
                continue
    return "Helvetica", "Helvetica-Bold", False


# Runs once when this file is imported.
FONT, FONT_BOLD, UNICODE_OK = _register_fonts()


# Make text safe for reportlab: escape characters like < > & that would otherwise be read as markup.
def _t(text) -> str:
    """Escape for reportlab Paragraph markup; degrade gracefully without a Unicode font."""
    text = escape(str(text))
    return text if UNICODE_OK else text.encode("latin-1", "replace").decode("latin-1")


# Text styles (font, size, colour) used throughout the PDF.
def _styles():
    def st(name, **kw):
        base = dict(fontName=FONT, fontSize=10, leading=14, textColor=INK)
        base.update(kw)
        return ParagraphStyle(name, **base)
    return {
        "body": st("body"),
        "small": st("small", fontSize=8, leading=10.5),
        "h2": st("h2", fontName=FONT_BOLD, fontSize=14, leading=18, textColor=PURPLE_DARK,
                 spaceBefore=12, spaceAfter=6, keepWithNext=1),
        "title": st("title", fontName=FONT_BOLD, fontSize=22, leading=26, textColor=colors.white),
        "subtitle": st("subtitle", fontSize=10, leading=14, textColor=colors.HexColor("#ddd6fe")),
        "big": st("big", fontName=FONT_BOLD, fontSize=40, leading=44, textColor=PURPLE, alignment=TA_CENTER),
        "bigcap": st("bigcap", fontSize=9, leading=12, alignment=TA_CENTER),
        "badge": st("badge", fontName=FONT_BOLD, fontSize=15, leading=19, alignment=TA_CENTER),
        "th": st("th", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=colors.white),
    }


# Stacked horizontal bar: each segment's width is its share of the suspected sentences.
def _bar(summary) -> "Table":
    """Stacked horizontal bar showing the share of each sentence category."""
    from reportlab.graphics.shapes import Drawing, Rect
    n = summary["Suspect sentences analysed"] or 1
    parts = [(LABEL_EXACT, summary["Exact matches"]), (LABEL_PARAPHRASE, summary["Paraphrased sentences"]),
             (LABEL_SIMILAR, summary["Semantically similar sentences"]), (LABEL_NONE, summary["Not flagged"])]
    d = Drawing(PAGE_W, 22)
    x = 0.0
    for label, count in parts:
        w = PAGE_W * count / n
        if w > 0:
            d.add(Rect(x, 0, w, 22, fillColor=SEG[label], strokeColor=colors.white, strokeWidth=1))
        x += w
    wrap = Table([[d]], colWidths=[PAGE_W])
    wrap.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return wrap


# Drawn at the bottom of every page: reminder that this is not proof, plus the page number.
def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont(FONT, 7.5)
    canvas.setFillColor(colors.HexColor("#6b21a8"))
    canvas.drawString(18 * mm, 10 * mm, "Automated similarity analysis - not proof of plagiarism. A person must review the flagged text.")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(PURPLE_LIGHT)
    canvas.line(18 * mm, 13.5 * mm, A4[0] - 18 * mm, 13.5 * mm)
    canvas.restoreState()


# Builds the whole PDF in memory and returns it as bytes (the server sends it to the browser as a download).
def build_pdf_report(result: ComparisonResult, original_name: str = "Original document",
                     suspect_name: str = "Suspected document", max_rows: int = 60) -> bytes:
    S, ss = result.summary, _styles()
    verdict = S["Verdict"]
    fg, bg = VERDICT_COLORS[verdict]
    # 'story' is the ordered list of elements (paragraphs, tables, spacers) that reportlab
    # lays out page after page.
    story = []

    # ---- header band
    head = Table([[Paragraph("Plagiarism Check Report", ss["title"])],
                  [Paragraph(f"{_t(suspect_name)}  compared with  {_t(original_name)}<br/>"
                             f"Generated {datetime.datetime.now():%d %B %Y, %H:%M}", ss["subtitle"])]],
                 colWidths=[PAGE_W])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PURPLE_DARK),
                              ("LEFTPADDING", (0, 0), (-1, -1), 14), ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                              ("TOPPADDING", (0, 0), (0, 0), 14), ("BOTTOMPADDING", (0, -1), (-1, -1), 14)]))
    story += [head, Spacer(1, 10)]

    # ---- at a glance
    story.append(Paragraph("Result at a glance", ss["h2"]))
    left = [Paragraph(f"{S['Plagiarism percentage']}%", ss["big"]),
            Paragraph("of the suspected document is copied or reworded from the original", ss["bigcap"])]
    badge_style = ParagraphStyle("b", parent=ss["badge"], textColor=colors.HexColor(fg))
    right = [Paragraph(_t(verdict.upper()), badge_style), Spacer(1, 4),
             Paragraph("Automated verdict based on the percentage. Please read the evidence below.", ss["bigcap"])]
    glance = Table([[left, right]], colWidths=[PAGE_W * 0.5, PAGE_W * 0.5])
    glance.setStyle(TableStyle([("BOX", (0, 0), (0, 0), 1, PURPLE_LIGHT), ("BACKGROUND", (0, 0), (0, 0), PURPLE_PALE),
                                ("BACKGROUND", (1, 0), (1, 0), colors.HexColor(bg)),
                                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                ("TOPPADDING", (0, 0), (-1, -1), 12), ("BOTTOMPADDING", (0, 0), (-1, -1), 12)]))
    story += [glance, Spacer(1, 10), _bar(S), Spacer(1, 6)]

    rows = [[("", ""), "Type of sentence", "Count", "% of suspect sentences"]]
    figs = [(LABEL_EXACT, S["Exact matches"], S["Exact matches (% of suspect sentences)"]),
            (LABEL_PARAPHRASE, S["Paraphrased sentences"], S["Paraphrased (% of suspect sentences)"]),
            (LABEL_SIMILAR, S["Semantically similar sentences"], S["Semantically similar (% of suspect sentences)"]),
            (LABEL_NONE, S["Not flagged"], round(100 - S["Overall similarity percentage"], 1))]
    tbl = [["", Paragraph("Type of sentence", ss["th"]), Paragraph("Count", ss["th"]), Paragraph("Share", ss["th"])]]
    for label, c, p in figs:
        tbl.append(["", Paragraph(label, ss["body"]), Paragraph(str(c), ss["body"]), Paragraph(f"{p}%", ss["body"])])
    t = Table(tbl, colWidths=[10, PAGE_W - 10 - 70 - 70, 70, 70])
    style = [("BACKGROUND", (0, 0), (-1, 0), PURPLE), ("LINEBELOW", (0, 1), (-1, -1), 0.4, PURPLE_LIGHT),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, (label, _, _) in enumerate(figs, start=1):
        style.append(("BACKGROUND", (0, i), (0, i), SEG[label]))
    t.setStyle(TableStyle(style))
    story += [t]

    # ---- plain words
    story.append(Paragraph("What this means, in plain words", ss["h2"]))
    for line in plain_language_summary(result, original_name, suspect_name):
        story += [Paragraph(_t(line), ss["body"]), Spacer(1, 4)]

    # ---- matches
    flagged = [m for m in result.sentence_matches if m.label != LABEL_NONE]
    order = {LABEL_EXACT: 0, LABEL_PARAPHRASE: 1, LABEL_SIMILAR: 2}
    flagged.sort(key=lambda m: (order[m.label], -m.cosine))
    story.append(Paragraph("Sentences that matched the original", ss["h2"]))
    if not flagged:
        story.append(Paragraph("No sentences were flagged.", ss["body"]))
    else:
        data = [[Paragraph(h, ss["th"]) for h in ("Type", "Suspected document sentence", "Matching original sentence", "Score")]]
        for m in flagged[:max_rows]:
            data.append([Paragraph(f"<b>{_t(m.label)}</b>", ss["small"]),
                         Paragraph(f"<b>#{m.suspect_number}</b> {_t(m.suspect_text)}", ss["small"]),
                         Paragraph(f"<b>#{m.original_number}</b> {_t(m.original_text)}", ss["small"]),
                         Paragraph(f"{m.cosine:.2f}", ss["small"])])
        mt = Table(data, colWidths=[84, (PAGE_W - 84 - 42) / 2, (PAGE_W - 84 - 42) / 2, 42], repeatRows=1)
        mst = [("BACKGROUND", (0, 0), (-1, 0), PURPLE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
               ("LINEBELOW", (0, 1), (-1, -1), 0.4, PURPLE_LIGHT)]
        for i, m in enumerate(flagged[:max_rows], start=1):
            if i % 2 == 0:
                mst.append(("BACKGROUND", (0, i), (-1, i), PURPLE_PALE))
        mt.setStyle(TableStyle(mst))
        story.append(mt)
        if len(flagged) > max_rows:
            story += [Spacer(1, 4), Paragraph(f"Showing the top {max_rows} of {len(flagged)} flagged sentences. "
                                              "The CSV report lists all of them.", ss["small"])]

    # ---- passages
    if result.passage_matches:
        heading = Paragraph("Similar passages (several sentences in a row)", ss["h2"])
        for k, p in enumerate(result.passage_matches[:10]):
            box = Table([[Paragraph(f"<b>Suspected sentences {p.suspect_start}-{p.suspect_end}</b> "
                                    f"matches <b>original sentences {p.original_start}-{p.original_end}</b> "
                                    f"(score {p.cosine:.2f})", ss["small"])],
                         [Paragraph("<b>Suspected:</b> " + _t(p.suspect_text), ss["small"])],
                         [Paragraph("<b>Original:</b> " + _t(p.original_text), ss["small"])]], colWidths=[PAGE_W])
            box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, PURPLE_MID), ("BACKGROUND", (0, 0), (-1, 0), PURPLE_LIGHT)]))
            story += [KeepTogether(([heading] if k == 0 else []) + [box, Spacer(1, 6)])]

    # ---- how to read
    story.append(Paragraph("How to read this report", ss["h2"]))
    g = Table([[Paragraph(f"<b>{_t(a)}</b>", ss["small"]), Paragraph(_t(b), ss["small"])] for a, b in GLOSSARY],
              colWidths=[100, PAGE_W - 100])
    g.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, PURPLE_LIGHT)]))
    story.append(g)

    # ---- final result
    final = Table([[Paragraph("FINAL RESULT", ParagraphStyle("f", parent=ss["th"], fontSize=10))],
                   [Paragraph(f"Plagiarism percentage: <b>{S['Plagiarism percentage']}%</b> &nbsp;&nbsp; "
                              f"Verdict: <font color='{fg}'><b>{_t(verdict.upper())}</b></font>", ss["body"])],
                   [Paragraph(_t(verdict_explanation(result)), ss["body"])],
                   [Paragraph("<b>Suggested next steps</b><br/>" + "<br/>".join("- " + _t(x) for x in next_steps(verdict)), ss["small"])],
                   [Paragraph("<b>Please note:</b> " + _t(DISCLAIMER.replace("**", "")), ss["small"])]],
                  colWidths=[PAGE_W])
    final.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), PURPLE_DARK), ("BOX", (0, 0), (-1, -1), 1.2, PURPLE),
                               ("BACKGROUND", (0, 1), (-1, -1), PURPLE_PALE),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [Spacer(1, 14), KeepTogether([final])]

    # ---- settings
    st = result.settings
    story.append(Paragraph("Settings used", ss["h2"]))
    story.append(Paragraph(
        f"Model: all-MiniLM-L6-v2 (Sentence-BERT), cosine similarity. Paraphrase threshold {st.paraphrase_threshold:g}, "
        f"semantically-similar threshold {st.similar_threshold:g}, passage threshold {st.passage_threshold:g} "
        f"(window {st.window_size} sentences), minimum sentence length {st.min_words} words. Verdict levels: "
        f"Plagiarized at {st.plagiarized_pct:g}% or more, Possibly plagiarized from {st.review_pct:g}%. "
        "These thresholds are adjustable heuristics, not a validated standard.", ss["small"]))

    # Render the story into the in-memory buffer.
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                      bottomMargin=20 * mm, title="Plagiarism Check Report",
                      author="Semantic Plagiarism Checker").build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
