from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, HttpUrl


class Lead(BaseModel):
    source: str = Field(default="encuentra24")
    title: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    year: Optional[int] = None
    price: Optional[float] = None
    price_text: Optional[str] = None
    description: Optional[str] = None
    url: HttpUrl
    location: Optional[str] = None
    seller_id: Optional[str] = None
    seller_name: Optional[str] = None
    seller_profile_url: Optional[str] = None
    seller_is_page: Optional[bool] = None
    seller_category: Optional[str] = None
    seller_phone: Optional[str] = None
    phone: Optional[str] = None
    dealer_score: int = 0
    ml_prob_private: Optional[float] = None
    is_private_seller: bool = False
    raw: Dict[str, Any] = Field(default_factory=dict)
