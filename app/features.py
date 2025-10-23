from __future__ import annotations

import math
import re
from typing import Dict

from . import rules
from .utils import parse_price


def build_feature_dict(lead: Dict[str, object]) -> Dict[str, float]:
    seller_name = str(lead.get("seller_name") or "").lower()
    title = str(lead.get("title") or "")
    description = str(lead.get("description") or "")
    combined_text = " ".join(filter(None, [seller_name, title.lower(), description.lower()]))
    dealer_kw_in_name = any(keyword in seller_name for keyword in rules.DEALER_KEYWORDS)
    dealer_kw_in_text = any(keyword in combined_text for keyword in rules.DEALER_KEYWORDS)
    finance_terms = any(term in combined_text for term in rules.FINANCE_TERMS)
    price_value = lead.get("price") or 0.0
    if isinstance(price_value, str):
        price_value = parse_price(price_value)
    digits_only = re.sub(r"\D", "", str(lead.get("seller_phone") or ""))
    phone_digits_count = len(digits_only)
    features = {
        "has_dealer_kw_in_name": 1.0 if dealer_kw_in_name else 0.0,
        "has_dealer_kw_in_text": 1.0 if dealer_kw_in_text else 0.0,
        "has_finance_terms": 1.0 if finance_terms else 0.0,
        "text_len": float(len(description)),
        "price_num": float(price_value) if price_value else 0.0,
        "phone_digits_count": float(phone_digits_count),
    }
    features["log_price"] = math.log10(features["price_num"] + 1.0)
    features["short_desc"] = 1.0 if features["text_len"] < 120 else 0.0
    return features
