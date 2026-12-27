"""Turns files into text. Runs in a short-lived child process, so a hostile file can exhaust only that process."""
import io
import re
import resource


class Unreadable(Exception):
    pass


def extract(kind: str, data: bytes, max_pages: int) -> list[tuple[str, str]]:
    """[(location, text)]. The location is what a source reference shows."""
    stream = io.BytesIO(data)
    if kind == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(stream)
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable("This PDF is password-protected. Remove the password and upload it again.")
        if len(reader.pages) > max_pages:
            raise Unreadable(f"This PDF has more than {max_pages} pages. Split it and upload the parts.")
        return [(f"page {i}", p.extract_text() or "") for i, p in enumerate(reader.pages, 1)]
    if kind == "docx":
        from docx import Document as Docx
        from docx.table import Table
        parts, heading, lines = [], "start", []
        for block in Docx(stream).iter_inner_content():
            if isinstance(block, Table):
                lines += [" | ".join(c.text.strip() for c in row.cells) for row in block.rows]
            elif (block.style.name or "").startswith("Heading") and block.text.strip():
                parts.append((heading, "\n".join(lines)))
                heading, lines = f"section “{block.text.strip()[:80]}”", [block.text]
            else:
                lines.append(block.text)
        return parts + [(heading, "\n".join(lines))]
    if kind == "pptx":
        from pptx import Presentation
        out = []
        for i, slide in enumerate(Presentation(stream).slides, 1):
            text = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    text.append(shape.text_frame.text)
                if getattr(shape, "has_table", False) and shape.has_table:
                    text += [" | ".join(c.text for c in row.cells) for row in shape.table.rows]
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                text.append(slide.notes_slide.notes_text_frame.text)
            out.append((f"slide {i}", "\n".join(text)))
        return out
    if kind == "xlsx":
        from openpyxl import load_workbook
        out = []
        for sheet in load_workbook(stream, read_only=True, data_only=True).worksheets:
            rows, start = [], 1
            for n, row in enumerate(sheet.iter_rows(values_only=True, max_row=20000), 1):
                if any(c is not None for c in row):
                    rows.append(" | ".join("" if c is None else str(c) for c in row))
                if n % 40 == 0:
                    out.append((f"{sheet.title}, rows {start}–{n}", "\n".join(rows)))
                    rows, start = [], n + 1
            out.append((f"{sheet.title}, from row {start}", "\n".join(rows)))
        return out
    text = data.decode("utf-8", errors="replace")
    if kind == "md":
        parts = re.split(r"(?m)^(?=#{1,3} )", text)
        return [(f"section “{p.splitlines()[0].lstrip('# ')[:80]}”" if p.startswith("#") else "start", p) for p in parts if p.strip()]
    return [("", text)]


def child(pipe, kind, data, max_pages):
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    try:
        pipe.send(("ok", extract(kind, data, max_pages)))
    except Unreadable as e:
        pipe.send(("unreadable", str(e)))
    except Exception:
        pipe.send(("unreadable", "We couldn't read this file. It may be damaged. Export it again and retry."))
