"""Explanation retrieval with safe catalogue-empty fallbacks."""

from explainer.models import Explanation
from explainer.features import find_overwritten_swap

PARTS = (
    ("thought", "What you probably thought"),
    ("why", "Why that idea does not work"),
    ("correct", "The correct idea"),
)

CORRECTED_EXAMPLES = {
    "assignment_alias_of_list": "items = [1, 2]\nseparate = items.copy()",
    "shallow_copy_nested": "nested = [[1], [2]]\nseparate = [row[:] for row in nested]",
    "mutable_default_arg": "def add_item(item, items=None):\n    if items is None:\n        items = []\n    items.append(item)\n    return items",
    "is_used_for_value_compare": "if answer == expected:\n    print('match')",
    "parameter_reassigned": "def replace(value):\n    value = 'new'\n    return value\n\nname = replace(name)",
    "param_modified_not_returned": "def increment(value):\n    value += 1\n    return value\n\ncount = increment(count)",
    "global_missing": "def increment():\n    global count\n    count += 1",
    "return_value_ignored": "result = calculate_total()\nprint(result)",
    "range_end_exclusive": "for number in range(start, stop + 1):\n    print(number)",
    "range_len_index_error": "for item in items:\n    print(item)",
    "list_modified_while_iterating": "remaining = [item for item in items if keep(item)]",
    "while_no_update": "while count < limit:\n    count += 1",
    "int_division_confusion": "whole = numerator // denominator\nexact = numerator / denominator",
    "input_not_converted": "age = int(input('Age: '))",
    "assign_vs_compare": "if answer == expected:\n    print('match')",
    "string_item_assignment": "text = 'x' + text[1:]",
    "float_equality": "close = abs(total - expected) < 1e-9",
    "print_instead_of_return": "def total(values):\n    return sum(values)",
    "print_returns_none": "def message():\n    return 'ready'\n\nresult = message()",
    "return_inside_loop": "def first_positive(numbers):\n    found = None\n    for number in numbers:\n        if number > 0:\n            found = number\n            break\n    return found",
}

ALIAS_EXPLANATIONS = {
    "simple": {
        "thought": "You may have thought that b = a created a second list.",
        "why": "It creates another name for the same list. Changing b also changes a because both names point to the same object.",
        "correct": "Use items.copy() or copy.deepcopy() for nested lists, then change only the copied list.",
    },
    "normal": {
        "thought": "You probably expected assignment to copy the list into a separate container.",
        "why": "In Python, assignment gives an existing object another name. b = a does not allocate a second list, so mutations made through b are visible through a.",
        "correct": "Create an independent list with items.copy() for a flat list, or copy.deepcopy(items) when nested objects must be fully separate.",
    },
    "detailed": {
        "thought": "The mental model treated b = a as a value-copy operation.",
        "why": "Python variables are references to objects. Assignment binds b to the same object already bound to a; it does not copy or clone that object.",
        "correct": "Remember: assignment changes object bindings, while copy changes object ownership. Use a shallow copy for a flat list or copy.deepcopy for nested mutable structures.",
    },
}

UNMATCHED_EXPLANATIONS = {
    "simple": {
        "thought": "We can't tell what you expected yet.",
        "why": "Different Python rules can produce similar results, so guessing could teach the wrong thing.",
        "correct": "Tell us what you expected, or try a tiny example and check each value.",
    },
    "normal": {
        "thought": "Your code and note don't yet point to one clear misconception.",
        "why": "Several rules, such as types, assignment, or control flow, can lead to similar outputs. We need one more clue.",
        "correct": "Compare the expected and actual output, then trace each variable after every line. Add that expectation to your note.",
    },
    "detailed": {
        "thought": "The code and note don't provide enough evidence to identify a specific misconception reliably.",
        "why": "Without a specific expected-versus-actual result, multiple Python rules could explain the behavior. Choosing one now would be a guess.",
        "correct": "Include the exact input and expected output, then compare them with the actual output. Inspect the relevant variable's value and type at each step to find where your expectation diverges.",
    },
}


def unmatched_explanation_for(
    level, note="", expected_output="", actual_output="", trace_error=""
):
    """Explain this submission's evidence without guessing at a diagnosis."""
    level_text = UNMATCHED_EXPLANATIONS.get(level, UNMATCHED_EXPLANATIONS["normal"])
    note = (note or "").strip()
    expected_output = (expected_output or "").strip()
    actual_output = (actual_output or "").strip()
    trace_error = (trace_error or "").strip()

    thought = (
        f'Your note says: “{note[:180]}”.'
        if note else
        "Your note doesn't yet say what result you expected."
    )
    if expected_output:
        thought += f' You expected: “{expected_output[:180]}”.'

    if trace_error:
        why = (
            f"The trace could not complete: {trace_error[:180]} "
            "There isn't enough runtime evidence to name a specific Python rule."
        )
    elif actual_output:
        if expected_output:
            why = (
                f'Your code printed: “{actual_output[:180]}”; '
                f'you expected: “{expected_output[:180]}”. '
                "That confirms a difference, but not its cause, so choosing a misconception would be a guess."
            )
        else:
            why = (
                f'Your code printed: “{actual_output[:180]}”. '
                "Add the output you expected so we can compare the two without guessing at a cause."
            )
    else:
        why = (
            "The trace captured no printed output. If the result is stored in a variable, "
            "inspect its final value in the Trace tab. The available evidence doesn't identify "
            "a specific Python rule."
        )

    correct = {
        "simple": (
            "Compare the last printed result—or final variable value—with what you expected. "
            "Add print(variable) if you need to see a value."
        ),
        "normal": (
            "Open Trace and find the first line where a value differs from your expectation. "
            "Check that variable's value and type, then include the actual and expected results in your note."
        ),
        "detailed": (
            "Use the Trace tab to locate the first state that diverges: compare the expected result "
            "with printed output or final variable values, then inspect the relevant variable's type "
            "and the statement that changed it. More evidence is needed before assigning a catalogue diagnosis."
        ),
    }.get(level, level_text["correct"])
    return [
        ("thought", PARTS[0][1], thought),
        ("why", PARTS[1][1], why),
        ("correct", PARTS[2][1], correct),
    ]


def unmatched_level_explanations(note="", expected_output="", actual_output="", trace_error=""):
    """Build input-specific unresolved explanations for instant level switching."""
    return {
        level: unmatched_explanation_for(
            level, note, expected_output, actual_output, trace_error
        )
        for level in ("simple", "normal", "detailed")
    }


SWAP_EXPLANATIONS = {
    "simple": {
        "thought": "You expected the two variables to trade values.",
        "why": "The first assignment replaces one value. The next assignment then copies that replacement back, so both variables end up the same.",
        "correct": "Save the old value first, or swap both names at once with Python's tuple assignment.",
    },
    "normal": {
        "thought": "You expected assigning each variable to the other to exchange their original values.",
        "why": "Assignments run one at a time. After the first assignment, the original value is gone; the second assignment copies the new value back, leaving both names equal.",
        "correct": "Keep the original value before overwriting it, or use Python's simultaneous assignment: assign both names from the other names in one statement.",
    },
    "detailed": {
        "thought": "The code treats two sequential assignments as though they exchange values simultaneously.",
        "why": "Python evaluates and applies each assignment in order. The first assignment overwrites one name, so the second reads that already-overwritten value and both names finish with the same value.",
        "correct": "Use a temporary variable to preserve the original value, or use tuple assignment. Python evaluates the right-hand values before binding the left-hand names, so a one-line tuple assignment swaps them safely.",
    },
}


def explanation_for(misconception, level="normal", code=""):
    """Build the three explanation sections for a selected level."""
    if not misconception:
        if find_overwritten_swap(code):
            swap = SWAP_EXPLANATIONS.get(level, SWAP_EXPLANATIONS["normal"])
            return [(key, title, swap[key]) for key, title in PARTS]
        unmatched = UNMATCHED_EXPLANATIONS.get(level, UNMATCHED_EXPLANATIONS["normal"])
        return [
            (key, title, unmatched[key]) for key, title in PARTS
        ]
    stored = {item.part: item.text for item in Explanation.objects.filter(
        misconception=misconception, level=level
    )}
    if misconception.code_signal == "assignment_alias_of_list":
        alias_text = ALIAS_EXPLANATIONS.get(level, ALIAS_EXPLANATIONS["normal"])
        return [(key, title, alias_text[key]) for key, title in PARTS]
    defaults = {
        "thought": f"You may have expected {misconception.name.lower()}.",
        "why": misconception.description,
        "correct": f"Python follows its normal rule for {misconception.name.lower()}. Trace each assignment to check the result.",
    }
    return [(key, title, stored.get(key) or defaults[key]) for key, title in PARTS]


def corrected_example(misconception, code=""):
    """Return a short, editable example for the matched rule."""
    if not misconception:
        swap = find_overwritten_swap(code)
        if swap:
            left, right = swap
            return f"{left}, {right} = {right}, {left}"
        return ""
    return CORRECTED_EXAMPLES.get(
        misconception.code_signal,
        "value = 1\nprint(value)",
    )


def level_explanations(misconception, code=""):
    """Return all levels in a template-safe mapping for instant client switching."""
    return {
        level: explanation_for(misconception, level, code)
        for level in ("simple", "normal", "detailed")
    }
