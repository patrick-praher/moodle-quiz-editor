# moodle-quiz-editor (`mqedit`)

A small local web editor for **Python scripts that generate Moodle XML quizzes**.

The workflow: a script (`generate_moodle_quiz.py`) builds every question with helper calls like
`multichoice(...)`, `cloze(...)`, `essay(...)` and writes `moodle_quiz.xml`, which you import
into Moodle. Fixing details *inside Moodle* after the import means the script and the question
bank drift apart (and re-importing creates new question versions with the old points).
`mqedit` lets you make those edits **in the script**, then regenerates and previews the XML
right away, so the script stays the single source of truth.

![screenshot](docs/screenshot.png)

## Usage

```bash
# run straight from GitHub (needs uv)
uvx --from git+https://github.com/patrick-praher/moodle-quiz-editor mqedit generate_moodle_quiz.py

# or install it once
uv tool install git+https://github.com/patrick-praher/moodle-quiz-editor
cd my-exam-folder && mqedit        # opens generate_moodle_quiz.py
```

The browser opens at `http://127.0.0.1:8765/`.

* **Left:** all questions with their points (read from the generated XML) and the total.
* **Middle:** the selected question as a form: name, question text, answers with scores,
  feedback, points, and so on. Press **Ctrl/⌘+S** to save.
* **Right:** a preview built from the regenerated XML, showing correct answers, scores, cloze
  blanks filled in with the solution, embedded images, and warnings (for example: positive
  scores don't add up to 100 %, no 100 % answer, scores Moodle doesn't accept, a matching
  question with too few pairs).

You can also move questions up and down, duplicate, delete, insert a new question of any
type, add or remove answers, add per-answer feedback, add missing parameters (`points=`,
`feedback=`, …), and undo.

### Options

| Option | Default | |
|---|---|---|
| `script` | `generate_moodle_quiz.py` | the generator script |
| `--python` | `python3` on `PATH` | interpreter used to run the generator |
| `--xml` | first argument of `write_quiz(...)` | generated file to preview |
| `--validator` | `$MQEDIT_VALIDATOR` | optional script run as `python VALIDATOR quiz.xml` after each save |
| `--port` | `8765` | `0` picks any free port |
| `--no-browser` | | don't open a browser |

## How edits are applied

The script is parsed with Python's `ast` module. Every editable value maps to an exact
source range, and saving replaces **only that range**. Comments, blank lines, formatting
and everything else stay as they are. Long strings are wrapped into implicitly concatenated
lines that line up with the original.

* **Literals** (strings, numbers, `True`/`False`) are edited as plain form fields.
* **Computed values** (`frac_split(3)`, f-strings with `cz_num(...)`, variables, function
  calls) are shown as a Python expression field and saved exactly as typed.
* Every change is checked to still be valid Python before it is written.
* If the file changed on disk in the meantime (edited in VS Code, by an AI assistant, by
  `git checkout`…), the save is refused rather than overwriting it. Without unsaved edits the
  editor reloads automatically.
* *Undo* restores earlier versions of the file (kept in memory while `mqedit` is running).

Recognized builders (matched by function name, so `mx.multichoice(...)` works too):
`category`, `multichoice`, `truefalse`, `shortanswer`, `numerical`, `essay`, `matching`,
`cloze`, with the signatures of the `moodle_xml.py` helper library. Moving, deleting and
duplicating work for questions written as their own statement (`qs.append(multichoice(...))`)
or as an element of a list literal.

The server only listens on `127.0.0.1`, rejects requests with a foreign `Host` header and only
writes to the one script it was started with.

## Claude Code skill `moodle-exam`

[`skill/moodle-exam/`](skill/moodle-exam) is the [Claude Code](https://claude.com/claude-code)
skill that writes the generator scripts in the first place, from exam material (Markdown/PDF
exams, notebooks, a topic). It includes the `moodle_xml.py` helper library with the question
builders, a validator, and a template. Its section „Skriptaufbau" lays the scripts out so that
`mqedit` can turn as much as possible into form fields.

Install it by copying the folder into your skills directory:

```bash
cp -R skill/moodle-exam ~/.claude/skills/
```

The template and SKILL.md refer to the helper library at
`~/.claude-pabs/skills/moodle-exam/scripts`. If your skills are somewhere else, change that
path. Exam folder conventions and example paths in SKILL.md match the author's repositories.

## Claude Code skill `moodle-quiz-setup`

[`skill/moodle-quiz-setup/`](skill/moodle-quiz-setup) is the follow-up skill: with
the Claude in Chrome browser extension it imports the generated XML into the course
question bank and creates one quiz per class with standard exam settings (opening time,
30-minute limit, one attempt, group restriction, no feedback or points until manually graded,
one question per page, shuffled questions and answers). Each quiz draws a fixed number of
random questions per topic, plus fixed questions such as an essay. The generator has to put
each topic into its own category for this; SKILL.md describes how.

```bash
cp -R skill/moodle-quiz-setup ~/.claude/skills/
```

Course, group and question bank IDs are looked up in Moodle every time, not stored in the skill.

## Development

```bash
uv run --with pytest pytest
PYTHONPATH=src python3 -m moodle_quiz_editor path/to/generate_moodle_quiz.py
```

No runtime dependencies, only the standard library (Python ≥ 3.10).

## License

MIT
