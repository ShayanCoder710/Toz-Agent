import json
import math
import os
import re
from pathlib import Path

from .documents import (
    DocumentError,
    FONT_NAME,
    MONO_NAME,
    _ensure_fonts,
    _int,
    _plain,
    _visual,
    has_rtl,
    parse_blocks,
)


class PdfError(DocumentError):
    pass


PAGE_SIZES = {"a4": "A4", "letter": "LETTER", "legal": "LEGAL", "a3": "A3", "a5": "A5"}
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
BLOCK_TYPES = (
    "heading",
    "text",
    "bullets",
    "numbers",
    "table",
    "image",
    "quote",
    "code",
    "spacer",
    "page_break",
)
MAX_PAGES = 100
MAX_BLOCKS = 400
MAX_TABLE_COLS = 10
MAX_TABLE_ROWS = 200
MAX_ITEMS = 100
MAX_TEXT = 20000


def _hex(value, default, field):
    raw = str(value or "").strip()
    if not raw:
        return default
    if not HEX_RE.match(raw):
        raise PdfError(f"{field} must be a hex color like #b45309")
    return raw.lower()


def _number(value, default, low, high, field):
    if value in (None, ""):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise PdfError(f"{field} must be a number")
    if not math.isfinite(number) or number < low or number > high:
        raise PdfError(f"{field} must be between {low} and {high}")
    return number


def _text(value, where, required=True, limit=MAX_TEXT):
    text = str(value if value is not None else "").strip()
    if required and not text:
        raise PdfError(f"{where}: text is required")
    if len(text) > limit:
        raise PdfError(f"{where}: text is too long; max is {limit} characters")
    return text


def _items(value, where):
    if not isinstance(value, list) or not value:
        raise PdfError(f"{where}: items must be a non-empty list of strings")
    if len(value) > MAX_ITEMS:
        raise PdfError(f"{where}: too many items; max is {MAX_ITEMS}")
    result = []
    for item in value:
        if isinstance(item, (dict, list)):
            raise PdfError(f"{where}: each item must be text")
        text = _text(item, where, limit=4000)
        result.append(text)
    return result


def _resolve_image(root, raw, where):
    raw_text = str(raw or "").strip()
    if not raw_text:
        raise PdfError(f"{where}: image path is required")
    if root is None:
        raise PdfError(f"{where}: image path needs a project folder")
    root_path = Path(root).resolve()
    candidate = Path(os.path.expanduser(raw_text))
    if not candidate.is_absolute():
        candidate = root_path / candidate
    resolved = candidate.resolve()
    if resolved != root_path and root_path not in resolved.parents:
        raise PdfError(f"{where}: image is outside the project folder: {raw_text}")
    if not resolved.is_file():
        raise PdfError(f"{where}: image not found: {raw_text}")
    if resolved.suffix.lower() not in IMAGE_TYPES:
        raise PdfError(f"{where}: supported images are png, jpg, gif and webp")
    return str(resolved)


def _normalize_table(block, where):
    header = block.get("header")
    rows = block.get("rows")
    if header is None and rows is None:
        raise PdfError(f"{where}: table needs rows (and optional header)")
    norm_header = None
    if header is not None:
        if not isinstance(header, list) or not header:
            raise PdfError(f"{where}: header must be a non-empty list")
        norm_header = [str(cell if cell is not None else "").strip() for cell in header]
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise PdfError(f"{where}: rows must be a list of rows")
    if len(rows) > MAX_TABLE_ROWS:
        raise PdfError(f"{where}: too many table rows; max is {MAX_TABLE_ROWS}")
    norm_rows = []
    for row in rows:
        if not isinstance(row, list):
            raise PdfError(f"{where}: each table row must be a list")
        norm_rows.append([str(cell if cell is not None else "").strip() for cell in row])
    if not norm_header and not norm_rows:
        raise PdfError(f"{where}: table has no cells")
    cols = max([len(row) for row in norm_rows] + ([len(norm_header)] if norm_header else [0]))
    if cols == 0 or cols > MAX_TABLE_COLS:
        raise PdfError(f"{where}: table must have 1 to {MAX_TABLE_COLS} columns")
    widths = block.get("widths")
    norm_widths = None
    if widths is not None:
        if not isinstance(widths, list) or len(widths) != cols:
            raise PdfError(f"{where}: widths must have {cols} numbers")
        values = []
        for width in widths:
            try:
                number = float(width)
            except (TypeError, ValueError):
                raise PdfError(f"{where}: widths must be numbers")
            if number <= 0:
                raise PdfError(f"{where}: widths must be positive")
            values.append(number)
        total = sum(values)
        norm_widths = [value / total for value in values]
    return {
        "type": "table",
        "header": norm_header,
        "rows": norm_rows,
        "widths": norm_widths,
        "caption": _text(block.get("caption"), where, required=False, limit=500),
    }


def _normalize_block(raw, root, where):
    if not isinstance(raw, dict):
        raise PdfError(f"{where}: each block must be an object")
    kind = str(raw.get("type") or "").strip().lower()
    if kind not in BLOCK_TYPES:
        raise PdfError(f"{where}: unknown block type '{kind}'; use {', '.join(BLOCK_TYPES)}")
    if kind == "heading":
        level = _int(raw.get("level"), 1)
        if level < 1 or level > 4:
            raise PdfError(f"{where}: heading level must be 1 to 4")
        return {"type": "heading", "level": level, "text": _text(raw.get("text"), where)}
    if kind == "text" or kind == "quote":
        return {"type": kind, "text": _text(raw.get("text"), where)}
    if kind in ("bullets", "numbers"):
        return {"type": kind, "items": _items(raw.get("items"), where)}
    if kind == "table":
        return _normalize_table(raw, where)
    if kind == "image":
        return {
            "type": "image",
            "path": _resolve_image(root, raw.get("path"), where),
            "width": _number(raw.get("width"), 0, 0, 2000, f"{where} width"),
            "height": _number(raw.get("height"), 0, 0, 2000, f"{where} height"),
            "caption": _text(raw.get("caption"), where, required=False, limit=500),
            "align": str(raw.get("align") or "center").strip().lower()
            if str(raw.get("align") or "center").strip().lower() in ("left", "center", "right")
            else "center",
        }
    if kind == "code":
        return {"type": "code", "text": _text(raw.get("text"), where)}
    if kind == "spacer":
        return {"type": "spacer", "height": _number(raw.get("height"), 12, 0, 120, f"{where} height")}
    return {"type": "page_break"}


def _normalize_cover(value):
    if not isinstance(value, dict):
        return None
    cover = {
        "title": _text(value.get("title"), "cover", required=False, limit=300),
        "subtitle": _text(value.get("subtitle"), "cover", required=False, limit=500),
        "author": _text(value.get("author"), "cover", required=False, limit=200),
        "date": _text(value.get("date"), "cover", required=False, limit=100),
        "meta": [],
    }
    meta = value.get("meta")
    if meta is not None:
        cover["meta"] = _items(meta, "cover")
    if not any([cover["title"], cover["subtitle"], cover["author"], cover["date"], cover["meta"]]):
        raise PdfError("cover must have title, subtitle, author, date or meta")
    return cover


def spec_from_markdown(markdown, title=""):
    blocks = []
    bullets = []
    numbers = []

    def flush_lists():
        nonlocal bullets, numbers
        if bullets:
            blocks.append({"type": "bullets", "items": bullets})
            bullets = []
        if numbers:
            blocks.append({"type": "numbers", "items": numbers})
            numbers = []

    for kind, value in parse_blocks(markdown or ""):
        if kind == "bullet":
            if numbers:
                flush_lists()
            bullets.append(_plain(value))
            continue
        if kind == "number":
            if bullets:
                flush_lists()
            numbers.append(_plain(value))
            continue
        flush_lists()
        if kind.startswith("h"):
            level = min(4, max(1, _int(kind[1:], 1)))
            blocks.append({"type": "heading", "level": level, "text": _plain(value)})
        elif kind == "code":
            blocks.append({"type": "code", "text": value})
        elif kind == "table":
            rows = [[_plain(cell) for cell in row] for row in value]
            table = {"type": "table", "rows": rows[1:] if len(rows) > 1 else rows}
            if len(rows) > 1:
                table["header"] = rows[0]
            blocks.append(table)
        else:
            blocks.append({"type": "text", "text": _plain(value)})
    flush_lists()
    spec = {"blocks": blocks}
    if title:
        spec["title"] = title
    return spec


def normalize_spec(raw_spec=None, markdown="", title="", root=None):
    if isinstance(raw_spec, str):
        raw_spec = raw_spec.strip()
        if raw_spec:
            try:
                raw_spec = json.loads(raw_spec)
            except ValueError:
                raise PdfError("spec is not valid JSON")
        else:
            raw_spec = None
    if raw_spec is None or raw_spec == {}:
        if not str(markdown or "").strip():
            raise PdfError("provide a spec object or markdown content")
        raw_spec = spec_from_markdown(markdown, title)
    if not isinstance(raw_spec, dict):
        raise PdfError("spec must be a JSON object")
    spec_title = _text(raw_spec.get("title") or title, "title", required=False, limit=300)
    author = _text(raw_spec.get("author"), "author", required=False, limit=200)
    language = str(raw_spec.get("language") or "auto").strip().lower()
    if language not in ("auto", "fa", "en"):
        raise PdfError("language must be auto, fa or en")
    page = raw_spec.get("page") if isinstance(raw_spec.get("page"), dict) else {}
    size_key = str(page.get("size") or "A4").strip().lower()
    if size_key not in PAGE_SIZES:
        raise PdfError("page.size must be A4, Letter, Legal, A3 or A5")
    orientation = str(page.get("orientation") or "portrait").strip().lower()
    if orientation not in ("portrait", "landscape"):
        raise PdfError("page.orientation must be portrait or landscape")
    margin_mm = _number(page.get("margin_mm"), 20, 10, 40, "page.margin_mm")
    theme = raw_spec.get("theme") if isinstance(raw_spec.get("theme"), dict) else {}
    accent = _hex(theme.get("accent"), "#b45309", "theme.accent")
    heading_color = _hex(theme.get("heading_color"), "#111827", "theme.heading_color")
    font_size = _number(theme.get("font_size"), 11, 8, 16, "theme.font_size")
    footer = _text(raw_spec.get("footer"), "footer", required=False, limit=200)
    cover = _normalize_cover(raw_spec.get("cover"))
    raw_pages = raw_spec.get("pages")
    if raw_pages is None and isinstance(raw_spec.get("blocks"), list):
        raw_pages = [{"blocks": raw_spec.get("blocks")}]
    if not isinstance(raw_pages, list) or not raw_pages:
        raise PdfError("spec needs at least one page: use pages [{blocks: [...]}] or blocks [...]")
    if len(raw_pages) > MAX_PAGES:
        raise PdfError(f"too many pages; max is {MAX_PAGES}")
    pages = []
    total = 0
    has_text = bool(cover and (cover["title"] or cover["subtitle"] or cover["meta"]))
    for page_index, raw_page in enumerate(raw_pages):
        if not isinstance(raw_page, dict):
            raise PdfError(f"page {page_index + 1} must be an object")
        raw_blocks = raw_page.get("blocks")
        if not isinstance(raw_blocks, list) or not raw_blocks:
            raise PdfError(f"page {page_index + 1} needs a blocks list")
        blocks = []
        for block_index, raw_block in enumerate(raw_blocks):
            where = f"page {page_index + 1} block {block_index + 1}"
            block = _normalize_block(raw_block, root, where)
            if block["type"] in ("heading", "text", "bullets", "numbers", "quote", "code"):
                has_text = True
            elif block["type"] == "table":
                has_text = True
            blocks.append(block)
            total += 1
            if total > MAX_BLOCKS:
                raise PdfError(f"too many blocks; max is {MAX_BLOCKS}")
        pages.append({"blocks": blocks})
    return {
        "title": spec_title,
        "author": author,
        "language": language,
        "page": {
            "size": PAGE_SIZES[size_key],
            "orientation": orientation,
            "margin_mm": margin_mm,
        },
        "theme": {
            "accent": accent,
            "heading_color": heading_color,
            "font_size": font_size,
        },
        "footer": footer,
        "cover": cover,
        "pages": pages,
        "has_text": has_text,
        "expected_pages": len(pages) + (1 if cover else 0),
    }


def _markup(text):
    from xml.sax.saxutils import escape

    return escape(_visual(str(text or ""))).replace("\n", "<br/>")


def _style(style, text, rtl_right, ltr_left, suffix):
    rtl = has_rtl(text)
    alignment = rtl_right if rtl else ltr_left
    return style.clone(style.name + suffix, alignment=alignment), rtl


def _pdf_styles(spec):
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle

    size = spec["theme"]["font_size"]
    accent = spec["theme"]["accent"]
    heading_color = spec["theme"]["heading_color"]
    base = ParagraphStyle(
        "body",
        fontName=FONT_NAME,
        fontSize=size,
        leading=round(size * 1.7, 1),
        spaceAfter=7,
        textColor="#1f2937",
        alignment=TA_LEFT,
    )
    styles = {
        "body": base,
        "title": ParagraphStyle("doc_title", parent=base, fontSize=22, leading=30, spaceAfter=10, textColor=heading_color),
        "cover_title": ParagraphStyle("cover_title", parent=base, fontSize=30, leading=40, spaceAfter=12, textColor=heading_color),
        "cover_subtitle": ParagraphStyle("cover_subtitle", parent=base, fontSize=15, leading=24, spaceAfter=12, textColor="#4b5563"),
        "cover_meta": ParagraphStyle("cover_meta", parent=base, fontSize=11, leading=19, spaceAfter=4, textColor="#6b7280"),
        "h1": ParagraphStyle("h1", parent=base, fontSize=round(size * 1.65, 1), leading=round(size * 2.2, 1), spaceBefore=12, spaceAfter=8, textColor=heading_color),
        "h2": ParagraphStyle("h2", parent=base, fontSize=round(size * 1.38, 1), leading=round(size * 1.9, 1), spaceBefore=10, spaceAfter=6, textColor=heading_color),
        "h3": ParagraphStyle("h3", parent=base, fontSize=round(size * 1.18, 1), leading=round(size * 1.75, 1), spaceBefore=8, spaceAfter=5, textColor=accent),
        "h4": ParagraphStyle("h4", parent=base, fontSize=size, leading=round(size * 1.7, 1), spaceBefore=6, spaceAfter=4, textColor=accent),
        "quote": ParagraphStyle("quote", parent=base, textColor="#4b5563", spaceBefore=4, spaceAfter=10),
        "caption": ParagraphStyle("caption", parent=base, fontSize=max(8.5, size - 2), leading=max(12.0, size * 1.4), spaceBefore=3, spaceAfter=8, textColor="#6b7280"),
        "code": ParagraphStyle("code", parent=base, fontName=MONO_NAME, fontSize=max(8.0, size - 2.5), leading=max(11.0, size * 1.35), spaceBefore=2, spaceAfter=8, textColor="#111827"),
        "cell": ParagraphStyle("cell", parent=base, fontSize=max(8.5, size - 1.5), leading=max(12.0, size * 1.45), spaceAfter=0),
        "cell_header": ParagraphStyle("cell_header", parent=base, fontSize=max(8.5, size - 1.5), leading=max(12.0, size * 1.45), spaceAfter=0, textColor="#ffffff"),
        "bullet": ParagraphStyle("bullet", parent=base, leftIndent=16, bulletIndent=4, spaceAfter=4),
        "bullet_rtl": ParagraphStyle("bullet_rtl", parent=base, rightIndent=16, spaceAfter=4),
        "number": ParagraphStyle("number", parent=base, leftIndent=18, spaceAfter=4),
        "number_rtl": ParagraphStyle("number_rtl", parent=base, rightIndent=18, spaceAfter=4),
    }
    return styles, TA_RIGHT, TA_LEFT, TA_CENTER


def _image_flowable(block, content_width, content_height):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether

    path = block["path"]
    try:
        reader = ImageReader(path)
        natural_width, natural_height = reader.getSize()
    except Exception as exc:
        raise PdfError(f"could not read image {Path(path).name}: {exc}")
    if not natural_width or not natural_height:
        raise PdfError(f"image has no size: {Path(path).name}")
    width = block["width"] or min(float(natural_width), content_width)
    width = min(width, content_width)
    if block["height"]:
        height = block["height"]
    else:
        height = width * float(natural_height) / float(natural_width)
    if height > content_height * 0.9:
        height = content_height * 0.9
        width = height * float(natural_width) / float(natural_height)
    image = Image(path, width=width, height=height)
    image.hAlign = {"left": "LEFT", "center": "CENTER", "right": "RIGHT"}[block["align"]]
    return image


def _render_blocks(blocks, spec, styles, rtl_right, ltr_left, ta_center, content_width, content_height):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (
        KeepTogether,
        PageBreak,
        Paragraph,
        Preformatted,
        Spacer,
        Table,
        TableStyle,
    )

    accent = colors.HexColor(spec["theme"]["accent"])
    line_color = colors.HexColor("#cbd5e1")
    zebra = colors.HexColor("#f8fafc")
    story = []
    for block in blocks:
        kind = block["type"]
        if kind == "heading":
            level = block["level"]
            style, _ = _style(styles[f"h{level}"], block["text"], rtl_right, ltr_left, f"_{level}")
            story.append(Paragraph(_markup(block["text"]), style))
        elif kind == "text":
            style, _ = _style(styles["body"], block["text"], rtl_right, ltr_left, "_body")
            story.append(Paragraph(_markup(block["text"]), style))
        elif kind == "quote":
            style, rtl = _style(styles["quote"], block["text"], rtl_right, ltr_left, "_quote")
            if rtl:
                style = style.clone("quote_rtl", rightIndent=14, borderPadding=0)
            else:
                style = style.clone("quote_ltr", leftIndent=14)
            story.append(Paragraph(_markup(block["text"]), style))
        elif kind == "bullets":
            for item in block["items"]:
                if has_rtl(item):
                    style, _ = _style(styles["bullet_rtl"], item, rtl_right, ltr_left, "_brtl")
                    story.append(Paragraph(_markup("• " + item), style))
                else:
                    style, _ = _style(styles["bullet"], item, rtl_right, ltr_left, "_bltr")
                    story.append(Paragraph(_markup(item), style, bulletText="•"))
            story.append(Spacer(1, 3))
        elif kind == "numbers":
            for index, item in enumerate(block["items"], start=1):
                if has_rtl(item):
                    style, _ = _style(styles["number_rtl"], item, rtl_right, ltr_left, "_nrtl")
                    story.append(Paragraph(_markup(f"{index}. {item}"), style))
                else:
                    style, _ = _style(styles["number"], item, rtl_right, ltr_left, "_nltr")
                    story.append(Paragraph(_markup(item), style, bulletText=f"{index}."))
            story.append(Spacer(1, 3))
        elif kind == "code":
            lines = []
            for line in block["text"].split("\n"):
                while len(line) > 95:
                    lines.append(line[:95])
                    line = line[95:]
                lines.append(line)
            story.append(Preformatted("\n".join(lines), styles["code"]))
        elif kind == "spacer":
            story.append(Spacer(1, block["height"]))
        elif kind == "page_break":
            story.append(PageBreak())
        elif kind == "image":
            image = _image_flowable(block, content_width, content_height)
            if block["caption"]:
                caption_style, _ = _style(styles["caption"], block["caption"], rtl_right, ltr_left, "_cap")
                story.append(
                    KeepTogether([image, Spacer(1, 4), Paragraph(_markup(block["caption"]), caption_style)])
                )
            else:
                story.append(image)
        elif kind == "table":
            header = block["header"]
            rows = block["rows"]
            cols = max(
                [len(row) for row in rows] + ([len(header)] if header else [0])
            )
            data = []
            if header:
                cells = []
                for cell in header + [""] * (cols - len(header)):
                    style, _ = _style(styles["cell_header"], cell, rtl_right, ltr_left, "_th")
                    cells.append(Paragraph(_markup(cell), style))
                data.append(cells)
            for row in rows:
                cells = []
                for cell in row + [""] * (cols - len(row)):
                    style, _ = _style(styles["cell"], cell, rtl_right, ltr_left, "_td")
                    cells.append(Paragraph(_markup(cell), style))
                data.append(cells)
            widths = block["widths"] or [1.0 / cols] * cols
            table = Table(
                data,
                colWidths=[content_width * width for width in widths],
                repeatRows=1 if header else 0,
            )
            commands = [
                ("GRID", (0, 0), (-1, -1), 0.5, line_color),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
            if header:
                commands.append(("BACKGROUND", (0, 0), (-1, 0), accent))
                commands.append(("TEXTCOLOR", (0, 0), (-1, 0), colors.white))
            start = 1 if header else 0
            for row_index in range(start, len(data)):
                if (row_index - start) % 2 == 1:
                    commands.append(("BACKGROUND", (0, row_index), (-1, row_index), zebra))
            table.setStyle(TableStyle(commands))
            story.append(Spacer(1, 2))
            story.append(table)
            if block["caption"]:
                caption_style, _ = _style(styles["caption"], block["caption"], rtl_right, ltr_left, "_tcap")
                story.append(Paragraph(_markup(block["caption"]), caption_style))
            else:
                story.append(Spacer(1, 8))
    return story


def _cover_story(cover, spec, styles, rtl_right, ltr_left, content_height):
    from reportlab.lib import colors
    from reportlab.platypus import HRFlowable, PageBreak, Paragraph, Spacer

    accent = colors.HexColor(spec["theme"]["accent"])
    rtl = has_rtl(" ".join([cover["title"], cover["subtitle"]] + cover["meta"]))
    story = [Spacer(1, content_height * 0.24)]
    if cover["title"]:
        style, _ = _style(styles["cover_title"], cover["title"], rtl_right, ltr_left, "_ct")
        story.append(Paragraph(_markup(cover["title"]), style))
        story.append(
            HRFlowable(
                width="28%",
                thickness=2.5,
                color=accent,
                spaceBefore=2,
                spaceAfter=14,
                hAlign="RIGHT" if rtl else "LEFT",
            )
        )
    if cover["subtitle"]:
        style, _ = _style(styles["cover_subtitle"], cover["subtitle"], rtl_right, ltr_left, "_cs")
        story.append(Paragraph(_markup(cover["subtitle"]), style))
    story.append(Spacer(1, 16))
    meta_lines = []
    if cover["author"]:
        meta_lines.append(cover["author"])
    if cover["date"]:
        meta_lines.append(cover["date"])
    meta_lines.extend(cover["meta"])
    for line in meta_lines:
        style, _ = _style(styles["cover_meta"], line, rtl_right, ltr_left, "_cm")
        story.append(Paragraph(_markup(line), style))
    story.append(PageBreak())
    return story


def validate_pdf(path, expect_pages=None, expect_text=True):
    from pypdf import PdfReader

    path = Path(path)
    if not path.is_file() or path.stat().st_size < 400:
        raise PdfError("validation failed: PDF file is missing or too small")
    with open(path, "rb") as handle:
        head = handle.read(5)
    if head != b"%PDF-":
        raise PdfError("validation failed: file is not a PDF")
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise PdfError("validation failed: PDF is encrypted")
        pages = len(reader.pages)
    except PdfError:
        raise
    except Exception as exc:
        raise PdfError(f"validation failed: PDF cannot be opened ({exc})")
    if pages < 1:
        raise PdfError("validation failed: PDF has no pages")
    if expect_pages and pages < expect_pages:
        raise PdfError(f"validation failed: expected at least {expect_pages} page(s), got {pages}")
    text_chars = 0
    for index in range(min(pages, 50)):
        try:
            text_chars += len((reader.pages[index].extract_text() or "").strip())
        except Exception:
            continue
    if expect_text and text_chars == 0:
        raise PdfError("validation failed: PDF has no extractable text")
    warnings = []
    if expect_pages and pages > expect_pages:
        warnings.append(f"content overflowed to {pages} pages")
    return {
        "pages": pages,
        "text_chars": text_chars,
        "bytes": path.stat().st_size,
        "warnings": warnings,
    }


def build_pdf(path, raw_spec=None, markdown="", title="", root=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, A4, A5, LEGAL, LETTER
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, SimpleDocTemplate

    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise PdfError("PDF path must end with .pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    root_path = Path(root).resolve() if root is not None else path.parent.resolve()
    spec = normalize_spec(raw_spec, markdown=markdown, title=title, root=root_path)
    _ensure_fonts()
    sizes = {"A4": A4, "LETTER": LETTER, "LEGAL": LEGAL, "A3": A3, "A5": A5}
    page_size = sizes[spec["page"]["size"]]
    if spec["page"]["orientation"] == "landscape":
        page_size = (page_size[1], page_size[0])
    margin = spec["page"]["margin_mm"] * mm
    content_width = page_size[0] - 2 * margin
    content_height = page_size[1] - 2 * margin
    if content_width < 100 or content_height < 100:
        raise PdfError("page margins are too large for this page size")
    styles, rtl_right, ltr_left, ta_center = _pdf_styles(spec)
    story = []
    if spec["cover"]:
        story.extend(
            _cover_story(spec["cover"], spec, styles, rtl_right, ltr_left, content_height)
        )
    for index, page in enumerate(spec["pages"]):
        story.extend(
            _render_blocks(
                page["blocks"],
                spec,
                styles,
                rtl_right,
                ltr_left,
                ta_center,
                content_width,
                content_height,
            )
        )
        if index < len(spec["pages"]) - 1:
            story.append(PageBreak())
    footer = spec["footer"]
    footer_rtl = has_rtl(footer)
    footer_color = colors.HexColor("#6b7280")

    def paint_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 8.5)
        canvas.setFillColor(footer_color)
        bottom = doc.bottomMargin
        y = max(10, bottom / 2 - 2)
        canvas.drawCentredString(doc.pagesize[0] / 2, y, str(doc.page))
        if footer:
            text = _visual(footer)
            if footer_rtl:
                canvas.drawRightString(doc.pagesize[0] - doc.leftMargin, y, text)
            else:
                canvas.drawString(doc.leftMargin, y, text)
        canvas.restoreState()

    temp = path.with_name(path.name + ".tmp")
    if temp.exists():
        try:
            temp.unlink()
        except OSError:
            pass
    try:
        doc = SimpleDocTemplate(
            str(temp),
            pagesize=page_size,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=margin,
            bottomMargin=margin,
            title=spec["title"],
            author=spec["author"],
            creator="Toz PDF Builder",
        )
        doc.build(story, onFirstPage=paint_footer, onLaterPages=paint_footer)
        info = validate_pdf(
            temp,
            expect_pages=spec["expected_pages"],
            expect_text=spec["has_text"],
        )
        os.replace(temp, path)
    except PdfError:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
        raise
    except Exception as exc:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
        raise PdfError(f"could not build PDF: {exc}")
    return {
        "path": str(path),
        "title": spec["title"],
        "pages": info["pages"],
        "bytes": info["bytes"],
        "text_chars": info["text_chars"],
        "warnings": info["warnings"],
        "expected_pages": spec["expected_pages"],
    }
