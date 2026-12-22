# TraceLab

TraceLab is a Django learning tool that connects a short Python program and a
student's note to one of 20 catalogue misconceptions, then shows a bounded
execution trace.

## Requirements and setup

Python 3.10+ and pip are required. The included requirements install Django,
NumPy, sentence-transformers, scikit-learn, and Matplotlib.

### Windows PowerShell

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_misconceptions
python manage.py runserver
```

### Linux or macOS

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_misconceptions
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. The project uses Django's local SQLite database.
The seed command assigns stable misconception IDs 1–20 and can safely be run
again to refresh the catalogue.

When code contains the clear sequential overwrite pattern `a = b` followed by
`b = a`, TraceLab explains why both names end up with the same value and shows
the safe tuple-assignment swap. This code-specific explanation is kept separate
from the 20-item misconception catalogue; other swap implementations still use
the normal evidence-based matching and clarification flow.

## Tests

Run the complete Django test suite:

```sh
python manage.py test
```

Focused tests are in `explainer/test_features.py`, `explainer/test_matching.py`,
`explainer/test_sandbox.py`, and `explainer/test_tracing.py`, alongside the
existing views and model tests in `explainer/tests.py`.

## Dataset and evaluation

The authored evaluation corpus is `dataset/wrong_programs.csv` (90 rows: four
examples for each of the 20 misconceptions and 10 correct programs). Labels use
stable misconception IDs; `0` means no misconception. These examples are
synthetic and are not collected student submissions.

Validate the CSV and run the metrics:

```sh
python manage.py load_dataset
python manage.py evaluate
```

The evaluator calculates top-1/top-3 and per-class accuracy, confidence and
clarification counts, Cohen's kappa from the two label columns, trace success,
stored follow-up correctness, and stored trace-helpfulness ratings. It writes
`evaluation/report.md`, `evaluation/confusion_matrix.csv`, and
`evaluation/confusion_matrix.png`. Re-run the command to refresh the report;
the metric values are computed from the dataset and current database, not
embedded in the report template. You can provide `--dataset PATH` and
`--output-dir PATH` to either command.

`dataset/google_form_questions.md` contains a question list for collecting
real examples. Obtain consent, remove names and other personal data, and have
two people label samples before adding them to a research evaluation.

## Note matching

`config/settings.py` defines `MATCHING_BACKEND`, `MATCHING_MODEL_NAME`, the
code/text weights, and the confidence threshold.

- The default `MATCHING_BACKEND = "tfidf"` is deterministic and does not
  initialize or download a model during ordinary tests.
- Set `MATCHING_BACKEND = "auto"` to try the configured
  `all-MiniLM-L6-v2` sentence-transformers model from the local cache only.
  It does not download a model during ordinary requests/tests.
- Set `MATCHING_BACKEND = "sentence-transformers"` to explicitly request the
  cached local model; if it is unavailable the fallback is still used.
- If the package or cached model is unavailable, the detector falls back to
  built-in standard-library TF-IDF cosine similarity.
- Set `MATCHING_BACKEND = "tfidf"` to select the fallback explicitly. The
  sentence-transformers package/model is optional at runtime. Scikit-learn is
  still used by the evaluation command, but is not required for note matching.

No persistent embedding cache is required: catalogue embeddings are computed
from the current catalogue at detection time, so teacher-edited notes take
effect immediately.

## Required local AI learning coach

Every successful submission requires the local Ollama service. The existing
misconception detector remains responsible for the diagnosis; Ollama uses that
diagnosis (when available), the current code and trace, and up to five recent
attempt summaries for the same student to generate a personalized analogy,
reasoning hint, and check question. Previous summaries include misconception
labels, short student notes, and follow-up answer counts, not the previous code.
If there is no confirmed diagnosis, the prompt tells the model not to invent
one. The generated response is stored with the submission and displayed as text;
it is never executed. A separate prompt that excludes the original code asks
for a fresh, concept-matched coding problem, a reference solution, test inputs,
and two implementation hints. The reference solution is validated and run by
the restricted tracer to derive the expected output for each test.

The practice card gives the learner the problem statement and a sample input and
output; the learner writes a Python program to solve it. Their code is run in the
restricted tracer against four test cases, and feedback reports how many pass.
Ollama does not grade the submitted solution. Two hints are revealed in order;
the third reveals the reference solution with encouragement. Learner solutions
are not saved or sent to Ollama. Older submissions without a saved exercise
must be submitted again to generate one.

Register with a unique student ID and password, then sign in on future visits.
Each submission is linked to that account, and the AI coach uses up to five
prior attempts belonging to the same account. Existing submissions made before
accounts were added remain unlinked and are not automatically attached to a
new account. The personal dashboard and submission pages require sign-in and
show only the current account's activity. Each submission sends the current
code, trace, and bounded history summary to Ollama at the fixed loopback address
`127.0.0.1:11434`; it is not sent to a hosted AI service.
If Ollama is disabled, stopped, or returns an invalid response, the app does not
save or display an analysis result. Start Ollama and retry.

Install and start Ollama separately, then download the configured model:

```sh
ollama pull qwen2.5-coder:3b
ollama serve
```

Set `AI_TUTOR_MODEL`, `AI_TUTOR_TIMEOUT`, or `AI_TUTOR_ENABLED` in
`config/settings.py` as needed. Disabling the coach also prevents new analyses.
The model is not downloaded by Django or by the test suite.

## Trace sandbox: scope and limitations

Student snippets execute in a separate Python subprocess with isolated-mode
startup, a temporary working directory, a reduced environment, a five-second
wall-clock timeout, bounded trace/output, a restricted builtins dictionary,
and static validation. Imports are limited to documented names from `math`,
`random`, `copy`, `collections`, and `itertools`. General attribute reflection,
private/dunder access, generators/yield, dynamic execution, file APIs, and
network-capable modules are rejected. `input()` consumes the sample values
entered on the submission page (one per line) and always returns text.

Class definitions and exponentiation using the `**` operator are explicitly
unsupported and rejected with a clear trace message. Dictionary unpacking and
keyword argument unpacking are distinct syntax and are not the exponentiation
operator. `resource` CPU/address-space limits are applied where the operating
system provides them; Windows relies on the wall-clock timeout and restricted
language surface instead.

This is a defense-in-depth teaching sandbox, **not an OS security boundary**.
The subprocess runs under the same account as Django, so a Python runtime
vulnerability or a future mistake in the allowed language surface could expose
that account's permissions. Do not expose this development application to
untrusted public users. For public deployment, run snippets inside a separately
configured container/VM with OS-enforced filesystem, network, CPU, and memory
restrictions, and keep the Django process outside that boundary.

## Project scope

The application has student submissions and a private, account-specific
learning dashboard; a teacher catalogue-management view is future work (the
Django admin remains available for development). The trace language is
intentionally a safe subset of Python, not a general-purpose code runner.
