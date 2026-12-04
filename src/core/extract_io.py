"""Format-tolerant multi-format file reader (.txt, .csv, .tsv, .docx, .pdf, .json, .md) and message splitter."""
import csv, hashlib, json, os, re, xml.etree.ElementTree as ET, zipfile


def content_hash(text):
    norm = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def extract_file_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = ET.fromstring(z.read("word/document.xml"))
            return "\n\n".join(
                "".join(p.itertext()).strip()
                for p in xml.iter()
                if p.tag.endswith("}p") and "".join(p.itertext()).strip()
            )
    if ext == ".pdf":
        try:
            import pypdf
            return "\n\n".join((p.extract_text() or "") for p in pypdf.PdfReader(path).pages).strip()
        except Exception:
            raw = open(path, "rb").read().decode("latin-1", errors="ignore")
            return "\n".join(re.findall(r"\(([^\(\)\\]{3,})\)", raw))
    if ext in (".csv", ".tsv"):
        sep = "\t" if ext == ".tsv" else ","
        with open(path, encoding="utf-8", errors="ignore", newline="") as f:
            rows = [r for r in csv.reader(f, delimiter=sep) if any(c.strip() for c in r)]
        if rows and any(h.lower().strip() in ("from", "sender", "message", "text") for h in rows[0]):
            rows = rows[1:]
        return "\n\n".join(" | ".join(c.strip() for c in r if c and c.strip()) for r in rows)
    if ext == ".json":
        data = json.load(open(path, encoding="utf-8"))
        if isinstance(data, list):
            return "\n\n".join(json.dumps(x, ensure_ascii=False) if isinstance(x, dict) else str(x) for x in data)
        if isinstance(data, dict) and isinstance(data.get("messages"), list):
            return "\n\n".join(json.dumps(x, ensure_ascii=False) for x in data["messages"])
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


_HEADER_RE = re.compile(
    r"^(?:#?\d+\s*[\|\.\)\-:]\s+|From\s*:|Message\s*#?\d+\s*:|\[\d+\]\s*)",
    re.IGNORECASE,
)


def segment_messages(raw_text):
    """Split arbitrary raw text into candidate message blocks without assuming a single layout."""
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    lines = text.split("\n")
    header_starts = [i for i, ln in enumerate(lines) if _HEADER_RE.match(ln.strip())]

    blocks = []
    if len(header_starts) >= 2:
        for pos, start in enumerate(header_starts):
            end = header_starts[pos + 1] if pos + 1 < len(header_starts) else len(lines)
            chunk = "\n".join(lines[start:end]).strip()
            if chunk:
                blocks.append(chunk)
    else:
        para_blocks = [b.strip() for b in re.split(r"\n\s*\n+", text) if b.strip()]
        if len(para_blocks) >= 2:
            blocks = para_blocks
        else:
            non_empty = [ln.strip() for ln in lines if ln.strip()]
            blocks = non_empty if len(non_empty) >= 4 else [text]

    return [
        {"seg_id": i + 1, "raw_text": b, "hash": content_hash(b)}
        for i, b in enumerate(blocks)
    ]
