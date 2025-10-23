from __future__ import annotations

from typing import Optional

DEALER_KEYWORDS = [
    "motors",
    "autos",
    "dealer",
    "concesionario",
    "agencia",
    "multimarca",
    "car sales",
    "autos panama",
    "automarket",
    "group",
]

FINANCE_TERMS = [
    "financiamiento",
    "crédito",
    "leasing",
    "aprobación",
    "prima",
    "garantía",
    "itbms",
    "factura",
    "recibimos su usado",
]


def rule_score(seller_name: Optional[str], text: Optional[str]) -> int:
    score = 0
    lower_name = (seller_name or "").lower()
    lower_text = (text or "").lower()
    if any(keyword in lower_name for keyword in DEALER_KEYWORDS):
        score += 3
    if any(keyword in lower_text for keyword in DEALER_KEYWORDS):
        score += 3
    if any(term in lower_text for term in FINANCE_TERMS):
        score += 2
    return score


def hard_flags(text: Optional[str]) -> bool:
    lower_text = (text or "").lower()
    return any(term in lower_text for term in ("itbms", "factura", "concesionario"))


def decision(score: int, hard: bool) -> str:
    if hard:
        return "dealer"
    if score <= 2:
        return "private"
    return "gray"
