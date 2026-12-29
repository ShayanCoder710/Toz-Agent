import io
import re
from pathlib import Path

import config


class DocumentError(Exception):
    pass


RTL_RE = re.compile(r"[\u0600-\u06FF]")
FONT_NAME = "Vazirmatn"
MONO_NAME = "JetBrainsMono"
_FONTS_READY = False


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def has_rtl(text):
    return bool(RTL_RE.search(text or ""))


def _visual(text):
    text = text or ""
    if not has_rtl(text):
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def _plain(text):
    text = str(text or "")
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text


def parse_blocks(content):
    lines = (content or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks = []
    paragraph = []
    code_lines = []
    in_code = False

    def flush():
        nonlocal paragraph
        if paragraph:
            blocks.append(("p", " ".join(item.strip() for item in paragraph).strip()))
            paragraph = []

    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            if in_code:
                blocks.append(("code", "\n".join(code_lines)))
                code_lines = []
                in_code = False
            else:
                in_code = True
            index += 1
            continue
        if in_code:
            code_lines.append(line)
            index += 1
            continue
        if not stripped:
            flush()
            index += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush()
            blocks.append((f"h{len(heading.group(1))}", heading.group(2).strip()))
            index += 1
            continue
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        if bullet:
            flush()
            blocks.append(("bullet", bullet.group(1).strip()))
            index += 1
            continue
        number = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if number:
            flush()
            blocks.append(("number", number.group(1).strip()))
            index += 1
            continue
        if re.match(r"^([-*_]\s*){3,}$", stripped):
            flush()
            index += 1
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            flush()
            rows = []
            while index < len(lines):
                row = lines[index].strip()
                if not (row.startswith("|") and row.endswith("|")):
                    break
                cells = [cell.strip() for cell in row.strip("|").split("|")]
                if not all(re.match(r"^:?-{2,}:?$", cell) for cell in cells if cell):
                    rows.append(cells)
                index += 1
            if rows:
                blocks.append(("table", rows))
            continue
        paragraph.append(line)
        index += 1
    if in_code:
        blocks.append(("code", "\n".join(code_lines)))
    flush()
    return blocks


def _ensure_fonts():
    global _FONTS_READY
    if _FONTS_READY:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    base = Path(config.BASE_DIR) / "static" / "fonts"
    try:
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(base / "Vazirmatn-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(MONO_NAME, str(base / "JetBrainsMono-Bold.ttf")))
    except Exception as exc:
        raise DocumentError(f"could not load PDF fonts: {exc}") from exc
    _FONTS_READY = True


def _fill_docx_paragraph(paragraph, value):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for run in list(paragraph.runs):
        run._element.getparent().remove(run._element)
    for part in re.split(r"(\*\*[^*]+\*\*)", value or ""):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(_plain(part[2:-2]))
            run.bold = True
        else:
            paragraph.add_run(_plain(part))
    if has_rtl(value):
        pPr = paragraph._p.get_or_add_pPr()
        bidi = pPr.find(qn("w:bidi"))
        if bidi is None:
            bidi = OxmlElement("w:bidi")
            pPr.append(bidi)
        bidi.set(qn("w:val"), "1")
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    return paragraph


def _docx_paragraph(container, text, style=None, heading=False):
    if heading:
        paragraph = container.add_heading("", level=text[0])
        value = text[1]
    elif style:
        paragraph = container.add_paragraph(style=style)
        value = text
    else:
        paragraph = container.add_paragraph()
        value = text
    return _fill_docx_paragraph(paragraph, value)


def _docx_add_blocks(doc, content):
    for kind, value in parse_blocks(content):
        if kind.startswith("h"):
            level = min(9, max(1, _int(kind[1:], 1)))
            _docx_paragraph(doc, (level, value), heading=True)
        elif kind == "bullet":
            _docx_paragraph(doc, value, style="List Bullet")
        elif kind == "number":
            _docx_paragraph(doc, value, style="List Number")
        elif kind == "code":
            paragraph = doc.add_paragraph()
            run = paragraph.add_run(value)
            run.font.name = MONO_NAME
        elif kind == "table":
            rows = value
            cols = max(len(row) for row in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            table.style = "Table Grid"
            for r_index, row in enumerate(rows):
                for c_index, cell in enumerate(row):
                    table.cell(r_index, c_index).text = _plain(cell)
        else:
            _docx_paragraph(doc, value)


def create_docx(path, content, title=""):
    from docx import Document

    doc = Document()
    if title:
        _docx_paragraph(doc, (0, title), heading=True)
    _docx_add_blocks(doc, content)
    if not title and not content.strip():
        doc.add_paragraph("")
    doc.save(str(path))
    return "created"


def read_docx(path, pages=""):
    from docx import Document

    doc = Document(str(path))
    lines = []
    for index, paragraph in enumerate(doc.paragraphs):
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
        prefix = ""
        if style.startswith("heading"):
            digits = "".join(ch for ch in style if ch.isdigit())
            prefix = "#" * min(6, max(1, _int(digits, 1))) + " "
        elif "bullet" in style or "number" in style:
            prefix = "- "
        lines.append(f"[{index}] {prefix}{text}")
    for t_index, table in enumerate(doc.tables):
        lines.append(f"table {t_index}:")
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(lines[:400]) or "[empty document]"


def _replace_in_paragraph(paragraph, old, new, replace_all=True):
    before = paragraph.text
    if old not in before:
        return 0
    count = before.count(old) if replace_all else 1
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new) if replace_all else run.text.replace(old, new, 1)
    remaining = before.replace(old, new) if replace_all else before.replace(old, new, 1)
    if paragraph.text != remaining:
        if paragraph.runs:
            paragraph.runs[0].text = remaining
            for run in paragraph.runs[1:]:
                run.text = ""
        else:
            paragraph.add_run(remaining)
    return count


def _docx_all_paragraphs(doc):
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def edit_docx(path, args):
    from docx import Document

    doc = Document(str(path))
    action = str(args.get("action") or "").strip().lower()
    if action == "replace":
        old = args.get("old")
        new = args.get("new")
        if not isinstance(old, str) or old == "":
            raise DocumentError("old is required")
        if not isinstance(new, str):
            new = ""
        replace_all = bool(args.get("replace_all"))
        count = 0
        for paragraph in list(_docx_all_paragraphs(doc)):
            if old not in paragraph.text:
                continue
            count += _replace_in_paragraph(paragraph, old, new, replace_all)
            if not replace_all:
                break
        if count == 0:
            raise DocumentError("old text was not found in the document")
        doc.save(str(path))
        return f"replaced {count} match(es) in {path.name}"
    if action == "append":
        content = args.get("content")
        if not isinstance(content, str) or not content.strip():
            raise DocumentError("content is required")
        _docx_add_blocks(doc, content)
        doc.save(str(path))
        return f"appended content to {path.name}"
    if action in ("set_paragraph", "delete_paragraph"):
        index = _int(args.get("index"), -1)
        if index < 0 or index >= len(doc.paragraphs):
            raise DocumentError("index is out of range; read_document shows paragraph numbers")
        paragraph = doc.paragraphs[index]
        if action == "delete_paragraph":
            element = paragraph._element
            element.getparent().remove(element)
            doc.save(str(path))
            return f"deleted paragraph {index} in {path.name}"
        text = args.get("text")
        if not isinstance(text, str):
            raise DocumentError("text is required")
        _fill_docx_paragraph(paragraph, text)
        doc.save(str(path))
        return f"updated paragraph {index} in {path.name}"
    raise DocumentError(
        "unknown action for Word files; use replace, append, set_paragraph or delete_paragraph"
    )


def split_slides(content):
    raw = (content or "").replace("\r\n", "\n").replace("\r", "\n")
    chunks = re.split(r"^\s*---+\s*$", raw, flags=re.M)
    slides = []
    for chunk in chunks:
        lines = [line.rstrip() for line in chunk.split("\n") if line.strip()]
        if not lines:
            continue
        first = re.sub(r"^#{1,6}\s+", "", lines[0].strip()).strip()
        items = []
        for line in lines[1:]:
            stripped = line.strip()
            heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
            if heading:
                items.append(("text", heading.group(1).strip()))
                continue
            bullet = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
            if bullet:
                level = 1 if len(bullet.group(1)) >= 2 else 0
                items.append(("sub" if level else "bullet", bullet.group(3).strip()))
            else:
                items.append(("text", stripped))
        slides.append({"title": first, "lines": items})
    return slides


def _pptx_rtl(paragraph, text):
    if not has_rtl(text):
        return
    from pptx.enum.text import PP_ALIGN

    paragraph.alignment = PP_ALIGN.RIGHT
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("rtl", "1")


def _pptx_add_slide(prs, title, lines):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    if slide.shapes.title is not None:
        title_frame = slide.shapes.title.text_frame
        title_frame.text = _plain(title)
        _pptx_rtl(title_frame.paragraphs[0], title)
    body = slide.placeholders[1].text_frame
    body.clear()
    first = True
    for kind, text in lines:
        paragraph = body.paragraphs[0] if first else body.add_paragraph()
        first = False
        paragraph.text = _plain(text)
        paragraph.level = 1 if kind == "sub" else 0
        _pptx_rtl(paragraph, text)
    if first:
        body.paragraphs[0].text = ""
    return slide


def create_pptx(path, content, title=""):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slides = split_slides(content)
    if not slides and title:
        slides = [{"title": title, "lines": []}]
    if not slides:
        raise DocumentError("content is required")
    for item in slides:
        _pptx_add_slide(prs, item["title"], item["lines"])
    prs.save(str(path))
    return f"created {len(slides)} slide(s)"


def read_pptx(path, pages=""):
    from pptx import Presentation

    prs = Presentation(str(path))
    lines = []
    for index, slide in enumerate(prs.slides):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else ""
        lines.append(f"slide {index}: {title}")
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = (paragraph.text or "").strip()
                    if text:
                        lines.append("  " * paragraph.level + "- " + text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append("  " + " | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(lines) or "[empty presentation]"


def _pptx_replace_in_frame(frame, old, new, replace_all=False):
    count = 0
    for paragraph in frame.paragraphs:
        text = paragraph.text
        if old not in text:
            continue
        runs = paragraph.runs
        updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
        if runs:
            runs[0].text = updated
            for run in runs[1:]:
                run.text = ""
        else:
            paragraph.text = updated
        count += text.count(old) if replace_all else 1
        if not replace_all:
            return count
    return count


def edit_pptx(path, args):
    from pptx import Presentation

    prs = Presentation(str(path))
    action = str(args.get("action") or "").strip().lower()
    if action == "replace":
        old = args.get("old")
        new = args.get("new")
        if not isinstance(old, str) or old == "":
            raise DocumentError("old is required")
        if not isinstance(new, str):
            new = ""
        replace_all = bool(args.get("replace_all"))
        count = 0
        done = False
        for slide in prs.slides:
            if done:
                break
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                    count += _pptx_replace_in_frame(shape.text_frame, old, new, replace_all)
                    if not replace_all and count:
                        done = True
                        break
                if getattr(shape, "has_table", False) and shape.has_table:
                    for row in shape.table.rows:
                        for cell in row.cells:
                            count += _pptx_replace_in_frame(cell.text_frame, old, new, replace_all)
                            if not replace_all and count:
                                done = True
                                break
                        if done:
                            break
                if done:
                    break
        if count == 0:
            raise DocumentError("old text was not found in the presentation")
        prs.save(str(path))
        return f"replaced {count} match(es) in {path.name}"
    if action == "add_slide":
        title = str(args.get("title") or "").strip()
        bullets = args.get("bullets")
        lines = []
        if isinstance(bullets, list):
            for item in bullets:
                lines.append(("bullet", str(item)))
        elif isinstance(args.get("content"), str) and args.get("content").strip():
            for line in args["content"].split("\n"):
                stripped = line.strip()
                if not stripped:
                    continue
                match = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
                if match:
                    lines.append(("sub" if len(match.group(1)) >= 2 else "bullet", match.group(3).strip()))
                else:
                    lines.append(("text", stripped.lstrip("#").strip()))
        if not title:
            raise DocumentError("title is required")
        _pptx_add_slide(prs, title, lines)
        position = _int(args.get("index"), -1)
        count = len(prs.slides)
        if 0 <= position < count - 1:
            sld_ids = prs.slides._sldIdLst
            element = sld_ids[count - 1]
            sld_ids.remove(element)
            sld_ids.insert(position + 1, element)
        prs.save(str(path))
        return f"added slide '{title}' to {path.name}"
    if action == "delete_slide":
        index = _int(args.get("index"), -1)
        count = len(prs.slides)
        if index < 0 or index >= count:
            raise DocumentError("index is out of range; read_document shows slide numbers")
        if count <= 1:
            raise DocumentError("cannot delete the only slide")
        sld_ids = prs.slides._sldIdLst
        sld_id = sld_ids[index]
        rel_id = sld_id.rId
        prs.part.drop_rel(rel_id)
        sld_ids.remove(sld_id)
        prs.save(str(path))
        return f"deleted slide {index} from {path.name}"
    if action == "set_slide_title":
        index = _int(args.get("index"), -1)
        title = str(args.get("title") or "").strip()
        if index < 0 or index >= len(prs.slides):
            raise DocumentError("index is out of range; read_document shows slide numbers")
        if not title:
            raise DocumentError("title is required")
        slide = prs.slides[index]
        if slide.shapes.title is None:
            raise DocumentError("this slide has no title box")
        frame = slide.shapes.title.text_frame
        frame.text = _plain(title)
        _pptx_rtl(frame.paragraphs[0], title)
        prs.save(str(path))
        return f"updated the title of slide {index} in {path.name}"
    raise DocumentError(
        "unknown action for slides; use replace, add_slide, delete_slide or set_slide_title"
    )


def _page_indices(spec, total):
    spec = str(spec or "").strip().lower()
    if not spec or spec == "all":
        return list(range(total))
    result = []
    for part in spec.replace(" ", ",").split(","):
        if not part:
            continue
        if "-" in part:
            start_text, _, end_text = part.partition("-")
            start = _int(start_text, 1)
            end = _int(end_text, start)
            if start > end:
                start, end = end, start
            for number in range(max(1, start), min(total, end) + 1):
                if number - 1 not in result:
                    result.append(number - 1)
        else:
            number = _int(part, 0)
            if 1 <= number <= total and number - 1 not in result:
                result.append(number - 1)
    return result


def _pdf_styles():
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle

    base = ParagraphStyle(
        "body",
        fontName=FONT_NAME,
        fontSize=11,
        leading=19,
        spaceAfter=7,
        alignment=TA_LEFT,
    )
    styles = {
        "title": ParagraphStyle("title", parent=base, fontSize=20, leading=28, spaceAfter=14),
        "h1": ParagraphStyle("h1", parent=base, fontSize=16, leading=24, spaceAfter=10, spaceBefore=10),
        "h2": ParagraphStyle("h2", parent=base, fontSize=14, leading=21, spaceAfter=8, spaceBefore=8),
        "h3": ParagraphStyle("h3", parent=base, fontSize=12.5, leading=19, spaceAfter=6, spaceBefore=6),
        "p": base,
        "bullet": ParagraphStyle("bullet", parent=base, leftIndent=16, bulletIndent=4, spaceAfter=4),
        "number": ParagraphStyle("number", parent=base, leftIndent=16, bulletIndent=4, spaceAfter=4),
        "code": ParagraphStyle("code", parent=base, fontName=MONO_NAME, fontSize=9, leading=13, spaceAfter=8),
    }
    return styles, TA_RIGHT, TA_LEFT


def _pdf_paragraph(text, style, rtl_right, ltr_left):
    from xml.sax.saxutils import escape

    visual = _visual(text)
    if has_rtl(text):
        paragraph_style = style.clone(style.name + "_rtl", alignment=rtl_right)
    else:
        paragraph_style = style.clone(style.name + "_ltr", alignment=ltr_left)
    return escape(visual), paragraph_style


def create_pdf(path, content, title=""):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib import colors

    _ensure_fonts()
    styles, rtl_right, ltr_left = _pdf_styles()
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    story = []
    if title:
        markup, style = _pdf_paragraph(title, styles["title"], rtl_right, ltr_left)
        story.append(Paragraph(markup, style))
    for kind, value in parse_blocks(content):
        if kind.startswith("h"):
            level = min(3, max(1, _int(kind[1:], 1)))
            markup, style = _pdf_paragraph(_plain(value), styles[f"h{level}"], rtl_right, ltr_left)
            story.append(Paragraph(markup, style))
        elif kind == "bullet":
            markup, style = _pdf_paragraph(_plain(value), styles["bullet"], rtl_right, ltr_left)
            story.append(Paragraph(markup, style, bulletText="•"))
            style.spaceBefore = 0
        elif kind == "number":
            markup, style = _pdf_paragraph(_plain(value), styles["number"], rtl_right, ltr_left)
            story.append(Paragraph(markup, style, bulletText="•"))
        elif kind == "code":
            story.append(Preformatted(value, styles["code"]))
        elif kind == "table":
            rows = value
            cols = max(len(row) for row in rows)
            data = []
            for row in rows:
                cells = [_visual(_plain(cell)) for cell in row]
                while len(cells) < cols:
                    cells.append("")
                data.append(cells)
            table = Table(data, colWidths=[doc.width / cols] * cols)
            table.setStyle(
                TableStyle(
                    [
                        ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
                        ("FONTSIZE", (0, 0), (-1, -1), 10),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(table)
            story.append(Spacer(1, 8))
        else:
            markup, style = _pdf_paragraph(_plain(value), styles["p"], rtl_right, ltr_left)
            story.append(Paragraph(markup, style))
    if not story:
        raise DocumentError("content is required")
    doc.build(story)
    return "created PDF"


def read_pdf(path, pages=""):
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    total = len(reader.pages)
    chosen = _page_indices(pages, total) if pages else list(range(min(total, 20)))
    lines = [f"PDF with {total} pages."]
    used = 0
    for index in chosen:
        page = reader.pages[index]
        box = page.mediabox
        width = round(float(box.width))
        height = round(float(box.height))
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        chunk = f"\n--- page {index + 1} ({width} x {height} pt) ---\n{text[:4000] or '[no text]'}"
        if used + len(chunk) > 12000:
            lines.append("\n[more pages hidden; read a smaller page range with pages like '1-3']")
            break
        lines.append(chunk)
        used += len(chunk)
    return "\n".join(lines)


def _pdf_write(pages, path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for page in pages:
        writer.add_page(page)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as handle:
        writer.write(handle)
    temp.replace(path)


def _pdf_add_text(path, args):
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas as pdf_canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.lib import colors

    _ensure_fonts()
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise DocumentError("text is required")
    from pypdf import PdfWriter

    reader = PdfReader(str(path))
    total = len(reader.pages)
    spec = args.get("pages") if args.get("pages") not in (None, "") else args.get("page")
    chosen = _page_indices(spec if spec not in (None, "") else "1", total)
    if not chosen:
        raise DocumentError("page is out of range")
    size = _float(args.get("size"), 12.0)
    x = _float(args.get("x"), 40.0)
    y = _float(args.get("y"), 40.0)
    cover = bool(args.get("cover"))
    visual = _visual(text)
    writer = PdfWriter()
    writer.append(reader)
    for index in chosen:
        page = writer.pages[index]
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        buffer = io.BytesIO()
        canvas = pdf_canvas.Canvas(buffer, pagesize=(width, height))
        canvas.setFont(FONT_NAME, size)
        baseline = height - y - size
        lines = visual.split("\n")
        if cover:
            widest = max(pdfmetrics.stringWidth(line, FONT_NAME, size) for line in lines)
            box_height = (size + 3) * len(lines) + 3
            canvas.setFillColor(colors.white)
            canvas.rect(x - 2, baseline - 3, widest + 4, box_height, fill=1, stroke=0)
        canvas.setFillColor(colors.black)
        for offset, line in enumerate(lines):
            canvas.drawString(x, baseline - offset * (size + 3), line)
        canvas.save()
        buffer.seek(0)
        overlay = PdfReader(buffer).pages[0]
        page.merge_page(overlay)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as handle:
        writer.write(handle)
    temp.replace(path)
    return f"added text to page(s) {', '.join(str(i + 1) for i in chosen)} of {path.name}"


def edit_pdf(path, args):
    from pypdf import PdfReader

    action = str(args.get("action") or "").strip().lower()
    reader = PdfReader(str(path))
    total = len(reader.pages)
    if action == "add_text":
        return _pdf_add_text(path, args)
    if action == "delete_pages":
        if not str(args.get("pages") or "").strip():
            raise DocumentError("pages is required, for example '2' or '1,3-4'")
        chosen = _page_indices(args.get("pages"), total)
        if not chosen:
            raise DocumentError(f"pages is out of range; this file has {total} page(s)")
        keep = [index for index in range(total) if index not in chosen]
        if not keep:
            raise DocumentError("cannot delete every page")
        _pdf_write([reader.pages[index] for index in keep], path)
        return f"deleted page(s) {', '.join(str(i + 1) for i in chosen)} from {path.name}"
    if action == "rotate":
        chosen = _page_indices(args.get("pages") or "all", total)
        degrees = _int(args.get("degrees"), 90)
        for index in chosen:
            reader.pages[index].rotate(degrees)
        _pdf_write(reader.pages, path)
        return f"rotated page(s) {', '.join(str(i + 1) for i in chosen)} by {degrees} degrees"
    if action == "merge":
        other_path = args.get("file_path")
        if not isinstance(other_path, Path) or not other_path.is_file():
            raise DocumentError("file is required and must be a PDF in the project folder")
        other = PdfReader(str(other_path))
        _pdf_write(list(reader.pages) + list(other.pages), path)
        return f"merged {len(other.pages)} page(s) from {other_path.name} into {path.name}"
    if action == "extract":
        output = args.get("output_path")
        if not isinstance(output, Path):
            raise DocumentError("output is required, for example extracted.pdf")
        if not str(args.get("pages") or "").strip():
            raise DocumentError("pages is required, for example '1-2'")
        chosen = _page_indices(args.get("pages"), total)
        if not chosen:
            raise DocumentError(f"pages is out of range; this file has {total} page(s)")
        output.parent.mkdir(parents=True, exist_ok=True)
        _pdf_write([reader.pages[index] for index in chosen], output)
        return f"saved page(s) {', '.join(str(i + 1) for i in chosen)} to {output.name}"
    raise DocumentError(
        "unknown action for PDF files; use add_text, delete_pages, rotate, merge or extract"
    )


def create_document(path, content, title=""):
    suffix = path.suffix.lower()
    if suffix not in (".docx", ".pptx", ".pdf"):
        raise DocumentError("supported formats: .docx, .pptx and .pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = content if isinstance(content, str) else ""
    title = str(title or "").strip()
    if suffix == ".docx":
        create_docx(path, content, title)
        return f"created Word file {path.name}"
    if suffix == ".pptx":
        summary = create_pptx(path, content, title)
        return f"{summary.replace('created', 'created PowerPoint file')} {path.name}"
    from . import pdf_builder

    pdf_builder.build_pdf(path, raw_spec=None, markdown=content, title=title, root=path.parent)
    return f"created PDF file {path.name}"


def read_document(path, pages=""):
    suffix = path.suffix.lower()
    if not path.is_file():
        raise DocumentError(f"file not found: {path.name}")
    if suffix == ".docx":
        return read_docx(path)
    if suffix == ".pptx":
        return read_pptx(path)
    if suffix == ".pdf":
        return read_pdf(path, str(pages or ""))
    raise DocumentError("supported formats: .docx, .pptx and .pdf")


def edit_document(path, args):
    suffix = path.suffix.lower()
    if not path.is_file():
        raise DocumentError(f"file not found: {path.name}")
    if suffix == ".docx":
        return edit_docx(path, args)
    if suffix == ".pptx":
        return edit_pptx(path, args)
    if suffix == ".pdf":
        return edit_pdf(path, args)
    raise DocumentError("supported formats: .docx, .pptx and .pdf")
