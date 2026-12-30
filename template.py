"""Formatted memo: HTML preview and right-to-left Word export."""
import html, io, re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from doctypes import DRAFT_MARK, ORDINALS

HEADING = re.compile(rf"^({'|'.join(ORDINALS)}):")

def label(approved: bool) -> str:
    return "معتمدة من المراجع" if approved else "مسودة غير معتمدة"

def title_of(line: str, approved: bool) -> str:
    return line.removesuffix(DRAFT_MARK)

def to_html(draft: str, approved: bool = False) -> str:
    rows = [f"<p style='text-align:center;color:#a33'>{label(approved)}</p>"]
    for line in draft.splitlines():
        if not line.strip():
            continue
        text = html.escape(title_of(line, approved))
        if line.endswith(DRAFT_MARK):
            rows.append(f"<h2 style='text-align:center;color:#14365c'>{text}</h2>")
        elif HEADING.match(line):
            rows.append(f"<h4 style='color:#14365c;border-bottom:1px solid #14365c'>{text}</h4>")
        else:
            rows.append(f"<p>{text}</p>")
    return ("<div dir='rtl' style='background:#fff;color:#111;padding:32px;border:1px solid #ccc;"
            f"line-height:2'>{''.join(rows)}</div>")

def _rtl(paragraph, run):
    bidi = OxmlElement("w:bidi")
    paragraph._p.get_or_add_pPr().insert_element_before(bidi, "w:spacing", "w:ind", "w:jc", "w:rPr")
    rpr = run._r.get_or_add_rPr()
    fonts = rpr.get_or_add_rFonts()
    fonts.set(qn("w:cs"), "Arial")
    size = OxmlElement("w:szCs")
    size.set(qn("w:val"), str(int(run.font.size.pt * 2)))
    rpr.append(size)
    if run.bold:
        rpr.append(OxmlElement("w:bCs"))
    rpr.append(OxmlElement("w:rtl"))

def to_docx(draft: str, approved: bool = False) -> bytes:
    doc = Document()
    def add(text, size=14, bold=False, center=False):
        p = doc.add_paragraph()
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(text)
        run.font.size, run.bold = Pt(size), bold
        _rtl(p, run)
    add(label(approved), 11, center=True)
    for line in draft.splitlines():
        if not line.strip():
            continue
        title = line.endswith(DRAFT_MARK)
        add(title_of(line, approved), 20 if title else 14, bool(HEADING.match(line)), title)
    add("اسم المراجع: ....................    التوقيع: ....................")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
