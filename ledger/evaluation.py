"""Evaluation metrics used in the pilot (see the deck's evaluation slide)."""
from __future__ import annotations

FIELDS = ["landing_site", "vessel", "crew", "gear", "species_local", "weight_kg", "price_kes_per_kg"]


def _same(a, b) -> bool:
    if isinstance(b, (int, float)) and b is not None:
        try:
            return a is not None and abs(float(a) - float(b)) < 0.01
        except (TypeError, ValueError):
            return False
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def field_accuracy(predicted: list[dict], truth: list[dict], fields: list[str] = FIELDS) -> dict:
    """Share of answer-key fields reproduced exactly. Records are matched on (row, species),
    or on species alone for inputs without row numbers. Missing records count as wrong."""
    total = correct = 0
    per_field = {f: [0, 0] for f in fields}
    used: set[int] = set()
    for t in truth:
        match = None
        for i, p in enumerate(predicted):
            if i in used:
                continue
            if p.get("species_local") == t.get("species_local") and (t.get("row") is None or p.get("row") == t.get("row")):
                match = i
                break
        if match is not None:
            used.add(match)
        for f in fields:
            total += 1
            per_field[f][1] += 1
            if match is not None and _same(predicted[match].get(f), t.get(f)):
                correct += 1
                per_field[f][0] += 1
    return {"accuracy": round(correct / total, 4) if total else None, "correct": correct, "total": total,
            "per_field": {f: round(c / n, 3) for f, (c, n) in per_field.items() if n}}


def _edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wer(reference: str, hypothesis: str) -> float:
    """Word error rate for speech-to-text evaluation."""
    r, h = reference.lower().split(), hypothesis.lower().split()
    return _edit_distance(r, h) / max(1, len(r))


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate for handwriting evaluation."""
    return _edit_distance(list(reference), list(hypothesis)) / max(1, len(reference))
