"""CSV loading and validation for the labelled evaluation corpus."""

import csv

REQUIRED_COLUMNS = {
    "id", "code", "note", "expected_output",
    "label_misconception_id", "second_reviewer_label",
}


def load_dataset(path):
    """Load labelled programs and reject missing fields or invalid labels."""
    with open(path, encoding="utf-8-sig", newline="") as dataset_file:
        reader = csv.DictReader(dataset_file)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            raise ValueError(f"Dataset must contain columns: {', '.join(sorted(REQUIRED_COLUMNS))}")
        rows = list(reader)
    if not rows:
        raise ValueError("Dataset contains no labelled programs.")
    for row in rows:
        try:
            label = int(row["label_misconception_id"])
            second_label = int(row["second_reviewer_label"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Dataset row {row.get('id', '?')} has a non-integer label.") from exc
        if not 0 <= label <= 20 or not 0 <= second_label <= 20:
            raise ValueError(f"Dataset row {row.get('id', '?')} labels must be between 0 and 20.")
    return rows
