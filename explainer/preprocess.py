"""Input cleaning and small English/Hinglish note normalisation helpers."""

import ast
import re
import string


HINGLISH = {
    "kyun": "why", "kyu": "why", "badal": "change", "dono": "both",
    "nahi": "not", "nai": "not", "wapas": "return", "kiya": "did",
    "mila": "got", "laga": "thought", "mujhe": "i", "list": "list",
}


def clean_code(code: str) -> str:
    """Normalise indentation and trim trailing whitespace without changing lines."""
    return "\n".join(line.expandtabs(4).rstrip() for line in (code or "").splitlines())


def parse_code(code: str):
    """Parse code and return ``(tree, friendly_error)`` instead of raising SyntaxError."""
    cleaned = clean_code(code)
    try:
        return ast.parse(cleaned), None
    except SyntaxError as exc:
        detail = exc.msg or "invalid syntax"
        line = f" on line {exc.lineno}" if exc.lineno else ""
        return None, f"Python could not read this code{line}: {detail}."


def clean_note(note: str) -> str:
    """Lowercase a short note and normalise common Hinglish words."""
    text = (note or "").lower().replace("copy kiya", "copied")
    text = text.translate(str.maketrans({char: " " for char in string.punctuation}))
    words = [HINGLISH.get(word, word) for word in re.split(r"\s+", text) if word]
    return " ".join(words)
