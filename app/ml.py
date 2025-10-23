from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Sequence

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.feature_extraction import DictVectorizer

from .features import build_feature_dict

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
MODEL_CANDIDATES = [
    APP_DIR / "model.pkl",
    ROOT_DIR / "model.pkl",
]
VECTORIZER_CANDIDATES = [
    APP_DIR / "vectorizer.pkl",
    ROOT_DIR / "vectorizer.pkl",
]

_vectorizer: DictVectorizer | None = None
_model: LogisticRegression | None = None
_feature_names: List[str] = [
    "has_dealer_kw_in_name",
    "has_dealer_kw_in_text",
    "has_finance_terms",
    "text_len",
    "price_num",
    "phone_digits_count",
    "log_price",
    "short_desc",
]


def _load_assets() -> None:
    global _vectorizer, _model
    if _vectorizer and _model:
        return
    vectorizer_path = next((p for p in VECTORIZER_CANDIDATES if p.exists()), None)
    model_path = next((p for p in MODEL_CANDIDATES if p.exists()), None)
    if vectorizer_path and model_path:
        _vectorizer = joblib.load(vectorizer_path)
        _model = joblib.load(model_path)
        return
    _bootstrap_default_model()


def _bootstrap_default_model() -> None:
    global _vectorizer, _model
    template = {name: 0.0 for name in _feature_names}
    vectorizer = DictVectorizer(sparse=False)
    vectorizer.fit([template])
    feature_order = vectorizer.get_feature_names_out()
    weights = []
    for name in feature_order:
        if name == "has_dealer_kw_in_name":
            weights.append(-3.0)
        elif name == "has_dealer_kw_in_text":
            weights.append(-2.5)
        elif name == "has_finance_terms":
            weights.append(-2.0)
        elif name == "text_len":
            weights.append(0.0005)
        elif name == "price_num":
            weights.append(-0.000002)
        elif name == "phone_digits_count":
            weights.append(0.08)
        elif name == "log_price":
            weights.append(-0.2)
        elif name == "short_desc":
            weights.append(0.5)
        else:
            weights.append(0.0)
    model = LogisticRegression()
    model.classes_ = np.array([0, 1])
    model.coef_ = np.array([weights])
    model.intercept_ = np.array([1.2])
    model.n_features_in_ = len(feature_order)
    _vectorizer = vectorizer
    _model = model


def predict_proba(lead: dict) -> float:
    _load_assets()
    assert _vectorizer and _model
    feature_dict = build_feature_dict(lead)
    X = _vectorizer.transform([feature_dict])
    prob_private = float(_model.predict_proba(X)[0][1])
    return max(0.0, min(1.0, prob_private))


def train(feature_dicts: Sequence[dict], labels: Sequence[int], *, save: bool = True) -> None:
    vectorizer = DictVectorizer(sparse=False)
    X = vectorizer.fit_transform(feature_dicts)
    model = LogisticRegression(max_iter=500)
    model.fit(X, labels)
    if save:
        joblib.dump(vectorizer, ROOT_DIR / "vectorizer.pkl")
        joblib.dump(model, ROOT_DIR / "model.pkl")
    global _vectorizer, _model
    _vectorizer, _model = vectorizer, model
