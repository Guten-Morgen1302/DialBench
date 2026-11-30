"""SceneSpec: the seeded description of one chart. Ground truth lives here, before any pixel exists."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass

WORDS = [
    "Apple", "Banana", "Cherry", "Mango", "Peach", "Plum", "Grape", "Lemon", "Melon", "Pear",
    "Fig", "Kiwi", "Lime", "Guava", "Papaya", "Olive", "Berry", "Date", "Quince", "Apricot",
    "Orange", "Coconut", "Lychee", "Nectar", "Currant", "Tomato", "Carrot", "Potato", "Onion", "Radish",
]

N_MIN, N_MAX = 3, 8
V_MIN, V_MAX = 5.0, 100.0


def derive_seed(base: int, field: str) -> int:
    """Each spec field draws from its own seed, so adding a field never reshuffles the others."""
    digest = hashlib.sha256(f"{base}:{field}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass(frozen=True)
class SceneSpec:
    family: str
    labels: tuple
    values: tuple
    seed: int
    style: tuple = ()  # sorted (key, value) pairs: axis_mode, legend, colors, clutter, gridlines

    def to_dict(self) -> dict:
        d = {
            "family": self.family,
            "labels": list(self.labels),
            "values": [round(float(v), 6) for v in self.values],
            "seed": self.seed,
        }
        if self.style:
            d["style"] = {k: (list(map(list, v)) if k == "colors" else v) for k, v in self.style}
        return d

    def style_dict(self) -> dict:
        return {k: (tuple(tuple(c) for c in v) if k == "colors" else v) for k, v in self.style}

    def canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    def spec_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()[:16]

    @property
    def n(self) -> int:
        return len(self.labels)


def make_spec(seed: int) -> SceneSpec:
    n = random.Random(derive_seed(seed, "n")).randint(N_MIN, N_MAX)
    labels = random.Random(derive_seed(seed, "labels")).sample(WORDS, n)
    vrng = random.Random(derive_seed(seed, "values"))
    values = [round(vrng.uniform(V_MIN, V_MAX), 1) for _ in range(n)]
    return SceneSpec("bar", tuple(labels), tuple(values), seed)


def make_style(**kw) -> tuple:
    out = []
    for k, v in sorted(kw.items()):
        if k == "colors":
            v = tuple(tuple(int(x) for x in c) for c in v)
        out.append((k, v))
    return tuple(out)


def spec_from_dict(d: dict) -> SceneSpec:
    style = make_style(**d["style"]) if d.get("style") else ()
    return SceneSpec(d["family"], tuple(d["labels"]), tuple(d["values"]), d["seed"], style)
