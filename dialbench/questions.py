"""Questions and their exact answers, computed from the spec by pure functions."""

from __future__ import annotations

from dialbench.spec import SceneSpec, derive_seed

QTYPES = ("argmax", "read_value", "compare_two")

SUFFIX = " End your reply with a final line `ANSWER: <label or number>`."


def make_question(spec: SceneSpec) -> dict:
    qtype = QTYPES[derive_seed(spec.seed, "qtype") % 3]
    labels, values = list(spec.labels), list(spec.values)
    q: dict = {"qtype": qtype}
    if qtype == "argmax":
        q["text"] = "Which category has the highest value?" + SUFFIX
        q["answer"] = labels[max(range(len(values)), key=lambda i: values[i])]
    elif qtype == "read_value":
        i = derive_seed(spec.seed, "pick") % len(labels)
        q["label"] = labels[i]
        q["text"] = f"What is the value of {labels[i]}? Give a number." + SUFFIX
        q["answer"] = values[i]
    else:
        n = len(labels)
        i = derive_seed(spec.seed, "pick_a") % n
        j = derive_seed(spec.seed, "pick_b") % (n - 1)
        if j >= i:
            j += 1
        q["a"], q["b"] = labels[i], labels[j]
        q["text"] = f"Which is larger: {labels[i]} or {labels[j]}?" + SUFFIX
        q["answer"] = labels[i] if values[i] >= values[j] else labels[j]
    return q


def question_for_verifier(q: dict) -> dict:
    """The verifier sees the question but never the answer."""
    return {k: v for k, v in q.items() if k != "answer"}


def build_question(qtype: str, labels: list, values: list, label: str | None = None, a: str | None = None,
                   b: str | None = None) -> dict:
    """Exact question and answer from labels and values (used by the knob suites)."""
    vals = dict(zip(labels, values))
    q: dict = {"qtype": qtype}
    if qtype == "argmax":
        q["text"] = "Which category has the highest value?" + SUFFIX
        q["answer"] = max(vals, key=vals.get)
    elif qtype == "read_value":
        q["label"] = label
        q["text"] = f"What is the value of {label}? Give a number." + SUFFIX
        q["answer"] = vals[label]
    elif qtype == "ratio":
        q["a"], q["b"] = a, b
        q["text"] = f"How many times larger is the value of {a} than the value of {b}? Give a number such as 1.5." + SUFFIX
        q["answer"] = round(vals[a] / vals[b], 4)
    else:
        q["a"], q["b"] = a, b
        q["text"] = f"Which is larger: {a} or {b}?" + SUFFIX
        q["answer"] = a if vals[a] >= vals[b] else b
    return q
