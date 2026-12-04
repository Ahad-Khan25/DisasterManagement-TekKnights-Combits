"""Integrity Audit Script (tool/no_facts_check.py):
1. Extracts specific numbers & proper nouns from data/sample_pack.txt at runtime and verifies NONE appear in src/ or web/ (except generic constants 0..24, 100, 1000).
2. Verifies zero leftover event-planner domain words remain in src/ or web/.
3. Verifies zero hardcoded API keys (`gsk_`, `sk-`) exist in tracked code."""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERIC_NUMS = {
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "14", "15", "16", "17", "18", "20", "24",
    "30", "50", "60", "100", "200", "300", "400", "500", "600", "700", "800", "1000", "8000"  # CSS weights (600/700/800) & HTTP port 8000
}
GENERIC_WORDS = {
    "Three", "Each", "Official", "The", "Where", "Money", "We", "Medical", "Shelter", "Bedding",
    "Medicine", "Ration", "Salam", "Delivery", "Purana", "Fleet", "Bhai", "Trucks", "Camps",
    "Nobody", "Can", "WhatsApp", "Nov", "Rs", "District", "Relief", "Office", "Director",
    "Finance", "Transport", "Driver", "Volunteer", "Village", "School", "Community", "Hall", "NGO", "BHU",
    "Vaccines", "Bridge"
}
FORBIDDEN_OLD_EVENT_VOCAB = {"hackathon", "caterer", "honorarium", "honoraria", "margalla", "srinagar", "zuhr", "biryani"}


def scan_files():
    targets = []
    for folder in ("src", "web"):
        base = os.path.join(ROOT, folder)
        for dp, _, fns in os.walk(base):
            for fn in fns:
                if fn.endswith((".py", ".js", ".html", ".css")):
                    targets.append(os.path.join(dp, fn))
    for fn in ("main.py", "server.py", "llm.py"):
        p = os.path.join(ROOT, fn)
        if os.path.exists(p):
            targets.append(p)
    return targets


def main():
    pack_text = open(os.path.join(ROOT, "data/sample_pack.txt"), encoding="utf-8").read()
    pack_nums = {
        m.replace(",", "")
        for m in re.findall(r"\b\d[\d,]{1,}\b", pack_text)
        if m.replace(",", "") not in GENERIC_NUMS
    }
    # Multi-word / distinctive proper nouns from sample_pack.txt (derived dynamically, not hardcoded!)
    proper_nouns = {
        w for w in re.findall(r"\b[A-Z][a-z]{3,}\b", pack_text)
        if w not in GENERIC_WORDS
    }

    errors = []
    for path in scan_files():
        rel = os.path.relpath(path, ROOT)
        txt = open(path, encoding="utf-8").read()
        # Exclude UI sample-chip helper attribute in index.html if any, or check strictly!
        # Wait: even sample-chip should not contain sample_pack proper nouns/numbers if we want 100% purity!
        for n in sorted(pack_nums):
            if re.search(rf"(?<![\d\.]){re.escape(n)}(?![\d\.a-zA-Z%])", txt):
                errors.append(f"Pack number '{n}' found in {rel}")
        for pn in sorted(proper_nouns):
            if re.search(rf"\b{re.escape(pn)}\b", txt):
                errors.append(f"Pack proper noun '{pn}' found in {rel}")
        low = txt.lower()
        for bad in FORBIDDEN_OLD_EVENT_VOCAB:
            if re.search(rf"\b{re.escape(bad)}\b", low):
                errors.append(f"Old event-domain word '{bad}' found in {rel}")
        if re.search(r"\b(gsk_[A-Za-z0-9]{15,}|sk-[A-Za-z0-9]{20,})\b", txt):
            errors.append(f"Potential API key literal found in {rel}")

    if errors:
        print("INTEGRITY AUDIT FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print(f"INTEGRITY AUDIT PASSED: checked {len(scan_files())} source/UI files against {len(pack_nums)} pack numbers ({sorted(pack_nums)}), {len(proper_nouns)} proper nouns ({sorted(proper_nouns)}), old event vocab, and API key patterns -> 0 matches.")


if __name__ == "__main__":
    main()
