from dialbench.questions import QTYPES, make_question, question_for_verifier
from dialbench.spec import derive_seed, make_spec, spec_from_dict


def test_spec_is_deterministic_and_hash_stable():
    a, b = make_spec(7), make_spec(7)
    assert a == b and a.spec_hash() == b.spec_hash()
    assert make_spec(8).spec_hash() != a.spec_hash()


def test_spec_round_trips_through_dict():
    s = make_spec(11)
    assert spec_from_dict(s.to_dict()) == s


def test_derived_seeds_are_independent_per_field():
    assert derive_seed(5, "values") != derive_seed(5, "labels")
    assert derive_seed(5, "values") == derive_seed(5, "values")


def test_spec_field_ranges():
    for seed in range(50):
        s = make_spec(seed)
        assert 3 <= s.n <= 8 and len(set(s.labels)) == s.n
        assert all(5.0 <= v <= 100.0 for v in s.values)


def test_question_answers_match_the_spec_and_cover_all_types():
    seen = set()
    for seed in range(120):
        s = make_spec(seed)
        q = make_question(s)
        seen.add(q["qtype"])
        vals = dict(zip(s.labels, s.values))
        if q["qtype"] == "argmax":
            assert q["answer"] == max(vals, key=vals.get)
        elif q["qtype"] == "read_value":
            assert q["answer"] == vals[q["label"]]
        else:
            assert q["a"] != q["b"]
            assert vals[q["answer"]] >= min(vals[q["a"]], vals[q["b"]])
            assert q["answer"] == (q["a"] if vals[q["a"]] >= vals[q["b"]] else q["b"])
    assert seen == set(QTYPES)


def test_verifier_view_has_no_answer():
    q = make_question(make_spec(3))
    assert "answer" in q and "answer" not in question_for_verifier(q)
