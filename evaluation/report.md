# Evaluation report

Generated from `dataset/wrong_programs.csv` by `python manage.py evaluate`.

## Detector metrics

| Metric | Result |
|---|---:|
| Dataset programs | 90 |
| Top-1 accuracy | 100.0% (90/90) |
| Top-3 accuracy | 100.0% (90/90) |
| Average confidence | 0.740 |
| Low-confidence cases | 10/90 (11.1%) |
| Low-confidence cases asking for clarification | 10/10 (100.0% when applicable) |
| Cohen's kappa (reviewer labels) | 1.000 |

## Accuracy by class

| Class | Correct | Programs | Accuracy |
|---|---:|---:|---:|
| References and copying | 16 | 16 | 100.0% |
| Scope and functions | 16 | 16 | 100.0% |
| Loops and ranges | 16 | 16 | 100.0% |
| Operators and data types | 16 | 16 | 100.0% |
| Input and output | 16 | 16 | 100.0% |
| Correct programs | 10 | 10 | 100.0% |

## Trace and interaction metrics

| Metric | Result |
|---|---:|
| Trace success (no start failure or timeout) | 90/90 (100.0%) |
| Stored follow-up correctness | No stored attempts |
| Stored trace-helpfulness ratings | No stored ratings |

Confusion counts are in `confusion_matrix.csv`; the visualization is `confusion_matrix.png`. Synthetic labelled examples are not a substitute for evaluation on independently collected student submissions.
The primary and second-review labels in this synthetic CSV are identical; its kappa is a command/schema check, not independent annotator reliability.
