"""Multi-Input Ingestion Engine (Works Both Locally AND on 512MB Deployed Linux Containers Without API Keys):
1. Voice notes (.wav, .mp3, .ogg, .opus, .m4a, .webm, .aac, .mp4):
   - Tier 1 (if API key configured): Cloud `whisper-large-v3-turbo` (~0.5s, 0 MB RAM).
   - Tier 2 (always available offline & on Render Docker): Local `faster-whisper` (`small` on CUDA / `tiny` int8 on CPU <100MB RAM)
     using universal PyAV / ffmpeg 16kHz PCM decoder (handles WhatsApp `.ogg` Opus & browser `.webm` on all PyAV versions).
2. Handwritten shopping list photos (.png, .jpg, .jpeg, .webp, .bmp):
   - Tier 1: Local Ollama VLM if running locally.
   - Tier 2: Local `RapidOCR` ONNX (`opencv-python-headless`, <0.3GB RAM, ~200ms).
   - Tier 3: Local `tesseract` CLI OCR / `EasyOCR` / Windows Native OCR.
   - Tier 4: Cloud multimodal Vision (`meta-llama/llama-4-scout-17b-16e-instruct`).
3. Multi-format documents (.txt, .csv, .tsv, .json, .pdf, .docx, .md, .eml) via `src.core.extract_io`.
4. Pure-code mixed Urdu / Roman-Urdu / English language detector."""
import base64, gc, json, os, re, shutil, subprocess, tempfile, time, urllib.request, uuid
import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from src.core import extract_io, llm

AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".opus", ".m4a", ".webm", ".flac", ".aac", ".mp4", ".mpeg", ".oga"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".jfif"}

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


def _trim_silence_16k(pcm_f32):
    """0.4ms pure-NumPy leading/trailing silence trimmer (replaces slow ONNX Silero VAD on 0.1-vCPU containers)."""
    if not isinstance(pcm_f32, np.ndarray) or pcm_f32.size < 1600:
        return pcm_f32
    idx = np.where(np.abs(pcm_f32) > 0.008)[0]
    if idx.size == 0:
        return pcm_f32[:16000]
    pad = 2400  # 150ms padding
    lo = max(0, int(idx[0]) - pad)
    hi = min(pcm_f32.size, int(idx[-1]) + pad)
    return pcm_f32[lo:hi]


def _decode_audio_16k_float32(audio_path):
    """Universal 16kHz mono float32 audio decoder supporting WhatsApp `.ogg` (Opus), `.webm`, `.mp3`, `.m4a`, `.wav`
    across ALL PyAV versions (avoids faster-whisper's `metadata_errors` incompatibility on older PyAV) + ffmpeg fallback."""
    # 1. Try PyAV without `metadata_errors` kwarg
    try:
        import av
        container = av.open(audio_path, mode="r")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        chunks = []
        for frame in container.decode(audio=0):
            frame.pts = None
            out_frames = resampler.resample(frame)
            if not isinstance(out_frames, list):
                out_frames = [out_frames] if out_frames is not None else []
            for of in out_frames:
                chunks.append(np.frombuffer(bytes(of.planes[0]), dtype=np.int16))
        container.close()
        if chunks:
            pcm = np.concatenate(chunks)
            return _trim_silence_16k(pcm.astype(np.float32) / 32768.0)
    except Exception:
        pass

    # 2. Try ffmpeg CLI if installed (pre-installed in our Dockerfile!)
    if shutil.which("ffmpeg"):
        proc = subprocess.run(
            ["ffmpeg", "-nostdin", "-threads", "1", "-i", audio_path, "-f", "s16le", "-ac", "1", "-acodec", "pcm_s16le", "-ar", "16000", "-"],
            capture_output=True, timeout=15.0,
        )
        if proc.returncode == 0 and proc.stdout:
            return _trim_silence_16k(np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0)

    # 3. Return file path directly as final fallback
    return audio_path


def transcribe_audio(audio_path):
    """Transcribe mixed Urdu/Roman-Urdu/English voice note -> {text, confidence, model, locality, tokens}.
    Works both with Cloud Whisper API AND 100% offline/keyless via local `faster-whisper` (`tiny` on CPU / `small` on CUDA)."""
    t0 = time.time()
    prompt_hint = "kiryana order: kg, kilo, paao, dedh, dhai, sawa, darjan, dozen, chawal, doodh, anday, cheeni, wohi jo pichli baar liya tha."
    errors = []

    cfg = llm.get_config()

    # Tier 1: Fast Cloud Whisper API (`whisper-large-v3-turbo`, ~0.5s, 0 MB container RAM) when API key is present
    if cfg["allow_cloud"] and cfg["has_api_key"] and os.getenv("PREFER_LOCAL_STT", "0") != "1":
        try:
            boundary = f"----ShopAudioBoundary{uuid.uuid4().hex}"
            ext = os.path.splitext(audio_path)[1].lower() or ".ogg"
            safe_fname = f"voice_note{ext}"
            with open(audio_path, "rb") as f:
                audio_bytes = f.read()
            stt_model = os.getenv("CLOUD_STT_MODEL", "whisper-large-v3-turbo")
            parts = [
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{stt_model}\r\n".encode("utf-8"),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\n{prompt_hint}\r\n".encode("utf-8"),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\nverbose_json\r\n".encode("utf-8"),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{safe_fname}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode("utf-8")
                + audio_bytes
                + f"\r\n--{boundary}--\r\n".encode("utf-8"),
            ]
            req = urllib.request.Request(
                f"{cfg['cloud_base']}/audio/transcriptions",
                data=b"".join(parts),
                headers={
                    "Authorization": f"Bearer {cfg['api_key']}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "User-Agent": "kiryana-desk/2.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15.0) as resp:
                data = json.loads(resp.read())
            txt = (data.get("text") or "").strip()
            if txt:
                return {
                    "text": txt,
                    "confidence": 0.93,
                    "model": stt_model,
                    "locality": "cloud_fallback",
                    "input_tokens": None,
                    "output_tokens": None,
                    "total_tokens": None,
                    "latency_ms": round((time.time() - t0) * 1000, 1),
                }
        except Exception as e:
            errors.append(f"cloud_stt={e}")

    # Tier 2: Always-Available Local faster-whisper (`small` on CUDA GPU; lightweight `tiny` int8 on CPU/Render <100MB RAM)
    try:
        import faster_whisper
        use_cuda = False
        try:
            import torch
            use_cuda = torch.cuda.is_available()
        except Exception:
            pass
        default_sz = "small" if use_cuda else "tiny"
        m_size = os.getenv("WHISPER_MODEL_SIZE", default_sz)
        key = (m_size, use_cuda)
        if key not in _WHISPER_CACHE:
            _WHISPER_CACHE[key] = faster_whisper.WhisperModel(
                m_size,
                device="cuda" if use_cuda else "cpu",
                compute_type="int8_float16" if use_cuda else "int8",
                cpu_threads=1 if os.getenv("RENDER") else min(2, os.cpu_count() or 2),
                num_workers=1,
            )
        audio_input = _decode_audio_16k_float32(audio_path)
        segments, _ = _WHISPER_CACHE[key].transcribe(
            audio_input,
            beam_size=1,
            best_of=1,
            vad_filter=False,
            without_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=prompt_hint,
        )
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
        errors.append(f"local_stt={e}")

    raise RuntimeError(f"Audio STT failed ({'; '.join(errors)}).")


def _preprocess_handwriting_image(image_path):
    """Fast pen-on-paper contrast boost + cap resolution at 1000px for 5x faster CPU OCR."""
    img = Image.open(image_path).convert("RGB")
    if max(img.size) > 1000:
        ratio = 1000.0 / max(img.size)
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.Resampling.BILINEAR)
    gray = ImageOps.grayscale(img)
    boosted = ImageEnhance.Contrast(ImageOps.autocontrast(gray)).enhance(1.55)
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    boosted.save(tmp.name, format="PNG", optimize=False)
    tmp.close()
    return tmp.name


def _tesseract_cli_ocr(png_path):
    """Lightweight Linux/Container CLI OCR fallback (~15MB RAM) when tesseract-ocr is installed."""
    if not shutil.which("tesseract"):
        return None
    try:
        proc = subprocess.run(
            ["tesseract", png_path, "stdout", "--psm", "6"],
            capture_output=True, text=True, timeout=8.0, encoding="utf-8", errors="ignore",
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return "\n".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip())
    except Exception:
        pass
    return None


def _windows_native_ocr(png_path):
    """Zero-dependency Windows 10/11 WinRT `Windows.Media.Ocr` local OCR."""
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
    ocr_errors = []
    try:
        cfg = llm.get_config()

        # Tier 1: Local Ollama VLM if running locally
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
            except Exception as e:
                ocr_errors.append(f"ollama_vlm={e}")

        # Fast Cloud Vision first when API key is configured on CPU servers (~0.6s on Groq LPU, 0 CPU wait!)
        vis_candidates = [
            os.getenv("CLOUD_VISION_MODEL", "").strip(),
            "meta-llama/llama-4-scout-17b-16e-instruct",
        ]
        if cfg["allow_cloud"] and cfg["has_api_key"] and os.getenv("PREFER_LOCAL_OCR", "0") != "1":
            b64 = base64.b64encode(open(prep_png, "rb").read()).decode("ascii")
            headers = {"Authorization": f"Bearer {cfg['api_key']}"}
            for vis_model in [v for v in vis_candidates if v]:
                try:
                    body = {
                        "model": vis_model,
                        "temperature": 0,
                        "max_tokens": 220,
                        "messages": [{
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "Transcribe every line of this handwritten grocery/kiryana shopping list verbatim. Output ONLY the plain lines."},
                                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                            ],
                        }],
                    }
                    raw = llm._http_post_json(f"{cfg['cloud_base']}/chat/completions", body, headers, 7.0, True)
                    txt = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
                    if txt:
                        u = raw.get("usage") or {}
                        return {
                            "text": txt,
                            "confidence": 0.93,
                            "model": vis_model,
                            "locality": "cloud_fast",
                            "input_tokens": u.get("prompt_tokens"),
                            "output_tokens": u.get("completion_tokens"),
                            "total_tokens": u.get("total_tokens"),
                            "latency_ms": round((time.time() - t0) * 1000, 1),
                        }
                except Exception as e:
                    ocr_errors.append(f"{vis_model}={e}")

        # Tier 2: On 512MB cloud containers (RENDER), try ultra-fast Tesseract subprocess (~15MB RAM, ~0.25s) first
        if os.getenv("RENDER"):
            tess_first = _tesseract_cli_ocr(prep_png)
            if tess_first:
                return {
                    "text": tess_first,
                    "confidence": 0.86,
                    "model": "tesseract-ocr-container",
                    "locality": "local",
                    "input_tokens": None,
                    "output_tokens": None,
                    "total_tokens": None,
                    "latency_ms": round((time.time() - t0) * 1000, 1),
                }

        # Tier 3: Local RapidOCR ONNX with angle_cls disabled for 2x faster CPU speed
        try:
            from rapidocr_onnxruntime import RapidOCR
            if "engine" not in _RAPIDOCR_CACHE:
                _RAPIDOCR_CACHE["engine"] = RapidOCR()
            res_r, _ = _RAPIDOCR_CACHE["engine"](prep_png, use_det=True, use_cls=False, use_rec=True)
            if res_r:
                lines = [str(r[1]).strip() for r in res_r if str(r[1]).strip()]
                if lines:
                    avg_conf = sum(float(r[2]) for r in res_r) / len(res_r)
                    return {
                        "text": "\n".join(lines),
                        "confidence": round(avg_conf, 2),
                        "model": "rapidocr-onnx-fast",
                        "locality": "local",
                        "input_tokens": None,
                        "output_tokens": None,
                        "total_tokens": None,
                        "latency_ms": round((time.time() - t0) * 1000, 1),
                    }
        except Exception as e:
            ocr_errors.append(f"rapidocr={e}")

        # Tier 3: Linux Tesseract CLI OCR (ultra-low RAM fallback inside Docker)
        tess_txt = _tesseract_cli_ocr(prep_png) or _tesseract_cli_ocr(image_path)
        if tess_txt:
            return {
                "text": tess_txt,
                "confidence": 0.84,
                "model": "tesseract-ocr-local",
                "locality": "local",
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "latency_ms": round((time.time() - t0) * 1000, 1),
            }

        # Tier 4: Cloud Vision fallback (Groq Llama-4-Scout Vision)
        vis_candidates = [
            os.getenv("CLOUD_VISION_MODEL", "").strip(),
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "meta-llama/llama-4-maverick-17b-128e-instruct",
        ]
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
                            "confidence": 0.91,
                            "model": vis_model,
                            "locality": "cloud_fallback",
                            "input_tokens": u.get("prompt_tokens"),
                            "output_tokens": u.get("completion_tokens"),
                            "total_tokens": u.get("total_tokens"),
                            "latency_ms": round((time.time() - t0) * 1000, 1),
                        }
                except Exception as e:
                    ocr_errors.append(f"{vis_model}={e}")

        # Tier 5: Windows Native WinRT OCR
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

        raise RuntimeError(f"OCR could not read text from image ({'; '.join(ocr_errors[:3]) or 'blank/unreadable image'}).")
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
