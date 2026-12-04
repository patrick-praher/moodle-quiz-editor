"""
moodle_xml.py — small helper library to build Moodle XML question banks.

Usage (in an exam folder's generate_moodle_quiz.py):

    from moodle_xml import *
    qs = [
        category("$course$/ConfusionMatrix_20260915"),
        numerical("CM-1: Accuracy", "<p>Berechne die Accuracy.</p>", 0.7, tol=0.01,
                  image="ConfusionMatrix.png", feedback="<p>(TP+TN)/n = 7/10</p>"),
    ]
    write_quiz("moodle_quiz.xml", qs)

Every builder returns an XML string for one <question>. Images are looked up relative to
`IMAGE_DIR` (defaults to the directory of the calling script / cwd) and embedded as base64.
"""

from __future__ import annotations

import base64
import mimetypes
import os
from html import escape as _esc

IMAGE_DIR = os.getcwd()

# Fractions Moodle accepts for answers (positive; negatives are the same values with '-').
LEGAL_FRACTIONS = [100, 90, 83.33333, 80, 75, 70, 66.66667, 60, 50, 40, 33.33333, 30, 25,
                   20, 16.66667, 14.28571, 12.5, 11.11111, 10, 5, 0]


def frac_split(n: int) -> float:
    """Legal Moodle fraction for one of n equally weighted correct answers (100/n)."""
    target = 100 / n
    best = min(LEGAL_FRACTIONS, key=lambda f: abs(f - target))
    if abs(best - target) > 0.01:
        raise ValueError(f"100/{n} is not a legal Moodle fraction; use weights instead")
    return best


# ── low-level helpers ──────────────────────────────────────────────────────────

def _cd(text: str) -> str:
    return "<![CDATA[" + (text or "").replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _txt(tag: str, html: str, fmt: str = "html", extra: str = "") -> str:
    return f'<{tag} format="{fmt}"><text>{_cd(html)}</text>{extra}</{tag}>'


def _images(image):
    if not image:
        return [], ""
    names = [image] if isinstance(image, str) else list(image)
    html = "".join(
        f'<p><img src="@@PLUGINFILE@@/{os.path.basename(n)}" alt="{_esc(os.path.basename(n))}" '
        f'style="max-width:100%;height:auto;" /></p>' for n in names)
    return names, html


def _files(names) -> str:
    out = []
    for n in names:
        path = n if os.path.isabs(n) else os.path.join(IMAGE_DIR, n)
        with open(path, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode()
        out.append(f'<file name="{_esc(os.path.basename(n))}" path="/" encoding="base64">{b64}</file>')
    return "".join(out)


def _qtext(html: str, image) -> str:
    names, img_html = _images(image)
    return _txt("questiontext", img_html + html, extra=_files(names))


def _head(qtype: str, name: str, html: str, image, feedback: str, points: float) -> str:
    return (f'\n  <question type="{qtype}">\n'
            f"    <name><text>{_esc(name)}</text></name>\n"
            f"    {_qtext(html, image)}\n"
            f"    {_txt('generalfeedback', feedback)}\n"
            f"    <defaultgrade>{points}</defaultgrade>\n"
            f"    <penalty>0.3333333</penalty>\n"
            f"    <hidden>0</hidden>\n")


# ── question builders ─────────────────────────────────────────────────────────

def category(path: str, info: str = "") -> str:
    """Category marker; all following questions are imported into it."""
    return (f'\n  <question type="category">\n'
            f"    <category><text>{_esc(path)}</text></category>\n"
            f"    {_txt('info', info)}\n  </question>")


def multichoice(name, html, answers, single=True, shuffle=True, image=None,
                feedback="", points=1, numbering="abc") -> str:
    """answers: list of (fraction, text_html[, feedback_html]).
    single=True: exactly one answer with 100. single=False: positives sum to 100."""
    ans = ""
    for a in answers:
        frac, text, fb = (a + ("",))[:3]
        ans += (f'\n    <answer fraction="{frac}" format="html"><text>{_cd(text)}</text>'
                f"{_txt('feedback', fb)}</answer>")
    return (_head("multichoice", name, html, image, feedback, points)
            + f"    <single>{'true' if single else 'false'}</single>\n"
            f"    <shuffleanswers>{'true' if shuffle else 'false'}</shuffleanswers>\n"
            f"    <answernumbering>{numbering}</answernumbering>\n"
            f"    <showstandardinstruction>0</showstandardinstruction>\n"
            f"    {_txt('correctfeedback', '<p>Richtig!</p>')}\n"
            f"    {_txt('partiallycorrectfeedback', '<p>Teilweise richtig.</p>')}\n"
            f"    {_txt('incorrectfeedback', '<p>Falsch.</p>')}\n"
            f"    <shownumcorrect/>{ans}\n  </question>")


def truefalse(name, html, correct: bool, image=None, feedback="", points=1,
              fb_true="", fb_false="") -> str:
    t, f = (100, 0) if correct else (0, 100)
    return (_head("truefalse", name, html, image, feedback, points)
            + f'    <answer fraction="{t}" format="moodle_auto_format"><text>true</text>{_txt("feedback", fb_true)}</answer>\n'
            f'    <answer fraction="{f}" format="moodle_auto_format"><text>false</text>{_txt("feedback", fb_false)}</answer>\n'
            "  </question>")


def shortanswer(name, html, answers, case_sensitive=False, image=None, feedback="",
                points=1) -> str:
    """answers: list of (fraction, text[, feedback]). '*' is a wildcard in Moodle."""
    ans = "".join(
        f'\n    <answer fraction="{a[0]}" format="moodle_auto_format"><text>{_esc(a[1])}</text>'
        f"{_txt('feedback', a[2] if len(a) > 2 else '')}</answer>" for a in answers)
    return (_head("shortanswer", name, html, image, feedback, points)
            + f"    <usecase>{1 if case_sensitive else 0}</usecase>{ans}\n  </question>")


def numerical(name, html, value, tol=0.0, alt_answers=(), image=None, feedback="",
              points=1) -> str:
    """value: correct number (100%). alt_answers: [(value, tol[, fraction[, feedback]]), ...]
    e.g. the same result in percent."""
    def one(v, t, frac=100, fb="<p>Richtig!</p>"):
        return (f'\n    <answer fraction="{frac}" format="moodle_auto_format"><text>{v}</text>'
                f"{_txt('feedback', fb)}<tolerance>{t}</tolerance></answer>")
    ans = one(value, tol) + "".join(one(*a) for a in alt_answers)
    return (_head("numerical", name, html, image, feedback, points) + ans
            + "\n    <unitgradingtype>0</unitgradingtype><unitpenalty>0.1</unitpenalty>"
              "<showunits>3</showunits><unitsleft>0</unitsleft>\n  </question>")


def essay(name, html, points=2, image=None, feedback="", graderinfo="", lines=10,
          template="") -> str:
    """Manually graded. graderinfo = Bewertungshinweis for the teacher (Musterlösung)."""
    return (_head("essay", name, html, image, feedback, points)
            + "    <responseformat>editor</responseformat>\n"
            "    <responserequired>1</responserequired>\n"
            f"    <responsefieldlines>{lines}</responsefieldlines>\n"
            "    <attachments>0</attachments><attachmentsrequired>0</attachmentsrequired>\n"
            f"    {_txt('graderinfo', graderinfo)}\n"
            f"    {_txt('responsetemplate', template)}\n  </question>")


def matching(name, html, pairs, image=None, feedback="", points=None, distractors=()) -> str:
    """pairs: [(question_html, answer_text)]; distractors: extra answer_texts without a question."""
    sub = "".join(
        f'\n    <subquestion format="html"><text>{_cd(q)}</text><answer><text>{_esc(a)}</text></answer></subquestion>'
        for q, a in pairs)
    sub += "".join(
        f'\n    <subquestion format="html"><text></text><answer><text>{_esc(a)}</text></answer></subquestion>'
        for a in distractors)
    return (_head("matching", name, html, image, feedback, points or len(pairs))
            + f"    <shuffleanswers>true</shuffleanswers>{sub}\n"
            f"    {_txt('correctfeedback', '<p>Richtig!</p>')}\n"
            f"    {_txt('partiallycorrectfeedback', '<p>Teilweise richtig.</p>')}\n"
            f"    {_txt('incorrectfeedback', '<p>Falsch.</p>')}\n  </question>")


def cloze(name, html, image=None, feedback="") -> str:
    """html contains cloze fields built with cz_num / cz_short / cz_mc.
    Points = sum of the field weights (Moodle computes it)."""
    return _head("cloze", name, html, image, feedback, 1) + "  </question>"


# ── cloze field builders ──────────────────────────────────────────────────────

def _cz_esc(s) -> str:
    s = str(s)
    for ch in ["\\", "}", "#", "~", "/", '"']:
        s = s.replace(ch, "\\" + ch)
    return s


def cz_num(value, tol=0, weight=1, fb="", alts=()) -> str:
    """Numerical blank. alts: [(value, tol, percent)] for partial/alternative answers."""
    parts = [f"%100%{value}:{tol}" + (f"#{_cz_esc(fb)}" if fb else "")]
    parts += [f"%{p}%{v}:{t}" for v, t, p in alts]
    return "{" + f"{weight}:NUMERICAL:" + "~".join(parts) + "}"


def cz_short(correct, weight=1, alts=(), case_sensitive=False) -> str:
    """Short-answer blank. correct: str or list of accepted strings. alts: [(text, percent)]."""
    accepted = [correct] if isinstance(correct, str) else list(correct)
    parts = [f"%100%{_cz_esc(c)}" for c in accepted] + [f"%{p}%{_cz_esc(t)}" for t, p in alts]
    kind = "SHORTANSWER_C" if case_sensitive else "SHORTANSWER"
    return "{" + f"{weight}:{kind}:" + "~".join(parts) + "}"


def cz_mc(options, correct, weight=1, style="MULTICHOICE_S") -> str:
    """Drop-down blank. options: list of str; correct: the correct option string (or index).
    style: MULTICHOICE(_S) = dropdown, MULTICHOICE_V(_S) = vertical radio, _H = horizontal."""
    idx = options.index(correct) if isinstance(correct, str) else correct
    parts = [("%100%" if i == idx else "") + _cz_esc(o) for i, o in enumerate(options)]
    return "{" + f"{weight}:{style}:" + "~".join(parts) + "}"


# ── output ────────────────────────────────────────────────────────────────────

def write_quiz(path: str, questions, title: str = "") -> str:
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<quiz>\n'
           + (f"  <!-- {_esc(title)} -->\n" if title else "")
           + "  <!-- Import: Fragensammlung → Import → Moodle XML -->\n"
           + "".join(questions) + "\n</quiz>\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(xml)
    n = sum(1 for q in questions if 'type="category"' not in q)
    print(f"Wrote {path} ({n} questions)")
    return path
