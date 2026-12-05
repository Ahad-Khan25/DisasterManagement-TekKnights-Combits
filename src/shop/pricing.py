"""Deterministic Stock, Substitute Price-Difference, Bulk Discount, Daily Price & Credit Engine (0 LLM calls)."""
from src.shop import units


def effective_base_price(sku_row):
    override = sku_row.get("daily_price_override")
    return float(override) if override is not None else float(sku_row["unit_price"])


def price_line(sku_row, qty_in_base, is_sub_unit=False, sub_qty=0.0):
    """Compute exact deterministic line pricing, applying daily price overrides, bulk discount tiers, or sub-unit rates."""
    std_base = effective_base_price(sku_row)
    if is_sub_unit and sku_row.get("sub_unit_price") is not None:
        sub_p = float(sku_row["sub_unit_price"])
        line_total = round(sub_qty * sub_p, 2)
        return {
            "base_unit_price": sub_p,
            "unit_price_applied": sub_p,
            "billing_qty": sub_qty,
            "billing_unit": sku_row.get("sub_unit_name") or "piece",
            "discount_per_unit": 0.0,
            "discount_applied": 0.0,
            "bulk_applied": False,
            "line_total": line_total,
        }

    bulk_min = sku_row.get("bulk_min_qty")
    bulk_p = sku_row.get("bulk_unit_price")
    if bulk_min is not None and bulk_p is not None and qty_in_base >= float(bulk_min) - 1e-9:
        applied = float(bulk_p)
        bulk_applied = True
    else:
        applied = std_base
        bulk_applied = False

    disc_unit = max(0.0, round(std_base - applied, 2))
    disc_total = round(disc_unit * qty_in_base, 2)
    line_total = round(qty_in_base * applied, 2)
    return {
        "base_unit_price": std_base,
        "unit_price_applied": applied,
        "billing_qty": qty_in_base,
        "billing_unit": sku_row["base_unit"],
        "discount_per_unit": disc_unit,
        "discount_applied": disc_total,
        "bulk_applied": bulk_applied,
        "line_total": line_total,
    }


def check_stock_and_find_substitute(sku_row, qty_in_base, catalog_rows):
    """Check if `sku_row` has `>= qty_in_base` in live stock.
    If out of stock or insufficient, find the best in-stock same-category substitute and compute exact Rs difference!"""
    avail = float(sku_row.get("stock_qty") or 0.0)
    if avail >= qty_in_base - 1e-9:
        return {"in_stock": True, "available_qty": avail, "substitute": None, "prompt": None}

    orig_pricing = price_line(sku_row, qty_in_base)
    cat = (sku_row.get("category") or "").lower()
    candidates = [
        c for c in catalog_rows
        if c["sku"] != sku_row["sku"]
        and (c.get("category") or "").lower() == cat
        and float(c.get("stock_qty") or 0.0) >= qty_in_base - 1e-9
    ]
    # Sort closest in unit price
    candidates.sort(key=lambda c: abs(effective_base_price(c) - orig_pricing["unit_price_applied"]))

    if not candidates:
        short_msg = (
            f"{sku_row['name']} is out of stock (0 {sku_row['base_unit']} available) and no substitute is in stock."
            if avail <= 0
            else f"Only {avail:g} {sku_row['base_unit']} of {sku_row['name']} in stock (requested {qty_in_base:g})."
        )
        return {"in_stock": False, "available_qty": avail, "substitute": None, "prompt": short_msg}

    sub = candidates[0]
    sub_pricing = price_line(sub, qty_in_base)
    unit_diff = round(sub_pricing["unit_price_applied"] - orig_pricing["unit_price_applied"], 2)
    total_diff = round(sub_pricing["line_total"] - orig_pricing["line_total"], 2)

    if unit_diff < 0:
        diff_phrase = f"Rs {abs(unit_diff):g} cheaper"
    elif unit_diff > 0:
        diff_phrase = f"Rs {unit_diff:g} more"
    else:
        diff_phrase = "the exact same price"

    stock_reason = (
        f"{sku_row['name']} is out of stock"
        if avail <= 0
        else f"{sku_row['name']} has only {avail:g} {sku_row['base_unit']} left"
    )
    prompt = (
        f"{stock_reason}. {sub['name']} is in stock and {diff_phrase} "
        f"(Rs {sub_pricing['unit_price_applied']:g} vs Rs {orig_pricing['unit_price_applied']:g}/{sub['base_unit']}). OK?"
    )
    return {
        "in_stock": False,
        "available_qty": avail,
        "substitute": {
            "sku": sub["sku"],
            "name": sub["name"],
            "unit_price": sub_pricing["unit_price_applied"],
            "line_total": sub_pricing["line_total"],
            "unit_price_diff": unit_diff,
            "total_price_diff": total_diff,
            "diff_label": diff_phrase,
        },
        "prompt": prompt,
    }


def check_credit_eligibility(customer_row, order_total, payment_mode="cash", high_credit_threshold=5000.0):
    """Evaluate deterministic credit rules:
    - Cash orders always pass credit check.
    - Unknown / new customer requesting credit (especially high-value) -> requires owner approval!
    - Known customer whose `credit_balance + order_total > credit_limit` -> exceeds credit limit!"""
    mode = (payment_mode or "cash").strip().lower()
    if mode != "credit":
        return {"ok": True, "requires_owner_approval": False, "reason": None, "projected_balance": (customer_row or {}).get("credit_balance", 0.0)}

    if not customer_row or not int(customer_row.get("is_known", 0)):
        return {
            "ok": False,
            "requires_owner_approval": True,
            "risk_type": "new_number_credit",
            "reason": f"New/unverified number requesting Rs {order_total:,.0f} on credit — routed to owner for approval.",
            "projected_balance": order_total,
        }

    cur_bal = float(customer_row.get("credit_balance") or 0.0)
    limit = float(customer_row.get("credit_limit") or 0.0)
    proj = round(cur_bal + order_total, 2)

    if proj > limit + 1e-6:
        over_by = round(proj - limit, 2)
        return {
            "ok": False,
            "requires_owner_approval": True,
            "risk_type": "credit_limit_exceeded",
            "reason": (
                f"Credit limit exceeded: current balance Rs {cur_bal:,.0f} + order Rs {order_total:,.0f} = "
                f"Rs {proj:,.0f} (exceeds Rs {limit:,.0f} limit by Rs {over_by:,.0f})."
            ),
            "projected_balance": proj,
        }

    return {
        "ok": True,
        "requires_owner_approval": False,
        "reason": None,
        "projected_balance": proj,
        "remaining_credit": round(limit - proj, 2),
    }
