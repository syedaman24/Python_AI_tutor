# MASTER PROMPT — Misconception-Aware Explanation Generator with Visual Code Tracing

Paste everything below into your VS Code AI assistant (Copilot Agent / Claude Code). If it is too long for one message, save this file as `PROJECT_SPEC.md` in the project folder and tell the assistant: "Read PROJECT_SPEC.md fully and build the project phase by phase. Finish and test each phase before moving on."

---

## ROLE
You are a senior Python/Django engineer. Build a complete, runnable final-year mini project exactly as specified below. Do not skip features, do not leave TODOs or placeholder code. After each phase, run the tests/commands, fix errors, and tell me what to run to verify.

## PROJECT
**Title:** Misconception-Aware Explanation Generator with Visual Code Tracing
**Purpose:** When a student's Python program gives a wrong answer, the system finds the *reason* (the misconception) using the student's code plus a short note in their own words (English or Hinglish), explains it in three parts at three levels, and shows a line-by-line visual trace of the student's own code.

## TECH STACK (fixed)
- Python 3.10+, Django 4.2+, SQLite (default Django DB)
- `ast` module for code analysis
- `sentence-transformers` (model `all-MiniLM-L6-v2`) for note embeddings, with `numpy` cosine similarity. Add a fallback to TF-IDF (`scikit-learn`) if the model cannot be downloaded, so the app always runs.
- Tracer: separate subprocess using `sys.settrace`, output as JSON
- Frontend: Django templates + HTML + CSS + vanilla JavaScript + inline SVG (no React, no heavy frameworks). Chart on dashboard may use Chart.js from CDN.
- Create `requirements.txt`, a virtual-env setup guide, and a `README.md`.

## INPUTS (student input page)
1. Python code (textarea, monospace, line numbers if possible)
2. Short note in own words (English or Hinglish), e.g. "bhai list copy kiya but dono change ho gaye"
3. Expected output (text)
4. Explanation level selector: Simple / Normal / Detailed
5. Student name or ID (simple identification, no password needed; use Django session + a `Student` model)

## PROCESSING PIPELINE (implement as separate modules in an app called `explainer`)

### 1. Pre-processing (`preprocess.py`)
- Clean code (strip trailing whitespace, normalise tabs) and parse with `ast`. If a syntax error occurs, return a friendly message with line number instead of crashing.
- Clean note: lowercase, remove punctuation, split into words. Keep a small Hinglish normaliser (e.g. map `kyun/kyu`→why, `badal`→change, `dono`→both, `nahi/nai`→not, `copy kiya`→copied, `wapas`→return) so the embedding sees consistent text.
- Run the code in the sandbox and record trace (see Tracer).

### 2. Feature extraction (`features.py`)
- **Code signals** via `ast` (each signal is a named boolean/score), for example:
  - `param_modified_not_returned` — function changes a parameter but has no return of it
  - `assignment_alias_of_list` — `b = a` where `a` is a list/dict/set and later mutation
  - `shallow_copy_nested` — `copy.copy`/`list.copy`/`[:]` on nested lists then inner mutation
  - `mutable_default_arg` — `def f(x=[])`
  - `is_used_for_value_compare` — `is` with literals/ints/strings
  - `global_missing` — name assigned inside function that is read-before-assign or intended global
  - `print_instead_of_return` — function ends with `print` and its result is used by caller
  - `return_value_ignored` — call to function whose return value is discarded
  - `range_end_exclusive` — `range(1, n)` where note/expected output suggests including n
  - `list_modified_while_iterating`
  - `range_len_index_error`
  - `int_division_confusion` — `/` used where expected output is an int, or `//` where float expected
  - `input_not_converted` — `input()` used in arithmetic/comparison with int without `int()`
  - `assign_vs_compare` — `=` in condition (SyntaxError pattern) or `==` used as statement
  - `string_item_assignment`
  - `float_equality`
  - `while_no_update` — loop condition variables never updated in body
  - `print_returns_none` — `x = print(...)` or result of print used
- **Text signals:** embedding of the cleaned note.

### 3. Detection (`detector.py`)
- Misconception catalogue lives in the DB (see Models) with: id, class, name, description, `code_signal` key, `example_notes` (5+ English and Hinglish example sentences each), and the three-part explanation at three levels.
- Score = weighted combination: `0.6 * code_signal_match + 0.4 * max cosine similarity(note_embedding, example_note_embeddings)` (make weights constants in `settings`). Pre-compute and cache catalogue embeddings.
- Return top match, top-3 alternatives, and a **confidence score (0–1)**.
- **If confidence < threshold (default 0.45):** do NOT guess. Return a clarifying question (each misconception has a `clarifying_question` field; for low confidence use generic questions like "Did you expect the original variable to change after the function call?" with Yes/No buttons that re-run detection with the answer appended to the note).

### 4. Explanation (`explain.py`)
Every explanation has exactly **three parts**:
1. **What you probably thought**
2. **Why that idea does not work (what really happens)**
3. **The correct idea** (with a small corrected code snippet)

Each is stored at **three levels**: simple (1–2 short sentences, everyday words), normal, detailed (includes memory/reference model, a tiny example, and Python rule name). Show the level the student chose, with buttons to switch level instantly without reloading (JS).
Also generate a **follow-up question** (multiple choice, 3–4 options, one correct, with feedback text) per misconception, to check understanding. Store the student's answer and correctness.

### 5. Tracer / sandbox (`tracer.py`, `trace_runner.py`)
- Run student code in a **separate subprocess** (`subprocess.run` with `sys.executable`, `-I` isolated mode), with: 5-second timeout, memory limit via `resource` where available (Linux/Mac) and a graceful fallback on Windows, max 1000 trace steps, max output size, restricted builtins (remove `open`, `exec`, `eval`, `compile`, `__import__` except a safe whitelist: `math`, `random`, `copy`, `collections`, `itertools`), no network, temp working directory.
- `trace_runner.py` uses `sys.settrace` to record, for each executed line: `step`, `line_no`, `event` (line/call/return), `function`, `locals` (JSON-safe repr, truncated), `globals` (user-defined only), `stdout_so_far`. Also record object `id()`-based aliasing info so two variable names pointing to the same list can be shown as linked.
- Output a single JSON to stdout; the Django side parses it. Handle infinite loops/timeouts/exceptions and return an error trace entry instead of crashing.
- Tests must prove that `import os; os.system(...)`, `open('/etc/passwd')`, and `while True: pass` are blocked/timed out safely.

### 6. Visualisation (templates + `static/js/trace.js` + SVG)
- Show the student's code with each line hoverable/clickable. **Hover or click on a line** opens a side panel showing the variables at that step.
- Draw the trace as **SVG boxes, one box per function frame** (global frame + each function call), listing its variables and values. **Highlight the confusing variable** (the one linked to the detected misconception, e.g. the aliased list or the unreturned parameter) in a distinct colour, and draw an arrow/link between two names that reference the same object.
- Step controls: Prev / Next / Play, and a slider for the step number. Show the current line highlighted in the code view and the output so far.
- Responsive, clean, readable UI (CSS variables, light theme, college-project quality).

### 7. History dashboard (`/dashboard/`)
- Per-student history of detected misconceptions: count per misconception, count per class (5 classes), timeline of attempts, and repeat-mistake highlight ("You made this mistake 3 times — practise: …").
- Show "topics that need more practice" ranked list and follow-up-question accuracy.
- Chart (bar per class + list), plus a table of past submissions with link to reopen the explanation and trace.

## THE FIVE CLASSES AND 20 MISCONCEPTIONS (seed these via a data migration or `seed_misconceptions` management command, JSON fixture in `fixtures/`)

**Class 1 – References and copying**
1. Assignment copies a list (`b = a` aliasing)
2. Shallow copy of nested list is fully independent
3. Mutable default argument is created fresh every call
4. `is` and `==` are the same

**Class 2 – Scope and functions**
5. Reassigning a parameter changes the caller's variable
6. Modifying a parameter inside a function but forgetting to return it (immutable types)
7. Assigning to a global variable inside a function changes the global (missing `global`) / UnboundLocalError
8. Calling a function automatically stores/uses its result (return value ignored)

**Class 3 – Loops and ranges**
9. `range(a, b)` includes `b`
10. Off-by-one with `range(len(x))` / index out of range
11. Removing/adding items while iterating a list is safe
12. A `while` loop updates its condition variable by itself (infinite loop)

**Class 4 – Operators and data types**
13. `/` gives an integer (vs `//`)
14. `input()` returns a number
15. `=` and `==` are interchangeable
16. Strings can be changed in place (`s[0] = 'x'`)
17. Float arithmetic is exact (`0.1 + 0.2 == 0.3`)

**Class 5 – Input and output (print vs return)**
18. `print` and `return` do the same thing
19. A function with only `print` gives a value that can be used (`x = f()` is `None`)
20. Printing inside a loop vs returning after the loop (return exits the function on the first iteration)

For each of the 20: write 6+ example notes (mix of English and Hinglish), the clarifying question, the 3-part explanation × 3 levels, a corrected snippet, a follow-up MCQ.

## DATABASE MODELS (`models.py`)
`Student(name/usn, created_at)`, `MisconceptionClass(id, name)`, `Misconception(class FK, name, description, code_signal, clarifying_question, followup_question, option_a..d, correct_option, followup_feedback)`, `ExampleNote(misconception FK, text, language)`, `Explanation(misconception FK, level [simple/normal/detailed], part [thought/why/correct], text)`, `Submission(student FK, code, note, expected_output, level, detected_misconception FK null, confidence, alternatives JSON, trace JSON, created_at)`, `FollowUpAttempt(submission FK, chosen_option, is_correct, created_at)`. Register all in admin so a teacher can edit the catalogue.

## URLS / VIEWS
`/` input page · `/analyze/` POST → result page (explanation + trace + follow-up) · `/clarify/` POST (answer to clarifying question) · `/followup/` POST (check follow-up answer, returns JSON) · `/dashboard/` · `/submission/<id>/` · `/admin/`. Use Django forms with validation (max code length 5000 chars, max note 500 chars). CSRF on all POSTs.

## DATASET AND EVALUATION (important for the report)
1. Create `dataset/wrong_programs.csv` (and a loader) with **at least 60 wrong programs** (aim 80–100), columns: `id, code, note, expected_output, label_misconception_id, second_reviewer_label`. Cover all 20 misconceptions (3–5 each), mix English and Hinglish notes. Also create the Google Form question list (`dataset/google_form_questions.md`) so I can collect real programs from classmates.
2. Management command `python manage.py evaluate`:
   - Detector accuracy (top-1 and top-3), per-class accuracy, confusion matrix (saved as PNG and CSV), average confidence, % of low-confidence cases that triggered a clarifying question.
   - Inter-annotator agreement (Cohen's kappa) on the sample with `second_reviewer_label`.
   - Trace success rate (no crash/timeouts).
   - Follow-up question correctness from stored `FollowUpAttempt` data and a simple "was the trace helpful" 1–5 rating collected on the result page (add a small rating widget and model `TraceFeedback`).
   - Write results to `evaluation/report.md` as tables I can paste into my project report.

## TESTING
- Unit tests (`tests/`) for preprocessing, each code signal (at least one positive and one negative case), detector, tracer sandbox safety, views (status codes, CSRF), and dashboard counts. Use `pytest-django` or Django `TestCase`. Aim for all tests passing with `python manage.py test`.

## FOLDER STRUCTURE
```
misconception_project/
  manage.py, requirements.txt, README.md, PROJECT_SPEC.md
  config/            (settings, urls, wsgi)
  explainer/
    models.py admin.py views.py urls.py forms.py
    preprocess.py features.py detector.py explain.py tracer.py trace_runner.py
    management/commands/seed_misconceptions.py, evaluate.py, load_dataset.py
    fixtures/misconceptions.json
    templates/explainer/ (base.html, index.html, result.html, dashboard.html)
    static/explainer/ (css/style.css, js/trace.js, js/result.js)
    tests/
  dataset/ wrong_programs.csv, google_form_questions.md
  evaluation/ (generated reports)
```

## BUILD ORDER (do one phase at a time, run & verify, then continue)
1. Project setup, models, migrations, admin, seed command with the 20 misconceptions
2. Preprocess + feature extraction + tests
3. Tracer sandbox + tests (security tests first)
4. Detector (rules + embeddings + confidence + clarifying question) + tests
5. Explanation engine (3 parts × 3 levels, follow-up question)
6. Views, templates, input page, result page with level switching
7. SVG visual trace with hover panel, highlighting and aliasing arrows
8. History dashboard
9. Dataset (60–100 programs), loader, evaluation command, report output
10. Polish: error handling, README with screenshots instructions, run instructions for Windows and Linux, final full test run

## QUALITY RULES
- Clean, commented, PEP 8 code; type hints on public functions; docstrings on modules.
- No hard-coded absolute paths; all thresholds/weights in `settings.py`.
- Never `exec`/`eval` student code inside the Django process — only in the sandboxed subprocess.
- App must work offline after the first model download, and fall back to TF-IDF if the model is unavailable.
- Scope limit: Python only; no teacher view (leave a note in README as future work).
- Everything must run with: `pip install -r requirements.txt && python manage.py migrate && python manage.py seed_misconceptions && python manage.py runserver`.

## FINAL DELIVERABLES CHECKLIST
- [ ] Working web app matching all sections above
- [ ] 20 misconceptions seeded across 5 classes
- [ ] 3-part × 3-level explanations + follow-up questions
- [ ] Safe sandbox tracer + visual SVG trace with hover panel
- [ ] Clarifying question on low confidence
- [ ] History dashboard
- [ ] Dataset of 60–100 labelled programs + `evaluate` command + `evaluation/report.md`
- [ ] Passing tests, README

Start now with Phase 1. After each phase, summarise what was built, show the commands to verify, and wait for me to say "continue" before moving to the next phase.

## Implementation notes for the tracing and evaluation boundary

The tracer deliberately supports a restricted Python subset rather than all of
Python. `class` definitions and exponentiation with the `**` operator are
rejected explicitly; dictionary and keyword unpacking are distinct from
exponentiation. Generators, dynamic reflection, private/dunder attributes,
unapproved imports, file access, and dynamic execution are also rejected.
`input()` is supported with sample text supplied by the learner and returns a
string, as in Python.

Snippets run in a disposable subprocess, but that subprocess runs as the same
OS user as Django. The language restrictions and process limits are defense in
depth, not a substitute for OS/container isolation when accepting code from
untrusted public users. See `README.md` for the supported syntax and deployment
limitations.

The included 90-row CSV evaluation data is synthetic, with stable misconception
IDs 1–20 and label 0 for correct programs. `python manage.py evaluate` computes
its report and confusion-matrix outputs from the dataset and current stored
feedback; the generated metrics are not fixed project claims.
