import ast
import textwrap

import pytest

from moodle_quiz_editor.source_model import EditError, Script, py_str

SRC = textwrap.dedent('''\
    from moodle_xml import *

    CAT = "$course$/Test"


    def build():
        qs = [category(CAT)]
        # Überschrift mit Umlauten: äöü
        qs.append(multichoice(
            "Q-1: Größe",
            "<p>Welche Größe? "
            "Zweite Zeile.</p>",
            [(100, "richtig"),
             (frac_split(2), "teilweise", "Feedback"),
             (-50, "falsch")],
            points=2))

        qs.append(cloze("Q-2: Lücke", f"<p>{cz_short('UDP')}</p>"))
        qs.append(essay("Q-3: Text", "<p>Erkläre.</p>"))
        return qs


    LIST = [
        truefalse("L-1", "<p>a</p>", True),
        truefalse("L-2", "<p>b</p>", False),
    ]
    write_quiz("out.xml", build() + LIST)
    ''')


def model(src=SRC):
    s = Script(src)
    return s, s.model()


def q_by_name(qs, name):
    return next(q for q in qs if q["name"] == name)


def arg(q, param):
    return next(a["node"] for a in q["args"] if a["param"] == param)


def test_model_finds_builders_in_source_order():
    _, qs = model()
    assert [q["builder"] for q in qs] == [
        "category", "multichoice", "cloze", "essay", "truefalse", "truefalse"]
    mc = q_by_name(qs, "Q-1: Größe")
    assert arg(mc, "html") == {"id": arg(mc, "html")["id"], "kind": "str",
                               "value": "<p>Welche Größe? Zweite Zeile.</p>"}
    answers = arg(mc, "answers")
    assert answers["kind"] == "list"
    assert answers["items"][1]["items"][0] == {
        "id": answers["items"][1]["items"][0]["id"], "kind": "expr", "value": "frac_split(2)"}
    assert answers["items"][2]["items"][0]["value"] == "-50"
    assert arg(mc, "points")["value"] == "2"
    assert "feedback" in mc["missing"] and "points" not in mc["missing"]
    assert arg(q_by_name(qs, "Q-2: Lücke"), "html")["kind"] == "expr"


def test_xml_target():
    assert Script(SRC).xml_target() == "out.xml"


def test_set_string_after_umlauts_keeps_rest_intact():
    s, qs = model()
    mc = q_by_name(qs, "Q-1: Größe")
    new = s.apply([
        {"op": "set", "id": arg(mc, "name")["id"], "kind": "str", "value": 'Q-1: "Maße" neu'},
        {"op": "set", "id": arg(mc, "points")["id"], "kind": "num", "value": "1,5"},
    ])
    assert '"Q-1: \\"Maße\\" neu"' in new
    assert "points=1.5))" in new
    assert "# Überschrift mit Umlauten: äöü" in new
    assert "frac_split(2)" in new
    _, qs2 = model(new)
    assert q_by_name(qs2, 'Q-1: "Maße" neu')["builder"] == "multichoice"


def test_long_string_is_wrapped_and_aligned():
    s, qs = model()
    mc = q_by_name(qs, "Q-1: Größe")
    text = "<p>" + "Sehr langer Fragetext mit vielen Wörtern. " * 6 + "</p>"
    new = s.apply([{"op": "set", "id": arg(mc, "html")["id"], "kind": "str", "value": text}])
    _, qs2 = model(new)
    assert arg(q_by_name(qs2, "Q-1: Größe"), "html")["value"] == text
    lines = [ln for ln in new.splitlines() if "Sehr langer" in ln]
    assert len(lines) > 1 and len({len(ln) - len(ln.lstrip()) for ln in lines}) == 1


def test_expr_and_bool_edits_are_validated():
    s, qs = model()
    l1 = q_by_name(qs, "L-1")
    new = s.apply([{"op": "set", "id": arg(l1, "correct")["id"], "kind": "bool", "value": False}])
    assert 'truefalse("L-1", "<p>a</p>", False)' in new
    cz = q_by_name(qs, "Q-2: Lücke")
    with pytest.raises(EditError):
        s.apply([{"op": "set", "id": arg(cz, "html")["id"], "kind": "expr", "value": "f'<p>{'"}])
    with pytest.raises(EditError):
        s.apply([{"op": "set", "id": arg(mc_q(qs), "points")["id"], "kind": "num", "value": "zwei"}])


def mc_q(qs):
    return q_by_name(qs, "Q-1: Größe")


def test_list_append_and_remove():
    s, qs = model()
    answers = arg(mc_q(qs), "answers")
    new = s.apply([{"op": "list_append", "id": answers["id"]}])
    _, qs2 = model(new)
    assert len(arg(mc_q(qs2), "answers")["items"]) == 4
    assert '(-50, "falsch"),\n         (-50, "falsch")]' in new

    for idx in (0, 2):
        s, qs = model()
        new = s.apply([{"op": "list_remove", "id": arg(mc_q(qs), "answers")["id"], "index": idx}])
        items = arg(mc_q(model(new)[1]), "answers")["items"]
        assert len(items) == 2


def test_tuple_add_str():
    s, qs = model()
    first = arg(mc_q(qs), "answers")["items"][0]
    new = s.apply([{"op": "tuple_add_str", "id": first["id"]}])
    assert '[(100, "richtig", ""),' in new


def test_add_kw():
    s, qs = model()
    new = s.apply([{"op": "add_kw", "id": mc_q(qs)["id"], "key": "feedback"}])
    assert 'points=2, feedback="<p></p>"))' in new
    with pytest.raises(EditError):
        s.apply([{"op": "add_kw", "id": mc_q(qs)["id"], "key": "points"}])


def names(src):
    return [q["name"] for q in Script(src).model() if q["builder"] != "category"]


def test_unit_ops_on_statements():
    s, qs = model()
    essay_q = q_by_name(qs, "Q-3: Text")
    assert essay_q["can_up"] and not essay_q["can_down"]
    assert qs[0]["can_move"] and not qs[0]["can_up"] and not qs[0]["can_down"]

    new = s.apply([{"op": "move", "id": essay_q["id"], "dir": "up"}])
    assert names(new)[:3] == ["Q-1: Größe", "Q-3: Text", "Q-2: Lücke"]

    new = Script(SRC).apply([{"op": "delete", "id": essay_q["id"]}])
    assert "Q-3" not in new and names(new)[:2] == ["Q-1: Größe", "Q-2: Lücke"]

    s, qs = model()
    new = s.apply([{"op": "duplicate", "id": mc_q(qs)["id"]}])
    assert names(new)[:2] == ["Q-1: Größe", "Q-1: Größe (Kopie)"]

    s, qs = model()
    new = s.apply([{"op": "insert", "id": q_by_name(qs, "Q-2: Lücke")["id"], "builder": "matching"}])
    assert names(new)[:4] == ["Q-1: Größe", "Q-2: Lücke", "NEU: Titel", "Q-3: Text"]
    assert "\n    qs.append(matching(\n        \"NEU: Titel\"" in new


def test_unit_ops_on_list_elements():
    s, qs = model()
    l2 = q_by_name(qs, "L-2")
    new = s.apply([{"op": "move", "id": l2["id"], "dir": "up"}])
    assert names(new)[-2:] == ["L-2", "L-1"]
    new = Script(SRC).apply([{"op": "duplicate", "id": q_by_name(qs, "L-1")["id"]}])
    assert names(new)[-3:] == ["L-1", "L-1 (Kopie)", "L-2"]
    new = Script(SRC).apply([{"op": "delete", "id": l2["id"]}])
    assert names(new)[-1] == "L-1"
    ast.parse(new)


def test_conflicting_ops_rejected():
    s, qs = model()
    mc = mc_q(qs)
    with pytest.raises(EditError):
        s.apply([{"op": "set", "id": arg(mc, "name")["id"], "kind": "str", "value": "x"},
                 {"op": "delete", "id": mc["id"]}])


def test_py_str_roundtrip():
    for s in ['a "b" \\ c', "Zeile1\nZeile2", "ä" * 300, ""]:
        lit, _ = py_str(s, 8)
        assert ast.literal_eval("(" + lit + ")") == s
