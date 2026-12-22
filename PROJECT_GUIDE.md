# TraceLab — Project and Presentation Guide

This guide explains what the project does, how its main components fit
together, how to run a demonstration, and how to discuss it with a project
guide. The setup commands are for Windows PowerShell unless noted otherwise.

## 1. Project at a glance

**Formal title:** Misconception-Aware Explanation Generator with Visual Code
Tracing  
**Application name:** TraceLab

TraceLab helps a learner understand why a short Python program behaved
differently from what they expected. It combines:

- an evidence-based misconception detector using Python AST signals and
  similarity between the student's note and catalogue examples;
- a restricted, step-by-step execution trace;
- three levels of catalogue explanation;
- a required, locally run AI learning coach that generates a personalized
  analogy, reasoning hint, and possible check question; and
- a dashboard for submissions, recurring concepts, quiz outcomes, and learner
  activity.

The detector still assigns the misconception label. The AI coach does **not**
replace that diagnosis. However, a submission is only saved and presented as a
completed analysis if Ollama produces a valid coach response. In that sense,
AI is mandatory for the user-facing analysis flow, while the diagnosis itself
remains deterministic and catalogue-based.

## 2. Problem and objectives

Traditional programming feedback often reports only that an answer is wrong.
That may not help a beginner identify the mental model that caused the error.
TraceLab aims to:

1. connect a learner's code and written expectation to a likely Python
   misconception;
2. show what the submitted code actually did, step by step;
3. explain the relevant idea at a chosen level of detail;
4. use previous attempts and quiz answers to personalize AI coaching; and
5. give educators a compact view of recurring learning needs.

The catalogue contains **20 misconceptions across five concept families**:
references and copying, scope and functions, loops and ranges, operators and
data types, and input and output.

## 3. Architecture

```text
Browser (Django templates + vanilla JavaScript)
  |
  | submit code, note, expected output, sample input, detail level,
  | and the signed-in student's account
  v
Django view (explainer/views.py)
  |-- validate form
  |-- normalize/parse code (preprocess.py)
  |-- extract AST evidence (features.py)
  |-- rank catalogue matches (detector.py)
  |-- run restricted trace subprocess (tracer.py -> trace_runner.py)
  |-- send bounded current context + prior attempt summary to local Ollama
  |-- if AI response is valid: save and render result
  `-- if AI fails: show an error; do not save a completed submission
       |
       +--> SQLite models: students, submissions, catalogue, answers,
       |                  traces, feedback, and saved AI coach response
       `--> Ollama at 127.0.0.1:11434 (qwen2.5-coder:3b by default)
```

### Main files and responsibilities

| File or directory | Responsibility |
|---|---|
| `config/settings.py` | Django settings, database, detector weights/threshold, matching backend, and Ollama model/timeout |
| `config/urls.py` | Connects the project URL root to Django admin and the `explainer` app |
| `explainer/forms.py` | Validates student identity, code, note, expected output, sample input, and explanation level |
| `explainer/preprocess.py` | Cleans code and notes and parses Python syntax |
| `explainer/features.py` | Extracts narrow AST evidence for the 20 catalogue misconceptions |
| `explainer/detector.py` | Combines code evidence and note similarity, ranks candidates, and applies the confidence threshold |
| `explainer/explain.py` | Retrieves level-specific explanation text and corrected examples |
| `explainer/tracer.py` | Validates code, launches the isolated trace process, and bounds its runtime/output |
| `explainer/trace_runner.py` | Executes the supported Python subset and records line, variable, alias, input, and output snapshots |
| `explainer/ai_tutor.py` | Builds local coaching and concept-practice prompts, validates model output, sandbox-runs practice code, and checks answers deterministically |
| `explainer/views.py` | Coordinates submissions, clarification, AI requirements, results, feedback, and dashboard |
| `explainer/models.py` | Defines the SQLite-backed student, catalogue, submission, AI response, quiz, and trace-feedback records |
| `explainer/templates/explainer/` | Input, result, dashboard, and shared page templates |
| `explainer/static/explainer/` | Styling and browser-side trace, result, and dashboard interactions |
| `explainer/management/commands/` | Catalogue seeding, dataset loading, and evaluation commands |
| `dataset/` | Synthetic labelled programs and a question list for collecting future examples |
| `evaluation/` | Generated report and confusion-matrix files |

### Data relationships

- One `Student` can have many `Submission` records.
- A `Submission` may point to a detected `Misconception`; it also stores the
  code, note, expected output, confidence, alternatives, trace, and JSON AI
  coach response.
- A `MisconceptionClass` groups related `Misconception` records.
- Each misconception has example notes, three explanation parts at three
  levels, and a follow-up question.
- A submission can have follow-up attempts and one trace-helpfulness rating.

Students register with a unique student ID and password. Each account is
linked to one student profile, and submissions are associated with that
profile. The AI coach uses only that profile's recent attempts. Pre-account
submissions remain unlinked rather than being assigned by a potentially
ambiguous name. The student dashboard and saved submissions are private to the
signed-in account.

## 4. What happens when a student submits code

1. **Validate input.** Django checks required fields and maximum lengths.
2. **Detect a likely misconception.** The app extracts AST signals and compares
   the learner's note/expected output with the catalogue's example notes.
3. **Trace the program.** A separate Python process runs the supported subset
   and returns bounded snapshots. Sample `input()` values are supplied by the
   learner and are returned as strings, like Python's normal `input()`.
4. **Build the AI context.** The prompt includes the current diagnosis when
   there is one, current code/note/expected output, up to six trace snapshots,
   and a summary of up to five prior submissions for the same learner.
5. **Generate coaching.** Local Ollama returns three non-empty text fields:
   `analogy`, `hint`, and `check_question`.
6. **Generate transfer practice.** A separate prompt receives only the
   confirmed concept (or unresolved coaching cues), not the original code.
   Ollama returns a coding problem, a reference solution, four input cases,
   and two progressive hints. The app runs the reference solution in the
   restricted tracer to derive the expected output for each case; invalid,
   unsafe, or failing exercises are rejected.
7. **Save only after success.** A valid coach response and runnable exercise
   are stored with the submission. If Ollama is disabled, unavailable, times
   out, or returns invalid content, the app shows an error and does not save a
   completed analysis.
8. **Display learning tools.** The result page shows the catalogue explanation,
   trace controls, AI coach, the coding problem with sample I/O and a solution
   editor, follow-up question, and trace feedback.

The learner's program is run against all four test cases in the restricted
tracer. Feedback reports how many cases passed; Ollama never grades the
solution. Hints are revealed in order; the third reveals the reference solution
and encouraging feedback. Learner-written solutions are not saved.

If the detector cannot identify one misconception confidently, it asks for
clarification rather than asserting a diagnosis. The AI prompt also tells the
model not to invent one. If the student answers the clarification, the app
reruns detection and requires a fresh AI response before saving the revised
result.

## 5. Detection, explanations, and matching

### Misconception matching

The detector produces one boolean evidence signal for each catalogue
misconception. Examples include list aliasing followed by mutation, mutable
default arguments, value comparison with `is`, and an inclusive-range
expectation. It avoids treating any method call, item assignment, or `range()`
call as enough evidence by itself.

Current configuration in `config/settings.py`:

- code evidence weight: **0.4**;
- note similarity weight: **0.6**;
- confidence threshold: **0.45**;
- default note matcher: deterministic scikit-learn TF-IDF.

The optional sentence-transformers backend uses the configured model only from
the local cache. If unavailable, matching falls back to TF-IDF. This matching
fallback is separate from the AI coach: **Ollama is required for completed
submissions**, while note matching can work without a downloaded embedding
model.

When confidence is below the threshold, the detector leaves the top diagnosis
unconfirmed and asks a clarifying question. It also keeps top candidates as
alternatives.

### Explanation levels

Each result has three parts:

1. what the learner may have thought;
2. why that idea does not match Python's behavior; and
3. the correct mental model, with a corrected example when available.

The learner can select **Simple**, **Normal**, or **Detailed**. Switching levels
updates the displayed explanation in the browser without re-running analysis.
The no-match explanations also change with the selected level.

## 6. AI coach and learner history

The AI coach uses Ollama on the same machine as the Django application through
the fixed loopback endpoint `127.0.0.1:11434`. The default model is
`qwen2.5-coder:3b`.

For personalization, the prompt can include the last five prior attempts with:

- detected misconception name, or “unresolved”;
- a shortened student note; and
- follow-up response counts, including how many were correct.

Previous code is not included in the history summary. The current submission's
code and selected trace snapshots are included. The prompt treats student input
as untrusted data and tells the model not to change a confirmed diagnosis or
invent an unconfirmed one. The response is length-limited, validated, stored,
and rendered as text; it is never run as code.

**Data handling:** current submission context and the bounded history summary
are sent to the local Ollama service on the Django host, not to a hosted AI
provider. They are also stored in the local SQLite database. Use demonstration
IDs and avoid real personal or sensitive data unless appropriate privacy and
access controls are in place.

**Operational trade-off:** because AI is mandatory, a model outage prevents a
completed submission. This is useful for demonstrating an AI-centered feature,
but it adds latency and makes the app dependent on Ollama being available.

## 7. Trace sandbox and limitations

Student code is never executed inside the Django process. The tracer starts a
separate Python subprocess in isolated mode, a temporary working directory,
and a reduced environment. It applies a five-second timeout, caps trace events
and output, and restricts builtins, attributes, and imports.

The supported import whitelist is `math`, `random`, `copy`, `collections`, and
`itertools`, with selected names and methods. Class definitions, generators,
reflection, dynamic execution, file access, and exponentiation using `**` are
rejected. The tracer is designed for learning examples, not as a general
Python runner.

**Security limit:** this is defense in depth, not an OS security boundary. The
subprocess runs under the same OS account as Django. Do not expose this
development app to untrusted public users. Public deployment would require
separate container/VM isolation and OS-enforced CPU, memory, filesystem, and
network restrictions.

The current Django configuration is for local development, not deployment:
debug mode is enabled, the development secret key must not be used in
production, and student login/access controls are not implemented. Do not put
real learner data on a network-accessible instance without adding appropriate
authentication, authorization, secret management, and deployment settings.

## 8. Pages and routes

| Route | Purpose |
|---|---|
| `/` | Enter code and learning context |
| `/analyze/` | POST a submission; returns a result only when local AI succeeds |
| `/clarify/` | POST an answer to a low-confidence clarification and re-run analysis |
| `/followup/` | POST a multiple-choice answer and receive correctness feedback |
| `/dashboard/` | Workspace-wide submissions, concept-family counts, learner activity, and follow-up accuracy |
| `/submission/<id>/` | Reopen a saved result and trace |
| `/submission/<id>/ai-tutor/` | POST endpoint returning a fresh local coach response; the normal submission flow already generates and saves one |
| `/trace-feedback/<id>/` | POST a trace helpfulness rating |
| `/admin/` | Django admin for development and catalogue management |

The “class” dashboard currently groups by **misconception family**, not by
school class or cohort. It is not yet a multi-class classroom management
system.

## 9. Installation and running the demo

### One-time setup (Windows PowerShell)

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_misconceptions
```

Install Ollama separately if needed, then pull the configured model:

```powershell
ollama pull qwen2.5-coder:3b
```

Make sure Ollama is running. If it is not already running as a service, start
it in a separate PowerShell window:

```powershell
ollama serve
```

Then start Django in the project environment:

```powershell
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. If Ollama is unavailable, the submission form
will explain that it could not complete the AI-required analysis. No model is
downloaded by Django or by the test suite.

## 10. Suggested live demonstration

Use a demo-only learner ID such as `DEMO-204` and enter it consistently.

1. Open the submission page and explain that code is traced locally and the
   AI coach is required for a completed result.
2. Enter this example:

   ```python
   items = [1, 2]
   alias = items
   alias.append(3)
   print(items)
   ```

3. Add a note such as “I expected `alias` to be a separate list,” set the
   expected output to `[1, 2]`, and select a detail level.
4. Show the detected misconception, confidence, three-part explanation, and
   trace. Step through the alias mutation to show why `items` changes.
5. Show the saved AI coach's analogy and hint, then open the practice tab. Explain that
   coaching is generated locally by Ollama and that the detector—not the LLM—
   supplies the misconception label. The exercise is a new coding problem on
   the same concept. Write and run a solution, then show the test-case score.
   Reveal hints one by one and show the final reference solution.
6. Answer the follow-up question to add a quiz outcome to the learner's record.
7. Submit another example using the same `DEMO-204` ID. Explain that the AI
   prompt can now use a short summary of the earlier misconception and quiz
   outcome.
8. Open the signed-in student's private progress dashboard to show recurring
   concept families and recent activity for that account.
9. If time permits, submit a neutral/ambiguous example to demonstrate that
   TraceLab asks for clarification instead of forcing a diagnosis.

Avoid relying on a particular generated sentence during the demo: model
wording can vary. Explain the behavior and constraints rather than memorizing
one response.

## 11. What to say to the project guide

### 30-second project pitch

> “TraceLab is a Python learning tool for explaining misconceptions, not just
> reporting wrong output. It combines AST-based evidence and note matching to
> identify a likely misconception, runs the code in a restricted subprocess to
> show a visual trace, and requires a local Ollama model to create a
> history-aware analogy and hint plus a new concept-matched practice exercise.
> The catalogue detector provides the diagnosis, while the AI personalizes
> coaching using recent attempts. Learners write code for the practice problem;
> the app safely runs it against test cases rather than asking Ollama to grade it.
> The learner's code and bounded history
> stay on the local Ollama host rather than going to a hosted AI API.”

### If asked “What is the AI doing?”

> “The AI is the required personalized coaching layer. It receives the current
> code, trace, expected output, and a bounded summary of up to five previous
> attempts. It generates an analogy, a reasoning hint, and may suggest a
> check question. A separate prompt omits the original code and asks for a
> fresh coding problem, reference solution, tests, and implementation hints
> based on the same concept. The app validates both the reference and the
> learner's submitted program with its safe tracer.
> The existing evidence-based detector still chooses the misconception label.”

### If asked “Why use both a detector and a language model?”

> “The detector gives a repeatable, inspectable catalogue match from specific
> code and note evidence. The language model is better suited to phrasing
> personalized teaching guidance. Keeping those roles separate lets us show
> the evidence and trace while still offering adaptive explanations.”

### If asked “What happens when AI is offline?”

> “A completed submission requires Ollama. If the service is down or returns
> invalid data, the app reports the problem and does not save a completed
> result. This is an intentional trade-off for making the AI coach mandatory.”

### If asked “How did you evaluate it?”

> “The repository includes 90 synthetic labelled programs: four examples for
> each of 20 misconceptions and ten correct programs. The evaluation command
> calculates detector and trace metrics from that CSV. These results validate
> the pipeline against the authored corpus, not real-world student accuracy.
> The two reviewer-label columns are identical, so the reported kappa is not
> evidence of independent annotator agreement. AI response quality has not been
> established by that detector evaluation.”

### If asked “Can this safely run any Python program?”

> “No. The tracer supports a restricted subset and rejects several language
> features. It uses a subprocess and resource limits where available, but that
> is not a strong OS isolation boundary. It is a teaching prototype, not a
> public code-execution service.”

## 12. Dataset, evaluation, and verification

The dataset is `dataset/wrong_programs.csv`: 90 synthetic rows, four per
misconception plus ten correct programs. Label `0` means no misconception.
`python manage.py load_dataset` validates the required columns and label range.

Run evaluation with:

```powershell
python manage.py evaluate
```

The command calculates detector top-1/top-3 and per-class accuracy, confidence,
clarification counts, reviewer-label kappa, trace success, and stored
follow-up/trace-feedback metrics. It writes:

- `evaluation/report.md`
- `evaluation/confusion_matrix.csv`
- `evaluation/confusion_matrix.png`

The evaluator does **not** score the quality of Ollama's generated coaching.
The current report shows 100% top-1/top-3 on the synthetic corpus, but that
number must not be presented as measured accuracy on real students. The labels
in the two reviewer columns are identical.

Useful verification commands:

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
node --check explainer\static\explainer\js\result.js
```

Latest verification: the full suite passed **70 tests**, Django and migration
checks passed, and the browser flow was smoke-tested with local Ollama. The
detector's 90/90 synthetic-corpus result is not evidence of real-world
calibration or performance.

## 13. Honest limitations and future improvements

- Collect and independently label real student examples—with consent and
  identifying information removed—before making claims about detector
  effectiveness.
- Evaluate AI coaching separately for correctness, helpfulness, consistency,
  and whether it uses history appropriately.
- Replace development Django settings with production secret management,
  `DEBUG=False`, appropriate host configuration, and learner/teacher access
  controls before any network deployment.
- Add real class/cohort membership and per-class permissions to the dashboard.
- Add OS/container isolation before accepting code from public users.
- Consider a deliberate outage policy if the app is used outside a local demo;
  mandatory AI currently means no completed analysis when Ollama is down.

## 14. Reference documents

- [README.md](./README.md) — concise setup, tests, matching configuration, and
  sandbox limits.
- [PROJECT_SPEC.md](./PROJECT_SPEC.md) — original project requirements and
  implementation notes.
- [dataset/google_form_questions.md](./dataset/google_form_questions.md) —
  questions for collecting future examples responsibly.
