"""Zero-dependency PDF 1.4 generator for exporting the Final Relief Operations Plan & Audit Trace."""


def _pdf_escape(text):
    # Normalize Unicode punctuation/arrows/checkmarks to clean WinAnsi/ASCII equivalents for Type1 Helvetica
    repl = {
        "—": "-", "–": "-", "→": "->", "←": "<-", "·": "|", "•": "*",
        "✓": "[PASS]", "✗": "[FAIL]", "“": '"', "”": '"', "’": "'", "‘": "'",
        "×": "x", "≥": ">=", "≤": "<=",
    }
    s = str(text or "")
    for k, v in repl.items():
        s = s.replace(k, v)
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_line(line, max_chars=96):
    if len(line) <= max_chars:
        return [line]
    indent = len(line) - len(line.lstrip(" "))
    prefix = " " * min(indent + 2, 16)
    out = []
    cur = line
    while len(cur) > max_chars:
        cut = cur.rfind(" ", 0, max_chars)
        if cut <= indent:
            cut = max_chars
        out.append(cur[:cut])
        cur = prefix + cur[cut:].lstrip(" ")
    if cur:
        out.append(cur)
    return out


def build_plan_pdf_bytes(text_content, title="Flood Relief Operations Plan & Audit Trace"):
    """Render `text_content` into a clean multi-page Letter PDF (612 x 792 pt) with Emerald header."""
    raw_lines = (text_content or "").splitlines()
    wrapped = []
    for ln in raw_lines:
        if set(ln.strip()) in ({"="}, {"-"}) and len(ln.strip()) > 20:
            wrapped.append(("RULE", ""))
            continue
        for w in _wrap_line(ln, 96):
            is_bold = w.startswith("[") or w.startswith("RELIEF ") or w.startswith("SECTION ") or w.startswith("FIVE ") or w.startswith("OPEN ") or w.startswith("  CUMULATIVE")
            wrapped.append(("BOLD" if is_bold else "REG", w))

    lines_per_page = 52
    pages = [wrapped[i:i + lines_per_page] for i in range(0, max(1, len(wrapped)), lines_per_page)]

    objects = []  # 1-indexed PDF objects

    def add_obj(body_bytes):
        objects.append(body_bytes)
        return len(objects)

    font_reg_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>")
    font_sans_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids = []
    content_ids = []

    for p_idx, p_lines in enumerate(pages):
        cmds = [
            # Emerald header bar (#04724D -> 0.016, 0.447, 0.302)
            "0.016 0.447 0.302 rg",
            "36 736 540 32 re f",
            "1 1 1 rg",
            f"BT /F3 12 Tf 46 748 Td ({_pdf_escape(title)}) Tj ET",
            f"BT /F1 8.5 Tf 470 748 Td (Page {p_idx + 1} of {len(pages)}) Tj ET",
            "0 0 0 rg",
        ]
        y = 718
        for kind, txt in p_lines:
            if kind == "RULE":
                cmds.append("0.72 0.85 0.85 RG 0.6 w 36 " + f"{y + 3} m 576 {y + 3} l S")
                y -= 8
                continue
            font_ref = "/F2" if kind == "BOLD" else "/F1"
            fsize = "8.4" if kind == "BOLD" else "8.0"
            if kind == "BOLD":
                cmds.append("0.016 0.35 0.24 rg")
            else:
                cmds.append("0.1 0.14 0.16 rg")
            cmds.append(f"BT {font_ref} {fsize} Tf 36 {y} Td ({_pdf_escape(txt)}) Tj ET")
            y -= 12.5

        stream_bytes = "\n".join(cmds).encode("latin-1")
        cid = add_obj(b"<< /Length " + str(len(stream_bytes)).encode("ascii") + b" >>\nstream\n" + stream_bytes + b"\nendstream")
        content_ids.append(cid)

    pages_tree_id = len(objects) + len(pages) + 1
    for cid in content_ids:
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_tree_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R /F3 {font_sans_id} 0 R >> >> "
            f"/Contents {cid} 0 R >>".encode("ascii")
        )
        page_ids.append(pid)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    actual_pages_id = add_obj(f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii"))
    assert actual_pages_id == pages_tree_id
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_tree_id} 0 R >>".encode("ascii"))

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)
