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
