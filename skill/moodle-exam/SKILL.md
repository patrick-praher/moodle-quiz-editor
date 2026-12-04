---
name: moodle-exam
description: Create Moodle quiz/exam questions as an importable Moodle XML file (with embedded images) from exam material — markdown/PDF exams, notebooks, solution notes or a topic. Use whenever the user wants a Moodle test, Moodle quiz, Moodle-Prüfung, Fragensammlung/Question bank import, or wants to turn an existing (analog) exam into Moodle questions.
---

# Moodle exam (Moodle XML)

Builds a `*.xml` file that the teacher imports via
**Kurs → Fragensammlung → Import → Format „Moodle XML"**. All questions land in one
category, images are embedded as base64, so the single XML file is self-contained.

Conventions in this repo (follow them unless the user says otherwise):

- Exams live in `Exams/<Jahrgang III|IV|V>/<YYYYMMDD>_<Name>/`. Write the generator script and the
  XML **into that exam folder**, next to the images.
- Question text, feedback and names in **German**; technical ML terms stay English
  (Accuracy, Recall, Hidden Layer, …). Use Austrian school register ("Berechne…", "Gib … an").
- One generator script per exam: `generate_moodle_quiz.py` → `moodle_quiz.xml`. Re-running the
  script must reproduce the XML (fixed seeds), so the teacher can tweak and regenerate.
- Question names: `<PREFIX>-<n>: <Kurztitel>` (e.g. `CM-3: Precision berechnen`) so they sort
  nicely in the question bank.
- Category: `$course$/<Thema>_<YYYYMMDD>` (e.g. `$course$/ConfusionMatrix_20260915`).

## Workflow

1. **Read the source material** in the exam folder (the `.md`/`.pdf` exam, notebooks,
   solution notes such as `ML.txt`, images). Work out the correct answers yourself and
   double-check calculations with Python — never trust a number you have not recomputed.
2. **Map each task to a question type** (see table). Prefer auto-graded types; use `essay`
   only for genuine explanations. Ask the user only if the point distribution or the positive
   class / ambiguity cannot be resolved from the material — and flag ambiguities (like which
   class is "positive") in the question text itself.
3. **Write `generate_moodle_quiz.py`**: copy `templates/generate_moodle_quiz.py` into the
   exam folder and replace the example questions. Follow **„Skriptaufbau"** below exactly,
   because the teacher edits the script afterwards with `mqedit`.
   The template imports the helper library from `~/.claude-pabs/skills/moodle-exam/scripts`.
   If this skill lives somewhere else, adjust that path. If the path is not stable (claude.ai
   sandbox), copy `scripts/moodle_xml.py` next to the generator instead, so the exam folder
   is standalone.
4. **Run it, then validate**: `python <this skill's directory>/scripts/validate_moodle_xml.py moodle_quiz.xml`.
   Fix every error. The validator checks well-formedness, legal grade fractions, cloze syntax,
   that every `@@PLUGINFILE@@` image is embedded, and that each question has a correct answer.
5. **Report**: list questions (name, type, points), total points, and anything the teacher
   should check by hand in Moodle (preview each question once after import). Remind the
   teacher that details can be fixed **before the import** with
   `uvx --from git+https://github.com/patrick-praher/moodle-quiz-editor mqedit` in the exam
   folder. It edits the script and regenerates the XML on save. Changes made in Moodle after
   the import don't flow back into the script, and re-importing creates new questions.

## Skriptaufbau (editierbar mit mqedit)

`mqedit` reads the script with `ast` and turns every **literal** argument of a builder call into
a form field. Anything computed is shown as a raw Python field. To get the most form fields,
and to keep scripts consistent across exams, follow these rules:

1. **Fixed skeleton** as in the template: docstring (topic, sources, how to run it), import
   block, `moodle_xml.IMAGE_DIR = …`, `CAT = "$course$/…"`, then helper functions for computed
   solutions, then one function per topic `q_<thema>()` that returns `qs`, and finally
   `write_quiz("moodle_quiz.xml", …)` with a **literal** filename under `__main__`.
2. **One question = one statement** `qs.append(<builder>(...))`, separated by a blank line.
   Section comments (`# ── Thema ──`) go *between* the statements. Don't build questions
   inside a list comprehension, in a loop or with a helper wrapper unless you need variants
   (see 7). Otherwise the questions can't be moved, duplicated or deleted in the editor.
3. **Argument order**: `name` and `html` positional, then the type-specific main argument
   positional (`answers` / `correct` / `value` / `pairs`), then **always keywords**: `single=`,
   `tol=`, `distractors=`, `points=`, `lines=`, `feedback=`, `graderinfo=`. **Always write
   `points=` explicitly** (except for cloze, where the blank weights decide), so the points are
   visible and editable.
4. **Texts as plain string literals**: name, question text, answer texts, feedback,
   graderinfo. Write long texts as implicitly concatenated `"..."` lines, never `+`, `.format()`
   or f-strings without a reason. Unique, literal names in the form `PREFIX-n: Kurztitel`,
   because the preview matches questions by name.
5. **Answers as a list literal of tuples** `(Bewertung, "Text"[, "Feedback"])`, one tuple per
   line. Scores as numbers (`100`, `0`, `-50`) or `frac_split(n)`.
6. **Computed values** (results of calculations, values from a data structure): compute them
   above the question functions into a well-named variable (`HOSTS_26 = hosts(26)`) or call
   the function directly in the argument. Text around them stays literal. Use f-strings only
   where a computed value really has to go into the text, and for **cloze** (`cz_*` fields
   inline in the f-string).
7. **Variants** (several versions of one question) are the only exception to rule 2: one
   function per varied question with a loop and a fixed seed, in its own sub-category. Say in
   the report that these questions can only be changed in the code.

## Choosing question types

| Exam task | Moodle type | Helper |
|---|---|---|
| Single number (Accuracy, z, count) | `numerical` with tolerance | `numerical()` |
| Several numbers / blanks in one context (fill a confusion matrix, count nodes per layer) | `cloze` | `cloze()` + `cz_num()`, `cz_mc()`, `cz_short()` |
| Choose one option | `multichoice` single | `multichoice(single=True)` |
| Choose all that apply | `multichoice` multi | `multichoice(single=False)` |
| Richtig/Falsch | `truefalse` | `truefalse()` |
| Short term ("Wie heißt…") | `shortanswer` (case-insensitive) | `shortanswer()` |
| Assign terms to definitions | `matching` | `matching()` |
| Explain / argue | `essay` (manual grading, add a Bewertungshinweis in `graderinfo`) | `essay()` |

Rules of thumb:

- **Numerical answers**: give a sensible absolute tolerance (e.g. `0.01` for ratios, `0` for
  counts). If percentages are plausible, either say "als Dezimalzahl (z. B. 0,75)" in the text
  or add the percentage as a second accepted answer (`alt_answers=[(75, 0.5)]`). Moodle accepts
  `,` and `.` as decimal separator.
- **Multichoice multi**: positive fractions of the correct options must sum to 100, wrong
  options get negative fractions (usually `-100/len(correct)` or `-50`). Only Moodle's legal
  fractions are allowed — use `frac_split(n)`, which returns the right value for n correct answers.
- **Distractors** must be plausible typical mistakes (swapped FP/FN, forgot a layer, divided by
  the wrong total), not random numbers. Add per-answer feedback explaining the mistake.
- **Images**: pass the PNG/SVG filename; the helper embeds it. Generate missing figures with
  matplotlib into the exam folder first (consistent style, `dpi=150`, no answer leaked in the
  image).
- **Variants** (different numbers per student): generate N variants of a question with a fixed
  seed, put them in a sub-category (`$course$/Thema/CM-3`) and tell the teacher to add a
  "Zufallsfrage" from that category to the quiz. Recompute every answer per variant.
- Always escape cloze answers via the helpers (they escape `} # ~ / " \`).
- `generalfeedback`: put the worked solution (Rechenweg) there — it is shown after the attempt.

## Files

- `scripts/moodle_xml.py` — question builders + `write_quiz()`; read its docstrings for the
  exact signatures.
- `scripts/validate_moodle_xml.py` — static checks before import.
- `templates/generate_moodle_quiz.py` — starting point for every new exam (all question
  types, follows „Skriptaufbau"). Run as is: 8 questions, 12.5 points, validator OK.
- Editor: https://github.com/patrick-praher/moodle-quiz-editor (`mqedit`).
- Previous examples: `~/Repos/nscs/Exams/V/20261203_QUIC_Moodle/generate_moodle_quiz.py`
  (follows the rules), `~/Repos/dsai/Exams/IV/20260326_Test/` (older, before the rules).
