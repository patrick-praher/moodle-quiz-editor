"""Read a generated Moodle XML file into a preview model (points, answers, warnings)."""
from __future__ import annotations

import html
import mimetypes
import re
import xml.etree.ElementTree as ET

LEGAL_FRACTIONS = [100, 90, 83.33333, 80, 75, 70, 66.66667, 60, 50, 40, 33.33333, 30, 25,
                   20, 16.66667, 14.28571, 12.5, 11.11111, 10, 5, 0]

CLOZE_RE = re.compile(r"\{(\d*):([A-Z_]+):((?:\\.|[^\\}])*)\}")
UNESC_RE = re.compile(r"\\(.)")


def _t(el, path: str) -> str:
    found = el.find(path)
    return (found.text or "") if found is not None else ""


def _legal(f: float) -> bool:
    return any(abs(abs(f) - lf) < 0.01 for lf in LEGAL_FRACTIONS)


def _cloze_part(part: str):
    m = re.match(r"^(?:%(-?[\d.]+)%|(=))?(.*)$", part, re.S)
    frac = 100.0 if m.group(2) else float(m.group(1) or 0)
    ans = re.split(r"(?<!\\)#", m.group(3), maxsplit=1)[0]
    return frac, UNESC_RE.sub(r"\1", ans)


def render_cloze(text: str):
    """Replace cloze fields with highlighted solution spans; return (html, points, n_fields)."""
    total, count = 0.0, 0

    def repl(m):
        nonlocal total, count
        weight = float(m.group(1) or 1)
        kind = m.group(2)
        parts = [_cloze_part(p) for p in re.split(r"(?<!\\)~", m.group(3))]
        total += weight
        count += 1
        correct = [a for f, a in parts if f == 100] or ["(keine 100 %-Antwort!)"]
        if kind.startswith(("NUMERICAL", "NM")):
            shown = " | ".join(a.replace(":", " ± ") for a in correct)
        else:
            shown = " | ".join(correct)
        title = f"{kind}, {weight:g} P: " + " ~ ".join(
            f"{a} ({f:g} %)" for f, a in parts)
        cls = "blank" if correct[0] != "(keine 100 %-Antwort!)" else "blank bad"
        return (f'<span class="{cls}" title="{html.escape(title)}">'
                f"{'▾ ' if kind.startswith(('MULTICHOICE', 'MC')) else ''}"
                f"{html.escape(shown)}</span>")

    return CLOZE_RE.sub(repl, text), total, count


def parse(xml_path: str) -> dict:
    root = ET.parse(xml_path).getroot()
    questions, category = [], None
    for q in root.findall("question"):
        qtype = q.get("type")
        if qtype == "category":
            category = _t(q, "category/text")
            continue
        files = {}
        for f in q.iter("file"):
            mime = mimetypes.guess_type(f.get("name", ""))[0] or "application/octet-stream"
            files[f.get("name")] = f"data:{mime};base64,{(f.text or '').strip()}"

        def rich(path):
            s = _t(q, path)
            for name, uri in files.items():
                s = s.replace(f"@@PLUGINFILE@@/{name}", uri)
            return s

        d = {
            "type": qtype, "name": _t(q, "name/text"), "category": category,
            "text": rich("questiontext/text"), "feedback": rich("generalfeedback/text"),
            "points": float(_t(q, "defaultgrade") or 1), "answers": [], "warnings": [],
        }
        w = d["warnings"]
        for a in q.findall("answer"):
            d["answers"].append({
                "fraction": float(a.get("fraction", 0)), "text": _t(a, "text"),
                "feedback": _t(a, "feedback/text"), "tolerance": _t(a, "tolerance"),
            })
        fracs = [a["fraction"] for a in d["answers"]]

        if qtype == "multichoice":
            d["single"] = _t(q, "single") == "true"
            if d["single"] and 100 not in fracs:
                w.append("Keine Antwort mit 100 %.")
            if not d["single"]:
                pos = sum(f for f in fracs if f > 0)
                if abs(pos - 100) > 0.5:
                    w.append(f"Die positiven Bewertungen ergeben {pos:g} % statt 100 %.")
                if not any(f < 0 for f in fracs):
                    w.append("Keine negativen Bewertungen — Alles-Ankreuzen gibt volle Punkte.")
            bad = [f for f in fracs if not _legal(f)]
            if bad:
                w.append(f"Moodle kennt diese Bewertungen nicht: {', '.join(f'{f:g}' for f in bad)}")
        elif qtype in ("shortanswer", "numerical") and 100 not in fracs:
            w.append("Keine Antwort mit 100 %.")
        elif qtype == "matching":
            d["pairs"] = [{"q": _t(s, "text"), "a": _t(s, "answer/text")}
                          for s in q.findall("subquestion")]
            n_q = sum(1 for p in d["pairs"] if p["q"].strip())
            if n_q < 2 or len(d["pairs"]) < 3:
                w.append("Moodle verlangt mindestens 2 Fragen und 3 Antworten.")
        elif qtype == "essay":
            d["graderinfo"] = _t(q, "graderinfo/text")
        elif qtype == "cloze":
            d["text"], d["points"], n = render_cloze(d["text"])
            if not n:
                w.append("Keine Lückenfelder gefunden.")
        if "@@PLUGINFILE@@" in d["text"]:
            w.append("Bild ist nicht eingebettet (@@PLUGINFILE@@ ohne <file>).")
        questions.append(d)
    return {"questions": questions, "total": sum(q["points"] for q in questions)}
