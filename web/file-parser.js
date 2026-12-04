/* Offline Multi-Format Message Parser (Zero External Dependencies)
   Supports: .txt, .md, .eml, .csv, .json, .pdf (text + FlateDecode), .docx (ZIP + XML) */

window.ReliefFileParser = (() => {
  const ACCEPTED_EXTS = [".txt", ".pdf", ".docx", ".csv", ".json", ".md", ".eml"];

  async function inflateBytes(bytes, format = "deflate") {
    if (typeof DecompressionStream === "undefined") {
      throw new Error("Browser does not support native DecompressionStream.");
    }
    const ds = new DecompressionStream(format);
    const writer = ds.writable.getWriter();
    writer.write(bytes);
    writer.close();
    const out = await new Response(ds.readable).arrayBuffer();
    return new Uint8Array(out);
  }

  // ---------- PDF TEXT EXTRACTOR (Uncompressed + FlateDecode) ----------
  function decodePdfLiteralString(str) {
    let out = "";
    for (let i = 0; i < str.length; i++) {
      const ch = str[i];
      if (ch === "\\" && i + 1 < str.length) {
        const next = str[++i];
        if (next === "n") out += "\n";
        else if (next === "r") out += "\r";
        else if (next === "t") out += "\t";
        else if (next === "b") out += "\b";
        else if (next === "f") out += "\f";
        else if (next === "(" || next === ")" || next === "\\") out += next;
        else if (/[0-7]/.test(next)) {
          let oct = next;
          if (i + 1 < str.length && /[0-7]/.test(str[i + 1])) oct += str[++i];
          if (i + 1 < str.length && /[0-7]/.test(str[i + 1])) oct += str[++i];
          out += String.fromCharCode(parseInt(oct, 8));
        } else {
          out += next;
        }
      } else {
        out += ch;
      }
    }
    return out;
  }

  function decodePdfHexString(hex) {
    const clean = hex.replace(/\s+/g, "");
    if (!clean) return "";
    const bytes = [];
    for (let i = 0; i < clean.length; i += 2) {
      bytes.push(parseInt(clean.slice(i, i + 2).padEnd(2, "0"), 16));
    }
    // UTF-16BE BOM
    if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
      let s = "";
      for (let i = 2; i + 1 < bytes.length; i += 2) {
        s += String.fromCharCode((bytes[i] << 8) | bytes[i + 1]);
      }
      return s;
    }
    return bytes.map((b) => (b >= 32 && b <= 126 ? String.fromCharCode(b) : " ")).join("");
  }

  function extractTextFromPdfContent(contentStr) {
    const chunks = [];
    const btBlocks = contentStr.match(/BT[\s\S]*?ET/g) || [contentStr];
    for (const block of btBlocks) {
      const lineParts = [];
      // Match TJ arrays [...] TJ or single (...) Tj or <...> Tj
      const tokenRe = /\[([\s\S]*?)\]\s*TJ|\((?:\\.|[^\\)])*\)\s*Tj|<([0-9A-Fa-f\s]+)>\s*Tj/g;
      let m;
      while ((m = tokenRe.exec(block)) !== null) {
        if (m[1] !== undefined) {
          const innerRe = /\((?:\\.|[^\\)])*\)|<([0-9A-Fa-f\s]+)>/g;
          let im;
          while ((im = innerRe.exec(m[1])) !== null) {
            if (im[0].startsWith("(")) {
              lineParts.push(decodePdfLiteralString(im[0].slice(1, -1)));
            } else if (im[1]) {
              lineParts.push(decodePdfHexString(im[1]));
            }
          }
        } else if (m[2] !== undefined) {
          lineParts.push(decodePdfHexString(m[2]));
        } else {
          const lit = m[0].slice(1, m[0].lastIndexOf(")"));
          lineParts.push(decodePdfLiteralString(lit));
        }
      }
      const joined = lineParts.join("").replace(/[ \t]+/g, " ").trim();
      if (joined) chunks.push(joined);
    }
    return chunks.join("\n");
  }

  async function parsePdf(arrayBuffer) {
    const bytes = new Uint8Array(arrayBuffer);
    const latin1 = new TextDecoder("latin1").decode(bytes);
    const extracted = [];

    // 1. Scan streams (decompress FlateDecode when present)
    let pos = 0;
    while (pos < latin1.length) {
      const streamIdx = latin1.indexOf("stream", pos);
      if (streamIdx === -1) break;

      const headerStart = Math.max(0, streamIdx - 320);
      const dictSnippet = latin1.slice(headerStart, streamIdx);
      let dataStart = streamIdx + 6;
      if (latin1[dataStart] === "\r" && latin1[dataStart + 1] === "\n") dataStart += 2;
      else if (latin1[dataStart] === "\n" || latin1[dataStart] === "\r") dataStart += 1;

      const endIdx = latin1.indexOf("endstream", dataStart);
      if (endIdx === -1) break;

      let dataEnd = endIdx;
      while (dataEnd > dataStart && (bytes[dataEnd - 1] === 10 || bytes[dataEnd - 1] === 13)) {
        dataEnd--;
      }

      const rawSlice = bytes.slice(dataStart, dataEnd);
      const isFlate = /\/FlateDecode/.test(dictSnippet);
      const isImage = /\/Subtype\s*\/Image/.test(dictSnippet);

      if (!isImage && rawSlice.length > 0 && rawSlice.length < 5_000_000) {
        let decodedStr = "";
        if (isFlate) {
          try {
            const inflated = await inflateBytes(rawSlice, "deflate");
            decodedStr = new TextDecoder("latin1").decode(inflated);
          } catch {
            try {
              const inflated = await inflateBytes(rawSlice, "deflate-raw");
              decodedStr = new TextDecoder("latin1").decode(inflated);
            } catch {
              decodedStr = "";
            }
          }
        } else {
          decodedStr = latin1.slice(dataStart, dataEnd);
        }

        if (decodedStr && (decodedStr.includes("Tj") || decodedStr.includes("TJ"))) {
          const text = extractTextFromPdfContent(decodedStr);
          if (text.trim()) extracted.push(text.trim());
        }
      }
      pos = endIdx + 9;
    }

    // 2. Fallback: uncompressed text operators outside streams
    if (extracted.length === 0 && (latin1.includes("Tj") || latin1.includes("TJ"))) {
      const text = extractTextFromPdfContent(latin1);
      if (text.trim()) extracted.push(text.trim());
    }

    const result = extracted.join("\n\n").replace(/\n{3,}/g, "\n\n").trim();
    if (!result) {
      throw new Error(
        "No selectable text found in PDF (it may be a scanned image). Please upload a text-based PDF, DOCX, or TXT file, or paste the message text."
      );
    }
    return result;
  }

  // ---------- DOCX EXTRACTOR (Minimal ZIP + word/document.xml) ----------
  async function parseDocx(arrayBuffer) {
    const view = new DataView(arrayBuffer);
    const bytes = new Uint8Array(arrayBuffer);
    let offset = 0;

    while (offset + 30 <= bytes.length) {
      const sig = view.getUint32(offset, true);
      if (sig !== 0x04034b50) break; // PK\x03\x04
      const method = view.getUint16(offset + 8, true);
      const compSize = view.getUint32(offset + 18, true);
      const nameLen = view.getUint16(offset + 26, true);
      const extraLen = view.getUint16(offset + 28, true);
      const name = new TextDecoder("utf-8").decode(bytes.slice(offset + 30, offset + 30 + nameLen));
      const dataStart = offset + 30 + nameLen + extraLen;
      const dataEnd = dataStart + compSize;

      if (name === "word/document.xml") {
        let xmlBytes = bytes.slice(dataStart, dataEnd);
        if (method === 8) {
          xmlBytes = await inflateBytes(xmlBytes, "deflate-raw");
        }
        const xmlText = new TextDecoder("utf-8").decode(xmlBytes);
        const doc = new DOMParser().parseFromString(xmlText, "application/xml");
        const paragraphs = Array.from(doc.getElementsByTagName("*")).filter(
          (el) => el.localName === "p"
        );
        const lines = paragraphs
          .map((p) =>
            Array.from(p.getElementsByTagName("*"))
              .filter((el) => el.localName === "t")
              .map((t) => t.textContent || "")
              .join("")
              .trim()
          )
          .filter(Boolean);
        return lines.join("\n\n");
      }

      if (compSize === 0) break;
      offset = dataEnd;
    }

    throw new Error("Could not locate word/document.xml inside DOCX file.");
  }

  // ---------- CSV / JSON / TEXT ----------
  function parseCsv(text) {
    const lines = text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length <= 1) return text.trim();
    const headers = lines[0].split(",").map((h) => h.replace(/^"|"$/g, "").trim());
    return lines
      .slice(1)
      .map((line, idx) => {
        const cols = line.split(",").map((c) => c.replace(/^"|"$/g, "").trim());
        const pairs = headers.map((h, i) => `${h}: ${cols[i] ?? ""}`).join(" | ");
        return `Message ${idx + 1}: ${pairs}`;
      })
      .join("\n\n");
  }

  function parseJson(text) {
    const data = JSON.parse(text);
    const list = Array.isArray(data) ? data : Array.isArray(data.messages) ? data.messages : [data];
    return list
      .map((item, idx) => {
        if (typeof item === "string") return item;
        const sender = item.sender || item.from || `Sender ${idx + 1}`;
        const date = item.date ? ` (${item.date})` : "";
        const body = item.text || item.body || item.message || JSON.stringify(item);
        return `${sender}${date}: ${body}`;
      })
      .join("\n\n");
  }

  async function extractSingleFile(file) {
    const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
    if (ext === ".pdf") {
      const buf = await file.arrayBuffer();
      return await parsePdf(buf);
    }
    if (ext === ".docx") {
      const buf = await file.arrayBuffer();
      return await parseDocx(buf);
    }
    const text = await file.text();
    if (ext === ".csv") return parseCsv(text);
    if (ext === ".json") return parseJson(text);
    return text.trim();
  }

  async function extractFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return { text: "", names: [], count: 0 };
    const parts = [];
    const names = [];
    for (const f of files) {
      const extracted = await extractSingleFile(f);
      if (extracted) {
        parts.push(extracted);
        names.push(f.name);
      }
    }
    return {
      text: parts.join("\n\n"),
      names,
      count: names.length,
    };
  }

  return {
    ACCEPTED_EXTS,
    extractSingleFile,
    extractFiles,
  };
})();
