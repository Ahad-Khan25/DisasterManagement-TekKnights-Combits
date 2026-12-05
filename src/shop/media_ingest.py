"""Multi-Input Ingestion Engine:
1. Voice notes (.wav, .mp3, .ogg, .opus, .m4a, .webm):
   - Primary: Local `faster-whisper` (`small`, int8_float16 on GTX 1660 Super CUDA ~1.1GB VRAM / int8 CPU) when cached/enabled.
   - Fallback: OpenAI-compatible `whisper-large-v3-turbo` audio transcription endpoint (~0.5s).
2. Handwritten shopping list photos (.png, .jpg, .jpeg, .webp, .bmp):
   - Tier 1: Local Ollama VLM (`qwen2.5vl:3b` / `moondream` / `llava-phi3`) if installed locally.
   - Tier 2: Local `EasyOCR(['en','ur'])` if installed, or built-in Windows Native `Windows.Media.Ocr` (0 MB install, ~80ms!).
   - Tier 3: Cloud multimodal Vision model fallback if configured.
3. Multi-format documents (.txt, .csv, .tsv, .json, .pdf, .docx, .md, .eml) via `src.core.extract_io`.
4. Pure-code mixed Urdu / Roman-Urdu / English language detector."""
import base64, io, json, os, re, subprocess, tempfile, time, urllib.request, uuid
from PIL import Image, ImageEnhance, ImageOps
from src.core import extract_io, llm

AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".opus", ".m4a", ".webm", ".flac"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

ROMAN_URDU_MARKERS = {
    "chawal", "doodh", "anday", "anda", "cheeni", "chini", "atta", "daal", "ghee", "tel", "chai", "patti",
    "namak", "mirch", "sabun", "surf", "roti", "bread", "kilo", "paao", "pao", "dedh", "dhai", "sawa",
    "paune", "aadha", "adha", "darjan", "aur", "wohi", "wahi", "jo", "pichli", "baar", "liya", "tha",
    "bhej", "dein", "do", "ek", "teen", "char", "panch", "kal", "wale", "kharab", "niklay", "thay",
    "udhaar", "udhar", "khata", "haan", "nahi", "theek", "hata", "kam", "zyada",
}

_WHISPER_CACHE = {}
_EASYOCR_CACHE = {}
_RAPIDOCR_CACHE = {}


def detect_language(text):
    """Pure-code language detector for English, Urdu script, Roman Urdu, and mixed code-switching."""
    s = str(text or "").strip()
    if not s:
        return "unknown"
    has_urdu_script = bool(re.search(r"[\u0600-\u06FF]", s))
    latin_words = [w.lower() for w in re.findall(r"[A-Za-z']+", s)]
    ru_hits = sum(1 for w in latin_words if w in ROMAN_URDU_MARKERS)
    en_hits = sum(1 for w in latin_words if w not in ROMAN_URDU_MARKERS and len(w) >= 2)

    if has_urdu_script and latin_words:
        return "mixed (ur+en)"
    if has_urdu_script:
        return "ur"
    if ru_hits > 0 and en_hits > 0:
        return "mixed (roman_ur+en)"
    if ru_hits > 0:
        return "roman_ur"
    return "en"


def _local_faster_whisper_available():
    """Return True if faster_whisper is installed AND either CUDA is present, PREFER_LOCAL_STT=1, or small model is cached."""
    try:
        import faster_whisper  # noqa: F401
    except Exception:
        return False
    if os.getenv("PREFER_LOCAL_STT", "0") == "1":
        return True
    try:
        import torch
        if torch.cuda.is_available():
            return True
    except Exception:
        pass
    hf_cache = os.path.expanduser("~/.cache/huggingface/hub")
    return os.path.isdir(hf_cache) and any("faster-whisper" in d for d in os.listdir(hf_cache))


def transcribe_audio(audio_path):
    """Transcribe mixed Urdu/Roman-Urdu/English voice note -> {text, confidence, model, locality, tokens}."""
    t0 = time.time()
    prompt_hint = "kiryana order: kg, kilo, paao, dedh, dhai, sawa, darjan, dozen, chawal, doodh, anday, cheeni, wohi jo pichli baar liya tha."

    # 1. Local faster-whisper (GTX 1660 Super 6GB VRAM: small int8_float16 ~1.1GB VRAM)
    if _local_faster_whisper_available():
        try:
            import faster_whisper
            use_cuda = False
            try:
                import torch
                use_cuda = torch.cuda.is_available()
            except Exception:
                pass
            m_size = os.getenv("WHISPER_MODEL_SIZE", "small")
            key = (m_size, use_cuda)
            if key not in _WHISPER_CACHE:
                _WHISPER_CACHE[key] = faster_whisper.WhisperModel(
                    m_size,
                    device="cuda" if use_cuda else "cpu",
                    compute_type="int8_float16" if use_cuda else "int8",
                )
            segments, info = _WHISPER_CACHE[key].transcribe(audio_path, beam_size=3, initial_prompt=prompt_hint)
            seg_list = list(segments)
            txt = " ".join(s.text.strip() for s in seg_list).strip()
            avg_prob = (
                sum(min(1.0, max(0.3, float(getattr(s, "avg_logprob", -0.3)) + 1.0)) for s in seg_list) / len(seg_list)
                if seg_list else 0.85
            )
            return {
                "text": txt,
                "confidence": round(avg_prob, 2),
                "model": f"faster-whisper-{m_size} ({'cuda-int8_fp16' if use_cuda else 'cpu-int8'})",
                "locality": "local",
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "latency_ms": round((time.time() - t0) * 1000, 1),
            }
        except Exception as e:
            local_err = str(e)
    else:
        local_err = "local faster-whisper weights not pre-cached on CPU"

    # 2. Cloud Whisper API fallback (Groq whisper-large-v3-turbo ~0.5s)
    cfg = llm.get_config()
    if cfg["allow_cloud"] and cfg["has_api_key"]:
        boundary = f"----ShopAudioBoundary{uuid.uuid4().hex}"
        fname = os.path.basename(audio_path)
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        stt_model = os.getenv("CLOUD_STT_MODEL", "whisper-large-v3-turbo")
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{stt_model}\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\n{prompt_hint}\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\nverbose_json\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode("utf-8")
            + audio_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
        body = b"".join(parts)
        req = urllib.request.Request(
            f"{cfg['cloud_base']}/audio/transcriptions",
            data=body,
            headers={
                "Authorization": f"Bearer {cfg['api_key']}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "kiryana-agent/2.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            data = json.loads(resp.read())
        return {
            "text": (data.get("text") or "").strip(),
            "confidence": 0.92,
            "model": stt_model,
            "locality": "cloud_fallback",
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 1),
        }

    raise RuntimeError(f"Audio STT unavailable ({local_err}; cloud fallback disabled or no API key).")


def _preprocess_handwriting_image(image_path):
    """Boost pen-on-paper contrast and normalize resolution for cleaner handwriting OCR."""
    img = Image.open(image_path).convert("RGB")
    if max(img.size) < 900:
        scale = 2
        img = img.resize((img.width * scale, img.height * scale), Image.Resampling.BICUBIC)
    gray = ImageOps.grayscale(img)
    boosted = ImageEnhance.Contrast(ImageOps.autocontrast(gray)).enhance(1.65)
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    boosted.save(tmp.name, format="PNG")
    tmp.close()
    return tmp.name


def _windows_native_ocr(png_path):
    """Zero-dependency Windows 10/11 WinRT `Windows.Media.Ocr` local OCR (~80ms, 0 MB install)."""
    if os.name != "nt":
        return None
    abs_p = os.path.abspath(png_path).replace("'", "''")
    ps_script = f"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
function Await($WinRtTask, $ResultType) {{
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq $WinRtTask.GetType().Name }})[0]
  $netTask = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  return $netTask.Result
}}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{abs_p}')) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$res.Lines | ForEach-Object {{ $_.Text }}
"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True, text=True, timeout=6.0, encoding="utf-8", errors="ignore"
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return "\n".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip())
    except Exception:
        pass
    return None


def extract_handwritten_image(image_path):
    """Read handwritten shopping list photo -> {text, confidence, model, locality, tokens}."""
    t0 = time.time()
    prep_png = _preprocess_handwriting_image(image_path)
    try:
        cfg = llm.get_config()

        # Tier 1: Local Ollama VLM if a vision model (qwen2.5vl, moondream, llava) is installed locally
        if llm._tcp_reachable(cfg["ollama_host"], 0.2):
            try:
                tags_req = urllib.request.Request(f"{cfg['ollama_host']}/api/tags")
                installed = [m.get("name", "") for m in json.loads(urllib.request.urlopen(tags_req, timeout=1.5).read()).get("models", [])]
                vlm = next((m for m in installed if any(v in m.lower() for v in ("vl", "vision", "moondream", "llava", "minicpm"))), None)
                if vlm:
                    b64 = base64.b64encode(open(prep_png, "rb").read()).decode("ascii")
                    body = {
                        "model": vlm,
                        "stream": False,
                        "options": {"temperature": 0},
                        "messages": [{
                            "role": "user",
                            "content": "Read every line of this handwritten grocery/kiryana shopping list accurately. Return ONLY the plain text lines.",
                            "images": [b64],
                        }],
                    }
                    raw = llm._http_post_json(f"{cfg['ollama_host']}/api/chat", body, {}, 12.0, True)
                    txt = ((raw.get("message") or {}).get("content") or "").strip()
                    if txt:
                        in_t, out_t = raw.get("prompt_eval_count"), raw.get("eval_count")
                        return {
                            "text": txt,
                            "confidence": 0.88,
                            "model": f"ollama:{vlm}",
                            "locality": "local",
                            "input_tokens": in_t,
                            "output_tokens": out_t,
                            "total_tokens": (in_t + out_t) if isinstance(in_t, int) and isinstance(out_t, int) else None,
                            "latency_ms": round((time.time() - t0) * 1000, 1),
                        }
            except Exception:
                pass

        # Tier 2: Local RapidOCR ONNX (< 50 MB, ~200ms CPU/GPU, < 0.3 GB VRAM)
        try:
            from rapidocr_onnxruntime import RapidOCR
            if "engine" not in _RAPIDOCR_CACHE:
                _RAPIDOCR_CACHE["engine"] = RapidOCR()
            res_r, _ = _RAPIDOCR_CACHE["engine"](prep_png)
            if res_r:
                lines = [str(r[1]).strip() for r in res_r if str(r[1]).strip()]
                avg_conf = sum(float(r[2]) for r in res_r) / len(res_r)
                return {
                    "text": "\n".join(lines),
                    "confidence": round(avg_conf, 2),
                    "model": "rapidocr-onnx-local",
                    "locality": "local",
                    "input_tokens": None,
                    "output_tokens": None,
                    "total_tokens": None,
                    "latency_ms": round((time.time() - t0) * 1000, 1),
                }
        except Exception:
            pass

        # Tier 3: Local EasyOCR (GPU/CPU, supports Urdu + English) if installed
        try:
            import easyocr
            if "reader" not in _EASYOCR_CACHE:
                use_gpu = False
                try:
                    import torch
                    use_gpu = torch.cuda.is_available()
                except Exception:
                    pass
                _EASYOCR_CACHE["reader"] = easyocr.Reader(["en", "ur"], gpu=use_gpu, verbose=False)
            results = _EASYOCR_CACHE["reader"].readtext(prep_png)
            if results:
                lines = [r[1].strip() for r in results if r[1].strip()]
                avg_conf = sum(float(r[2]) for r in results) / len(results)
                return {
                    "text": "\n".join(lines),
                    "confidence": round(avg_conf, 2),
                    "model": "easyocr-en-ur",
                    "locality": "local",
                    "input_tokens": None,
                    "output_tokens": None,
                    "total_tokens": None,
                    "latency_ms": round((time.time() - t0) * 1000, 1),
                }
        except Exception:
            pass

        # Tier 3: Local Windows 10/11 Built-in WinRT OCR (0 MB install, ~80ms)
        win_txt = _windows_native_ocr(prep_png)
        if win_txt:
            return {
                "text": win_txt,
                "confidence": 0.86,
                "model": "windows-native-ocr",
                "locality": "local",
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "latency_ms": round((time.time() - t0) * 1000, 1),
            }

        # Tier 5: Cloud Vision fallback (if vision model available on OpenAI-compat endpoint)
        vis_candidates = [os.getenv("CLOUD_VISION_MODEL", "").strip(), "qwen/qwen3.8-27b", "meta-llama/llama-4-scout-17b-16e-instruct"]
        if cfg["allow_cloud"] and cfg["has_api_key"]:
            b64 = base64.b64encode(open(prep_png, "rb").read()).decode("ascii")
            headers = {"Authorization": f"Bearer {cfg['api_key']}"}
            for vis_model in [v for v in vis_candidates if v]:
                try:
                    body = {
                        "model": vis_model,
                        "temperature": 0,
                        "messages": [{
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "Transcribe every line of this handwritten grocery/kiryana shopping list verbatim. Output ONLY the plain lines."},
                                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                            ],
                        }],
                    }
                    raw = llm._http_post_json(f"{cfg['cloud_base']}/chat/completions", body, headers, 12.0, True)
                    txt = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
                    if txt:
                        u = raw.get("usage") or {}
                        return {
                            "text": txt,
                            "confidence": 0.89,
                            "model": vis_model,
                            "locality": "cloud_fallback",
                            "input_tokens": u.get("prompt_tokens"),
                            "output_tokens": u.get("completion_tokens"),
                            "total_tokens": u.get("total_tokens"),
                            "latency_ms": round((time.time() - t0) * 1000, 1),
                        }
                except Exception:
                    continue

        raise RuntimeError("No local or cloud OCR engine produced text from image.")
    finally:
        if os.path.exists(prep_png):
            try:
                os.remove(prep_png)
            except OSError:
                pass


def ingest_any_input(text=None, file_path=None, filename=None, file_bytes=None):
    """Unified multi-format ingestor for text, audio voice notes, handwritten photos, PDFs, DOCX, CSV, and JSON."""
    t0 = time.time()
    if text and not file_path and not file_bytes:
        s = str(text).strip()
        return {
            "input_type": "text",
            "text": s,
            "confidence": 1.0,
            "detected_lang": detect_language(s),
            "model": "direct-text",
            "locality": "local",
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    tmp_created = None
    try:
        if file_bytes and not file_path:
            ext = os.path.splitext(filename or "upload.txt")[1].lower() or ".txt"
            tf = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
            tf.write(file_bytes)
            tf.close()
            file_path = tf.name
            tmp_created = file_path

        ext = os.path.splitext(file_path or "")[1].lower()
        if ext in AUDIO_EXTS:
            res = transcribe_audio(file_path)
            res["input_type"] = "voice_note"
            res["detected_lang"] = detect_language(res["text"])
            return res

        if ext in IMAGE_EXTS:
            res = extract_handwritten_image(file_path)
            res["input_type"] = "handwritten_photo"
            res["detected_lang"] = detect_language(res["text"])
            return res

        doc_txt = extract_io.extract_file_text(file_path).strip()
        return {
            "input_type": f"document ({ext or '.txt'})",
            "text": doc_txt,
            "confidence": 0.98,
            "detected_lang": detect_language(doc_txt),
            "model": "extract-io-parser",
            "locality": "local",
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }
    finally:
        if tmp_created and os.path.exists(tmp_created):
            try:
                os.remove(tmp_created)
            except OSError:
                pass
