---
name: moodle-quiz-setup
description: Create and configure a Moodle quiz (Test) for an exam in the browser with Claude in Chrome — import the Moodle XML into the course question bank, create one quiz per class with the standard exam settings (date, 30 min, 1 attempt, group restriction, no feedback/points until reviewed, one question per page, shuffled), and add random questions per topic plus fixed questions. Use when the user wants a Moodle test/Prüfung created, scheduled or configured in a course, e.g. "create the exam in Moodle for 5A and 5B". For writing the questions/XML itself use the moodle-exam skill first.
---

# Moodle quiz setup (exam settings)

Turns an imported question set into ready-to-run Moodle quizzes. The questions come from the
`moodle-exam` skill (`generate_moodle_quiz.py` → `moodle_quiz.xml`).

## Standard exam settings (defaults — ask only if the user says otherwise)

| Setting (form field) | Value |
|---|---|
| Name (`name`) | `Test <Fach> <DD.MM.YYYY> <Klasse>`, e.g. `Test DSAI 21.12.2026 5B` |
| Öffnung (`timeopen[*]`) | lesson start given by the user |
| Schließung (`timeclose[*]`) | open + **40 min** (time limit + 10 min buffer) unless given |
| Zeitbegrenzung (`timelimit[*]`) | **30 min**, `overduehandling = autosubmit` |
| Versuche (`attempts`) | **1** |
| Bestwertung (`grade`) | **100** (slot marks are scaled) |
| Neue Seite (`questionsperpage`) | **1** question per page, `navmethod = free` |
| Antworten mischen (`shuffleanswers`) | **1** |
| Frageverhalten (`preferredbehaviour`) | **deferredfeedback** |
| Überprüfungsoptionen (`*during/*immediately/*open/*closed`) | **all off** — "Der Versuch während" cannot be unchecked, that is fine. Teacher enables them after manual grading. |
| Verfügbarkeit (`visible`) | 1 (students cannot start before `timeopen`); ask if the teacher prefers hidden |
| Zugriffsbeschränkung (`availabilityconditionsjson`) | `{"op":"&","c":[{"type":"group","id":<groupid>}],"showc":[false]}` — one quiz per class, hidden from the other group |
| Fragen mischen (edit page, per section) | **on** |

Question selection: **3 random questions per topic**, each random slot **1 mark**; essays are
**not** in the random pools (uneven workload) — one fixed essay for everyone with its own mark
(e.g. 4). Confirm the per-topic count and the essay choice with the user.

## Prerequisite: categories in the XML

Random slots need **one category per topic**. The generator must emit
`category(f"{CAT}/<Topic>")` at the start of each `q_<topic>()` and put essays in
`q_essays()` → `{CAT}/Essay`. Use a separate `CAT` per class (`$course$/<Fach>_<Datum>_5A`)
so classes never share pools. Regenerate + validate before importing.

## Workflow (Claude in Chrome)

Load the tools in one ToolSearch call (tabs_context_mcp, tabs_create_mcp, navigate, computer,
find, read_page, get_page_text, javascript_tool, form_input, file_upload, browser_batch).
The user asked for these changes, so form submits in their course are authorised; still
**never** create things in a different course than the one named.

1. **Look up IDs** (they change every school year — never hard-code from memory):
   - Groups: `fetch('/group/index.php?id=<course>')` → `#groups option` (value = id).
   - Question bank: `fetch('/question/banks.php?courseid=<course>')` → link `mod/qbank/view.php?id=<bankcmid>`.
   - Previous quiz as reference: `/course/modedit.php?update=<cmid>`, read the form fields.
2. **Import** each class XML: `/question/bank/importquestions/import.php?cmid=<bankcmid>` →
   radio `xml` → "Datei wählen ..." → tab "Datei hochladen" → `file_upload` on the
   `file-input "Anhang"` (re-`find` it after opening the tab, refs go stale) → "Datei hochladen"
   → check `catfromfile`/`contextfromfile` are on → "Import". Expect "N Fragen werden … importiert".
   Then read the category ids: in the random dialog's hidden `<select>` (see 5) or the
   category page. Both classes' topic categories have the **same names** — always work with ids.
3. **Create the quiz**: `/course/modedit.php?add=quiz&course=<course>&section=0&return=0`,
   fill the form with one `javascript_tool` call (set values, dispatch `change`; for review
   checkboxes uncheck every enabled `(attempt|correctness|maxmarks|marks|specificfeedback|generalfeedback|rightanswer|overallfeedback)(during|immediately|open|closed)`),
   set `availabilityconditionsjson` directly, then click "Speichern und anzeigen".
   **Verify** by fetching `/course/modedit.php?update=<new cmid>` and printing the fields
   (avoid returning raw URLs/JSON blobs — the tool may block "query string data"; print parsed values).
4. **Random slots** (`/mod/quiz/edit.php?cmid=<quiz>`), per topic:
   - open the **last** "Hinzufügen" menu → "Zufallsfrage" (via JS: last `.add-menu-outer` toggle, click the `a` matching /Zufallsfrage/);
   - "Sammlung wechseln" → pick the course bank (the dialog defaults to the quiz's own empty bank every time);
   - category autocomplete: type the topic name, click the entry, then **check the selected
     option value** in the modal `<select>` equals the expected category id;
   - click "Filter anwenden" **via JS** (its position shifts with the chip width);
   - set "Anzahl der Zufallsfragen" `<select>` to 3 and click "Zufallsfrage hinzufügen" — but only
     if `new URL(location).searchParams.get('filter')` contains `[<expected id>]` (guard against
     adding from the wrong pool). The page reloads after adding.
5. **Fixed questions**: last "Hinzufügen" → "aus einer Fragensammlung" → switch bank → Essay
   category → tick the question's checkbox (`input[name=q<questionid>]`) → "Ausgewählte Fragen zum Test hinzufügen".
6. **Finish**: tick "Fragen mischen", reload and verify: slot list per topic, marks
   (`.instancemaxmark`), one page per question, total, `maxgrade` 100, shuffle on.
   Check fixed questions with images: fetch the question preview and request the `img` src (expect 200 image/png).

## Report

Per quiz: link, open/close, group, settings, slot list with marks and total, which questions are
fixed, and what the teacher must do later (enable review options after grading; unhide if hidden).
Remind them that edits after import must be made in Moodle — re-importing duplicates questions —
and that the generator scripts should be committed so the repo matches Moodle.
