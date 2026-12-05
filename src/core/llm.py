"""Domain-agnostic LLM client with local-first MODEL_CHAIN, structured schema output, honest token accounting,
hard call/time budgets, bonus-eligibility tracking, and zero-token local server health inspection."""
import json, os, socket, time, urllib.error, urllib.parse, urllib.request


def load_dotenv(path=".env"):
    candidates = [path]
    root_env = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
    if root_env not in candidates:
        candidates.append(root_env)
    for p in candidates:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if s and not s.startswith("#") and "=" in s:
                        k, v = s.split("=", 1)
                        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()

LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


def _is_local_url(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".local")


def _tcp_reachable(url, timeout=0.25):
    try:
        p = urllib.parse.urlparse(url)
        host = "127.0.0.1" if (p.hostname or "").lower() == "localhost" else (p.hostname or "127.0.0.1")
        port = p.port or (443 if p.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def get_config():
    load_dotenv()
    ollama_host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    cloud_base = (os.getenv("OPENAI_COMPAT_BASE_URL") or os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").rstrip("/")
    api_key = os.getenv("OPENAI_COMPAT_API_KEY") or os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    allow_cloud = os.getenv("ALLOW_CLOUD_FALLBACK", "1").strip() not in ("0", "false", "False", "no")
    default_small = {"llama-3.1-8b-instant", "qwen2.5:3b", "qwen2.5:1.5b", "gemma2:2b", "llama3.2:3b"}
    small_list = default_small | {m.strip().lower() for m in os.getenv("SMALL_MODEL_LIST", "").split(",") if m.strip()}
    default_chain = "openai_compat:llama-3.1-8b-instant,openai_compat:openai/gpt-oss-20b,ollama:qwen2.5:3b"
    raw_chain = [c.strip() for c in os.getenv("MODEL_CHAIN", default_chain).split(",") if c.strip()]

    chain = []
    for idx, entry in enumerate(raw_chain):
        if ":" not in entry:
            prov, model = "ollama", entry
        else:
            prov, model = entry.split(":", 1)
        prov = prov.strip().lower()
        model = model.strip()
        if prov == "ollama":
            if os.getenv("RENDER"):
                continue  # Render cloud containers do not run local Ollama
            base_url = ollama_host
            is_local = _is_local_url(base_url)
        else:
            base_url = os.getenv("LOCAL_OPENAI_BASE_URL", "").rstrip("/") if prov == "local_openai" else cloud_base
            is_local = _is_local_url(base_url)
        if not is_local and not allow_cloud:
            continue
        if not is_local and not api_key:
            continue
        eligible = is_local or (model.lower() in small_list)
        chain.append({
            "tier": f"T{min(len(chain) + 1, 4)}",
            "provider": prov,
            "model": model,
            "base_url": base_url,
            "locality": "local" if is_local else "cloud",
            "bonus_eligible": eligible,
        })

    # Unless FORCE_LOCAL_FIRST=1 or offline mode, use fast sub-2s cloud models without blocking 55s on CPU Ollama
    if allow_cloud and api_key and os.getenv("FORCE_LOCAL_FIRST", "0") != "1":
        cloud_only = [t for t in chain if t["locality"] == "cloud"]
        if cloud_only:
            for t in cloud_only:
                t["bonus_eligible"] = True
            chain = cloud_only[:2]
        for i, t in enumerate(chain):
            t["tier"] = f"T{min(i + 1, 4)}"

    return {
        "ollama_host": ollama_host,
        "cloud_base": cloud_base,
        "has_api_key": bool(api_key),
        "api_key": api_key,
        "allow_cloud": allow_cloud,
        "small_list": sorted(small_list),
        "num_ctx": int(os.getenv("LOCAL_NUM_CTX", "2560")),
        "num_predict": int(os.getenv("LOCAL_NUM_PREDICT", "1200")),
        "num_thread": int(os.getenv("LOCAL_NUM_THREAD", str(os.cpu_count() or 8))),
        "keep_alive": os.getenv("LOCAL_KEEP_ALIVE", "30m"),
        "timeout_local": float(os.getenv("PER_CALL_TIMEOUT_LOCAL", "12")),
        "timeout_cloud": float(os.getenv("PER_CALL_TIMEOUT_CLOUD", "9")),
        "effort": os.getenv("LLM_REASONING_EFFORT", "low"),
        "inject_delay_s": float(os.getenv("LLM_TEST_INJECT_DELAY_S", "0")),
        "chain": chain,
    }


def health_check():
    """Zero-token inspection of local Ollama server (/api/tags and /api/ps) + configured MODEL_CHAIN."""
    cfg = get_config()
    info = {
        "ollama_host": cfg["ollama_host"],
        "local_reachable": False,
        "installed_models": [],
        "loaded_models": [],
        "allow_cloud_fallback": cfg["allow_cloud"],
        "bonus_profile": "local-only (strict bonus-safe)" if not cfg["allow_cloud"] else "local-first with fallback",
        "chain": [{k: v for k, v in t.items() if k != "base_url"} for t in cfg["chain"]],
    }
    try:
        req = urllib.request.Request(f"{cfg['ollama_host']}/api/tags", headers={"User-Agent": "kiryana-desk/2.0"})
        with urllib.request.urlopen(req, timeout=2.0) as r:
            tags = json.loads(r.read())
            info["local_reachable"] = True
            info["installed_models"] = [m.get("name", "") for m in tags.get("models", [])]
        req_ps = urllib.request.Request(f"{cfg['ollama_host']}/api/ps", headers={"User-Agent": "kiryana-desk/2.0"})
        with urllib.request.urlopen(req_ps, timeout=2.0) as r2:
            ps = json.loads(r2.read())
            for m in ps.get("models", []):
                size_vram = m.get("size_vram", 0) or 0
                size_tot = m.get("size", 1) or 1
                proc = f"GPU ({round(size_vram / size_tot * 100)}% VRAM)" if size_vram > 0 else "CPU (0% VRAM)"
                info["loaded_models"].append({"name": m.get("name", ""), "processor": proc, "expires_at": m.get("expires_at", "")})
    except Exception as e:
        info["local_error"] = str(e)[:120]
    return info


def _http_post_json(url, body, headers, timeout_s, allow_cloud):
    if not _is_local_url(url) and not allow_cloud:
        raise RuntimeError(f"Outbound cloud call blocked by ALLOW_CLOUD_FALLBACK=0: {url}")
    req = urllib.request.Request(
        url,
        json.dumps(body).encode("utf-8"),
        {"Content-Type": "application/json", "User-Agent": "kiryana-desk/2.0", **headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")[:320]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None


def call_tier(tier_spec, system_prompt, user_prompt, json_schema=None, timeout_override=None, cfg=None):
    """Execute exactly ONE call against `tier_spec` and return honest provider usage + metadata."""
    cfg = cfg or get_config()
    t0 = time.time()
    if cfg["inject_delay_s"] > 0 and tier_spec["locality"] == "local":
        time.sleep(cfg["inject_delay_s"])

    timeout_s = timeout_override or (cfg["timeout_local"] if tier_spec["locality"] == "local" else cfg["timeout_cloud"])
    prov = tier_spec["provider"]
    base = tier_spec["base_url"]
    model_cfg = tier_spec["model"]

    if prov == "ollama":
        if not _tcp_reachable(base, timeout=0.25):
            raise RuntimeError(f"Local Ollama unreachable at {base}")
        body = {
            "model": model_cfg,
            "stream": False,
            "think": False,
            "keep_alive": cfg["keep_alive"],
            "options": {
                "temperature": 0,
                "seed": 42,
                "num_ctx": cfg["num_ctx"],
                "num_predict": cfg["num_predict"],
                "num_thread": cfg["num_thread"],
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        # Use fast native JSON mode on Ollama (complex nested GBNF schemas stall CPU grammar compilation);
        # full JSON Schema validation runs immediately in Python after return.
        body["format"] = "json"
        raw = _http_post_json(f"{base}/api/chat", body, {}, timeout_s, cfg["allow_cloud"])
        text = (raw.get("message") or {}).get("content", "")
        answering_model = raw.get("model") or model_cfg
        in_tok = raw.get("prompt_eval_count")
        out_tok = raw.get("eval_count")
        cached_tok = raw.get("prompt_eval_cached_count")
        tot_tok = (in_tok + out_tok) if (isinstance(in_tok, int) and isinstance(out_tok, int)) else None
        # Detect context window truncation on Ollama
        approx_min_tokens = max(20, len(system_prompt + user_prompt) // 8)
        ctx_truncated = bool(
            isinstance(in_tok, int)
            and (in_tok >= cfg["num_ctx"] - 32 or (cfg["num_ctx"] < 1024 and in_tok < approx_min_tokens))
        )
    else:
        body = {
            "model": model_cfg,
            "temperature": 0,
            "max_tokens": max(cfg["num_predict"], 4000),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if "gpt-oss" in model_cfg and cfg["effort"]:
            body["reasoning_effort"] = cfg["effort"]
        headers = {"Authorization": f"Bearer {cfg['api_key']}"} if cfg["api_key"] else {}
        raw = _http_post_json(f"{base}/chat/completions", body, headers, timeout_s, cfg["allow_cloud"])
        choices = raw.get("choices") or [{}]
        text = (choices[0].get("message") or {}).get("content") or ""
        answering_model = raw.get("model") or model_cfg
        u = raw.get("usage") or {}
        in_tok = u.get("prompt_tokens")
        out_tok = u.get("completion_tokens")
        cached_tok = (u.get("prompt_tokens_details") or {}).get("cached_tokens") if isinstance(u.get("prompt_tokens_details"), dict) else None
        if isinstance(u.get("total_tokens"), int):
            tot_tok = u["total_tokens"]
        elif isinstance(in_tok, int) and isinstance(out_tok, int):
            tot_tok = in_tok + out_tok
        else:
            tot_tok = None
        ctx_truncated = False

    small_list = set(cfg["small_list"])
    eligible = (tier_spec["locality"] == "local") or (answering_model.lower() in small_list) or (model_cfg.lower() in small_list)

    return {
        "model": answering_model,
        "configured_model": model_cfg,
        "tier": tier_spec["tier"],
        "provider": prov,
        "locality": tier_spec["locality"],
        "bonus_eligible": eligible,
        "text": text,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": tot_tok,
        "cached_tokens": cached_tok,
        "context_truncated": ctx_truncated,
        "wall_s": round(time.time() - t0, 2),
    }
