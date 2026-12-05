"""Round 2 Disqualification Guard (`tool/no_hardcode_check.py`):
Dynamically reads `data/seed/catalog.json` & `data/seed/customers.json` and verifies that ZERO sample SKUs,
brand names, customer names, phone numbers, or API keys are hardcoded in `src/`, `web/`, `main.py`, or `server.py`."""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def collect_source_files():
    out = []
    for d in ("src", "web"):
        for dp, _, fns in os.walk(os.path.join(ROOT, d)):
            for fn in fns:
                if fn.endswith((".py", ".js", ".html", ".css")):
                    out.append(os.path.join(dp, fn))
    for fn in ("main.py", "server.py", "llm.py"):
        p = os.path.join(ROOT, fn)
        if os.path.exists(p):
            out.append(p)
    return out


def main():
    cat = json.load(open(os.path.join(ROOT, "data/seed/catalog.json"), encoding="utf-8"))
    custs = json.load(open(os.path.join(ROOT, "data/seed/customers.json"), encoding="utf-8"))

    banned_skus = {c["sku"] for c in cat}
    banned_brands = {c["brand"] for c in cat if c.get("brand") and c["brand"].lower() not in ("refined", "farm fresh", "sella")}
    banned_names = {c["name"] for c in custs} | {c["phone"] for c in custs}

    errors = []
    files = collect_source_files()
    for path in files:
        rel = os.path.relpath(path, ROOT)
        txt = open(path, encoding="utf-8").read()
        for sku in sorted(banned_skus):
            if re.search(rf"\b{re.escape(sku)}\b", txt):
                errors.append(f"Hardcoded SKU '{sku}' in {rel}")
        for br in sorted(banned_brands):
            if re.search(rf"\b{re.escape(br)}\b", txt, re.I):
                # Allow generic speech prompt vocab hint only if not in business logic — actually ban everywhere in src/shop & web!
                errors.append(f"Hardcoded catalog brand '{br}' in {rel}")
        for nm in sorted(banned_names):
            if nm in txt:
                errors.append(f"Hardcoded customer identifier '{nm}' in {rel}")
        if re.search(r"\b(gsk_[A-Za-z0-9]{15,}|sk-[A-Za-z0-9]{20,}|sb_publishable_[A-Za-z0-9_-]{10,})\b", txt):
            errors.append(f"Hardcoded secret/API key in {rel}")

    if errors:
        print("DISQUALIFICATION CHECK FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)

    print(
        f"NO-HARDCODE AUDIT PASSED: scanned {len(files)} source/UI files against "
        f"{sorted(banned_skus)}, {sorted(banned_brands)}, {sorted(banned_names)}, and secret key patterns -> 0 matches."
    )


if __name__ == "__main__":
    main()
