# ml/preprocess.py
"""
EQLab shared preprocessing - the ONLY place where reverse scoring is defined.

Convention
----------
* Raw answers (what the respondent ticked, 1-5) are stored in MySQL as-is.
* The model only ever sees CORRECTED values: for items flagged reverse in
  questionnaire.json the value becomes (min + max) - raw = 6 - raw.
  After correction, a higher number always means "more of the skill".
* Item order = question_id 1..30 = model input position 1..30.

Used by: generate_data.py, train.py, api.py, sanity_check.py
"""

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Sequence

import numpy as np

QUESTIONNAIRE_PATH = Path(__file__).resolve().parent / "questionnaire.json"
N_ITEMS = 30

_CACHE: Dict = {}


def load_questionnaire(path: Path = QUESTIONNAIRE_PATH) -> Dict:
    """Load and validate questionnaire.json (cached)."""
    key = str(path)
    if key in _CACHE:
        return _CACHE[key]

    with open(path, "r", encoding="utf-8") as f:
        q = json.load(f)

    items = q["items"]
    if len(items) != N_ITEMS:
        raise ValueError(f"questionnaire.json must have {N_ITEMS} items, found {len(items)}")
    if [i["position"] for i in items] != list(range(1, N_ITEMS + 1)):
        raise ValueError("items must be ordered by position 1..30 with no gaps")

    facet_domain = {f["key"]: f["domain"] for f in q["facets"]}
    for it in items:
        if not isinstance(it["reverse"], bool):
            raise ValueError(f"item {it['position']}: 'reverse' must be true/false")
        if it["domain"] not in q["domains"]:
            raise ValueError(f"item {it['position']}: unknown domain {it['domain']}")
        if facet_domain.get(it["facet"]) != it["domain"]:
            raise ValueError(f"item {it['position']}: facet/domain mismatch")

    lo, hi = q["scale"]["min"], q["scale"]["max"]
    if (lo, hi) != (1, 5):
        raise ValueError("this build expects a 1-5 Likert scale")

    _CACHE[key] = q
    return q


def reverse_flags() -> List[bool]:
    """Reverse flag for model positions 1..30 (index 0 = position 1)."""
    return [bool(i["reverse"]) for i in load_questionnaire()["items"]]


def reverse_positions() -> List[int]:
    """1-based positions that are reverse-scored, e.g. [6, 24, 30]."""
    return [i["position"] for i in load_questionnaire()["items"] if i["reverse"]]


def domains() -> List[str]:
    return list(load_questionnaire()["domains"])


def facets() -> List[str]:
    return [f["key"] for f in load_questionnaire()["facets"]]


def facet_to_domain() -> Dict[str, str]:
    return {f["key"]: f["domain"] for f in load_questionnaire()["facets"]}


def domain_to_facets() -> Dict[str, List[str]]:
    out = {d: [] for d in domains()}
    for f in load_questionnaire()["facets"]:
        out[f["domain"]].append(f["key"])
    return out


def question_to_facet() -> Dict[int, str]:
    """0-based model index -> facet name (matches metadata.json / api.py)."""
    return {i["position"] - 1: i["facet"] for i in load_questionnaire()["items"]}


def _flip(values: np.ndarray) -> np.ndarray:
    mask = np.array(reverse_flags(), dtype=bool)
    out = np.array(values, dtype=np.float32, copy=True)
    out[..., mask] = 6.0 - out[..., mask]
    return out


def _check(values: Sequence) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float32)
    if arr.shape[-1] != N_ITEMS:
        raise ValueError(f"expected {N_ITEMS} answers per respondent, got {arr.shape[-1]}")
    if arr.min() < 1 or arr.max() > 5:
        raise ValueError("all answers must be between 1 and 5")
    return arr


def correct_responses(raw: Sequence) -> np.ndarray:
    """RAW answers (1-5) -> CORRECTED values the model uses. Accepts (30,) or (n, 30)."""
    return _flip(_check(raw))


def raw_from_corrected(corrected: Sequence) -> np.ndarray:
    """Inverse of correct_responses (used only by the synthetic generator)."""
    return _flip(_check(corrected))


def questionnaire_fingerprint() -> str:
    """Hash of everything that changes the meaning of model inputs/outputs.
    Stored in metadata.json at data generation; api.py/train.py refuse to run on a mismatch."""
    q = load_questionnaire()
    payload = {
        "scale": q["scale"],
        "domains": q["domains"],
        "facets": q["facets"],
        "items": [[i["position"], i["domain"], i["facet"], i["reverse"]] for i in q["items"]],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


if __name__ == "__main__":
    print("Reverse positions:", reverse_positions())
    print("Domains:", domains())
    print("Fingerprint:", questionnaire_fingerprint())
    demo = [3] * 30
    demo[5] = 5
    print("raw pos6=5 ->", correct_responses(demo)[5], "(expected 1.0)")
