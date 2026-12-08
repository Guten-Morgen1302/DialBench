"""Turn a model reply into a scored answer. The reply must end with a line `ANSWER: <label or number>`."""

from __future__ import annotations

import re

from dialbench.verify import numeric_tolerance, ratio_tolerance

_PLACEHOLDER = re.compile(r"<[^>]*>")
_RANGE = re.compile(r"\d\s*(?:[-–—]|\b(?:to|or|and)\b)\s*\d", re.IGNORECASE)  # "40-45", "2 to 3", "2 or 3"


def parse_answer(text: str) -> str | None:
    found = None
    for line in text.splitlines():
        m = re.match(r"\s*ANSWER:\s*(.*)$", line, flags=re.IGNORECASE)
        if m:
            found = m.group(1).strip()
    if found is None or not found or _PLACEHOLDER.fullmatch(found):
        return None
    return found


def match_label(answer: str, labels: list[str]) -> str | None:
    tokens = re.findall(r"[A-Za-z0-9]+", answer.lower())
    hits = [lab for lab in labels if lab.lower() in tokens]
    return hits[0] if len(hits) == 1 else None


def parse_number(answer: str) -> float | None:
    if _RANGE.search(answer):
        return None
    cleaned = answer.replace(",", "").replace("%", "").replace("$", "").strip()
    if re.search(r"\d\s*[kKmMbB]\b", cleaned):  # "12K" is ambiguous scale, never guess
        return None
    m =re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(m.group(0)) if m else None


def score(question: dict, truth, reply: str, labels: list[str], span: float) -> str:
    """Return 'correct', 'wrong' or 'unparseable'."""
    ans = parse_answer(reply)
    if ans is None:
        return "unparseable"
    if question["qtype"] == "read_value":
        num = parse_number(ans)
        if num is None:
            return "unparseable"
        return "correct" if abs(num - float(truth)) <= numeric_tolerance(float(truth), span) else "wrong"
    if question["qtype"] == "ratio":
        num = parse_number(ans)
        if num is None:
            return "unparseable"
        return "correct" if abs(num - float(truth)) <= ratio_tolerance(float(truth)) else "wrong"
    lab = match_label(ans, labels)
    if lab is None:
        return "unparseable"
    return "correct" if lab == truth else "wrong"
