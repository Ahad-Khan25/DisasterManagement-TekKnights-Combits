"""Smart Item Matcher: rapidfuzz alias/brand matching + customer purchase history ranking + owner correction boosts.
Core Rule: Ask ONLY when an ambiguous match has NO history/brand winner AND candidate prices differ."""
import json
from rapidfuzz import fuzz
from src.shop import db, pricing


def _preference_map(conn, phone):
    norm_p = db.normalize_phone(phone)
    rows = conn.execute(
        "SELECT phone, generic_term, sku, order_count, owner_boost FROM customer_preferences WHERE phone IN (?, '*')",
        (norm_p,),
    ).fetchall()
    by_sku_term = {}
    for r in rows:
        key = (r["generic_term"].lower(), r["sku"])
        cur = by_sku_term.get(key, {"order_count": 0, "owner_boost": 0})
        if r["phone"] == norm_p:
            cur["order_count"] += int(r["order_count"] or 0)
            cur["owner_boost"] += int(r["owner_boost"] or 0) * 2
        else:
            cur["owner_boost"] += int(r["owner_boost"] or 0)
        by_sku_term[key] = cur
    return by_sku_term


def match_item_to_sku(conn, phone, raw_item, raw_brand="", catalog_rows=None):
    """Rank catalog SKUs for `(raw_item, raw_brand)` using fuzzy matching + customer history + owner corrections.
    Returns dict:
      {matched_sku, sku_row, candidates, confidence, resolved_by, ambiguous_price_question}
    """
    catalog = catalog_rows if catalog_rows is not None else db.get_catalog(conn)
    query_item = str(raw_item or "").strip().lower()
    query_brand = str(raw_brand or "").strip().lower()
    combined = f"{query_brand} {query_item}".strip()

    prefs = _preference_map(conn, phone)
    scored = []

    for c in catalog:
        sku = c["sku"]
        name_low = c["name"].lower()
        brand_low = (c.get("brand") or "").lower()
        cat_low = (c.get("category") or "").lower()
        aliases = [a.lower() for a in (c.get("aliases") or json.loads(c.get("aliases_json") or "[]"))]

        # Direct SKU hit
        if query_item.upper() == sku:
            scored.append({"sku": sku, "row": c, "fuzzy": 100.0, "brand_hit": True, "hist_count": 0, "boost": 0, "total": 200.0})
            continue

        # Fuzzy score across item name, category, brand, and aliases
        cand_strings = [name_low, cat_low] + aliases
        if brand_low:
            cand_strings.append(brand_low)

        best_item_fz = max((fuzz.WRatio(query_item, s) for s in cand_strings if s), default=0.0)
        best_comb_fz = max((fuzz.WRatio(combined, s) for s in cand_strings if s), default=0.0)
        fuzzy_score = max(best_item_fz, best_comb_fz)

        # Explicit brand match check (e.g. "olpers", "basmati", "sella", "tarang")
        brand_hit = False
        if query_brand and (
            fuzz.partial_ratio(query_brand, name_low) >= 85
            or (brand_low and fuzz.WRatio(query_brand, brand_low) >= 85)
            or any(fuzz.WRatio(query_brand, al) >= 88 for al in aliases if al != cat_low)
        ):
            brand_hit = True
        elif any(tok in name_low.split() or (brand_low and tok == brand_low) for tok in combined.split() if len(tok) >= 4 and tok != cat_low):
            brand_hit = True

        if fuzzy_score < 62.0 and not brand_hit:
            continue

        # History & owner correction boosts across query_item and category
        p_exact = prefs.get((query_item, sku), {"order_count": 0, "owner_boost": 0})
        p_cat = prefs.get((cat_low, sku), {"order_count": 0, "owner_boost": 0})
        hist_cnt = max(p_exact["order_count"], p_cat["order_count"])
        own_boost = p_exact["owner_boost"] + p_cat["owner_boost"]

        total_score = (
            fuzzy_score
            + (35.0 if brand_hit else 0.0)
            + (45.0 * own_boost)
            + (14.0 * min(hist_cnt, 5))
        )
        scored.append({
            "sku": sku,
            "row": c,
            "fuzzy": round(fuzzy_score, 1),
            "brand_hit": brand_hit,
            "hist_count": hist_cnt,
            "boost": own_boost,
            "total": round(total_score, 2),
        })

    if not scored:
        return {
            "matched_sku": None,
            "sku_row": None,
            "candidates": [],
            "confidence": 0.0,
            "resolved_by": "unmatched",
            "ambiguous_price_question": None,
        }

    scored.sort(key=lambda x: (-x["total"], -x["hist_count"], x["sku"]))
    top = scored[0]

    # Determine if multiple generic candidates compete (same category / close fuzzy score, no explicit brand, no history/owner winner)
    close_competitors = [
        s for s in scored[1:]
        if abs(s["fuzzy"] - top["fuzzy"]) <= 12.0
        and not top["brand_hit"]
        and top["boost"] == 0
        and top["hist_count"] == 0
    ]

    if close_competitors:
        top_price = pricing.effective_base_price(top["row"])
        diff_price_comps = [
            s for s in close_competitors
            if abs(pricing.effective_base_price(s["row"]) - top_price) > 1e-6
        ]
        if diff_price_comps:
            opts = [top] + diff_price_comps[:2]
            opts_str = " or ".join(
                f"{o['row']['name']} (Rs {pricing.effective_base_price(o['row']):g}/{o['row']['base_unit']})"
                for o in opts
            )
            return {
                "matched_sku": top["sku"],
                "sku_row": top["row"],
                "candidates": [o["sku"] for o in opts],
                "confidence": 0.55,
                "resolved_by": "ambiguous_price_diff",
                "ambiguous_price_question": f"For '{raw_item}', which one would you like: {opts_str}?",
            }

    resolved_by = (
        "owner_correction" if top["boost"] > 0
        else ("customer_history" if top["hist_count"] > 0 and not top["brand_hit"]
              else ("brand_exact" if top["brand_hit"] else "fuzzy_match"))
    )
    conf = min(0.99, round(top["fuzzy"] / 100.0 + (0.12 if top["hist_count"] or top["boost"] else 0.0), 2))
    return {
        "matched_sku": top["sku"],
        "sku_row": top["row"],
        "candidates": [s["sku"] for s in scored[:3]],
        "confidence": conf,
        "resolved_by": resolved_by,
        "ambiguous_price_question": None,
    }
