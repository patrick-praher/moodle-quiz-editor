#!/usr/bin/env python3
"""Static checks for a Moodle XML question file before import.

    python validate_moodle_xml.py moodle_quiz.xml

Exit code 1 if any ERROR was found. Prints a summary table (name, type, points).
"""
import re
import sys
import xml.etree.ElementTree as ET

LEGAL = [100, 90, 83.33333, 80, 75, 70, 66.66667, 60, 50, 40, 33.33333, 30, 25, 20,
         16.66667, 14.28571, 12.5, 11.11111, 10, 5, 0]
CLOZE_TYPES = {"NUMERICAL", "NM", "SHORTANSWER", "SA", "MW", "SHORTANSWER_C", "SAC", "MWC",
               "MULTICHOICE", "MC", "MULTICHOICE_V", "MCV", "MULTICHOICE_H", "MCH",
               "MULTICHOICE_S", "MCS", "MULTICHOICE_VS", "MCVS", "MULTICHOICE_HS", "MCHS",
               "MULTIRESPONSE", "MR", "MULTIRESPONSE_H", "MRH", "MULTIRESPONSE_S", "MRS",
               "MULTIRESPONSE_HS", "MRHS"}

errors, warnings = [], []


def legal(f: float) -> bool:
    return any(abs(abs(f) - l) < 0.001 for l in LEGAL)


def split_unescaped(s, ch):
    return re.split(r"(?<!\\)" + re.escape(ch), s)


def cloze_fields(text):
    """Yield the inside of each {…} cloze field, honouring backslash escapes."""
    i, n = 0, len(text)
    while i < n:
        if text[i] == "{" and (i == 0 or text[i - 1] != "\\"):
            j = i + 1
            while j < n and not (text[j] == "}" and text[j - 1] != "\\"):
                j += 1
            yield text[i + 1:j]
            i = j
        i += 1


def check_cloze(name, text):
    total = 0.0
    fields = [f for f in cloze_fields(text) if re.match(r"^\d*:[A-Z_]+:", f)]
    if not fields:
        errors.append(f"{name}: cloze question without any {{n:TYPE:…}} field")
    for f in fields:
        weight, kind, body = f.split(":", 2)
        total += float(weight or 1)
        if kind not in CLOZE_TYPES:
            errors.append(f"{name}: unknown cloze type '{kind}'")
            continue
        answers = split_unescaped(body, "~")
        has_full = False
        for a in answers:
            a = split_unescaped(a, "#")[0]
            m = re.match(r"^(=|%(-?[\d.]+)%)?(.*)$", a, re.S)
            frac = 100.0 if m.group(1) == "=" else float(m.group(2)) if m.group(2) else 0.0
            has_full |= frac == 100
            if m.group(2) and not legal(frac):
                errors.append(f"{name}: illegal cloze fraction {frac}")
            if kind in ("NUMERICAL", "NM") and frac > 0:
                val = m.group(3).split(":")[0]
                try:
                    float(val)
                except ValueError:
                    errors.append(f"{name}: numerical cloze answer '{val}' is not a number")
        if not has_full:
            errors.append(f"{name}: cloze field '{{{f[:40]}…}}' has no 100% answer")
    return total


def main(path):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        print(f"ERROR: not well-formed XML: {e}")
        return 1
    rows, total = [], 0.0
    for q in root.findall("question"):
        qt = q.get("type")
        if qt == "category":
            rows.append(("[category] " + (q.findtext("category/text") or ""), "", ""))
            continue
        name = q.findtext("name/text") or "<no name>"
        text = q.findtext("questiontext/text") or ""
        embedded = {f.get("name") for f in q.findall("questiontext/file")}
        for ref in re.findall(r"@@PLUGINFILE@@/([^\"'\s>?]+)", text):
            if ref not in embedded:
                errors.append(f"{name}: image '{ref}' referenced but not embedded")
        fracs = [float(a.get("fraction", 0)) for a in q.findall("answer")]
        for f in fracs:
            if not legal(f):
                errors.append(f"{name}: illegal answer fraction {f}")
        pts = float(q.findtext("defaultgrade") or 1)
        if qt == "multichoice":
            single = (q.findtext("single") or "true").strip() in ("true", "1")
            if single and max(fracs, default=0) != 100:
                errors.append(f"{name}: single-choice without a 100% answer")
            if not single and abs(sum(f for f in fracs if f > 0) - 100) > 0.1:
                errors.append(f"{name}: multi-choice positive fractions sum to "
                              f"{sum(f for f in fracs if f > 0):.2f}, not 100")
            if len(fracs) < 3:
                warnings.append(f"{name}: only {len(fracs)} options")
        elif qt in ("numerical", "shortanswer", "truefalse"):
            if 100 not in fracs:
                errors.append(f"{name}: no answer with fraction 100")
        elif qt == "cloze":
            pts = check_cloze(name, text)
        elif qt == "matching":
            if len([s for s in q.findall("subquestion") if (s.findtext("text") or "").strip()]) < 2:
                errors.append(f"{name}: matching needs at least 2 subquestions")
        elif qt == "essay":
            if not (q.findtext("graderinfo/text") or "").strip():
                warnings.append(f"{name}: essay without graderinfo (Bewertungshinweis)")
        total += pts
        rows.append((name, qt, f"{pts:g}"))

    w = max(len(r[0]) for r in rows) if rows else 10
    for r in rows:
        print(f"{r[0]:<{w}}  {r[1]:<12} {r[2]}")
    print(f"\nTotal points: {total:g}")
    for m in warnings:
        print("WARNING:", m)
    for m in errors:
        print("ERROR:", m)
    print("OK" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
