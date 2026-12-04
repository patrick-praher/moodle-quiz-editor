"""Find Moodle question builder calls in a generator script and edit them in place.

The script is parsed with `ast`; every edit is a byte-range replacement in the original
source, so comments, formatting and computed expressions (``frac_split(4)``, f-strings,
variables) survive untouched. Only the literal that was changed gets rewritten.
"""
from __future__ import annotations

import ast
import hashlib
import re

# Signatures of the builders in moodle_xml.py (positional order matters).
BUILDERS = {
    "category": ["path", "info"],
    "multichoice": ["name", "html", "answers", "single", "shuffle", "image", "feedback", "points",
                    "numbering"],
    "truefalse": ["name", "html", "correct", "image", "feedback", "points", "fb_true", "fb_false"],
    "shortanswer": ["name", "html", "answers", "case_sensitive", "image", "feedback", "points"],
    "numerical": ["name", "html", "value", "tol", "alt_answers", "image", "feedback", "points"],
    "essay": ["name", "html", "points", "image", "feedback", "graderinfo", "lines", "template"],
    "matching": ["name", "html", "pairs", "image", "feedback", "points", "distractors"],
    "cloze": ["name", "html", "image", "feedback"],
}

# Optional parameters that can be added to a call, with the source inserted for them.
DEFAULTS = {
    "info": '""', "single": "True", "shuffle": "True", "image": '""', "feedback": '"<p></p>"',
    "points": "1", "numbering": '"abc"', "fb_true": '""', "fb_false": '""',
    "case_sensitive": "False", "tol": "0", "alt_answers": "[]", "graderinfo": '"<p></p>"',
    "lines": "10", "template": '""', "distractors": "[]",
}

TEMPLATES = {
    "multichoice": ['"NEU: Titel"', '"<p>Fragetext</p>"',
                    '[(100, "Richtige Antwort"),\n{i} (0, "Falsche Antwort", "Warum falsch")]',
                    "points=1"],
    "truefalse": ['"NEU: Titel"', '"<p>Aussage</p>"', "True", "points=1"],
    "shortanswer": ['"NEU: Titel"', '"<p>Fragetext</p>"', '[(100, "Antwort")]', "points=1"],
    "numerical": ['"NEU: Titel"', '"<p>Fragetext</p>"', "0", "tol=0", "points=1"],
    "essay": ['"NEU: Titel"', '"<p>Fragetext</p>"', "points=2",
              'graderinfo="<p>Bewertungshinweis</p>"'],
    "matching": ['"NEU: Titel"', '"<p>Ordne zu.</p>"',
                 '[("Begriff A", "Definition A"),\n{i} ("Begriff B", "Definition B"),\n'
                 '{i} ("Begriff C", "Definition C")]'],
    "cloze": ['"NEU: Titel"', '"<p>QUIC läuft über {1:SHORTANSWER:%100%UDP}.</p>"'],
}

LINE_WIDTH = 100


class EditError(Exception):
    pass


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def builder_name(func) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _esc(s: str) -> str:
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 32:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def py_str(s: str, col: int) -> tuple[str, bool]:
    """Python literal for s; long strings become implicitly concatenated lines aligned at col."""
    lit = _esc(s)
    if col + len(lit) <= LINE_WIDTH and "\n" not in s:
        return lit, False
    avail = max(40, LINE_WIDTH - col)
    chunks, cur = [], ""
    for tok in re.findall(r"[^\s]*\s*", s):
        if not tok:
            continue
        if cur and len(_esc(cur + tok)) > avail:
            chunks.append(cur)
            cur = ""
        cur += tok
        if "\n" in tok:
            chunks.append(cur)
            cur = ""
    if cur or not chunks:
        chunks.append(cur)
    return ("\n" + " " * col).join(_esc(c) for c in chunks), len(chunks) > 1


def _num_source(value) -> str:
    v = str(value).strip().replace(",", ".")
    try:
        lit = ast.literal_eval(v)
    except (ValueError, SyntaxError):
        raise EditError(f"Keine gültige Zahl: {value!r}")
    if isinstance(lit, bool) or not isinstance(lit, (int, float)):
        raise EditError(f"Keine gültige Zahl: {value!r}")
    return v


class Script:
    def __init__(self, text: str):
        self.text = text
        self.data = text.encode("utf-8")
        self.tree = ast.parse(text)
        self.hash = digest(text)
        self._line_starts = [0] + [i + 1 for i, b in enumerate(self.data) if b == 10]
        self.parents = {}
        for p in ast.walk(self.tree):
            for c in ast.iter_child_nodes(p):
                self.parents[c] = p
        self.calls = sorted(
            (n for n in ast.walk(self.tree)
             if isinstance(n, ast.Call) and builder_name(n.func) in BUILDERS),
            key=lambda n: (n.lineno, n.col_offset))
        self.calls_by_id = {self.nid(c): c for c in self.calls}
        self.nodes = {}  # id -> node for every editable node handed to the client
        self.units = {}  # unit node (stmt or list element) -> call
        for c in self.calls:
            u = self._unit_node(c)
            if u is not None:
                self.units[u] = c

    # ── positions ────────────────────────────────────────────────────────────

    def off(self, lineno: int, col: int) -> int:
        return self._line_starts[lineno - 1] + col

    def span(self, node) -> tuple[int, int]:
        return self.off(node.lineno, node.col_offset), self.off(node.end_lineno, node.end_col_offset)

    def nid(self, node) -> str:
        a, b = self.span(node)
        return f"{a}-{b}"

    def src(self, node) -> str:
        a, b = self.span(node)
        return self.data[a:b].decode("utf-8")

    def col_chars(self, node) -> int:
        ls = self._line_starts[node.lineno - 1]
        return len(self.data[ls:ls + node.col_offset].decode("utf-8"))

    def _line_end(self, lineno: int) -> int:
        return self._line_starts[lineno] if lineno < len(self._line_starts) else len(self.data)

    def full_lines(self, node) -> tuple[int, int] | None:
        """Byte span of the whole lines of a statement, if it stands alone on them."""
        a, b = self.span(node)
        start, end = self._line_starts[node.lineno - 1], self._line_end(node.end_lineno)
        if self.data[start:a].strip() or self.data[b:end].strip():
            return None
        return start, end

    # ── model for the client ─────────────────────────────────────────────────

    def enc(self, node) -> dict:
        d = {"id": self.nid(node)}
        self.nodes[d["id"]] = node
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            d.update(kind="bool", value=node.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            d.update(kind="str", value=node.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            d.update(kind="num", value=self.src(node))
        elif (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
              and isinstance(node.operand, ast.Constant)
              and isinstance(node.operand.value, (int, float))
              and not isinstance(node.operand.value, bool)):
            d.update(kind="num", value=self.src(node))
        elif isinstance(node, (ast.List, ast.Tuple)) and self.src(node)[:1] in "([":
            d.update(kind="list" if isinstance(node, ast.List) else "tuple",
                     items=[self.enc(e) for e in node.elts])
        else:
            d.update(kind="expr", value=self.src(node))
        return d

    def model(self) -> list[dict]:
        out = []
        for call in self.calls:
            b = builder_name(call.func)
            params = BUILDERS[b]
            args = []
            for i, a in enumerate(call.args):
                p = params[i] if i < len(params) and not isinstance(a, ast.Starred) else f"arg{i}"
                args.append({"param": p, "node": self.enc(a)})
            for kw in call.keywords:
                args.append({"param": kw.arg or "**", "node": self.enc(kw.value)})
            present = {a["param"] for a in args}
            name = call.args[0] if call.args else None
            unit = self._unit_node(call)
            out.append({
                "id": self.nid(call),
                "builder": b,
                "line": call.lineno,
                "name": name.value if isinstance(name, ast.Constant) and isinstance(name.value, str)
                else None,
                "args": args,
                "missing": [p for p in params if p not in present and p in DEFAULTS],
                "can_move": unit is not None,
                "can_up": unit is not None and self._neighbor(unit, -1) is not None,
                "can_down": unit is not None and self._neighbor(unit, 1) is not None,
            })
        return out

    def xml_target(self) -> str | None:
        for n in ast.walk(self.tree):
            if (isinstance(n, ast.Call) and builder_name(n.func) == "write_quiz" and n.args
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                return n.args[0].value
        return None

    # ── units: the thing that is moved / deleted / duplicated ────────────────

    def _unit_node(self, call):
        """`qs.append(call)` / bare `call` statement, or element of a list literal."""
        p = self.parents.get(call)
        stmt = None
        if isinstance(p, ast.Expr):
            stmt = p
        elif (isinstance(p, ast.Call) and p.args == [call] and not p.keywords
              and isinstance(self.parents.get(p), ast.Expr)):
            stmt = self.parents[p]
        if stmt is not None:
            return stmt if self.full_lines(stmt) else None
        if isinstance(p, ast.List):
            return call
        return None

    def _siblings(self, unit):
        p = self.parents[unit]
        if isinstance(unit, ast.stmt):
            for field in ("body", "orelse", "finalbody"):
                lst = getattr(p, field, None)
                if isinstance(lst, list) and unit in lst:
                    return lst
            return None
        return p.elts

    def _neighbor(self, unit, d):
        sib = self._siblings(unit)
        if sib is None:
            return None
        i = sib.index(unit) + d
        if 0 <= i < len(sib) and sib[i] in self.units:
            return sib[i]
        return None

    def _unit_span(self, unit):
        return self.full_lines(unit) if isinstance(unit, ast.stmt) else self.span(unit)

    # ── edits ────────────────────────────────────────────────────────────────

    def _leaf_source(self, node, op) -> str:
        kind = op.get("kind")
        if kind == "str":
            text, multi = py_str(str(op.get("value", "")), self.col_chars(node))
            if multi and self._needs_parens(node):
                text, _ = py_str(str(op.get("value", "")), self.col_chars(node) + 1)
                text = "(" + text + ")"
            return text
        if kind == "num":
            return _num_source(op.get("value"))
        if kind == "bool":
            return "True" if op.get("value") else "False"
        if kind == "expr":
            code = str(op.get("value", ""))
            try:
                ast.parse(code.strip(), mode="eval")
            except SyntaxError as e:
                raise EditError(f"Ungültiger Python-Ausdruck: {e.msg} ({code[:60]!r})")
            return code.strip()
        raise EditError(f"Unbekannter Feldtyp {kind!r}")

    def _needs_parens(self, node) -> bool:
        p = self.parents.get(node)
        if isinstance(p, (ast.Call, ast.keyword, ast.List, ast.Dict, ast.Set)):
            return False
        if isinstance(p, ast.Tuple) and self.src(p).startswith("("):
            return False
        return True

    def _node(self, nid):
        node = self.nodes.get(nid)
        if node is None:
            raise EditError(f"Feld {nid} nicht gefunden — bitte neu laden")
        return node

    def _call(self, cid):
        call = self.calls_by_id.get(cid)
        if call is None:
            raise EditError(f"Frage {cid} nicht gefunden — bitte neu laden")
        return call

    def apply(self, ops: list[dict]) -> str:
        """Return the new source text after applying ops (does not write anything)."""
        if not self.nodes:
            self.model()
        reps = []  # (start, end, new_text)
        for op in ops:
            reps += self._op(op)
        reps.sort(key=lambda r: r[0])
        for (a1, b1, _), (a2, _, _) in zip(reps, reps[1:]):
            if a2 < b1:
                raise EditError("Überlappende Änderungen — bitte zuerst speichern")
        data = self.data
        for a, b, new in reversed(reps):
            data = data[:a] + new.encode("utf-8") + data[b:]
        text = data.decode("utf-8")
        try:
            ast.parse(text)
        except SyntaxError as e:
            raise EditError(f"Die Änderung ergibt ungültiges Python (Zeile {e.lineno}: {e.msg})")
        return text

    def _op(self, op) -> list[tuple[int, int, str]]:
        kind = op.get("op")
        if kind == "set":
            node = self._node(op["id"])
            a, b = self.span(node)
            return [(a, b, self._leaf_source(node, op))]

        if kind == "add_kw":
            call = self._call(op["id"])
            key = op["key"]
            if key not in DEFAULTS or any(k.arg == key for k in call.keywords):
                raise EditError(f"Parameter {key} kann nicht ergänzt werden")
            last = (call.args + [k.value for k in call.keywords])
            if last:
                end = max(self.span(n)[1] for n in last)
                return [(end, end, f", {key}={DEFAULTS[key]}")]
            end = self.span(call)[1] - 1
            return [(end, end, f"{key}={DEFAULTS[key]}")]

        if kind == "list_append":
            node = self._node(op["id"])
            if not isinstance(node, (ast.List, ast.Tuple)):
                raise EditError("Kein Listenfeld")
            a, b = self.span(node)
            if not node.elts:
                new = '""' + ("," if isinstance(node, ast.Tuple) else "")
                return [(a + 1, b - 1, new)]
            last = node.elts[-1]
            # one element per line (or long elements) → keep that layout, else inline
            multiline = (last.lineno != node.lineno or "\n" in self.src(last)
                         or len(self.src(last)) > 40)
            sep = ",\n" + " " * self.col_chars(last) if multiline else ", "
            end = self.span(last)[1]
            return [(end, end, sep + self.src(last))]

        if kind == "tuple_add_str":
            node = self._node(op["id"])
            if not isinstance(node, ast.Tuple) or not node.elts:
                raise EditError("Kein Tupel")
            end = self.span(node.elts[-1])[1]
            return [(end, end, ', ""')]

        if kind == "list_remove":
            node = self._node(op["id"])
            if not isinstance(node, (ast.List, ast.Tuple)):
                raise EditError("Kein Listenfeld")
            i, elts = int(op["index"]), node.elts
            if not 0 <= i < len(elts):
                raise EditError("Eintrag nicht gefunden")
            if len(elts) == 1:
                a, b = self.span(node)
                return [(a + 1, b - 1, "")]
            if i < len(elts) - 1:
                return [(self.span(elts[i])[0], self.span(elts[i + 1])[0], "")]
            return [(self.span(elts[i - 1])[1], self.span(elts[i])[1], "")]

        if kind in ("delete", "duplicate", "move", "insert"):
            call = self._call(op["id"])
            unit = self._unit_node(call)
            if unit is None:
                raise EditError("Diese Frage steht nicht als eigene Anweisung bzw. Listeneintrag "
                                "— bitte direkt im Skript bearbeiten")
            return getattr(self, f"_unit_{kind}")(unit, call, op)

        raise EditError(f"Unbekannte Operation {kind!r}")

    def _unit_delete(self, unit, call, op):
        if isinstance(unit, ast.stmt):
            a, b = self.full_lines(unit)
            return [(a, b, "")]
        elts = self.parents[unit].elts
        i = elts.index(unit)
        if len(elts) == 1:
            a, b = self.span(unit)
            return [(a, b, "")]
        if i < len(elts) - 1:
            return [(self.span(unit)[0], self.span(elts[i + 1])[0], "")]
        return [(self.span(elts[i - 1])[1], self.span(unit)[1], "")]

    def _copy_source(self, unit, call, a):
        """Source of the unit span starting at a, with ' (Kopie)' appended to the name."""
        _, b = self._unit_span(unit)
        text = self.data[a:b]
        name = call.args[0] if call.args else None
        if isinstance(name, ast.Constant) and isinstance(name.value, str):
            na, nb = self.span(name)
            lit, _ = py_str(name.value + " (Kopie)", 0)
            text = text[:na - a] + lit.encode("utf-8") + text[nb - a:]
        return text.decode("utf-8")

    def _unit_duplicate(self, unit, call, op):
        if isinstance(unit, ast.stmt):
            a, b = self.full_lines(unit)
            return [(b, b, "\n" + self._copy_source(unit, call, a))]
        a, b = self.span(unit)
        return [(b, b, ",\n" + " " * self.col_chars(unit) + self._copy_source(unit, call, a))]

    def _unit_move(self, unit, call, op):
        other = self._neighbor(unit, -1 if op.get("dir") == "up" else 1)
        if other is None:
            raise EditError("Kann nicht weiter verschoben werden")
        (a1, b1), (a2, b2) = self._unit_span(unit), self._unit_span(other)
        s1, s2 = self.data[a1:b1].decode("utf-8"), self.data[a2:b2].decode("utf-8")
        return [(a1, b1, s2), (a2, b2, s1)]

    def _unit_insert(self, unit, call, op):
        builder = op.get("builder")
        if builder not in TEMPLATES:
            raise EditError(f"Unbekannter Fragetyp {builder!r}")
        prefix = self.src(call.func)[:-len(builder_name(call.func))]
        col = self.col_chars(unit)
        ind = " " * (col + 4)
        parts = [p.replace("{i}", ind) for p in TEMPLATES[builder]]
        tmpl = f"{prefix}{builder}(\n" + ",\n".join(ind + p for p in parts) + ")"
        if isinstance(unit, ast.stmt):
            a, b = self.full_lines(unit)
            ca, cb = self.span(call)
            stmt = (self.data[a:ca].decode("utf-8") + tmpl + self.data[cb:b].decode("utf-8"))
            return [(b, b, "\n" + stmt)]
        _, b = self.span(unit)
        tmpl = f"{prefix}{builder}(\n" + ",\n".join(" " * (col + 4) + p for p in parts) + ")"
        return [(b, b, ",\n" + " " * col + tmpl)]
